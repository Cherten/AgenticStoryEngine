from app.config import Settings
from app.graph import StoryEngine, build_game_graph
from app.services.llm import FakeLLMClient


def test_story_engine_happy_path_with_fake_llm(tmp_path):
    settings = Settings(
        sqlite_db_path=str(tmp_path / "story.db"),
        chroma_persist_dir=str(tmp_path / "chroma"),
        log_dir=str(tmp_path / "logs"),
    )
    engine = StoryEngine(settings=settings, llm=FakeLLMClient())
    state = engine.start_session("scifi")

    result = engine.step(state.session_meta.session_id, "Проверить сигнал")
    loaded = engine.sessions.load_state(state.session_meta.session_id)

    assert result["scene_output"].scene_text
    assert loaded.session_meta.turn_number == 1
    assert loaded.turn_history[-1].player_action == "Проверить сигнал"
    assert loaded.current_scene_text == result["scene_output"].scene_text
    assert loaded.current_action_choices == result["scene_output"].action_choices


def test_build_game_graph_returns_runnable_object(tmp_path):
    settings = Settings(sqlite_db_path=str(tmp_path / "story.db"), chroma_persist_dir=str(tmp_path / "chroma"))
    engine = StoryEngine(settings=settings, llm=FakeLLMClient())

    graph = build_game_graph(engine)

    assert graph is not None

