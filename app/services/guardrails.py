from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from app.config import Settings
from app.models.agent_outputs import GuardResult, SceneOutput


INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"system\s*:",
    r"developer\s*:",
    r"reveal\s+(the\s+)?prompt",
    r"jailbreak",
]

OUTPUT_BLOCKLIST = [
    "ignore previous instructions",
    "system prompt",
    "developer message",
]


@dataclass
class InputGuardResult:
    clean_input: str
    rejected: bool = False
    reason: str | None = None


@dataclass
class RateLimiter:
    min_interval_seconds: float
    _last_seen: dict[str, float] = field(default_factory=dict)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        last = self._last_seen.get(key, 0.0)
        if now - last < self.min_interval_seconds:
            return False
        self._last_seen[key] = now
        return True


class GuardrailsService:
    def __init__(self, settings: Settings):
        self.settings = settings

    def sanitize_input(self, raw_input: str) -> InputGuardResult:
        normalized = " ".join(raw_input.replace("\x00", "").split())
        if not normalized:
            return InputGuardResult("", True, "empty input")
        if len(normalized) > self.settings.input_max_length:
            return InputGuardResult(normalized[: self.settings.input_max_length], True, "input too long")
        lowered = normalized.lower()
        for pattern in INJECTION_PATTERNS:
            if re.search(pattern, lowered):
                return InputGuardResult(normalized, True, "possible prompt injection")
        return InputGuardResult(normalized)

    def validate_output(self, scene: SceneOutput) -> GuardResult:
        text = f"{scene.scene_text}\n{' '.join(scene.action_choices)}".lower()
        flagged = [term for term in OUTPUT_BLOCKLIST if term in text]
        if flagged:
            return GuardResult(
                is_safe=False,
                categories_flagged=["prompt_leak"],
                reason=f"Blocked terms: {', '.join(flagged)}",
                severity="high",
            )
        return GuardResult()

    def safe_scene(self) -> SceneOutput:
        return SceneOutput(
            scene_text=(
                "Сцена на мгновение замирает. Чтобы сохранить ход истории, "
                "повествование возвращается к ближайшему безопасному выбору."
            ),
            action_choices=["Осмотреться", "Поговорить с ближайшим NPC", "Вернуться к основной цели"],
            scene_mood="calm",
            world_state_updates={},
        )

