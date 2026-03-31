# Workflow Diagram — Agentic Story Engine

Пошаговое выполнение одного хода (turn), включая ветки ошибок.

## Основной Workflow

```mermaid
flowchart TD
    START((Игрок вводит действие)) --> A[Input Node]
    A --> B{Sanitizer Node}
    B -->|valid| C[State Loader]
    B -->|rejected| B_ERR[/"Сообщение: действие не распознано"/]
    B_ERR --> START

    C --> C1[World State Manager: load state]
    C --> C2[RAG Retriever: query lore + history]
    C1 --> D
    C2 --> D

    D[Director Agent] -->|LLM call| D1{Timeout?}
    D1 -->|OK| E
    D1 -->|timeout| D_RETRY[Retry ×1]
    D_RETRY -->|OK| E
    D_RETRY -->|fail| D_FALLBACK[Fallback: generic continuation]
    D_FALLBACK --> E

    E[Character Agent × N] -->|LLM calls parallel| E1{Timeout?}
    E1 -->|OK| F
    E1 -->|timeout for NPC_i| E_FALLBACK["Fallback: NPC_i молчит"]
    E_FALLBACK --> F

    F[Scene Composer] -->|LLM call| G

    G{Content Guard}
    G -->|approved| H
    G -->|rejected, attempt ≤ 2| F_RETRY[Re-compose with constraints]
    F_RETRY --> G
    G -->|rejected 3×| SAFE[Safe Mode Composer]
    SAFE --> H

    H{Image prompt?}
    H -->|yes| I[Image Gen API]
    H -->|no| J

    I --> I1{Timeout 25s?}
    I1 -->|OK, image ready| J
    I1 -->|timeout/error| I_FALLBACK[/"Сцена без картинки"/]
    I_FALLBACK --> J

    J[State Saver]
    J --> J1[World State Manager: update]
    J --> J2[Session Store: save checkpoint]
    J --> J3[RAG: upsert event log]
    J1 --> K
    J2 --> K
    J3 --> K

    K[Render Node] --> L((Сцена отображена игроку))

    K -.->|async| M[Eval Node]
    M --> M1[Consistency check]
    M --> M2[Token usage log]
    M --> M3[Latency log]

    style B_ERR fill:#f96,stroke:#333
    style D_FALLBACK fill:#ff9,stroke:#333
    style E_FALLBACK fill:#ff9,stroke:#333
    style SAFE fill:#ff9,stroke:#333
    style I_FALLBACK fill:#ff9,stroke:#333
```

## Инициализация сессии (первый ход)

```mermaid
flowchart TD
    START((Игрок выбирает жанр + сложность)) --> A[Create Session]
    A --> B[Load Genre Template from Knowledge Base]
    B --> C[Director Agent: Initialize World]
    C -->|LLM call| D[Generate Setting + NPCs + Starting Situation]
    D --> E[World State Manager: create initial state]
    E --> F[RAG: index world lore]
    F --> G[RAG: create character memory collections]
    G --> H[Scene Composer: first scene]
    H --> I{Content Guard}
    I -->|approved| J[Image Gen: first illustration]
    I -->|rejected| H
    J --> K[Render Node]
    K --> L((Первая сцена отображена))
```

## Завершение сессии

```mermaid
flowchart TD
    A{Story Arc phase?} -->|RESOLUTION| B[Director Agent: generate epilogue]
    A -->|turn_number ≥ 30| C[Director Agent: force resolution]
    A -->|player quits| D[Session save + goodbye]

    B --> E[Scene Composer: final scene]
    C --> E
    E --> F{Content Guard}
    F -->|approved| G[Generate Story Summary]
    F -->|rejected| E
    G --> H[Save final state]
    H --> I[Render: epilogue + summary + stats]
    I --> J((Сессия завершена))
```
