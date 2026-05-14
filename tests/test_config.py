from app.config import Settings


def test_openrouter_settings_are_available():
    settings = Settings(
        openai_api_key="test-key",
        openai_base_url="https://openrouter.ai/api/v1",
        llm_model="inclusionai/ring-2.6-1t:free",
    )

    assert settings.has_openai_key
    assert settings.openai_base_url == "https://openrouter.ai/api/v1"
    assert settings.llm_model == "inclusionai/ring-2.6-1t:free"

