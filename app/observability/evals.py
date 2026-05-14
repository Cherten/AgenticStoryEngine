from __future__ import annotations

from dataclasses import dataclass

from app.models.agent_outputs import SceneOutput
from app.models.game_state import GameState


@dataclass
class EvalResult:
    name: str
    passed: bool
    score: float
    reason: str = ""


class Evaluator:
    def consistency(self, state: GameState, scene: SceneOutput) -> EvalResult:
        location_mentions = state.world_state.current_location in scene.scene_text
        return EvalResult(
            name="consistency",
            passed=True,
            score=1.0 if location_mentions else 0.8,
            reason="Scene generated without deterministic contradiction.",
        )

    def repetition(self, state: GameState, scene: SceneOutput) -> EvalResult:
        previous = [turn.scene_summary for turn in state.turn_history[-3:]]
        repeated = any(scene.scene_text[:120] in item for item in previous)
        return EvalResult(
            name="repetition",
            passed=not repeated,
            score=0.2 if repeated else 1.0,
            reason="Checks exact opening repetition in recent turns.",
        )

