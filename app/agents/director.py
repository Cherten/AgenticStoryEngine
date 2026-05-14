from __future__ import annotations

from app.config import Settings
from app.memory.context_builder import ContextBuilder
from app.models.agent_outputs import ArcUpdate, DirectorOutput
from app.models.game_state import GameState
from app.services.llm import LLMChatRequest, LLMClient


class DirectorAgent:
    def __init__(self, settings: Settings, llm: LLMClient, context: ContextBuilder):
        self.settings = settings
        self.llm = llm
        self.context = context

    def run(self, state: GameState, rag_results: dict, player_action: str) -> DirectorOutput:
        messages = self.context.build_director_context(state, rag_results, player_action)
        try:
            response = self.llm.chat(
                LLMChatRequest(
                    messages=messages,
                    model=self.settings.llm_model,
                    temperature=self.settings.llm_temperature_director,
                    max_tokens=self.settings.llm_max_tokens_director,
                    response_format={"type": "json_object"},
                )
            )
            return DirectorOutput.model_validate(response.json())
        except Exception:
            active = state.active_characters()
            return DirectorOutput(
                narrative_directive="Продолжить историю логично, без резкого поворота, учитывая последний выбор игрока.",
                npc_directives={name: "Отреагируй сдержанно и в рамках цели персонажа." for name in active},
                arc_update=ArcUpdate(),
                should_generate_image=False,
                tension_delta=0,
            )

