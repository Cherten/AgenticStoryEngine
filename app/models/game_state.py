from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from app.models.enums import (
    CharacterRole,
    Difficulty,
    Genre,
    Health,
    Language,
    StoryPhase,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ItemState(BaseModel):
    name: str
    description: str = ""
    location: str | None = None
    owner: str | None = None


class SessionMeta(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid4()))
    genre: Genre = Genre.NOIR
    difficulty: Difficulty = Difficulty.NORMAL
    language: Language = Language.RU
    created_at: datetime = Field(default_factory=utc_now)
    turn_number: int = 0
    status: str = "active"


class WorldState(BaseModel):
    current_location: str
    time_of_day: str = "evening"
    weather: str = "cloudy"
    global_events: list[str] = Field(default_factory=list)
    available_locations: list[str] = Field(default_factory=list)
    items: dict[str, ItemState] = Field(default_factory=dict)
    locked_areas: list[str] = Field(default_factory=list)


class CharacterState(BaseModel):
    name: str
    role: CharacterRole = CharacterRole.NEUTRAL
    personality: str
    current_location: str
    emotional_state: str = "calm"
    goals: list[str] = Field(default_factory=list)
    inventory: list[str] = Field(default_factory=list)
    relationships: dict[str, int] = Field(default_factory=dict)
    is_alive: bool = True
    is_present_in_scene: bool = True


class PlayerState(BaseModel):
    location: str
    inventory: list[str] = Field(default_factory=list)
    reputation: dict[str, int] = Field(default_factory=dict)
    known_facts: list[str] = Field(default_factory=list)
    health: Health = Health.HEALTHY


class StoryArc(BaseModel):
    phase: StoryPhase = StoryPhase.EXPOSITION
    main_conflict: str
    plot_points_hit: list[str] = Field(default_factory=list)
    planned_twists: list[str] = Field(default_factory=list)
    tension_level: int = Field(default=2, ge=0, le=10)
    turns_in_current_phase: int = 0


class TurnRecord(BaseModel):
    turn_number: int
    player_action: str
    scene_summary: str
    npc_actions: dict[str, str] = Field(default_factory=dict)
    state_diff: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)


class GameState(BaseModel):
    session_meta: SessionMeta
    world_state: WorldState
    characters: dict[str, CharacterState]
    player_state: PlayerState
    story_arc: StoryArc
    turn_history: list[TurnRecord] = Field(default_factory=list)
    recent_summary: str = ""
    current_scene_text: str = ""
    current_action_choices: list[str] = Field(default_factory=list)
    current_image_url: str | None = None
    image_count: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0

    def to_json(self) -> str:
        return self.model_dump_json()

    @classmethod
    def from_json(cls, value: str) -> "GameState":
        return cls.model_validate_json(value)

    def next_turn_number(self) -> int:
        return self.session_meta.turn_number + 1

    def active_characters(self) -> dict[str, CharacterState]:
        return {
            name: character
            for name, character in self.characters.items()
            if character.is_alive and character.is_present_in_scene
        }

