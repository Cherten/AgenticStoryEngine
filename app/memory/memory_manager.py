from __future__ import annotations

from app.config import Settings
from app.models.agent_outputs import SceneOutput
from app.models.game_state import GameState
from app.services.retriever import RetrieverService
from app.services.session_manager import SessionManager


class MemoryManager:
    def __init__(self, settings: Settings, sessions: SessionManager, retriever: RetrieverService):
        self.settings = settings
        self.sessions = sessions
        self.retriever = retriever

    def update_after_turn(
        self,
        state: GameState,
        scene: SceneOutput,
        character_actions: dict[str, str],
    ) -> GameState:
        turn = state.session_meta.turn_number
        self.retriever.index_event(
            state.session_meta.session_id,
            turn,
            scene.scene_text[:1000],
            importance="high" if state.story_arc.tension_level >= 7 else "medium",
        )
        for character_name, action in character_actions.items():
            self.retriever.index_character_interaction(
                state.session_meta.session_id,
                character_name,
                turn,
                action,
            )
        self.summarize_if_needed(state)
        self.save_checkpoint(state)
        return state

    def summarize_if_needed(self, state: GameState) -> GameState:
        turn_number = state.session_meta.turn_number
        if turn_number == 0 or turn_number % self.settings.summarization_interval != 0:
            return state
        older = state.turn_history[:-self.settings.short_term_window]
        if not older:
            return state
        key_events = "; ".join(turn.scene_summary for turn in older[-5:])
        state.recent_summary = (
            f"{state.recent_summary}\nКраткое резюме последних событий: {key_events}"
        ).strip()[:2000]
        return state

    def save_checkpoint(self, state: GameState) -> None:
        self.sessions.save_state(state)

    def load_checkpoint(self, session_id: str, turn: int | None = None) -> GameState:
        return self.sessions.load_state(session_id, turn)

