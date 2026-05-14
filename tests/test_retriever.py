from app.config import Settings
from app.services.llm import FakeLLMClient
from app.services.retriever import RetrieverService, recency_score


def test_recency_score_decreases_with_age():
    assert recency_score(10, 10) == 1.0
    assert recency_score(0, 30) == 0.0
    assert recency_score(None, 30) == 0.5


def test_retriever_fallback_indexes_and_queries(tmp_path):
    settings = Settings(chroma_persist_dir=str(tmp_path / "chroma"))
    retriever = RetrieverService(settings, FakeLLMClient())
    retriever._client = None

    retriever.init_world_lore("s1", ["Старый маяк скрывает ключ."])
    chunks = retriever.query_lore("маяк", "s1")

    assert chunks
    assert "маяк" in chunks[0].text

