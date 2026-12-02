"""Configured chat and embedding factories and a non-generating model health check."""

import asyncio
import time
from enum import Enum

import httpx
from google.genai import Client
from google.genai.types import HttpOptions, HttpRetryOptions
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.fake import FakeListLLM
from langchain_google_genai import GoogleGenerativeAI, GoogleGenerativeAIEmbeddings

from app.core.config import DEFAULT_CHAT_MODELS, settings


class LLMProvider(str, Enum):
    GOOGLE = "google"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"
    FAKE = "fake"


def get_default_provider():
    return (
        LLMProvider.GOOGLE
        if settings.DEFAULT_LLM_PROVIDER == "gemini"
        else LLMProvider(settings.DEFAULT_LLM_PROVIDER)
    )


def get_available_providers():
    return [
        p
        for p in LLMProvider
        if p == LLMProvider.OLLAMA
        or (p == LLMProvider.FAKE and get_default_provider() == p)
        or getattr(settings, p.value.upper() + "_API_KEY", None)
    ]


def get_llm_client(
    provider=None, model_override=None, temperature_override=None, *, api_key=None
):
    provider = provider or get_default_provider()
    name = "gemini" if provider == LLMProvider.GOOGLE else provider.value
    model = model_override or (
        settings.CHAT_MODEL
        if provider == get_default_provider()
        else getattr(settings, name.upper() + "_CHAT_MODEL", DEFAULT_CHAT_MODELS[name])
    )
    if not model:
        raise ValueError("A model identifier is required for the selected provider.")
    temperature = 0.2 if temperature_override is None else temperature_override
    if provider == LLMProvider.FAKE:
        return FakeListLLM(responses=["Deterministic smoke-test answer."])
    if provider == LLMProvider.GOOGLE:
        key = api_key or settings.GOOGLE_API_KEY
        if not key:
            raise ValueError("Configure GOOGLE_API_KEY for Gemini.")
        return GoogleGenerativeAI(
            model=model,
            temperature=temperature,
            google_api_key=key,
            max_output_tokens=settings.MAX_CHAT_OUTPUT_TOKENS,
            # One SDK request per application attempt; the shared retry wrapper
            # in rag_engine owns bounded retries covered by token reservations.
            max_retries=1,
        )
    if provider == LLMProvider.OPENAI:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model,
            temperature=temperature,
            api_key=api_key or settings.OPENAI_API_KEY,
            max_tokens=settings.MAX_CHAT_OUTPUT_TOKENS,
            max_retries=0,
        )
    if provider == LLMProvider.ANTHROPIC:
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=model,
            temperature=temperature,
            api_key=api_key or settings.ANTHROPIC_API_KEY,
            max_tokens=settings.MAX_CHAT_OUTPUT_TOKENS,
            max_retries=0,
        )
    from langchain_community.llms import Ollama

    return Ollama(
        model=model,
        temperature=temperature,
        base_url=settings.OLLAMA_BASE_URL,
        num_predict=settings.MAX_CHAT_OUTPUT_TOKENS,
    )


def embedding_id():
    if get_default_provider() == LLMProvider.FAKE:
        return "test/deterministic-32-v1"
    return "google/" + settings.EMBEDDING_MODEL.removeprefix("models/")


def get_embedding_client(provider=None, *, api_key=None):
    if (provider or get_default_provider()) == LLMProvider.FAKE:
        return DeterministicFakeEmbedding(size=32)
    key = api_key or settings.GOOGLE_API_KEY
    if not key:
        raise ValueError("Configure GOOGLE_API_KEY for embeddings.")
    embeddings = GoogleGenerativeAIEmbeddings(
        model="models/" + settings.EMBEDDING_MODEL.removeprefix("models/"),
        google_api_key=key,
    )
    # langchain-google-genai currently constructs its own Google GenAI Client
    # with the SDK's default retries. Replace that client using the SDK's public
    # configuration so application retries remain the single bounded retry
    # layer accounted for by our reservations.
    embeddings.client.close()
    embeddings.client = Client(
        api_key=key,
        http_options=HttpOptions(retry_options=HttpRetryOptions(attempts=1)),
    )
    return embeddings


_health_cache = {}
_health_lock = asyncio.Lock()


async def _available(client, url, headers, method=None):
    response = await client.get(url, headers=headers)
    if response.status_code == 404:
        raise ValueError(
            "Configured model is unavailable or retired. Update the model setting."
        )
    if response.status_code in {400, 401, 403}:
        raise ValueError("Provider rejected the configured credentials or model.")
    response.raise_for_status()
    if method and method not in response.json().get("supportedGenerationMethods", []):
        raise ValueError("Configured model does not support the required operation.")


async def check_ai_service_health():
    provider = get_default_provider()
    key = (provider, settings.CHAT_MODEL, embedding_id())
    async with _health_lock:
        now = time.monotonic()
        cached = _health_cache.get(key)
        if cached and now < cached[0]:
            return cached[1]
        result = {
            "status": "healthy",
            "provider": provider.value,
            "model": settings.CHAT_MODEL,
            "embedding": key[2],
        }
        try:
            if provider != LLMProvider.FAKE:
                async with httpx.AsyncClient(
                    timeout=3, follow_redirects=False
                ) as client:
                    base = "https://generativelanguage.googleapis.com/v1beta/models/"
                    headers = {"x-goog-api-key": settings.GOOGLE_API_KEY or ""}
                    await _available(
                        client,
                        base + settings.EMBEDDING_MODEL.removeprefix("models/"),
                        headers,
                        "embedContent",
                    )
                    if provider == LLMProvider.GOOGLE:
                        await _available(
                            client,
                            base + settings.CHAT_MODEL.removeprefix("models/"),
                            headers,
                            "generateContent",
                        )
                    elif provider == LLMProvider.OPENAI:
                        await _available(
                            client,
                            "https://api.openai.com/v1/models/" + settings.CHAT_MODEL,
                            {
                                "Authorization": "Bearer "
                                + (settings.OPENAI_API_KEY or "")
                            },
                        )
                    elif provider == LLMProvider.ANTHROPIC:
                        await _available(
                            client,
                            "https://api.anthropic.com/v1/models/"
                            + settings.CHAT_MODEL,
                            {
                                "x-api-key": settings.ANTHROPIC_API_KEY or "",
                                "anthropic-version": "2023-06-01",
                            },
                        )
                    else:
                        response = await client.post(
                            settings.OLLAMA_BASE_URL.rstrip("/") + "/api/show",
                            json={"model": settings.CHAT_MODEL},
                        )
                        response.raise_for_status()
        except ValueError as exc:
            result.update(status="degraded", error=str(exc))
        except httpx.HTTPError:
            result.update(
                status="degraded", error="Model provider is temporarily unavailable."
            )
        _health_cache[key] = (
            time.monotonic() + (300 if result["status"] == "healthy" else 15),
            result,
        )
        return result
