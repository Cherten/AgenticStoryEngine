from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.models.enums import CharacterRole, Difficulty, Genre, Language, StoryPhase
from app.models.game_state import (
    CharacterState,
    GameState,
    ItemState,
    PlayerState,
    SessionMeta,
    StoryArc,
    TurnRecord,
    WorldState,
)


class WorldStateManager:
    def __init__(self, template_dir: str = "app/templates/genres"):
        self.template_dir = Path(template_dir)

    def create_initial_state(
        self,
        genre: str = "noir",
        difficulty: str = "normal",
        language: str = "ru",
    ) -> GameState:
        template = self._load_template(genre)
        start_location = template["start_location"]
        meta = SessionMeta(
            genre=Genre(genre),
            difficulty=Difficulty(difficulty),
            language=Language(language),
        )
        characters = {
            raw["name"]: CharacterState(
                name=raw["name"],
                role=CharacterRole(raw.get("role", "neutral")),
                personality=raw["personality"],
                current_location=raw.get("location", start_location),
                emotional_state=raw.get("emotional_state", "calm"),
                goals=raw.get("goals", []),
                relationships={"player": raw.get("relationship", 0)},
                is_present_in_scene=raw.get("present", True),
            )
            for raw in template.get("characters", [])
        }
        items = {
            raw["name"]: ItemState(
                name=raw["name"],
                description=raw.get("description", ""),
                location=raw.get("location", start_location),
            )
            for raw in template.get("items", [])
        }
        return GameState(
            session_meta=meta,
            world_state=WorldState(
                current_location=start_location,
                time_of_day=template.get("time_of_day", "evening"),
                weather=template.get("weather", "cloudy"),
                available_locations=template.get("locations", [start_location]),
                items=items,
            ),
            characters=characters,
            player_state=PlayerState(location=start_location),
            story_arc=StoryArc(
                phase=StoryPhase.EXPOSITION,
                main_conflict=template["main_conflict"],
                planned_twists=template.get("planned_twists", []),
            ),
            recent_summary=template.get("opening_summary", ""),
            current_scene_text=f"{template.get('opening_summary', '')}\n\nЧто вы сделаете первым?",
            current_action_choices=["Осмотреться", "Поговорить с ближайшим NPC", "Изучить улику"],
        )

    def lore_documents(self, genre: str) -> list[str]:
        template = self._load_template(genre)
        docs = [template.get("lore", "")]
        for character in template.get("characters", []):
            docs.append(
                f"NPC {character['name']}: {character['personality']}. "
                f"Goals: {', '.join(character.get('goals', []))}."
            )
        return [doc for doc in docs if doc.strip()]

    def apply_updates(
        self,
        state: GameState,
        updates: dict[str, Any] | None,
        player_action: str,
        scene_text: str,
        action_choices: list[str] | None = None,
        image_url: str | None = None,
        npc_actions: dict[str, str] | None = None,
    ) -> GameState:
        updates = updates or {}
        if location := updates.get("current_location"):
            if location in state.world_state.available_locations:
                state.world_state.current_location = location
                state.player_state.location = location

        if time_of_day := updates.get("time_of_day"):
            state.world_state.time_of_day = str(time_of_day)
        if weather := updates.get("weather"):
            state.world_state.weather = str(weather)

        for event in updates.get("global_events", []):
            if event not in state.world_state.global_events:
                state.world_state.global_events.append(str(event))

        for fact in updates.get("known_facts", []):
            if fact not in state.player_state.known_facts:
                state.player_state.known_facts.append(str(fact))

        for character_name, change in updates.get("characters", {}).items():
            character = state.characters.get(character_name)
            if not character:
                continue
            if emotional_state := change.get("emotional_state"):
                character.emotional_state = str(emotional_state)
            if relationship_delta := change.get("relationship_delta"):
                current = character.relationships.get("player", 0)
                character.relationships["player"] = max(
                    -100, min(100, current + int(relationship_delta))
                )
            if location := change.get("current_location"):
                character.current_location = str(location)

        state.session_meta.turn_number += 1
        state.story_arc.turns_in_current_phase += 1
        state.current_scene_text = scene_text
        state.current_action_choices = action_choices or []
        state.current_image_url = image_url
        state.turn_history.append(
            TurnRecord(
                turn_number=state.session_meta.turn_number,
                player_action=player_action,
                scene_summary=scene_text[:700],
                npc_actions=npc_actions or {},
                state_diff=updates,
            )
        )
        if state.session_meta.turn_number >= 30 or state.story_arc.phase == StoryPhase.RESOLUTION:
            state.session_meta.status = "completed"
        return state

    def _load_template(self, genre: str) -> dict[str, Any]:
        path = self.template_dir / f"{genre}.yaml"
        if not path.exists():
            raise ValueError(f"Unknown genre template: {genre}")
        with path.open("r", encoding="utf-8") as handle:
            return yaml.safe_load(handle)

