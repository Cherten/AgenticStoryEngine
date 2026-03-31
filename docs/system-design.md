# System Design — Agentic Story Engine

## 1. Ключевые архитектурные решения

| # | Решение | Обоснование | Альтернативы (отклонённые) |
|---|---|---|---|
| AD-1 | **LangGraph** как фреймворк оркестрации | Граф состояний с явными переходами, checkpointing, поддержка циклов и условных веток. Идеально ложится на пошаговый game loop | CrewAI (слишком высокоуровневый, меньше контроля), чистый LangChain (нет встроенного графа состояний), custom (больше кода) |
| AD-2 | **Единый StateGraph** вместо отдельных цепочек агентов | Все агенты работают как узлы одного графа, общаясь через shared state. Упрощает отладку, checkpointing, failover | Отдельные микросервисы (overengineering для PoC), pub/sub (избыточная сложность) |
| AD-3 | **Structured World State (JSON)** + **Vector Store (ChromaDB)** | JSON — для каноничного состояния (точные факты, инвентарь). ChromaDB — для семантического поиска по лору и истории событий | Только vector store (теряются точные факты), только JSON (нет семантического поиска), полноценная СУБД (overengineering) |
| AD-4 | **GPT-4o-mini** как основная модель | Баланс цены/качества; достаточное качество генерации для нарратива, низкая стоимость (~$0.15/1M input tokens) | GPT-4o (дорого для каждого хода), Claude (аналогичен, но нет нативной интеграции с DALL-E), open-source (качество ниже, нужен GPU) |
| AD-5 | **Streamlit** для UI | Быстрый прототип с состоянием сессии, нативная поддержка Python, markdown, изображений. PoC не требует сложного frontend | Gradio (меньше контроля над layout), React (overengineering), CLI (плохой UX для демо) |
| AD-6 | **SQLite** для персистентности | Zero-config, файловая база, достаточна для single-user PoC. Хранение сессий, world state snapshots, логов | PostgreSQL (overengineering), Redis (volatility), файлы JSON (нет транзакций) |
| AD-7 | **Двухуровневая memory**: short-term (context window) + long-term (external) | Short-term — последние 3–5 ходов в полном виде в промпте. Long-term — суммаризация + vector retrieval для более старых событий | Только context window (ограничен), только external (потеря деталей), sliding window (теряется начало) |
| AD-8 | **Агент-режиссёр отделён от агентов-персонажей** | Разделение ответственности: режиссёр управляет аркой и темпом, персонажи — репликами и поведением. Снижает связность промптов | Один агент на всё (промпт слишком сложный, хуже качество), по агенту на каждую функцию (слишком много LLM-вызовов) |

## 2. Модули и их роли

### Обзор модулей

| Модуль | Тип | Роль | Вход | Выход |
|---|---|---|---|---|
| **Web UI** | Frontend | Интерфейс игрока: отображение сцен, приём ввода | HTTP-запросы от браузера | Рендеринг сцен, изображений, вариантов действий |
| **Orchestrator** | Core | Управление execution graph: порядок вызовов, условия переходов, retry, checkpointing | Player action + текущий GameState | Обновлённый GameState + SceneOutput |
| **Input Sanitizer** | Guard | Очистка и валидация пользовательского ввода | Raw player input | Sanitized input или rejection |
| **Director Agent** | Agent (LLM) | Драматургия: планирование арки, сюжетные повороты, контроль темпа | GameState + story arc state | Narrative plan (directive для текущего хода) |
| **Character Agent** | Agent (LLM) | Генерация реплик и действий NPC в рамках их личности | Narrative plan + character profile + character memory | NPC dialogue + actions |
| **Scene Composer** | Agent (LLM) | Сборка финальной сцены: описание, атмосфера, варианты действий | Narrative plan + NPC outputs + world state | Полное описание сцены + варианты действий |
| **World State Manager** | Service | CRUD каноничного состояния мира | State update requests | Текущий world state, diff |
| **Knowledge Base (RAG)** | Service | Хранение и поиск по лору, шаблонам, истории событий | Семантический запрос | Релевантные фрагменты лора/истории |
| **Content Guardrails** | Guard | Проверка выхода агентов на безопасность и уместность | Текст генерации | Approved text или rejection + причина |
| **Image Generator** | Service | Генерация иллюстраций к сценам | Scene description (prompt) | URL/bytes изображения или fallback |
| **Session Manager** | Service | Save/load/list сессий, автосохранение | GameState | Persisted state, session metadata |
| **Eval & Monitoring** | Observability | Трейсинг, метрики, автоматические evals | Все события системы | Логи, метрики, алерты |

### Граница LLM vs. детерминированная логика

```
┌─────────────────────────────────────────────────────────────┐
│                    LLM-powered (недетерминированные)         │
│                                                             │
│   Director Agent    Character Agent    Scene Composer        │
│   Content Guardrails (classifier)     Consistency Eval      │
│   Image Prompt Generation                                   │
└─────────────────────────────────────────────────────────────┘
┌─────────────────────────────────────────────────────────────┐
│                    Детерминированные                         │
│                                                             │
│   Orchestrator (graph)    Input Sanitizer    World State Mgr│
│   Session Manager    Knowledge Base (retrieval pipeline)    │
│   Image Gen API call    Token counter    Rate limiter       │
└─────────────────────────────────────────────────────────────┘
```

## 3. Основной Workflow (Game Loop)

### Happy Path — один ход

```
1. RECEIVE_INPUT
   └─ Web UI получает действие игрока (выбор из вариантов или свободный текст)

2. SANITIZE_INPUT
   └─ Input Sanitizer: regex-фильтр, blocklist, нормализация
   └─ При отклонении → REJECT_INPUT (возврат к п.1 с сообщением)

3. LOAD_STATE
   └─ World State Manager загружает текущий GameState
   └─ Knowledge Base retrieves релевантный лор (top-k)

4. DIRECTOR_PLAN
   └─ Director Agent получает: player action, world state, story arc phase, event history
   └─ Возвращает: narrative_directive (что должно произойти в этом ходу),
      story_arc_update, optional plot_twist flag

5. CHARACTER_REACTIONS
   └─ Для каждого активного NPC в сцене:
      Character Agent получает: directive, character profile, character memory
      Возвращает: npc_dialogue, npc_actions, emotional_state_update
   └─ Параллельный вызов для независимых NPC

6. COMPOSE_SCENE
   └─ Scene Composer собирает: directive + npc outputs + world state
   └─ Возвращает: scene_text, action_choices (3–4 варианта), image_prompt (optional)

7. CONTENT_GUARD
   └─ Content Guardrails проверяет scene_text + npc outputs
   └─ При отклонении → REGENERATE (возврат к п.6 с constraints, max 2 retry)

8. GENERATE_IMAGE (условный, параллельно с п.9)
   └─ Если image_prompt задан → Image Generator API
   └─ Timeout 20с → fallback: сцена без картинки

9. UPDATE_STATE
   └─ World State Manager применяет обновления: локация, инвентарь, отношения, время
   └─ Session Manager автосохраняет GameState

10. RENDER
    └─ Web UI отображает: scene_text + image (если есть) + action_choices

11. LOG & EVAL
    └─ Async: запись трейса, token usage, latency
    └─ Async: consistency eval (LLM-as-judge, не блокирует ход)
```

### Ветки ошибок

| Точка | Ошибка | Обработка |
|---|---|---|
| п.2 | Input rejected (injection / невалидный) | Пользователю сообщение: «Действие не распознано, попробуйте иначе» |
| п.4 | Director timeout / error | Retry ×1 → fallback: generic continuation без plot twist |
| п.5 | Character Agent timeout | Retry ×1 → fallback: NPC молчит, сцена продолжается без его реплики |
| п.6 | Scene Composer error | Retry ×1 → fallback: минимальная сцена из directive + state |
| п.7 | Content rejected 2× подряд | Сцена генерируется в «safe mode» с максимально ограничительным промптом |
| п.8 | Image gen timeout/error | Graceful degradation: сцена без картинки, retry в фоне |
| п.9 | State save error | Retry ×2 → алерт в логах, сессия продолжается (state в памяти) |
| любой | Unhandled exception | Глобальный try/catch, логирование, пользователю: «Произошла ошибка, сессия сохранена» |

## 4. State / Memory / Context Handling

### Иерархия состояний

```
GameState (корневой объект, персистентный)
├── SessionMeta
│   ├── session_id: str
│   ├── genre: str
│   ├── difficulty: str
│   ├── created_at: datetime
│   └── turn_number: int
│
├── WorldState (каноничный, structured)
│   ├── current_location: Location
│   ├── time_of_day: str
│   ├── global_events: list[Event]       # необратимые события мира
│   ├── available_locations: list[Location]
│   └── items: dict[str, Item]           # предметы в мире
│
├── Characters: dict[str, CharacterState]
│   └── CharacterState
│       ├── name, role, personality: str
│       ├── current_location: str
│       ├── emotional_state: str
│       ├── goals: list[str]
│       ├── inventory: list[str]
│       ├── relationships: dict[str, int]  # отношение к другим (-100..100)
│       └── is_alive: bool
│
├── PlayerState
│   ├── inventory: list[str]
│   ├── location: str
│   ├── reputation: dict[str, int]
│   └── known_facts: list[str]
│
├── StoryArc
│   ├── phase: enum(EXPOSITION, RISING_ACTION, CLIMAX, FALLING_ACTION, RESOLUTION)
│   ├── main_conflict: str
│   ├── plot_points_hit: list[str]
│   ├── planned_twists: list[str]        # оставшиеся (mutable)
│   └── tension_level: int (0–10)
│
└── TurnHistory: list[TurnRecord]
    └── TurnRecord
        ├── turn_number: int
        ├── player_action: str
        ├── scene_text: str (сокращённый после суммаризации)
        ├── npc_actions: dict[str, str]
        ├── state_diff: dict              # что изменилось в world state
        └── timestamp: datetime
```

### Memory Policy

| Тип памяти | Что хранится | Где | Время жизни | Бюджет токенов |
|---|---|---|---|---|
| **Immediate context** | Последние 3 хода (полный текст) | LLM prompt (messages) | До суммаризации | ~2000 tokens |
| **Recent summary** | Суммаризация ходов 4–N | LLM prompt (system section) | Обновляется каждые 5 ходов | ~500 tokens |
| **Long-term facts** | Ключевые события, решения, отношения | ChromaDB + structured JSON | Вся сессия | Retrieved top-5, ~400 tokens |
| **Character memory** | Взаимодействия конкретного NPC с игроком | Per-character vector store partition | Вся сессия | Retrieved top-3, ~300 tokens |
| **World lore** | Описания локаций, предметов, правила мира | ChromaDB (static collection) | Постоянно (read-only) | Retrieved top-3, ~300 tokens |

### Context Budget (на один LLM-вызов)

```
Общий бюджет: 8192 tokens (GPT-4o-mini context = 128K, но экономим)
┌──────────────────────────────────────────────┐
│ System prompt (агент + жанр + правила) ~1500 │
│ World state snapshot (structured)      ~500  │
│ Story arc state                        ~200  │
│ Recent summary                         ~500  │
│ Last 3 turns (full)                    ~2000 │
│ Retrieved lore (RAG)                   ~300  │
│ Retrieved character memory             ~300  │
│ Current player action                  ~100  │
│ ─────────────────────────────────────────── │
│ Reserved for output                    ~2500 │
│ Buffer                                 ~292  │
└──────────────────────────────────────────────┘
Total input: ~5400 tokens
Total output: ~2500 tokens
Cost per turn: ~$0.001 (input) + ~$0.001 (output) ≈ $0.002
```

При 3 LLM-вызовах на ход (Director + Character + Composer) × 20 ходов = 60 вызовов ≈ $0.12 на текст. С учётом image gen ($0.04/image × ~7 images) ≈ $0.40 за сессию. Укладываемся в бюджет $1.50.

## 5. Retrieval-контур

### Архитектура RAG

```
                    ┌─────────────────────────┐
                    │      Query Builder      │
                    │  (формирует запрос из   │
                    │   контекста хода)       │
                    └────────┬────────────────┘
                             │ query string
                             ▼
                    ┌─────────────────────────┐
                    │     ChromaDB Search     │
                    │    (cosine similarity)  │
                    └────────┬────────────────┘
                             │ top-K candidates
                             ▼
                    ┌─────────────────────────┐
                    │     Reranker (light)    │
                    │  (relevance + recency)  │
                    └────────┬────────────────┘
                             │ top-N results
                             ▼
                    ┌─────────────────────────┐
                    │    Context Formatter    │
                    │  (markdown → prompt)    │
                    └─────────────────────────┘
```

### Коллекции в ChromaDB

| Коллекция | Содержимое | Размер | Обновление |
|---|---|---|---|
| `world_lore` | Описания локаций, предметов, правила жанра, шаблоны NPC | ~50–100 документов | При инициализации мира (один раз) |
| `event_log` | Записи событий каждого хода (суммаризированные) | ~1 doc/turn, растёт | После каждого хода |
| `character_memory_{name}` | Взаимодействия конкретного NPC с игроком | ~1 doc/interaction | После взаимодействия |

### Параметры поиска

| Параметр | Значение |
|---|---|
| Embedding model | `text-embedding-3-small` (OpenAI) |
| Similarity metric | Cosine |
| Top-K (retrieval) | 10 |
| Top-N (после reranking) | 3–5 (зависит от коллекции) |
| Reranking strategy | Скоринг = `0.7 × cosine_sim + 0.3 × recency_score` |
| Chunk size | 200–400 tokens |
| Overlap | 50 tokens |

## 6. Tool / API-интеграции

| Tool | API | Назначение | Timeout | Retry | Fallback |
|---|---|---|---|---|---|
| `llm_generate` | OpenAI Chat Completions | Генерация текста (все агенты) | 30с | 2× с backoff | Ошибка → пользователю сообщение, retry на следующем ходу |
| `llm_classify` | OpenAI Chat Completions | Content moderation, consistency eval | 10с | 1× | Skip eval, log warning |
| `embed_text` | OpenAI Embeddings | Создание embeddings для RAG | 10с | 2× | Использовать предыдущий embedding |
| `generate_image` | OpenAI DALL-E 3 | Генерация иллюстраций | 25с | 1× | Сцена без картинки |
| `chroma_query` | ChromaDB (local) | Семантический поиск | 5с | 1× | Пустой контекст |
| `chroma_upsert` | ChromaDB (local) | Запись в vector store | 5с | 2× | Retry в фоне, log error |
| `sqlite_read` | SQLite (local) | Чтение state/session | 2с | 1× | Ошибка → аварийное завершение |
| `sqlite_write` | SQLite (local) | Запись state/session | 2с | 2× | Log critical, continue in-memory |

### Side Effects

| Tool | Side Effects | Идемпотентность |
|---|---|---|
| `llm_generate` | Нет (read-only) | Нет (stochastic) |
| `generate_image` | Расход бюджета ($0.04/image) | Нет |
| `chroma_upsert` | Изменение vector store | Да (upsert by ID) |
| `sqlite_write` | Изменение БД | Да (transactional, по session_id + turn) |

## 7. Failure Modes, Fallbacks & Guardrails

### Failure Mode Analysis

| Failure Mode | Severity | Detection | Recovery | Max Impact |
|---|---|---|---|---|
| OpenAI API outage | Critical | HTTP 5xx, timeout | Retry → fallback model (если настроен) → graceful stop | Сессия приостановлена |
| LLM hallucination (факты мира) | High | Consistency eval (LLM-as-judge) | Сверка с world state, регенерация при противоречии | 1 некорректный ход (исправляется на следующем) |
| Context overflow | High | Token counter перед вызовом | Принудительная суммаризация, truncation oldest turns | Потеря деталей старых событий |
| Infinite loop в графе | Critical | Max iterations counter (=5) | Force exit → render last valid state | Сессия завершается с сохранением |
| Image gen failure | Low | HTTP error / timeout | Показ сцены без картинки | Нет иллюстрации |
| SQLite corruption | Critical | Integrity check при старте | Restore from last checkpoint | Потеря последнего хода |
| Prompt injection success | High | Output validator, anomaly detection | Regenerate, log incident | 1 некорректный ответ |

### Guardrails Pipeline

```
Input Guardrails                    Output Guardrails
┌──────────────┐                    ┌──────────────────┐
│ Regex filter │                    │ Keyword filter    │
│ (blocklist)  │                    │ (blocklist)       │
└──────┬───────┘                    └────────┬─────────┘
       │                                     │
       ▼                                     ▼
┌──────────────┐                    ┌──────────────────┐
│ Length check │                    │ LLM classifier   │
│ (max 500ch)  │                    │ (safe/unsafe)    │
└──────┬───────┘                    └────────┬─────────┘
       │                                     │
       ▼                                     ▼
┌──────────────┐                    ┌──────────────────┐
│ Encoding     │                    │ System prompt    │
│ normalization│                    │ leak detector    │
└──────────────┘                    └──────────────────┘
```

## 8. Технические и операционные ограничения

### Сводка (уточнённая)

| Категория | Параметр | Значение | Жёсткое/Мягкое |
|---|---|---|---|
| **Latency** | p95 ход (текст) | ≤ 15с | Жёсткое |
| **Latency** | p95 ход (с картинкой) | ≤ 30с | Мягкое |
| **Latency** | p99 ход | ≤ 45с | Мягкое |
| **Cost** | Стоимость сессии (20 ходов) | ≤ $1.50 | Жёсткое |
| **Cost** | Месячный бюджет API | ≤ $50 | Жёсткое |
| **Reliability** | Успешное завершение сессии | ≥ 95% | Жёсткое |
| **Reliability** | World state consistency | 0 противоречий | Жёсткое |
| **Scale** | Одновременные сессии | 1 | Жёсткое (PoC) |
| **Scale** | Макс. ходов в сессии | 30 | Жёсткое |
| **Scale** | Макс. NPC в сцене | 3 | Мягкое |
| **Quality** | Narrative coherence | ≥ 4/5 | Мягкое |
| **Quality** | Choice meaningfulness | ≥ 3/5 | Мягкое |
| **Security** | Guardrail bypass rate | 0% (adversarial tests) | Жёсткое |

### Constraints по вызовам

| Ресурс | Лимит per turn | Лимит per session |
|---|---|---|
| LLM calls | ≤ 5 (Director + Characters + Composer + Guardrail + Eval) | ≤ 150 |
| Image gen calls | ≤ 1 | ≤ 10 |
| Embedding calls | ≤ 3 | ≤ 90 |
| ChromaDB queries | ≤ 5 | ≤ 150 |
| Total tokens (input) | ≤ 25K | ≤ 500K |
| Total tokens (output) | ≤ 10K | ≤ 200K |
