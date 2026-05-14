from __future__ import annotations

from dataclasses import dataclass

from app.models.game_state import GameState


INPUT_COST_PER_1M = 0.15
OUTPUT_COST_PER_1M = 0.60


@dataclass
class TurnMetrics:
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    image_count: int = 0

    @property
    def cost_usd(self) -> float:
        return (
            self.input_tokens * INPUT_COST_PER_1M / 1_000_000
            + self.output_tokens * OUTPUT_COST_PER_1M / 1_000_000
            + self.image_count * 0.04
        )


def session_stats(state: GameState) -> dict[str, str | int | float]:
    return {
        "session_id": state.session_meta.session_id,
        "turn": state.session_meta.turn_number,
        "phase": str(state.story_arc.phase),
        "tension": state.story_arc.tension_level,
        "images": state.image_count,
        "tokens": state.total_tokens,
        "cost_usd": round(state.total_cost_usd, 4),
        "status": state.session_meta.status,
    }

