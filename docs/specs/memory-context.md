# Spec: Memory & Context Management

## Назначение

Управление всеми типами памяти системы: session state (structured), short-term context (prompt window), long-term memory (vector store), и context budget allocation.

## Типы памяти

### 1. Session State (Structured / Каноничный)

**Хранилище:** SQLite (`game_states` table) + in-memory Python object

**Содержимое:** GameState — единственный источник истины о мире.

```python
@dataclass
class GameState:
    session_meta: SessionMeta
    world_state: WorldState
    characters: dict[str, CharacterState]
    player_state: PlayerState
    story_arc: StoryArc
    turn_history: list[TurnRecord]

@dataclass
class SessionMeta:
    session_id: str
    genre: str              # "noir" | "fantasy" | "scifi"
    difficulty: str         # "easy" | "normal" | "hard"
    language: str           # "ru" | "en"
    created_at: datetime
    turn_number: int

@dataclass
class WorldState:
    current_location: str
    time_of_day: str        # "morning" | "afternoon" | "evening" | "night"
    weather: str
    global_events: list[str]
    available_locations: list[str]
    items: dict[str, ItemState]
    locked_areas: list[str]

@dataclass
class CharacterState:
    name: str
    role: str               # "ally" | "antagonist" | "neutral"
    personality: str        # Short description
    current_location: str
    emotional_state: str    # "calm" | "angry" | "scared" | "suspicious" | ...
    goals: list[str]
    inventory: list[str]
    relationships: dict[str, int]  # name → score (-100..100)
    is_alive: bool
    is_present_in_scene: bool

@dataclass
class PlayerState:
    location: str
    inventory: list[str]
    reputation: dict[str, int]  # faction/npc → score
    known_facts: list[str]
    health: str             # "healthy" | "wounded" | "critical"

@dataclass
class StoryArc:
    phase: str              # EXPOSITION | RISING_ACTION | CLIMAX | FALLING_ACTION | RESOLUTION
    main_conflict: str
    plot_points_hit: list[str]
    planned_twists: list[str]
    tension_level: int      # 0-10
    turns_in_current_phase: int

@dataclass
class TurnRecord:
    turn_number: int
    player_action: str
    scene_summary: str      # Сокращённая версия (после суммаризации)
    npc_actions: dict[str, str]
    state_diff: dict
    timestamp: datetime
```

### 2. Short-Term Context (Prompt Window)

**Хранилище:** Формируется on-the-fly при сборке промпта

**Содержимое:** Последние 3 хода в полном виде — игрок видит непрерывность.

```python
def build_short_term_context(turn_history: list[TurnRecord], n: int = 3) -> str:
    """Берёт последние N ходов, форматирует в читаемый текст."""
    recent = turn_history[-n:]
    parts = []
    for turn in recent:
        parts.append(
            f"--- Ход {turn.turn_number} ---\n"
            f"Действие игрока: {turn.player_action}\n"
            f"Что произошло: {turn.scene_summary}\n"
            f"Действия NPC: {_format_npc_actions(turn.npc_actions)}"
        )
    return "\n\n".join(parts)
```

### 3. Recent Summary (Compressed History)

**Хранилище:** Поле в GameState, обновляется каждые 5 ходов

**Назначение:** Суммаризация ходов 4..N-3 (между long-term и short-term).

```python
SUMMARIZATION_INTERVAL = 5  # каждые 5 ходов

def should_summarize(turn_number: int) -> bool:
    return turn_number > 0 and turn_number % SUMMARIZATION_INTERVAL == 0

def summarize_turns(turns: list[TurnRecord], existing_summary: str) -> str:
    """
    LLM-вызов: суммаризация ходов в 2-3 абзаца.
    Промпт: 'Ты — историк. Сожми следующие события в краткое резюме,
    сохраняя ключевые факты, решения, изменения отношений.'
    """
    ...
```

### 4. Long-Term Memory (Vector Store)

**Хранилище:** ChromaDB (см. `retriever.md`)

**Содержимое:** Семантически индексированные события, факты, взаимодействия.

**Когда используется:** Когда агенту нужно вспомнить факт, не попадающий в short-term context.

## Memory Policy

### Жизненный цикл данных хода

```
Ход N произошёл
    │
    ├─→ TurnRecord сохраняется в turn_history (полный)
    ├─→ Event indexed в ChromaDB event_log
    ├─→ Character interactions indexed в character_memory_*
    ├─→ GameState snapshot saved в SQLite
    │
    │  ... проходит 3 хода ...
    │
    ├─→ Ход N выходит из short-term window (последние 3)
    │   Остаётся в turn_history, но scene_summary вместо полного текста
    │
    │  ... проходит до следующей суммаризации ...
    │
    └─→ Ход N включается в recent_summary (сжатая версия)
        Полный TurnRecord остаётся в SQLite для аудита
```

### Правила вытеснения

| Возраст | Где хранится | Доступ |
|---|---|---|
| Ходы N-2 .. N (последние 3) | Prompt window (полный текст) | Прямой, в каждом LLM-вызове |
| Ходы start .. N-3 | Recent summary + ChromaDB | Summary в промпте; детали — через RAG query |
| Любой ход | SQLite (game_states) | Только для save/load, не используется в runtime |

## Context Budget

### Allocation per LLM call

```
Total budget: ~5500 tokens (input) + 2500 tokens (output)
═══════════════════════════════════════════════════════════

FIXED SECTIONS:
┌──────────────────────────────────────────────────┐
│ System prompt                            ~1200 tk│
│ ├─ Agent role & rules                            │
│ ├─ Genre-specific instructions                   │
│ └─ Output format spec                            │
├──────────────────────────────────────────────────┤
│ World state (structured JSON)             ~500 tk│
│ ├─ Current location, time, weather               │
│ ├─ Active characters & emotional states          │
│ ├─ Player inventory & health                     │
│ └─ Story arc phase & tension                     │
├──────────────────────────────────────────────────┤
│ Story arc directive                       ~200 tk│
│ └─ Current phase, target, constraints            │
└──────────────────────────────────────────────────┘

DYNAMIC SECTIONS (may be truncated):
┌──────────────────────────────────────────────────┐
│ Recent summary                            ~500 tk│
│ Short-term context (last 3 turns)        ~2000 tk│
│ RAG: lore chunks                          ~300 tk│
│ RAG: event history                        ~400 tk│
│ RAG: character memory                     ~300 tk│
├──────────────────────────────────────────────────┤
│ Current player action                     ~100 tk│
└──────────────────────────────────────────────────┘

OUTPUT RESERVE:                            ~2500 tk
```

### Truncation Strategy

Когда суммарный input приближается к бюджету:

1. Сокращается RAG-контекст (top-3 → top-2 → top-1)
2. Сокращается short-term window (3 хода → 2 хода)
3. Сокращается recent summary (перегенерация с меньшим лимитом)
4. Последний resort: world state → только essential fields

```python
CONTEXT_SECTIONS_PRIORITY = [
    ("system_prompt", 1200, False),      # never truncate
    ("current_action", 100, False),      # never truncate
    ("world_state", 500, False),         # never truncate
    ("story_arc", 200, False),           # never truncate
    ("short_term_3", 2000, True),        # truncatable → 2 turns → 1 turn
    ("recent_summary", 500, True),       # truncatable → shorter summary
    ("rag_lore", 300, True),             # truncatable → fewer chunks
    ("rag_events", 400, True),           # truncatable → fewer chunks
    ("rag_character", 300, True),        # truncatable → fewer chunks
]
```

## API контракт

```python
class ContextBuilder:
    def build_director_context(self, state: GameState, rag_results: dict) -> list[dict]:
        """Собирает messages для Director Agent."""

    def build_character_context(
        self,
        state: GameState,
        character_name: str,
        directive: str,
        rag_results: dict
    ) -> list[dict]:
        """Собирает messages для Character Agent."""

    def build_composer_context(
        self,
        state: GameState,
        directive: str,
        npc_outputs: dict,
        rag_results: dict
    ) -> list[dict]:
        """Собирает messages для Scene Composer."""

    def estimate_tokens(self, messages: list[dict]) -> int:
        """Оценка количества токенов (tiktoken)."""

    def truncate_to_budget(self, messages: list[dict], budget: int) -> list[dict]:
        """Обрезает динамические секции по приоритету."""


class MemoryManager:
    def update_after_turn(self, state: GameState, turn_result: TurnResult) -> GameState:
        """Обновляет все виды памяти после хода."""

    def summarize_if_needed(self, state: GameState) -> GameState:
        """Суммаризирует старые ходы если пора."""

    def save_checkpoint(self, state: GameState) -> None:
        """Сохраняет полный GameState в SQLite."""

    def load_checkpoint(self, session_id: str, turn: int | None = None) -> GameState:
        """Загружает GameState. turn=None → последний."""
```

## Ограничения

| Параметр | Значение |
|---|---|
| Max input tokens per LLM call | ~5500 |
| Max output tokens per LLM call | 2500 |
| Short-term window | 3 turns (degradable to 1) |
| Summarization interval | Every 5 turns |
| Max turn_history in memory | 30 TurnRecords |
| Max GameState JSON size | ~10 KB |
| Token counting method | tiktoken (cl100k_base) |
