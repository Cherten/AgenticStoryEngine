# Data Flow Diagram — Agentic Story Engine

Как данные проходят через систему: что передаётся, что хранится, что логируется.

## Полный Data Flow одного хода

```mermaid
flowchart LR
    subgraph PLAYER ["Игрок (браузер)"]
        P_IN[/"Текст действия (≤500 символов)"/]
        P_OUT[/"Сцена + картинка + варианты"/]
    end

    subgraph INPUT_LAYER ["Input Layer"]
        SANITIZER["Input Sanitizer"]
    end

    subgraph CONTEXT_LAYER ["Context Assembly"]
        WSM_R["World State Manager\n(read)"]
        RAG_Q["RAG Retriever\n(query)"]
    end

    subgraph AGENT_LAYER ["Agent Layer (LLM)"]
        DIR["Director Agent"]
        CHAR["Character Agent(s)"]
        COMP["Scene Composer"]
    end

    subgraph GUARD_LAYER ["Guardrails"]
        CG["Content Guard"]
    end

    subgraph OUTPUT_LAYER ["Output Layer"]
        IMG["Image Generator"]
        RENDER["Renderer"]
    end

    subgraph STORAGE ["Storage"]
        SQLITE[("SQLite\nGameState\nSessions")]
        CHROMA[("ChromaDB\nLore | Events\nChar Memory")]
    end

    subgraph EXTERNAL ["External APIs"]
        OAI["OpenAI API"]
        DALLE["DALL-E 3"]
    end

    subgraph OBSERVABILITY ["Observability"]
        LOGS["Structured Logs\n(JSON files)"]
        TRACES["LangSmith\nTraces"]
    end

    P_IN -->|raw text| SANITIZER
    SANITIZER -->|clean action| WSM_R
    SANITIZER -->|clean action| RAG_Q

    WSM_R -->|GameState snapshot| DIR
    RAG_Q -->|lore chunks + event history| DIR
    SQLITE -->|state data| WSM_R
    CHROMA -->|embeddings| RAG_Q
    RAG_Q -->|embed request| OAI

    DIR -->|narrative directive + arc update| CHAR
    DIR -->|LLM request| OAI
    OAI -->|completion| DIR

    CHAR -->|NPC dialogues + actions| COMP
    CHAR -->|LLM request| OAI
    CHAR -->|memory query| CHROMA
    OAI -->|completion| CHAR

    COMP -->|scene draft + choices + image prompt| CG
    COMP -->|LLM request| OAI
    OAI -->|completion| COMP

    CG -->|approved scene| IMG
    CG -->|classify request| OAI

    IMG -->|image prompt| DALLE
    DALLE -->|image URL| IMG

    IMG -->|scene + image| RENDER
    RENDER --> P_OUT

    CG -.->|guardrail events| LOGS
    DIR -.->|trace| TRACES
    CHAR -.->|trace| TRACES
    COMP -.->|trace| TRACES
    RENDER -.->|turn record| SQLITE
    RENDER -.->|event embedding| CHROMA
    RENDER -.->|latency + tokens| LOGS
```

## Данные: что хранится

| Хранилище | Данные | Формат | Объём за сессию (20 ходов) |
|---|---|---|---|
| **SQLite** — `sessions` | Метаданные сессии: id, жанр, timestamps | Row (structured) | ~1 KB |
| **SQLite** — `game_states` | Полный GameState snapshot per turn | JSON blob | ~200 KB (20 × ~10 KB) |
| **SQLite** — `turn_log` | Player action, scene text, state diff, latency | Row (structured) | ~100 KB |
| **ChromaDB** — `world_lore` | Описания локаций, предметов, правил жанра | Embedding + metadata | ~50 docs, ~25 KB |
| **ChromaDB** — `event_log` | Суммаризированные события каждого хода | Embedding + metadata | ~20 docs, ~10 KB |
| **ChromaDB** — `character_memory_*` | Взаимодействия NPC с игроком | Embedding + metadata | ~30 docs, ~15 KB |
| **Log files** — `turns/` | Полный лог каждого хода (input, outputs, metrics) | JSON | ~300 KB |
| **Log files** — `api_calls/` | Каждый LLM/API вызов: модель, tokens, latency, status | JSON | ~50 KB |
| **Log files** — `guardrails/` | Триггеры модерации | JSON | ~5 KB |

## Данные: что передаётся внешним API

```mermaid
flowchart TB
    subgraph SENT_TO_OPENAI ["→ OpenAI API"]
        S1["System prompt (~1500 tok)\nЖанр, роль агента, правила"]
        S2["World state snapshot (~500 tok)\nТекущее состояние мира"]
        S3["Narrative context (~3000 tok)\nИстория ходов, RAG-контекст"]
        S4["Player action (~100 tok)\nSanitized user input"]
    end

    subgraph SENT_TO_DALLE ["→ DALL-E 3 API"]
        D1["Image prompt (~100 tok)\nОписание сцены для иллюстрации\n(сформировано агентом,\nбез raw user input)"]
    end

    subgraph NOT_SENT ["НЕ отправляется"]
        N1["Session ID"]
        N2["SQLite data"]
        N3["Логи и метрики"]
        N4["Raw user input\n(только sanitized)"]
    end

    style NOT_SENT fill:#e8ffe8,stroke:#333
```

## Данные: что логируется на каждом ходе

```mermaid
flowchart LR
    TURN["Turn #N"] --> LOG_TURN["turn_log.jsonl"]
    TURN --> LOG_API["api_calls.jsonl"]
    TURN --> LOG_GUARD["guardrails.jsonl"]
    TURN --> LOG_EVAL["evals.jsonl"]

    LOG_TURN --- T1["turn_number, timestamp"]
    LOG_TURN --- T2["player_action (sanitized)"]
    LOG_TURN --- T3["scene_text (truncated)"]
    LOG_TURN --- T4["state_diff"]
    LOG_TURN --- T5["total_latency_ms"]

    LOG_API --- A1["model, endpoint"]
    LOG_API --- A2["input_tokens, output_tokens"]
    LOG_API --- A3["latency_ms, status_code"]
    LOG_API --- A4["estimated_cost_usd"]

    LOG_GUARD --- G1["trigger_type (input/output)"]
    LOG_GUARD --- G2["rule_matched"]
    LOG_GUARD --- G3["action_taken (block/regen)"]

    LOG_EVAL --- E1["consistency_score"]
    LOG_EVAL --- E2["arc_phase_correct"]
    LOG_EVAL --- E3["character_memory_accuracy"]
```
