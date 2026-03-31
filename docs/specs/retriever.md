# Spec: RAG Retriever

## Назначение

Обеспечивает семантический поиск по базе знаний мира и истории событий. Даёт агентам релевантный контекст без хранения всего в промпте.

## Источники данных

| Коллекция | Источник | Описание | Тип |
|---|---|---|---|
| `world_lore` | Genre template + Director Agent (init) | Описания локаций, предметов, правила мира, бэкграунд NPC | Static (заполняется при создании сессии) |
| `event_log` | State Saver (каждый ход) | Суммаризированные события: «Игрок нашёл ключ в библиотеке», «Маркус узнал о предательстве» | Append-only |
| `character_memory_{npc_name}` | Character Agent (после взаимодействия) | Записи вида «Игрок помог мне в бою — доверие +20», «Игрок солгал мне о карте» | Append-only |

## Индексация

### Embedding Pipeline

```
Document (text)
    │
    ▼
┌─────────────┐
│ Chunker     │  Split by paragraphs, max 400 tokens, overlap 50
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ Embedder    │  OpenAI text-embedding-3-small (1536 dims)
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ ChromaDB    │  collection.add(ids, embeddings, documents, metadatas)
│ Upsert      │
└─────────────┘
```

### Metadata Schema

```python
{
    "source": "world_lore" | "event_log" | "character_memory",
    "session_id": str,
    "turn_number": int | None,        # None для lore
    "character_name": str | None,      # Только для character_memory
    "timestamp": str,                  # ISO 8601
    "importance": "low" | "medium" | "high",
    "tags": list[str]                  # ["location", "item", "npc", "event", "relationship"]
}
```

### Параметры chunking

| Параметр | Значение | Обоснование |
|---|---|---|
| Max chunk size | 400 tokens | Баланс: достаточно контекста, не раздувает промпт |
| Overlap | 50 tokens | Сохраняет контекст между чанками |
| Separator | `\n\n` (paragraph), fallback `\n` | Естественные границы текста |

## Поиск (Query Pipeline)

### Алгоритм

```
Query (text, коллекция, фильтры)
    │
    ▼
┌──────────────────┐
│ Query Embedding  │  text-embedding-3-small
└───────┬──────────┘
        │
        ▼
┌──────────────────┐
│ ChromaDB Search  │  cosine similarity, top-K=10
│ + metadata filter│  where={"session_id": current_session}
└───────┬──────────┘
        │ top-10 candidates
        ▼
┌──────────────────┐
│ Reranker         │  score = 0.7 × cosine_sim + 0.3 × recency_score
└───────┬──────────┘
        │ top-N results
        ▼
┌──────────────────┐
│ Context Formatter│  Markdown formatting, token budget check
└──────────────────┘
```

### Recency Score

```python
def recency_score(doc_turn: int, current_turn: int, max_turns: int = 30) -> float:
    """0.0 (самый старый) .. 1.0 (текущий ход)"""
    if doc_turn is None:  # lore — всегда актуален
        return 0.5
    age = current_turn - doc_turn
    return max(0.0, 1.0 - age / max_turns)
```

### Параметры поиска по коллекциям

| Коллекция | Top-K (retrieval) | Top-N (rerank) | Max tokens | Reranking weight |
|---|---|---|---|---|
| `world_lore` | 10 | 3 | 300 | cosine: 0.9, recency: 0.1 |
| `event_log` | 10 | 5 | 400 | cosine: 0.7, recency: 0.3 |
| `character_memory_*` | 5 | 3 | 300 | cosine: 0.6, recency: 0.4 |

## API контракт

```python
class RetrieverService:
    def query_lore(
        self,
        query: str,
        session_id: str,
        top_n: int = 3,
        max_tokens: int = 300
    ) -> list[RetrievedChunk]:
        """Поиск по лору мира."""

    def query_events(
        self,
        query: str,
        session_id: str,
        current_turn: int,
        top_n: int = 5,
        max_tokens: int = 400
    ) -> list[RetrievedChunk]:
        """Поиск по истории событий."""

    def query_character_memory(
        self,
        query: str,
        character_name: str,
        session_id: str,
        current_turn: int,
        top_n: int = 3,
        max_tokens: int = 300
    ) -> list[RetrievedChunk]:
        """Поиск по памяти конкретного персонажа."""

    def index_event(
        self,
        session_id: str,
        turn_number: int,
        event_text: str,
        importance: str = "medium",
        tags: list[str] = []
    ) -> None:
        """Индексирует событие хода."""

    def index_character_interaction(
        self,
        session_id: str,
        character_name: str,
        turn_number: int,
        interaction_text: str,
        tags: list[str] = []
    ) -> None:
        """Индексирует взаимодействие с NPC."""

    def init_world_lore(
        self,
        session_id: str,
        lore_documents: list[str]
    ) -> None:
        """Индексирует лор при создании сессии."""

@dataclass
class RetrievedChunk:
    text: str
    score: float           # combined score после reranking
    source: str            # коллекция
    metadata: dict
    token_count: int
```

## Ограничения

| Параметр | Значение |
|---|---|
| Max embedding requests per turn | 3 (query lore + events + character) |
| Embedding latency (p95) | ≤ 500ms |
| ChromaDB query latency (p95) | ≤ 200ms |
| Total retrieval latency (p95) | ≤ 1.5s |
| Max documents in `world_lore` | 100 |
| Max documents in `event_log` | 60 (30 turns × 2 events avg) |
| Max documents per `character_memory_*` | 30 |
| Embedding cost per turn | ~$0.0001 (3 queries × ~200 tokens × $0.02/1M) |

## Failure Modes

| Ошибка | Вероятность | Обработка |
|---|---|---|
| Embedding API timeout | Низкая | Retry ×1 → возврат пустого контекста (агент работает без RAG) |
| ChromaDB query error | Низкая | Retry ×1 → пустой контекст |
| Irrelevant results | Средняя | Порог минимального score (cosine > 0.3), ниже — отбрасываем |
| Index write failure | Низкая | Async retry, log warning (не блокирует ход) |
