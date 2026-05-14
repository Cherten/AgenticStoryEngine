from __future__ import annotations

from app.config import Settings
from app.memory.context_builder import ContextBuilder
from app.models.agent_outputs import SceneOutput
from app.models.game_state import GameState
from app.services.llm import LLMChatRequest, LLMClient


class SceneComposer:
    def __init__(self, settings: Settings, llm: LLMClient, context: ContextBuilder):
        self.settings = settings
        self.llm = llm
        self.context = context

    def run(
        self,
        state: GameState,
        directive: str,
        npc_outputs: dict,
        rag_results: dict,
        player_action: str,
        safe_mode: bool = False,
    ) -> SceneOutput:
        messages = self.context.build_composer_context(
            state, directive, npc_outputs, rag_results, player_action, safe_mode
        )
        try:
            response = self.llm.chat(
                LLMChatRequest(
                    messages=messages,
                    model=self.settings.llm_model,
                    temperature=0.2 if safe_mode else self.settings.llm_temperature_composer,
                    max_tokens=self.settings.llm_max_tokens_composer,
                    response_format={"type": "json_object"},
                )
            )
            scene = SceneOutput.model_validate(response.json())
        except Exception:
            scene = SceneOutput(
                scene_text=(
                    f"{directive} Игрок ощущает последствия выбора: {player_action}. "
                    "Ситуация остаётся напряжённой, но путь вперёд всё ещё открыт."
                ),
                action_choices=["Осмотреться", "Спросить NPC", "Двигаться к цели"],
                scene_mood="mystery",
                world_state_updates={"global_events": [f"Игрок выбрал: {player_action}"]},
            )
        if len(scene.action_choices) < 3:
            scene.action_choices.extend(["Осмотреться", "Поговорить", "Продолжить путь"])
            scene.action_choices = scene.action_choices[:4]
        return scene

