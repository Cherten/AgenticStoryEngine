from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import Settings
from app.models.game_state import GameState, TurnRecord


class ContextBuilder:
    def __init__(self, settings: Settings, prompt_dir: str = "app/templates/prompts"):
        self.settings = settings
        self.prompt_dir = Path(prompt_dir)

    def build_director_context(self, state: GameState, rag_results: dict[str, Any], player_action: str) -> list[dict[str, str]]:
        return self._messages(
            "director.md",
            state,
            rag_results,
            f"Действие игрока: {player_action}\nСформируй JSON directive для текущего хода.",
        )

    def build_character_context(
        self,
        state: GameState,
        character_name: str,
        directive: str,
        rag_results: dict[str, Any],
        player_action: str,
    ) -> list[dict[str, str]]:
        character = state.characters[character_name]
        user = (
            f"Персонаж: {character.model_dump_json()}\n"
            f"Directive: {directive}\n"
            f"Действие игрока: {player_action}\n"
            "Верни JSON CharacterOutput."
        )
        return self._messages("character.md", state, rag_results, user)

    def build_composer_context(
        self,
        state: GameState,
        directive: str,
        npc_outputs: dict[str, Any],
        rag_results: dict[str, Any],
        player_action: str,
        safe_mode: bool = False,
    ) -> list[dict[str, str]]:
        user = (
            f"Directive: {directive}\nNPC outputs: {json.dumps(npc_outputs, ensure_ascii=False)}\n"
            f"Действие игрока: {player_action}\nSafe mode: {safe_mode}\n"
            "Собери финальную сцену и верни JSON SceneOutput."
        )
        return self._messages("composer.md", state, rag_results, user)

    def estimate_tokens(self, messages: list[dict[str, str]]) -> int:
        return max(1, sum(len(message["content"]) for message in messages) // 4)

    def truncate_to_budget(self, messages: list[dict[str, str]], budget: int) -> list[dict[str, str]]:
        if self.estimate_tokens(messages) <= budget:
            return messages
        truncated = [dict(message) for message in messages]
        for message in reversed(truncated):
            if message["role"] == "user" and len(message["content"]) > 1000:
                message["content"] = message["content"][:4000] + "\n[context truncated]"
                break
        return truncated

    def short_term_context(self, turn_history: list[TurnRecord], n: int | None = None) -> str:
        window = n or self.settings.short_term_window
        parts = []
        for turn in turn_history[-window:]:
            parts.append(
                f"--- Ход {turn.turn_number} ---\n"
                f"Действие игрока: {turn.player_action}\n"
                f"Что произошло: {turn.scene_summary}\n"
                f"Действия NPC: {json.dumps(turn.npc_actions, ensure_ascii=False)}"
            )
        return "\n\n".join(parts)

    def _messages(
        self,
        prompt_name: str,
        state: GameState,
        rag_results: dict[str, Any],
        user_content: str,
    ) -> list[dict[str, str]]:
        system = (
            self._read_prompt(prompt_name)
            .replace("{genre}", state.session_meta.genre.value)
            .replace("{language}", state.session_meta.language.value)
        )
        context = {
            "world_state": state.world_state.model_dump(mode="json"),
            "story_arc": state.story_arc.model_dump(mode="json"),
            "recent_summary": state.recent_summary,
            "short_term": self.short_term_context(state.turn_history),
            "rag": self._serialize_rag(rag_results),
        }
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            {"role": "user", "content": user_content},
        ]
        return self.truncate_to_budget(messages, self.settings.context_budget_input)

    def _read_prompt(self, name: str) -> str:
        path = self.prompt_dir / name
        return path.read_text(encoding="utf-8")

    def _serialize_rag(self, rag_results: dict[str, Any]) -> dict[str, Any]:
        if isinstance(rag_results, list):
            return {"chunks": [getattr(chunk, "text", str(chunk)) for chunk in rag_results]}
        serialized = {}
        for key, value in rag_results.items():
            if isinstance(value, list):
                serialized[key] = [getattr(chunk, "text", str(chunk)) for chunk in value]
            elif isinstance(value, dict):
                serialized[key] = {
                    nested_key: [getattr(chunk, "text", str(chunk)) for chunk in chunks]
                    for nested_key, chunks in value.items()
                }
            else:
                serialized[key] = value
        return serialized

