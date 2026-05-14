from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings


class JsonlLogger:
    def __init__(self, settings: Settings):
        self.log_dir = Path(settings.log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.log_dir / "events.jsonl"

    def log(self, event: str, payload: dict[str, Any]) -> None:
        safe_payload = {
            key: ("[masked]" if "key" in key.lower() or "secret" in key.lower() else value)
            for key, value in payload.items()
        }
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "payload": safe_payload,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

