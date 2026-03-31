# Spec: Serving & Configuration

## Назначение

Описывает запуск системы, конфигурацию, управление секретами и версионирование моделей.

## Запуск

### Требования к окружению

| Требование | Версия | Обоснование |
|---|---|---|
| Python | ≥ 3.11 | Match types, asyncio improvements |
| OS | Windows / Linux / macOS | Кроссплатформенность PoC |
| RAM | ≥ 4 GB | ChromaDB in-memory, Streamlit |
| Disk | ≥ 500 MB | SQLite, ChromaDB persist, logs, images |
| Network | Доступ к api.openai.com | LLM + image gen |

### Структура проекта

```
AgenticStoryEngine/
├── app/
│   ├── __init__.py
│   ├── main.py                 # Streamlit entry point
│   ├── config.py               # Configuration loader
│   ├── graph.py                # LangGraph StateGraph definition
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── director.py         # Director Agent
│   │   ├── character.py        # Character Agent
│   │   └── composer.py         # Scene Composer
│   ├── services/
│   │   ├── __init__.py
│   │   ├── world_state.py      # World State Manager
│   │   ├── retriever.py        # RAG Retriever
│   │   ├── image_gen.py        # Image Generator
│   │   ├── session_manager.py  # Session save/load
│   │   └── guardrails.py       # Input/Output guardrails
│   ├── memory/
│   │   ├── __init__.py
│   │   ├── context_builder.py  # Context assembly & budgeting
│   │   └── memory_manager.py   # Summarization, memory policy
│   ├── models/
│   │   ├── __init__.py
│   │   ├── game_state.py       # GameState dataclasses
│   │   ├── agent_outputs.py    # Director/Character/Scene outputs
│   │   └── enums.py            # StoryPhase, Genre, etc.
│   ├── observability/
│   │   ├── __init__.py
│   │   ├── logger.py           # Structured logging
│   │   ├── metrics.py          # Token/cost/latency tracking
│   │   └── evals.py            # Consistency evaluator
│   └── templates/
│       ├── genres/
│       │   ├── noir.yaml       # Noir genre template
│       │   ├── fantasy.yaml    # Fantasy genre template
│       │   └── scifi.yaml      # Sci-fi genre template
│       └── prompts/
│           ├── director.md     # Director system prompt
│           ├── character.md    # Character system prompt (template)
│           ├── composer.md     # Scene Composer system prompt
│           └── guard.md        # Content Guard classifier prompt
├── data/
│   ├── chroma/                 # ChromaDB persist directory
│   ├── sqlite/                 # SQLite database files
│   └── logs/                   # Structured log files
├── tests/
│   ├── test_agents.py
│   ├── test_retriever.py
│   ├── test_guardrails.py
│   └── test_graph.py
├── docs/                       # Documentation (this directory)
├── .env.example                # Environment variables template
├── .gitignore
├── pyproject.toml              # Dependencies (Poetry)
├── requirements.txt            # Dependencies (pip fallback)
└── README.md
```

### Команды запуска

```bash
# 1. Установка зависимостей
pip install -r requirements.txt
# или
poetry install

# 2. Настройка переменных окружения
cp .env.example .env
# Заполнить OPENAI_API_KEY в .env

# 3. Запуск
streamlit run app/main.py

# 4. Запуск тестов
pytest tests/ -v
```

## Конфигурация

### Файл конфигурации: `app/config.py`

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # API Keys
    openai_api_key: str
    langsmith_api_key: str = ""
    langsmith_project: str = "agentic-story-engine"

    # LLM
    llm_model: str = "gpt-4o-mini"
    llm_temperature_director: float = 0.7
    llm_temperature_character: float = 0.9
    llm_temperature_composer: float = 0.8
    llm_max_tokens_director: int = 1500
    llm_max_tokens_character: int = 800
    llm_max_tokens_composer: int = 2500
    llm_timeout_seconds: int = 30

    # Image Generation
    image_model: str = "dall-e-3"
    image_size: str = "1024x1024"
    image_quality: str = "standard"
    image_timeout_seconds: int = 25
    image_max_per_session: int = 10

    # Embeddings
    embedding_model: str = "text-embedding-3-small"
    embedding_timeout_seconds: int = 10

    # RAG
    chroma_persist_dir: str = "data/chroma"
    rag_top_k: int = 10
    rag_top_n_lore: int = 3
    rag_top_n_events: int = 5
    rag_top_n_character: int = 3
    rag_min_score: float = 0.3

    # Memory
    short_term_window: int = 3
    summarization_interval: int = 5
    context_budget_input: int = 5500
    context_budget_output: int = 2500

    # Session
    sqlite_db_path: str = "data/sqlite/story_engine.db"
    max_turns_per_session: int = 30
    autosave: bool = True

    # Guardrails
    input_max_length: int = 500
    guardrail_max_retries: int = 2
    rate_limit_seconds: float = 3.0

    # Observability
    log_dir: str = "data/logs"
    log_level: str = "INFO"
    enable_langsmith: bool = False
    enable_evals: bool = True

    # Limits
    max_cost_per_session_usd: float = 1.50
    max_cost_per_day_usd: float = 10.00
    max_tokens_per_session: int = 500000

    class Config:
        env_file = ".env"
        env_prefix = "ASE_"
```

### Переменные окружения (.env.example)

```bash
# Required
ASE_OPENAI_API_KEY=sk-...

# Optional (LangSmith)
ASE_LANGSMITH_API_KEY=ls-...
ASE_ENABLE_LANGSMITH=false

# Optional overrides
ASE_LLM_MODEL=gpt-4o-mini
ASE_IMAGE_MODEL=dall-e-3
ASE_LOG_LEVEL=INFO
ASE_MAX_COST_PER_SESSION_USD=1.50
```

## Управление секретами

| Секрет | Хранение | Доступ |
|---|---|---|
| `OPENAI_API_KEY` | `.env` (не в git) | `Settings.openai_api_key` |
| `LANGSMITH_API_KEY` | `.env` (не в git) | `Settings.langsmith_api_key` |

### Правила

- `.env` добавлен в `.gitignore`
- `.env.example` содержит все ключи без значений
- Секреты **не логируются** (masked в structured logs)
- Секреты **не включаются** в LLM prompts
- При отсутствии ключа — ясное сообщение об ошибке при старте

## Версионирование моделей

| Модель | Текущая версия | Fallback | Когда менять |
|---|---|---|---|
| Chat LLM | `gpt-4o-mini` | `gpt-4o-mini-2024-07-18` (pinned) | При деградации качества |
| Embeddings | `text-embedding-3-small` | — | При изменении API |
| Image | `dall-e-3` | Stable Diffusion XL (self-hosted) | При превышении бюджета |

### Стратегия версионирования

- В PoC используются latest-алиасы моделей (`gpt-4o-mini`)
- При переходе к production — пиннинг конкретных версий
- Смена модели — через конфиг (`ASE_LLM_MODEL`), без изменения кода
- Промпты хранятся отдельно (templates/prompts/), версионируются с кодом в git

## Зависимости

### requirements.txt

```
# Core
langgraph>=0.2.0
langchain-openai>=0.2.0
langchain-community>=0.3.0
openai>=1.50.0
pydantic>=2.0.0
pydantic-settings>=2.0.0

# RAG
chromadb>=0.5.0

# Storage
# sqlite3 — stdlib

# UI
streamlit>=1.38.0

# Observability
langsmith>=0.1.0
tiktoken>=0.7.0

# Utils
python-dotenv>=1.0.0
pyyaml>=6.0.0

# Dev
pytest>=8.0.0
pytest-asyncio>=0.23.0
```
