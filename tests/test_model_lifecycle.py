from functools import partial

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

    # Exercise the SDK's complete request construction without provider traffic.
    monkeypatch.setattr(
        llm_config,
        "GoogleGenerativeAIEmbeddings",
        partial(
            llm_config.GoogleGenerativeAIEmbeddings,
            client_args={"transport": httpx.MockTransport(receive)},
        ),
    )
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
