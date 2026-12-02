import pytest
from unittest.mock import patch
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.services import rag_engine
from app.services import llm_config
import httpx


def test_model_identifiers_validated():
    with pytest.raises(ValidationError, match="CHAT_MODEL"):
        Settings(CHAT_MODEL="model with spaces")


def test_embedding_transport_receives_usable_credential(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "disposable-sdk-fixture")

    def receive(request):
        assert request.headers["x-goog-api-key"] == "disposable-sdk-fixture"
        return httpx.Response(200, json={"embeddings": [{"values": [0.25, 0.75]}]})

    transport = httpx.MockTransport(receive)

    real_client = llm_config.Client

    def receive_with_configured_client(*, api_key, http_options):
        assert http_options.retry_options.attempts == 1
        configured_options = http_options.model_copy(
            update={
                "client_args": {"transport": transport},
                "async_client_args": {"transport": transport},
            }
        )
        return real_client(api_key=api_key, http_options=configured_options)

    monkeypatch.setattr(llm_config, "Client", receive_with_configured_client)
    assert llm_config.get_embedding_client().embed_query("offline fixture") == [
        0.25,
        0.75,
    ]


async def test_retired_chat_model_reported_and_metadata_check_cached(monkeypatch):
    urls = []

    def respond(request):
        urls.append(request.url.path)
        if request.url.path.endswith("offline-retired-model"):
            return httpx.Response(404)
        return httpx.Response(
            200, json={"supportedGenerationMethods": ["embedContent"]}
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(llm_config.httpx, "AsyncClient", lambda **kwargs: client)
    monkeypatch.setattr(settings, "CHAT_MODEL", "offline-retired-model")
    monkeypatch.setattr(llm_config, "_health_cache", {})
    first = await llm_config.check_ai_service_health()
    assert first["status"] == "degraded" and "retired" in first["error"]
    assert await llm_config.check_ai_service_health() == first
    assert len(urls) == 2


def test_configured_chat_reaches_normal_generation_factory(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_MODEL", "fixture-model")
    monkeypatch.setattr(rag_engine, "_llm_instance", None)
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "local-fixture")
    with patch("app.services.llm_config.GoogleGenerativeAI") as constructor:
        rag_engine.get_llm()
    assert constructor.call_args.kwargs["model"] == "fixture-model"
    assert constructor.call_args.kwargs["max_retries"] == 1


def test_config_requires_embedding_budget_to_cover_all_attempts():
    with pytest.raises(ValidationError, match="worst-case retry reservation"):
        Settings(
            MAX_REPO_EMBEDDING_TOKENS=250_000,
            MAX_PROVIDER_ATTEMPTS=3,
            MAX_INGESTION_TASK_RETRIES=3,
            TENANT_DAILY_EMBEDDING_TOKENS=2_999_999,
        )


def test_fake_provider_is_deterministic_without_a_key(monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT_LLM_PROVIDER", "fake")
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", None)
    monkeypatch.setattr(rag_engine, "_llm_instance", None)
    monkeypatch.setattr(rag_engine, "_embeddings_instance", None)
    assert rag_engine.get_llm().invoke("fixture") == rag_engine.get_llm().invoke(
        "fixture"
    )
    assert rag_engine.get_embeddings().embed_query(
        "fixture"
    ) == rag_engine.get_embeddings().embed_query("fixture")
