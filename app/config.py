from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openrouter_http_referer: str = "http://localhost:8501"
    openrouter_app_title: str = "Agentic Story Engine"
    langsmith_api_key: str = ""
    langsmith_project: str = "agentic-story-engine"

    llm_model: str = "inclusionai/ring-2.6-1t:free"
    llm_temperature_director: float = 0.7
    llm_temperature_character: float = 0.9
    llm_temperature_composer: float = 0.8
    llm_max_tokens_director: int = 1500
    llm_max_tokens_character: int = 800
    llm_max_tokens_composer: int = 2500
    llm_timeout_seconds: int = 30

    image_model: str = "dall-e-3"
    image_size: str = "1024x1024"
    image_quality: str = "standard"
    image_timeout_seconds: int = 25
    image_max_per_session: int = 10

    embedding_model: str = "text-embedding-3-small"
    embedding_timeout_seconds: int = 10

    chroma_persist_dir: str = "data/chroma"
    rag_top_k: int = 10
    rag_top_n_lore: int = 3
    rag_top_n_events: int = 5
    rag_top_n_character: int = 3
    rag_min_score: float = 0.3

    short_term_window: int = 3
    summarization_interval: int = 5
    context_budget_input: int = 5500
    context_budget_output: int = 2500

    sqlite_db_path: str = "data/sqlite/story_engine.db"
    max_turns_per_session: int = 30
    autosave: bool = True

    input_max_length: int = 500
    guardrail_max_retries: int = 2
    rate_limit_seconds: float = 3.0

    log_dir: str = "data/logs"
    log_level: str = "INFO"
    enable_langsmith: bool = False
    enable_evals: bool = True

    max_cost_per_session_usd: float = 1.50
    max_cost_per_day_usd: float = 10.00
    max_tokens_per_session: int = 500000

    llm_max_retries: int = 2
    embedding_max_retries: int = 1
    image_max_retries: int = 1

    model_config = SettingsConfigDict(env_file=".env", env_prefix="ASE_", extra="ignore")

    @property
    def has_openai_key(self) -> bool:
        return bool(self.openai_api_key and not self.openai_api_key.startswith("sk-..."))


@lru_cache
def get_settings() -> Settings:
    return Settings()

