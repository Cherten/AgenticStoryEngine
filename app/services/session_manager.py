from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings
from app.models.game_state import GameState


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class SessionInfo:
    session_id: str
    genre: str
    difficulty: str
    language: str
    created_at: str
    updated_at: str
    status: str


class SessionManager:
    def __init__(self, settings: Settings):
        self.db_path = Path(settings.sqlite_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    genre TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    language TEXT DEFAULT 'ru',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    status TEXT DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS game_states (
                    session_id TEXT NOT NULL,
                    turn_number INTEGER NOT NULL,
                    state_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (session_id, turn_number),
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                );

                CREATE TABLE IF NOT EXISTS turn_log (
                    session_id TEXT NOT NULL,
                    turn_number INTEGER NOT NULL,
                    player_action TEXT,
                    scene_text TEXT,
                    state_diff_json TEXT,
                    latency_ms INTEGER,
                    tokens_used INTEGER,
                    cost_usd REAL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (session_id, turn_number),
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                );
                """
            )

    def save_state(self, state: GameState) -> None:
        meta = state.session_meta
        timestamp = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions(session_id, genre, difficulty, language, created_at, updated_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    status = excluded.status
                """,
                (
                    meta.session_id,
                    meta.genre.value,
                    meta.difficulty.value,
                    meta.language.value,
                    meta.created_at.isoformat(),
                    timestamp,
                    meta.status,
                ),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO game_states(session_id, turn_number, state_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (meta.session_id, meta.turn_number, state.to_json(), timestamp),
            )

    def log_turn(
        self,
        state: GameState,
        player_action: str,
        scene_text: str,
        state_diff: dict[str, Any] | None = None,
        latency_ms: int = 0,
    ) -> None:
        meta = state.session_meta
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO turn_log(
                    session_id, turn_number, player_action, scene_text, state_diff_json,
                    latency_ms, tokens_used, cost_usd, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    meta.session_id,
                    meta.turn_number,
                    player_action,
                    scene_text,
                    json.dumps(state_diff or {}, ensure_ascii=False),
                    latency_ms,
                    state.total_tokens,
                    state.total_cost_usd,
                    now_iso(),
                ),
            )

    def load_state(self, session_id: str, turn: int | None = None) -> GameState:
        query = (
            "SELECT state_json FROM game_states WHERE session_id = ? AND turn_number = ?"
            if turn is not None
            else "SELECT state_json FROM game_states WHERE session_id = ? ORDER BY turn_number DESC LIMIT 1"
        )
        params: tuple[Any, ...] = (session_id, turn) if turn is not None else (session_id,)
        with self._connect() as conn:
            row = conn.execute(query, params).fetchone()
        if row is None:
            raise KeyError(f"Session not found: {session_id}")
        return GameState.from_json(row["state_json"])

    def list_sessions(self) -> list[SessionInfo]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions ORDER BY updated_at DESC"
            ).fetchall()
        return [SessionInfo(**dict(row)) for row in rows]

    def mark_completed(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET status = 'completed', updated_at = ? WHERE session_id = ?",
                (now_iso(), session_id),
            )

