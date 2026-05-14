from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from app.config import Settings

try:
    from openai import OpenAI
except Exception:  # pragma: no cover - optional dependency guard
    OpenAI = None


@dataclass
class LLMChatRequest:
    messages: list[dict[str, str]]
    model: str
    temperature: float = 0.8
    max_tokens: int = 2500
    response_format: dict[str, str] | None = None


@dataclass
class LLMChatResponse:
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    model: str = ""
    finish_reason: str = "stop"

    def json(self) -> dict[str, Any]:
        return json.loads(self.content)


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = (
            OpenAI(
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                default_headers=self._default_headers(),
            )
            if settings.has_openai_key and OpenAI
            else None
        )

    def _default_headers(self) -> dict[str, str]:
        if "openrouter.ai" not in self.settings.openai_base_url:
            return {}
        return {
            "HTTP-Referer": self.settings.openrouter_http_referer,
            "X-Title": self.settings.openrouter_app_title,
        }

    def chat(self, request: LLMChatRequest) -> LLMChatResponse:
        if self._client is None:
            raise RuntimeError("ASE_OPENAI_API_KEY is required for live LLM generation")

        start = time.perf_counter()
        last_error: Exception | None = None
        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                response = self._client.chat.completions.create(
                    model=request.model,
                    messages=request.messages,
                    temperature=request.temperature,
                    max_tokens=request.max_tokens,
                    response_format=request.response_format,
                    timeout=self.settings.llm_timeout_seconds,
                )
                usage = response.usage
                choice = response.choices[0]
                return LLMChatResponse(
                    content=choice.message.content or "",
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    latency_ms=int((time.perf_counter() - start) * 1000),
                    model=response.model,
                    finish_reason=choice.finish_reason or "stop",
                )
            except Exception as exc:  # pragma: no cover - network-specific
                last_error = exc
                if attempt >= self.settings.llm_max_retries:
                    break
                time.sleep(min(2 * (attempt + 1), 30))
        raise RuntimeError(f"LLM request failed: {last_error}") from last_error

    def embed(self, text: str) -> list[float] | None:
        if self._client is None:
            return None
        last_error: Exception | None = None
        for attempt in range(self.settings.embedding_max_retries + 1):
            try:
                response = self._client.embeddings.create(
                    model=self.settings.embedding_model,
                    input=text,
                    timeout=self.settings.embedding_timeout_seconds,
                )
                return response.data[0].embedding
            except Exception as exc:  # pragma: no cover - network-specific
                last_error = exc
                if attempt >= self.settings.embedding_max_retries:
                    break
                time.sleep(2)
        return None


class FakeLLMClient:
    def chat(self, request: LLMChatRequest) -> LLMChatResponse:
        payload = {
            "narrative_directive": "Продвинуть сцену, сохраняя тон жанра и последствия выбора игрока.",
            "npc_directives": {},
            "should_generate_image": False,
            "tension_delta": 1,
            "scene_text": "Сцена продолжается: выбор игрока меняет расстановку сил, а детали мира становятся яснее.",
            "action_choices": ["Осмотреться", "Поговорить с NPC", "Пойти к новой локации"],
            "scene_mood": "mystery",
            "world_state_updates": {"global_events": ["Игрок сделал значимый выбор."]},
            "is_safe": True,
            "categories_flagged": [],
            "reason": None,
            "severity": "none",
        }
        return LLMChatResponse(content=json.dumps(payload, ensure_ascii=False), model=request.model)

    def embed(self, text: str) -> list[float]:
        seed = sum(ord(char) for char in text) or 1
        return [float((seed + i) % 97) / 97 for i in range(64)]

