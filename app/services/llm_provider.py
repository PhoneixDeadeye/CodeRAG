"""Provider-compatible text and embedding API for application clients."""

from functools import cached_property
from typing import AsyncIterator

from app.core.config import settings
from app.services import llm_config


class BaseLLMProvider:
    provider_name: str

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key
        if self.provider_name in {"gemini", "anthropic", "openai"}:
            prefix = (
                "GOOGLE"
                if self.provider_name == "gemini"
                else self.provider_name.upper()
            )
            self.api_key = api_key or getattr(settings, f"{prefix}_API_KEY")
            if not self.api_key:
                raise ValueError(f"{prefix}_API_KEY is required")

    @property
    def provider(self):
        return llm_config.LLMProvider(
            "google" if self.provider_name == "gemini" else self.provider_name
        )

    async def generate(self, prompt: str, temperature: float = 0.2) -> str:
        client = llm_config.get_llm_client(
            self.provider, temperature_override=temperature, api_key=self.api_key
        )
        result = await client.ainvoke(prompt)
        return result if isinstance(result, str) else result.content

    async def stream(self, prompt: str, temperature: float = 0.2) -> AsyncIterator[str]:
        client = llm_config.get_llm_client(
            self.provider, temperature_override=temperature, api_key=self.api_key
        )
        async for chunk in client.astream(prompt):
            yield chunk if isinstance(chunk, str) else chunk.content

    @cached_property
    def embeddings(self):
        return llm_config.get_embedding_client(
            self.provider,
            api_key=self.api_key if self.provider_name == "gemini" else None,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.embeddings.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self.embeddings.embed_query(text)


class GeminiProvider(BaseLLMProvider):
    provider_name = "gemini"


class OpenAIProvider(BaseLLMProvider):
    provider_name = "openai"

    @cached_property
    def embeddings(self):
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(
            api_key=self.api_key, model=settings.OPENAI_EMBEDDING_MODEL
        )


class AnthropicProvider(BaseLLMProvider):
    provider_name = "anthropic"


class OllamaProvider(BaseLLMProvider):
    provider_name = "ollama"


class FakeProvider(BaseLLMProvider):
    provider_name = "fake"


_PROVIDERS = {
    p.provider_name: p
    for p in (
        GeminiProvider,
        OpenAIProvider,
        AnthropicProvider,
        OllamaProvider,
        FakeProvider,
    )
}


class LLMProviderFactory:
    @staticmethod
    def create(provider_name: str, api_key: str | None = None) -> BaseLLMProvider:
        provider = _PROVIDERS.get(provider_name.lower())
        if provider is None:
            raise ValueError(f"Unknown LLM provider: {provider_name}")
        return provider(api_key)

    @staticmethod
    def get_default() -> BaseLLMProvider:
        return LLMProviderFactory.create(settings.DEFAULT_LLM_PROVIDER)

    @staticmethod
    def get_available_providers() -> list[str]:
        return [
            "gemini" if p == llm_config.LLMProvider.GOOGLE else p.value
            for p in llm_config.get_available_providers()
        ]
