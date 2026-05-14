from typing import Any, Literal

from pydantic import BaseModel, Field


class ArcUpdate(BaseModel):
    new_phase: str | None = None
    plot_point_hit: str | None = None
    twist_triggered: str | None = None


class DirectorOutput(BaseModel):
    narrative_directive: str
    npc_directives: dict[str, str] = Field(default_factory=dict)
    arc_update: ArcUpdate | None = None
    should_generate_image: bool = False
    tension_delta: int = Field(default=0, ge=-2, le=2)


class CharacterOutput(BaseModel):
    dialogue: str | None = None
    action: str
    emotional_state_update: str = "calm"
    relationship_delta: int = Field(default=0, ge=-10, le=10)
    internal_thought: str = ""


class SceneOutput(BaseModel):
    scene_text: str
    action_choices: list[str] = Field(default_factory=list, min_length=0, max_length=4)
    image_prompt: str | None = None
    scene_mood: str = "mystery"
    world_state_updates: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def rejection(cls, message: str) -> "SceneOutput":
        return cls(scene_text=message, action_choices=["Попробовать другое действие"])


class GuardResult(BaseModel):
    is_safe: bool = True
    categories_flagged: list[str] = Field(default_factory=list)
    reason: str | None = None
    severity: Literal["none", "low", "medium", "high"] = "none"


class LLMCallRecord(BaseModel):
    node: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    status: str = "ok"

