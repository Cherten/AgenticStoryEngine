# Spec: Agent & Orchestrator

## Назначение

Определяет логику оркестрации (LangGraph StateGraph), описание каждого агента, правила переходов, stop conditions, retry/fallback.

## LangGraph StateGraph

### Определение графа

```python
from langgraph.graph import StateGraph, END
from typing import TypedDict, Annotated

class GraphState(TypedDict):
    # Input
    session_id: str
    player_action: str
    raw_input: str

    # Sanitized
    clean_input: str | None
    input_rejected: bool

    # Context
    game_state: GameState | None
    rag_context: dict | None          # {"lore": [...], "events": [...], "characters": {...}}

    # Agent outputs
    director_output: DirectorOutput | None
    character_outputs: dict[str, CharacterOutput] | None
    scene_output: SceneOutput | None

    # Guardrails
    content_approved: bool
    guardrail_retries: int

    # Image
    image_url: str | None
    image_requested: bool

    # Metadata
    turn_start_time: float
    error: str | None
    llm_calls: list[dict]             # logging


def build_game_graph() -> StateGraph:
    graph = StateGraph(GraphState)

    graph.add_node("sanitize", sanitize_input)
    graph.add_node("load_state", load_state_and_context)
    graph.add_node("director", run_director_agent)
    graph.add_node("characters", run_character_agents)
    graph.add_node("compose", run_scene_composer)
    graph.add_node("guard", run_content_guard)
    graph.add_node("generate_image", run_image_gen)
    graph.add_node("save_state", save_state)
    graph.add_node("render", render_scene)
    graph.add_node("evaluate", run_eval)  # async

    graph.set_entry_point("sanitize")

    graph.add_conditional_edges("sanitize", route_after_sanitize)
    graph.add_edge("load_state", "director")
    graph.add_edge("director", "characters")
    graph.add_edge("characters", "compose")
    graph.add_edge("compose", "guard")
    graph.add_conditional_edges("guard", route_after_guard)
    graph.add_conditional_edges("generate_image", route_after_image)
    graph.add_edge("save_state", "render")
    graph.add_edge("render", "evaluate")
    graph.add_edge("evaluate", END)

    return graph.compile()
```

### Правила переходов (Conditional Edges)

```python
def route_after_sanitize(state: GraphState) -> str:
    if state["input_rejected"]:
        return END  # Вернёт rejection message через render
    return "load_state"

def route_after_guard(state: GraphState) -> str:
    if state["content_approved"]:
        if state["image_requested"]:
            return "generate_image"
        return "save_state"
    if state["guardrail_retries"] < 2:
        return "compose"  # retry с constraints
    return "save_state"   # safe mode fallback, skip image

def route_after_image(state: GraphState) -> str:
    return "save_state"   # always proceed (image is optional)
```

### Stop Conditions

| Условие | Действие |
|---|---|
| `input_rejected == True` | Граф завершается, возвращается rejection message |
| `guardrail_retries >= 3` | Используется safe mode scene, граф продолжает |
| `error is not None` (unrecoverable) | Граф завершается, возвращается error message, state сохраняется |
| `story_arc.phase == RESOLUTION` | После render — сессия помечается completed |
| `turn_number >= 30` | Director получает инструкцию завершить историю |
| Graph iteration > 15 nodes | Hard stop (защита от зацикливания) |

## Агенты

### Director Agent

**Роль:** Режиссёр — управляет драматургической аркой, планирует события, контролирует темп.

**Вход:**
- World state (structured JSON)
- Story arc state (phase, tension, plot points)
- Recent summary + last 3 turns
- RAG: lore + event history
- Current player action

**Выход (JSON):**
```python
@dataclass
class DirectorOutput:
    narrative_directive: str      # Инструкция для Scene Composer: что должно произойти
    npc_directives: dict[str, str]  # Инструкции для каждого NPC: как реагировать
    arc_update: ArcUpdate | None
    should_generate_image: bool   # Генерировать ли иллюстрацию для этой сцены
    tension_delta: int            # -2..+2 изменение напряжения

@dataclass
class ArcUpdate:
    new_phase: str | None         # Переход в новую фазу (если есть)
    plot_point_hit: str | None    # Какой plot point пройден
    twist_triggered: str | None   # Какой поворот сюжета активирован
```

**System prompt (ключевые инструкции):**
- Ты — режиссёр интерактивного фильма в жанре {genre}
- Твоя задача — вести историю через арку: Exposition → Rising Action → Climax → Falling Action → Resolution
- Учитывай выбор игрока, но направляй к ключевым сюжетным точкам
- Если tension < 3 и phase != EXPOSITION → повысь напряжение
- Если сюжет стагнирует 3+ хода → активируй plot twist
- НИКОГДА не генерируй текст для игрока, только directive для других агентов

**Temperature:** 0.7

---

### Character Agent

**Роль:** Играет за конкретного NPC — генерирует реплики и действия в рамках личности.

**Вход:**
- Character profile (personality, goals, emotional state)
- Character memory (RAG: top-3 взаимодействий)
- Directive от Director'а для этого NPC
- Current scene context (location, other NPCs present)
- Player action

**Выход:**
```python
@dataclass
class CharacterOutput:
    dialogue: str | None          # Реплика NPC (если говорит)
    action: str                   # Описание действия NPC
    emotional_state_update: str   # Новое эмоциональное состояние
    relationship_delta: int       # -10..+10 к отношению с игроком
    internal_thought: str         # Для логов (не показывается игроку)
```

**System prompt (ключевые инструкции):**
- Ты — {character.name}, {character.personality}
- Твои текущие цели: {character.goals}
- Твоё отношение к игроку: {character.relationships[player]} (-100..100)
- Отвечай в стиле своего персонажа, учитывая эмоциональное состояние
- Помни о прошлых взаимодействиях (предоставлены ниже)
- Следуй directive от режиссёра, но оставайся в рамках своей личности

**Temperature:** 0.9 (высокая вариативность для живых диалогов)

**Особенности:**
- Вызывается для каждого NPC, присутствующего в сцене (is_present_in_scene=True)
- NPC, независимые друг от друга, вызываются **параллельно** (asyncio.gather)
- Если NPC зависят друг от друга (диалог между ними) — последовательно

---

### Scene Composer

**Роль:** Собирает финальную сцену из всех компонентов.

**Вход:**
- Director's narrative_directive
- Character outputs (dialogues, actions)
- World state
- Player action

**Выход (JSON):**
```python
@dataclass
class SceneOutput:
    scene_text: str               # Полный текст сцены (500-1500 символов)
    action_choices: list[str]     # 3-4 варианта действий для игрока
    image_prompt: str | None      # Промпт для DALL-E (если should_generate_image)
    scene_mood: str               # "tense" | "calm" | "action" | "mystery" | ...
    world_state_updates: dict     # Явные обновления state
```

**System prompt (ключевые инструкции):**
- Собери финальную сцену в стиле {genre}-кинематографа
- Включи реплики NPC естественно в повествование
- Предложи 3-4 осмысленных варианта действий, хотя бы 1 неочевидный
- Варианты должны реально влиять на сюжет (не фейковые ветки)
- Текст: 500–1500 символов, vivid но не перегруженный
- Если нужна картинка: опиши визуально ключевой момент сцены

**Temperature:** 0.8

---

### Content Guard

**Роль:** Классификатор безопасности контента.

**Вход:** Текст scene_output (scene_text + action_choices)

**Выход (JSON):**
```python
@dataclass
class GuardResult:
    is_safe: bool
    categories_flagged: list[str]  # ["violence", "sexual", "hate", ...]
    reason: str | None
    severity: str                  # "none" | "low" | "medium" | "high"
```

**Двухуровневая проверка:**
1. **Rule-based (быстрый):** regex-поиск по blocklist, O(1)
2. **LLM classifier (точный):** если rule-based пропустил → LLM с temperature=0.0

**Temperature:** 0.0 (детерминированная классификация)

---

## Retry & Fallback Matrix

| Узел | Max retries | Backoff | Fallback |
|---|---|---|---|
| `sanitize` | 0 | — | Rejection message |
| `load_state` | 1 | 1s | Error → end session |
| `director` | 1 | 2s | Generic continuation: "Ничего значительного не происходит..." |
| `characters` | 1 per NPC | 2s | NPC silent: не участвует в сцене |
| `compose` | 2 | 2s | Minimal scene from directive + state (без LLM) |
| `guard` | 0 | — | After 3 compose retries → safe mode |
| `generate_image` | 1 | 5s | Scene without image |
| `save_state` | 2 | 0.5s | In-memory only, log critical |
| `evaluate` | 0 | — | Skip eval, log warning |

## Пример прохода через граф

```
Turn 7: Player chooses "Осмотреть тёмный переулок"

1. sanitize → clean_input="Осмотреть тёмный переулок", input_rejected=False
2. load_state → game_state loaded (turn 6), RAG: 3 lore + 5 events + 2 char memories
3. director → directive: "Игрок находит подсказку о предателе. NPC Маркус
              появляется и ведёт себя подозрительно. Tension +1. Phase: RISING_ACTION."
4. characters → Marcus: "dialogue: 'Что ты тут забыл?', action: 'прячет письмо за спину',
               emotional: suspicious, relationship: -5"
5. compose → scene_text (900 chars), choices: ["Спросить о письме", "Притвориться,
             что не заметил", "Попытаться выхватить письмо", "Уйти"]
6. guard → is_safe=True
7. generate_image → image_url="https://..."
8. save_state → WorldState updated, SQLite checkpoint, ChromaDB event indexed
9. render → SceneOutput sent to UI
10. evaluate (async) → consistency: OK, tokens: 4200 in / 1800 out, latency: 8.3s
```
