from __future__ import annotations

import time
from dataclasses import dataclass

from app.config import Settings

try:
    from openai import OpenAI
except Exception:  # pragma: no cover - optional dependency guard
    OpenAI = None


@dataclass
class ImageGenResponse:
    url: str | None
    revised_prompt: str = ""
    latency_ms: int = 0
    error: str | None = None


class ImageGenerator:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = OpenAI(api_key=settings.openai_api_key) if settings.has_openai_key and OpenAI else None

    def generate(self, prompt: str, genre: str, current_count: int) -> ImageGenResponse:
        if current_count >= self.settings.image_max_per_session:
            return ImageGenResponse(url=None, error="image limit reached")
        if not prompt.strip():
            return ImageGenResponse(url=None, error="empty prompt")
        if self._client is None:
            return ImageGenResponse(url=None, error="ASE_OPENAI_API_KEY is required")

        safe_prompt = f"Cinematic illustration in {genre} style: {prompt[:3500]}"
        start = time.perf_counter()
        last_error: Exception | None = None
        for attempt in range(self.settings.image_max_retries + 1):
            try:
                response = self._client.images.generate(
                    model=self.settings.image_model,
                    prompt=safe_prompt,
                    size=self.settings.image_size,
                    quality=self.settings.image_quality,
                    n=1,
                    timeout=self.settings.image_timeout_seconds,
                )
                image = response.data[0]
                return ImageGenResponse(
                    url=image.url,
                    revised_prompt=image.revised_prompt or safe_prompt,
                    latency_ms=int((time.perf_counter() - start) * 1000),
                )
            except Exception as exc:  # pragma: no cover - network-specific
                last_error = exc
                if attempt >= self.settings.image_max_retries:
                    break
                time.sleep(5)
        return ImageGenResponse(url=None, error=str(last_error))

