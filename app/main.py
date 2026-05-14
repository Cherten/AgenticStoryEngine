from __future__ import annotations

import streamlit as st

from app.config import get_settings
from app.graph import StoryEngine
from app.models.game_state import GameState
from app.observability.metrics import session_stats


def get_engine() -> StoryEngine:
    if "engine" not in st.session_state:
        st.session_state.engine = StoryEngine(get_settings())
    return st.session_state.engine


def hydrate_loaded_scene(state: GameState) -> None:
    st.session_state.last_scene = (
        state.current_scene_text
        or (state.turn_history[-1].scene_summary if state.turn_history else "")
        or state.recent_summary
        or "История готова начаться."
    )
    st.session_state.last_choices = state.current_action_choices or [
        "Осмотреться",
        "Поговорить",
        "Двигаться дальше",
    ]
    if state.current_image_url:
        st.session_state.last_image = state.current_image_url
    else:
        st.session_state.pop("last_image", None)


def render_sidebar(engine: StoryEngine) -> None:
    st.sidebar.header("Сессия")
    try:
        sessions = engine.sessions.list_sessions()
    except Exception as exc:
        st.sidebar.warning(f"Не удалось прочитать сохранения: {exc}")
        sessions = []
    if sessions:
        selected = st.sidebar.selectbox(
            "Загрузить сохранение",
            options=[""] + [session.session_id for session in sessions],
            format_func=lambda value: "Не выбрано" if not value else value[:8],
        )
        if selected and st.sidebar.button("Загрузить"):
            state = engine.sessions.load_state(selected)
            st.session_state.session_id = selected
            hydrate_loaded_scene(state)
            st.rerun()
    if "session_id" in st.session_state:
        state = engine.sessions.load_state(st.session_state.session_id)
        st.sidebar.json(session_stats(state))


def render_new_game(engine: StoryEngine) -> None:
    st.subheader("Новая история")
    genre = st.selectbox("Жанр", ["noir", "fantasy", "scifi"], format_func={"noir": "Нуар", "fantasy": "Фэнтези", "scifi": "Sci-Fi"}.get)
    difficulty = st.selectbox("Сложность", ["easy", "normal", "hard"], index=1)
    if st.button("Начать новую игру"):
        state = engine.start_session(genre, difficulty, "ru")
        st.session_state.session_id = state.session_meta.session_id
        hydrate_loaded_scene(state)
        st.rerun()


def render_game(engine: StoryEngine) -> None:
    state = engine.sessions.load_state(st.session_state.session_id)
    if "last_scene" not in st.session_state or "last_choices" not in st.session_state:
        hydrate_loaded_scene(state)
    st.subheader(f"{state.session_meta.genre.value.upper()} / ход {state.session_meta.turn_number}")
    if not get_settings().has_openai_key:
        st.info("Нет `ASE_OPENAI_API_KEY`: приложение запустится, но LLM/image вызовы будут заменены fallback-сценами.")

    if st.session_state.get("last_scene"):
        st.markdown(st.session_state.last_scene)
    elif state.turn_history:
        st.markdown(state.turn_history[-1].scene_summary)
    else:
        st.markdown(state.recent_summary or "История готова начаться.")

    if image_url := st.session_state.get("last_image"):
        st.image(image_url)

    choices = st.session_state.get("last_choices") or ["Осмотреться", "Поговорить", "Двигаться дальше"]
    selected = st.radio("Выберите действие", choices, index=0)
    free_text = st.text_area("Или введите своё действие", max_chars=get_settings().input_max_length)
    action = free_text.strip() or selected

    if st.button("Сделать ход", disabled=state.session_meta.status == "completed"):
        with st.spinner("Агенты собирают сцену..."):
            result = engine.step(state.session_meta.session_id, action)
        scene = result.get("scene_output")
        if scene is None:
            st.error(result.get("error") or "Не удалось собрать сцену.")
            return
        st.session_state.last_scene = scene.scene_text
        st.session_state.last_choices = scene.action_choices
        st.session_state.last_image = result.get("image_url")
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Agentic Story Engine", page_icon="ASE", layout="wide")
    st.title("Agentic Story Engine")
    engine = get_engine()
    render_sidebar(engine)
    if "session_id" not in st.session_state:
        render_new_game(engine)
    else:
        col1, col2 = st.columns([3, 1])
        with col1:
            render_game(engine)
        with col2:
            if st.button("Новая игра"):
                del st.session_state["session_id"]
                st.session_state.pop("last_scene", None)
                st.session_state.pop("last_choices", None)
                st.session_state.pop("last_image", None)
                st.rerun()


if __name__ == "__main__":
    main()

