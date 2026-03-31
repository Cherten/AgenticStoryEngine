# C4 Container Diagram — Agentic Story Engine

Frontend, backend, orchestrator, retriever, tool layer, storage, observability.

```mermaid
C4Container
    title Container Diagram — Agentic Story Engine

    Person(player, "Игрок")

    System_Boundary(ase, "Agentic Story Engine") {

        Container(ui, "Web UI", "Streamlit / Python", "Интерфейс игрока: рендеринг сцен, приём ввода, отображение изображений")

        Container(orchestrator, "Orchestrator", "Python / LangGraph", "StateGraph: маршрутизация между агентами, checkpointing, retry/fallback, game loop")

        Container(agents, "Agent Layer", "Python / LangChain", "Director Agent, Character Agent(s), Scene Composer — LLM-powered генерация нарратива")

        Container(guardrails, "Guardrails", "Python", "Input Sanitizer + Output Content Filter (rule-based + LLM classifier)")

        Container(retriever, "RAG Retriever", "Python / ChromaDB", "Семантический поиск по лору мира, истории событий, памяти персонажей")

        Container(state_mgr, "World State Manager", "Python", "CRUD каноничного состояния мира, валидация, diff-tracking")

        Container(session_store, "Session Store", "SQLite", "Персистентное хранение GameState, автосохранение после каждого хода")

        Container(vector_db, "Vector DB", "ChromaDB (embedded)", "Хранение embeddings: world lore, event log, character memory")

        Container(observability, "Observability", "Python / LangSmith", "Логирование, трейсинг, метрики, автоматические evals")
    }

    System_Ext(openai, "OpenAI API", "GPT-4o-mini, Embeddings")
    System_Ext(dalle, "DALL-E 3 API", "Image Generation")
    System_Ext(langsmith_ext, "LangSmith Cloud", "Trace Storage")

    Rel(player, ui, "HTTP", "Действия игрока")
    Rel(ui, orchestrator, "Python call", "Player action")
    Rel(orchestrator, guardrails, "Validate I/O", "Input / Output text")
    Rel(orchestrator, agents, "Execute node", "Context + directive")
    Rel(orchestrator, state_mgr, "Read/Write state", "GameState")
    Rel(orchestrator, retriever, "Query", "Semantic search")
    Rel(agents, openai, "HTTPS", "Chat Completions")
    Rel(agents, dalle, "HTTPS", "Image generation")
    Rel(retriever, vector_db, "Query/Upsert", "Embeddings")
    Rel(retriever, openai, "HTTPS", "text-embedding-3-small")
    Rel(state_mgr, session_store, "SQL", "Read/Write GameState")
    Rel(observability, langsmith_ext, "HTTPS", "Traces")
    Rel(orchestrator, observability, "Log events", "Traces, metrics")
```

## Связи между контейнерами

| Источник | Назначение | Протокол | Данные |
|---|---|---|---|
| Web UI → Orchestrator | In-process (Python) | Player action, session_id |
| Orchestrator → Agent Layer | In-process (LangGraph node call) | GameState context, directive |
| Orchestrator → Guardrails | In-process | Raw input / generated output |
| Orchestrator → World State Manager | In-process | State read/update requests |
| Orchestrator → RAG Retriever | In-process | Semantic query |
| Agent Layer → OpenAI API | HTTPS REST | Prompt → completion |
| Agent Layer → DALL-E 3 API | HTTPS REST | Image prompt → image URL |
| RAG Retriever → ChromaDB | Embedded API | Query/upsert vectors |
| RAG Retriever → OpenAI Embeddings | HTTPS REST | Text → embedding vector |
| World State Manager → SQLite | File I/O | SQL queries |
| Observability → LangSmith | HTTPS | Trace data |
