# C4 Component Diagram — Agentic Story Engine Core

Внутреннее устройство ядра системы: Orchestrator + Agent Layer.

```mermaid
C4Component
    title Component Diagram — Orchestrator & Agent Layer

    Container_Boundary(orchestrator, "Orchestrator (LangGraph StateGraph)") {

        Component(graph_engine, "Graph Engine", "LangGraph StateGraph", "Исполняет граф: переходы между узлами, условные ветки, checkpointing")

        Component(input_node, "Input Node", "Python", "Принимает player action, запускает граф")

        Component(sanitizer_node, "Sanitizer Node", "Python", "Regex + blocklist фильтрация, нормализация ввода")

        Component(state_loader, "State Loader Node", "Python", "Загружает текущий GameState + RAG-контекст")

        Component(director_node, "Director Node", "LLM Agent", "Планирует ход: narrative directive, arc update, plot twist")

        Component(character_node, "Character Node", "LLM Agent", "Генерирует реплики/действия NPC (вызывается для каждого активного NPC)")

        Component(composer_node, "Scene Composer Node", "LLM Agent", "Собирает финальную сцену: текст + варианты действий + image prompt")

        Component(guard_node, "Content Guard Node", "Python + LLM", "Проверяет output на безопасность и уместность")

        Component(image_node, "Image Gen Node", "Python", "Вызывает DALL-E API, обрабатывает timeout/fallback")

        Component(state_saver, "State Saver Node", "Python", "Обновляет WorldState, сохраняет в SQLite, пишет в ChromaDB")

        Component(render_node, "Render Node", "Python", "Формирует SceneOutput для Web UI")

        Component(eval_node, "Eval Node", "Python + LLM", "Async: consistency check, logging, metrics")
    }

    Container_Ext(world_state, "World State Manager")
    Container_Ext(rag, "RAG Retriever / ChromaDB")
    Container_Ext(session, "Session Store / SQLite")
    Container_Ext(openai, "OpenAI API")
    Container_Ext(dalle, "DALL-E 3 API")

    Rel(input_node, sanitizer_node, "→")
    Rel(sanitizer_node, state_loader, "→ (clean input)")
    Rel(state_loader, director_node, "→ (state + context)")
    Rel(director_node, character_node, "→ (directive)")
    Rel(character_node, composer_node, "→ (NPC outputs)")
    Rel(composer_node, guard_node, "→ (scene draft)")
    Rel(guard_node, image_node, "→ (approved scene)")
    Rel(guard_node, composer_node, "← (rejected, retry)")
    Rel(image_node, state_saver, "→")
    Rel(state_saver, render_node, "→")
    Rel(render_node, eval_node, "→ (async)")

    Rel(state_loader, world_state, "Read state")
    Rel(state_loader, rag, "Query lore + history")
    Rel(director_node, openai, "LLM call")
    Rel(character_node, openai, "LLM call")
    Rel(composer_node, openai, "LLM call")
    Rel(guard_node, openai, "LLM classify")
    Rel(image_node, dalle, "Generate image")
    Rel(state_saver, world_state, "Update state")
    Rel(state_saver, session, "Save checkpoint")
    Rel(state_saver, rag, "Upsert event")
    Rel(eval_node, openai, "LLM-as-judge")
```

## Переходы в графе

```mermaid
stateDiagram-v2
    [*] --> InputNode
    InputNode --> SanitizerNode
    SanitizerNode --> StateLoader : valid
    SanitizerNode --> InputNode : rejected (re-prompt)
    StateLoader --> DirectorNode
    DirectorNode --> CharacterNode
    CharacterNode --> ComposerNode
    ComposerNode --> ContentGuard
    ContentGuard --> ImageGenNode : approved
    ContentGuard --> ComposerNode : rejected (retry ≤2)
    ContentGuard --> SafeModeComposer : rejected 3×
    SafeModeComposer --> ImageGenNode
    ImageGenNode --> StateSaver
    StateSaver --> RenderNode
    RenderNode --> EvalNode
    EvalNode --> [*]
```

## Ответственности компонентов

| Компонент | Inputs | Outputs | LLM? | Stateful? |
|---|---|---|---|---|
| Input Node | Raw player action | Structured action | Нет | Нет |
| Sanitizer Node | Structured action | Clean action / rejection | Нет | Нет |
| State Loader | session_id, clean action | Full context (state + RAG) | Нет | Read-only |
| Director Node | Full context | Narrative directive, arc update | Да | Нет (reads arc from state) |
| Character Node | Directive + char profiles | NPC dialogues, actions | Да | Нет (reads memory from RAG) |
| Composer Node | Directive + NPC outputs + state | Scene text, choices, image prompt | Да | Нет |
| Content Guard | Scene draft | Approved / rejected + reason | Да (classifier) | Нет |
| Image Gen Node | Image prompt | Image URL / None | Нет (API call) | Нет |
| State Saver | Full turn results | Updated GameState | Нет | Write |
| Render Node | GameState + scene + image | SceneOutput (UI-ready) | Нет | Нет |
| Eval Node | Full turn data | Eval results, logs | Да (judge) | Write (logs) |
