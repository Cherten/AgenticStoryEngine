# Spec: Observability & Evals

## Назначение

Определяет метрики, логи, трейсы и автоматические проверки качества, которые собираются и анализируются в runtime.

## 1. Метрики

### Метрики реального времени (per turn)

| Метрика | Тип | Источник | Формула / описание |
|---|---|---|---|
| `turn_latency_ms` | Gauge | Orchestrator | `render_time - input_time` |
| `llm_latency_ms` | Gauge | LLM client | Per-call latency |
| `image_latency_ms` | Gauge | Image client | Time for DALL-E call |
| `input_tokens` | Counter | LLM client | Tokens sent to LLM |
| `output_tokens` | Counter | LLM client | Tokens received from LLM |
| `turn_cost_usd` | Gauge | Metrics collector | Sum of all API costs for this turn |
| `session_cost_usd` | Counter | Metrics collector | Cumulative session cost |
| `guardrail_triggers` | Counter | Content Guard | Number of blocks (input + output) |
| `rag_query_count` | Counter | Retriever | Number of RAG queries |
| `rag_avg_score` | Gauge | Retriever | Mean relevance score of retrieved chunks |
| `image_gen_count` | Counter | Image Gen | Number of images generated |
| `error_count` | Counter | Global | Errors per turn |

### Метрики сессии (per session)

| Метрика | Тип | Описание |
|---|---|---|
| `session_duration_s` | Gauge | Total session wall-clock time |
| `total_turns` | Counter | Number of turns played |
| `total_cost_usd` | Gauge | Total API cost |
| `total_tokens` | Counter | Total tokens (input + output) |
| `story_arc_completed` | Boolean | Did the story reach RESOLUTION? |
| `guardrail_total_triggers` | Counter | Total content blocks |
| `consistency_violations` | Counter | Number of detected inconsistencies |
| `images_generated` | Counter | Total images |
| `avg_turn_latency_ms` | Gauge | Mean turn latency |
| `p95_turn_latency_ms` | Gauge | 95th percentile turn latency |

### Реализация

```python
@dataclass
class TurnMetrics:
    turn_number: int
    timestamp: str
    turn_latency_ms: int
    llm_calls: list[LLMCallMetrics]
    image_gen: ImageGenMetrics | None
    rag_queries: list[RAGQueryMetrics]
    guardrail_events: list[GuardrailEvent]
    total_input_tokens: int
    total_output_tokens: int
    estimated_cost_usd: float
    errors: list[str]

@dataclass
class LLMCallMetrics:
    agent: str              # "director" | "character_{name}" | "composer" | "guard" | "eval"
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    status: str             # "success" | "retry" | "fallback" | "error"
    cost_usd: float

@dataclass
class ImageGenMetrics:
    model: str
    latency_ms: int
    status: str             # "success" | "timeout" | "error" | "skipped"
    cost_usd: float

@dataclass
class RAGQueryMetrics:
    collection: str
    query_tokens: int
    results_count: int
    avg_score: float
    latency_ms: int
```

## 2. Логи

### Structured Logging Format

Все логи — JSON Lines (.jsonl), один файл в день.

```json
{
    "timestamp": "2026-03-06T14:30:00.123Z",
    "level": "INFO",
    "component": "director_agent",
    "session_id": "abc123",
    "turn_number": 7,
    "event": "llm_call_complete",
    "data": {
        "model": "gpt-4o-mini",
        "input_tokens": 4200,
        "output_tokens": 1100,
        "latency_ms": 3400,
        "status": "success"
    }
}
```

### Файловая структура логов

```
data/logs/
├── turns/
│   └── 2026-03-06.jsonl          # Лог ходов (player action, scene, state diff)
├── api_calls/
│   └── 2026-03-06.jsonl          # Все LLM/API вызовы
├── guardrails/
│   └── 2026-03-06.jsonl          # Триггеры модерации
├── evals/
│   └── 2026-03-06.jsonl          # Результаты автоматических оценок
└── errors/
    └── 2026-03-06.jsonl          # Ошибки и исключения
```

### Уровни логирования

| Уровень | Что логируется |
|---|---|
| DEBUG | Полные промпты и ответы LLM (только в dev) |
| INFO | Ход начат/завершён, API calls, state updates |
| WARNING | Fallback activated, RAG empty results, slow query |
| ERROR | API error, state save failed, guardrail critical |
| CRITICAL | Unhandled exception, session corruption, budget exceeded |

### Маскирование

- API ключи: маскируются (`sk-...***`)
- Полные промпты: логируются только на уровне DEBUG
- Player input: логируется sanitized версия

## 3. Трейсы

### LangSmith Integration (опционально)

```python
import os
os.environ["LANGCHAIN_TRACING_V2"] = "true"
os.environ["LANGCHAIN_PROJECT"] = "agentic-story-engine"

# Каждый прогон через граф автоматически трейсится LangGraph
# Можно открыть трейс в LangSmith UI и увидеть:
# - Полный граф выполнения с таймингами
# - Промпты и ответы каждого агента
# - Token usage
# - Ошибки и retries
```

### Собственный трейсинг (fallback без LangSmith)

```python
@dataclass
class TurnTrace:
    session_id: str
    turn_number: int
    nodes_visited: list[NodeTrace]
    total_latency_ms: int
    success: bool

@dataclass
class NodeTrace:
    node_name: str
    start_time: float
    end_time: float
    latency_ms: int
    status: str             # "success" | "retry" | "fallback" | "skipped"
    input_summary: str      # First 200 chars of input
    output_summary: str     # First 200 chars of output
    llm_call: LLMCallMetrics | None
```

## 4. Автоматические Evals

### Eval: World State Consistency

**Когда:** После каждого хода (async, не блокирует)

**Как:** LLM-as-judge с temperature=0.0

```python
CONSISTENCY_EVAL_PROMPT = """
Ты — критик интерактивной истории. Проверь текст последней сцены
на противоречия с каноничным состоянием мира.

Состояние мира (факты):
{world_state_json}

Текст последней сцены:
{scene_text}

Найди ВСЕ противоречия. Для каждого укажи:
- Факт из мира, который нарушен
- Цитату из сцены, которая противоречит
- Severity: critical / minor

Если противоречий нет, верни пустой список.

Output JSON: {"contradictions": [...], "score": 0-10}
"""
```

**Output:**
```python
@dataclass
class ConsistencyEvalResult:
    turn_number: int
    contradictions: list[Contradiction]
    score: int                # 0 (много противоречий) .. 10 (идеально)
    eval_latency_ms: int

@dataclass
class Contradiction:
    fact: str
    scene_quote: str
    severity: str             # "critical" | "minor"
```

**Действия при обнаружении:**
- `score < 5`: WARNING в логах, метрика `consistency_violations += 1`
- `score < 3`: В следующем ходе Director получает исправляющую инструкцию
- `critical` contradiction: World State Manager откатывает некорректное обновление

---

### Eval: Story Arc Progress

**Когда:** После каждого хода

**Как:** Детерминированная проверка (без LLM)

```python
def eval_story_arc(story_arc: StoryArc, turn_number: int) -> ArcEvalResult:
    warnings = []

    if turn_number > 5 and story_arc.phase == "EXPOSITION":
        warnings.append("Застрял в экспозиции слишком долго")

    if turn_number > 20 and story_arc.phase != "CLIMAX" and story_arc.phase != "FALLING_ACTION":
        warnings.append("Кульминация не наступила к 20-му ходу")

    if story_arc.turns_in_current_phase > 7:
        warnings.append(f"Слишком долго в фазе {story_arc.phase}")

    if story_arc.tension_level < 2 and story_arc.phase == "RISING_ACTION":
        warnings.append("Низкое напряжение в фазе нарастания")

    return ArcEvalResult(
        phase=story_arc.phase,
        tension=story_arc.tension_level,
        turns_in_phase=story_arc.turns_in_current_phase,
        warnings=warnings,
        is_healthy=len(warnings) == 0
    )
```

---

### Eval: Character Memory Accuracy

**Когда:** Когда NPC ссылается на прошлое событие

**Как:** LLM-as-judge — проверка ссылки на память по записям в character_memory

```python
MEMORY_EVAL_PROMPT = """
NPC {character_name} сказал: "{npc_dialogue}"

Записи его памяти о взаимодействиях с игроком:
{memory_records}

Оцени: корректно ли NPC вспомнил прошлые события?
- accurate: воспоминание совпадает с записями
- inaccurate: воспоминание противоречит записям
- fabricated: NPC "вспомнил" то, чего не было

Output JSON: {"accuracy": "accurate"|"inaccurate"|"fabricated", "explanation": str}
"""
```

---

### Eval: Repetition Detector

**Когда:** После каждого хода

**Как:** Embedding similarity между текущей сценой и последними 5

```python
def eval_repetition(
    current_scene_embedding: list[float],
    recent_scene_embeddings: list[list[float]],
    threshold: float = 0.92
) -> RepetitionEvalResult:
    similarities = [cosine_sim(current_scene_embedding, e) for e in recent_scene_embeddings]
    max_sim = max(similarities) if similarities else 0.0
    return RepetitionEvalResult(
        max_similarity=max_sim,
        is_repetitive=max_sim > threshold,
        most_similar_turn=similarities.index(max_sim) if similarities else None
    )
```

---

## 5. Алерты и реакции

| Условие | Severity | Действие |
|---|---|---|
| `session_cost_usd > max_cost` | CRITICAL | Блокировать новые LLM-вызовы, завершить сессию |
| `turn_latency > 30s` (без image) | WARNING | Логировать, уменьшить context budget |
| `consistency_score < 3` | WARNING | Добавить исправляющую инструкцию Director'у |
| `repetition_detected` | WARNING | Активировать plot twist на следующем ходу |
| `guardrail_triggers > 5 per session` | WARNING | Ужесточить guardrails (lower threshold) |
| `error_count > 3 per session` | ERROR | Предложить перезапуск сессии |
| `unhandled_exception` | CRITICAL | Сохранить state, показать ошибку, логировать stack trace |

## 6. Dashboard (PoC-уровень)

В Streamlit sidebar отображается:

```
📊 Session Stats
├── Turn: 7 / 30
├── Phase: RISING_ACTION (tension: 6/10)
├── Cost: $0.18 / $1.50
├── Tokens: 32K / 500K
├── Images: 3 / 10
├── Avg latency: 6.2s
└── Warnings: 0
```

Полная аналитика — в JSON-логах и (опционально) LangSmith UI.
