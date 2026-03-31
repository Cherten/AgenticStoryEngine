# Spec: Tools & API Integrations

## Обзор интеграций

| Tool ID | Провайдер | Endpoint | Назначение |
|---|---|---|---|
| `llm_chat` | OpenAI | `POST /v1/chat/completions` | Генерация текста (все агенты) |
| `llm_embed` | OpenAI | `POST /v1/embeddings` | Создание embeddings для RAG |
| `image_gen` | OpenAI | `POST /v1/images/generations` | Генерация иллюстраций (DALL-E 3) |
| `chroma_query` | ChromaDB (local) | Python API | Семантический поиск |
| `chroma_upsert` | ChromaDB (local) | Python API | Запись документов/embeddings |
| `sqlite_exec` | SQLite (local) | Python `sqlite3` | Чтение/запись состояний и логов |

---

## 1. `llm_chat` — OpenAI Chat Completions

### Контракт

```python
@dataclass
class LLMChatRequest:
    messages: list[dict]       # [{"role": "system"|"user"|"assistant", "content": str}]
    model: str = "gpt-4o-mini"
    temperature: float = 0.8   # Для нарратива — выше; для evals — 0.0
    max_tokens: int = 2500
    response_format: dict | None = None  # {"type": "json_object"} для structured output

@dataclass
class LLMChatResponse:
    content: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    model: str
    finish_reason: str         # "stop" | "length" | "content_filter"
```

### Параметры по ролям агентов

| Агент | temperature | max_tokens | response_format | Обоснование |
|---|---|---|---|---|
| Director Agent | 0.7 | 1500 | JSON | Structured directive: нужен парсинг |
| Character Agent | 0.9 | 800 | text | Свободный текст, больше креативности |
| Scene Composer | 0.8 | 2500 | JSON | Structured: scene_text + choices + image_prompt |
| Content Guard (classifier) | 0.0 | 100 | JSON | Детерминированная классификация |
| Consistency Eval | 0.0 | 500 | JSON | Детерминированная оценка |

### Ошибки

| HTTP Status | Причина | Обработка |
|---|---|---|
| 200 + `finish_reason=content_filter` | OpenAI заблокировал контент | Retry с softened prompt, log event |
| 400 | Невалидный запрос (слишком длинный prompt) | Truncate context, retry |
| 429 | Rate limit | Backoff 5s → 15s → 30s, max 3 retry |
| 500, 502, 503 | Server error | Retry ×2 с exp backoff (2s, 4s) |
| Timeout (30s) | Сеть / перегрузка | Retry ×1, затем fallback |

### Timeout & Retry Policy

```python
LLM_CHAT_CONFIG = {
    "timeout_seconds": 30,
    "max_retries": 2,
    "backoff_base_seconds": 2,
    "backoff_max_seconds": 30,
}
```

### Side Effects

- Расход токенов (billing)
- Данные отправляются в OpenAI (см. governance.md: нет PII)

### Защита

- User input передаётся только в `user` message, никогда в `system`
- System prompt не содержит секретов
- `max_tokens` ограничивает длину ответа и стоимость

---

## 2. `llm_embed` — OpenAI Embeddings

### Контракт

```python
@dataclass
class EmbedRequest:
    text: str
    model: str = "text-embedding-3-small"

@dataclass
class EmbedResponse:
    embedding: list[float]     # 1536 dimensions
    input_tokens: int
    latency_ms: int
```

### Ошибки & Retry

| Ошибка | Обработка |
|---|---|
| 429 Rate limit | Backoff 2s → 5s, max 2 retry |
| 500+ Server error | Retry ×1 → return None (RAG работает без нового embedding) |
| Timeout (10s) | Retry ×1 → skip |

### Ограничения

| Параметр | Значение |
|---|---|
| Max input length | 8191 tokens |
| Calls per turn | ≤ 3 |
| Cost per call | ~$0.00002 (200 tokens × $0.02/1M) |

---

## 3. `image_gen` — DALL-E 3

### Контракт

```python
@dataclass
class ImageGenRequest:
    prompt: str                # ≤ 4000 characters
    size: str = "1024x1024"
    quality: str = "standard"  # "standard" | "hd"
    style: str = "vivid"       # "vivid" | "natural"

@dataclass
class ImageGenResponse:
    url: str                   # Temporary URL (expires in ~1h)
    revised_prompt: str        # DALL-E's interpretation
    latency_ms: int
```

### Ошибки

| Ошибка | Обработка |
|---|---|
| 400 (content policy) | Log → fallback: сцена без картинки |
| 429 Rate limit | Backoff → skip image for this turn |
| 500+ / Timeout (25s) | Retry ×1 → fallback: сцена без картинки |

### Ограничения

| Параметр | Значение |
|---|---|
| Calls per turn | ≤ 1 |
| Calls per session | ≤ 10 |
| Cost per call | ~$0.04 (standard 1024×1024) |
| Latency (p50) | ~10s |
| Latency (p95) | ~20s |

### Защита

- Промпт для DALL-E формируется Scene Composer, **не содержит raw user input**
- Добавляется стилистический prefix: `"Cinematic illustration in [genre] style: "` 
- Blocklist: промпт проверяется на запрещённые слова перед отправкой

---

## 4. `chroma_query` / `chroma_upsert` — ChromaDB

### Контракт

```python
# Query
collection.query(
    query_embeddings=[embedding],
    n_results=10,
    where={"session_id": session_id},
    include=["documents", "metadatas", "distances"]
)

# Upsert
collection.upsert(
    ids=[doc_id],
    documents=[text],
    embeddings=[embedding],
    metadatas=[metadata]
)
```

### Ошибки

| Ошибка | Обработка |
|---|---|
| Collection not found | Auto-create collection |
| Corrupt index | Re-index from SQLite event log |
| Query timeout (5s) | Return empty results, log warning |

### Ограничения

| Параметр | Значение |
|---|---|
| Max collections per session | 5 (lore + events + 3 characters) |
| Max docs per collection | 100 |
| Query latency (p95) | ≤ 200ms |
| Storage | In-process, ~10MB per session |

---

## 5. `sqlite_exec` — SQLite

### Schema

```sql
CREATE TABLE sessions (
    session_id TEXT PRIMARY KEY,
    genre TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    language TEXT DEFAULT 'ru',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT DEFAULT 'active'  -- active | completed | abandoned
);

CREATE TABLE game_states (
    session_id TEXT NOT NULL,
    turn_number INTEGER NOT NULL,
    state_json TEXT NOT NULL,      -- Full GameState as JSON
    created_at TEXT NOT NULL,
    PRIMARY KEY (session_id, turn_number),
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);

CREATE TABLE turn_log (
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
```

### Ошибки

| Ошибка | Severity | Обработка |
|---|---|---|
| DB locked | Medium | Retry ×3 с backoff 100ms |
| Disk full | Critical | Alert, stop session gracefully |
| Corruption | Critical | Integrity check → re-create from last backup |

### Ограничения

| Параметр | Значение |
|---|---|
| DB file size limit | 100 MB |
| Write latency (p95) | ≤ 50ms |
| Concurrent writes | 1 (WAL mode) |

---

## Сводная таблица: Timeout / Retry / Fallback

| Tool | Timeout | Max Retries | Backoff | Fallback |
|---|---|---|---|---|
| `llm_chat` | 30s | 2 | Exponential (2s base) | Ошибка пользователю / generic scene |
| `llm_embed` | 10s | 1 | Fixed 2s | Skip embedding |
| `image_gen` | 25s | 1 | Fixed 5s | Сцена без картинки |
| `chroma_query` | 5s | 1 | Fixed 1s | Пустой контекст |
| `chroma_upsert` | 5s | 2 | Fixed 1s | Async retry, log |
| `sqlite_exec` | 2s | 2 | Fixed 0.1s | In-memory state |
