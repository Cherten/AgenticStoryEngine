from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings
from app.services.llm import LLMClient


@dataclass
class RetrievedChunk:
    text: str
    score: float
    source: str
    metadata: dict[str, Any]
    token_count: int


def recency_score(doc_turn: int | None, current_turn: int, max_turns: int = 30) -> float:
    if doc_turn is None:
        return 0.5
    return max(0.0, 1.0 - (current_turn - doc_turn) / max_turns)


class RetrieverService:
    def __init__(self, settings: Settings, llm: LLMClient | Any):
        self.settings = settings
        self.llm = llm
        self._fallback_docs: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        Path(settings.chroma_persist_dir).mkdir(parents=True, exist_ok=True)
        try:
            import chromadb

            self._client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
        except Exception:
            self._client = None

    def query_lore(self, query: str, session_id: str, top_n: int | None = None, max_tokens: int = 300) -> list[RetrievedChunk]:
        return self._query("world_lore", query, session_id, None, top_n or self.settings.rag_top_n_lore, max_tokens)

    def query_events(
        self,
        query: str,
        session_id: str,
        current_turn: int,
        top_n: int | None = None,
        max_tokens: int = 400,
    ) -> list[RetrievedChunk]:
        return self._query("event_log", query, session_id, current_turn, top_n or self.settings.rag_top_n_events, max_tokens)

    def query_character_memory(
        self,
        query: str,
        character_name: str,
        session_id: str,
        current_turn: int,
        top_n: int | None = None,
        max_tokens: int = 300,
    ) -> list[RetrievedChunk]:
        return self._query(
            f"character_memory_{self._collection_suffix(character_name)}",
            query,
            session_id,
            current_turn,
            top_n or self.settings.rag_top_n_character,
            max_tokens,
        )

    def index_event(self, session_id: str, turn_number: int, event_text: str, importance: str = "medium", tags: list[str] | None = None) -> None:
        self._upsert("event_log", f"{session_id}:event:{turn_number}", event_text, session_id, turn_number, None, importance, tags or ["event"])

    def index_character_interaction(
        self,
        session_id: str,
        character_name: str,
        turn_number: int,
        interaction_text: str,
        tags: list[str] | None = None,
    ) -> None:
        self._upsert(
            f"character_memory_{self._collection_suffix(character_name)}",
            f"{session_id}:{character_name}:{turn_number}",
            interaction_text,
            session_id,
            turn_number,
            character_name,
            "medium",
            tags or ["relationship"],
        )

    def init_world_lore(self, session_id: str, lore_documents: list[str]) -> None:
        for idx, document in enumerate(lore_documents):
            self._upsert("world_lore", f"{session_id}:lore:{idx}", document, session_id, None, None, "high", ["lore"])

    def _query(
        self,
        collection_name: str,
        query: str,
        session_id: str,
        current_turn: int | None,
        top_n: int,
        max_tokens: int,
    ) -> list[RetrievedChunk]:
        embedding = self.llm.embed(query)
        if self._client is None or embedding is None:
            return self._fallback_query(collection_name, session_id, top_n, current_turn)
        try:
            collection = self._client.get_or_create_collection(collection_name)
            result = collection.query(
                query_embeddings=[embedding],
                n_results=self.settings.rag_top_k,
                where={"session_id": session_id},
                include=["documents", "metadatas", "distances"],
            )
        except Exception:
            return self._fallback_query(collection_name, session_id, top_n, current_turn)

        chunks: list[RetrievedChunk] = []
        for document, metadata, distance in zip(
            result.get("documents", [[]])[0],
            result.get("metadatas", [[]])[0],
            result.get("distances", [[]])[0],
        ):
            cosine = max(0.0, 1.0 - float(distance))
            recency = recency_score(metadata.get("turn_number"), current_turn or 0)
            score = 0.7 * cosine + 0.3 * recency
            if score >= self.settings.rag_min_score:
                chunks.append(RetrievedChunk(document[:max_tokens * 4], score, collection_name, metadata, len(document.split())))
        return sorted(chunks, key=lambda chunk: chunk.score, reverse=True)[:top_n]

    def _upsert(
        self,
        collection_name: str,
        doc_id: str,
        text: str,
        session_id: str,
        turn_number: int | None,
        character_name: str | None,
        importance: str,
        tags: list[str],
    ) -> None:
        metadata = {
            "source": collection_name,
            "session_id": session_id,
            "turn_number": turn_number,
            "character_name": character_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "importance": importance,
            "tags": ",".join(tags),
        }
        self._fallback_docs.setdefault(collection_name, []).append((text, metadata))
        embedding = self.llm.embed(text)
        if self._client is None or embedding is None:
            return
        try:
            collection = self._client.get_or_create_collection(collection_name)
            collection.upsert(ids=[doc_id], documents=[text], embeddings=[embedding], metadatas=[metadata])
        except Exception:
            return

    def _fallback_query(self, collection_name: str, session_id: str, top_n: int, current_turn: int | None) -> list[RetrievedChunk]:
        chunks = []
        for text, metadata in self._fallback_docs.get(collection_name, []):
            if metadata.get("session_id") != session_id:
                continue
            score = recency_score(metadata.get("turn_number"), current_turn or 0)
            chunks.append(RetrievedChunk(text=text, score=score, source=collection_name, metadata=metadata, token_count=len(text.split())))
        return sorted(chunks, key=lambda chunk: chunk.score, reverse=True)[:top_n]

    def _collection_suffix(self, value: str) -> str:
        return "".join(char.lower() if char.isalnum() else "_" for char in value)

