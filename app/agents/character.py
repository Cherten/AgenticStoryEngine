from __future__ import annotations

from app.config import Settings
from app.memory.context_builder import ContextBuilder
from app.models.agent_outputs import CharacterOutput
from app.models.game_state import GameState
from app.services.llm import LLMChatRequest, LLMClient


class CharacterAgent:
    def __init__(self, settings: Settings, llm: LLMClient, context: ContextBuilder):
        self.settings = settings
        self.llm = llm
        self.context = context

    def run(
        self,
        state: GameState,
        character_name: str,
        directive: str,
        rag_results: dict,
        player_action: str,
    ) -> CharacterOutput:
        messages = self.context.build_character_context(
            state, character_name, directive, rag_results, player_action
        )
        try:
            response = self.llm.chat(
                LLMChatRequest(
                    messages=messages,
                    model=self.settings.llm_model,
                    temperature=self.settings.llm_temperature_character,
                    max_tokens=self.settings.llm_max_tokens_character,
                    response_format={"type": "json_object"},
                )
            )
            return CharacterOutput.model_validate(response.json())
        except Exception:
            return CharacterOutput(action=f"{character_name} молча наблюдает за развитием событий.")

