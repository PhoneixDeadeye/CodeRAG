"""
Multi-Model LLM Configuration

Provides configuration for multiple LLM providers:
- Google Gemini (default)
- OpenAI GPT models
- Anthropic Claude
- Local Ollama

Usage:
    from llm_config import get_llm_client, LLMProvider

    client = get_llm_client(LLMProvider.OPENAI)
"""

from enum import Enum
from typing import Any, Optional
import os
import logging

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    """Supported LLM providers."""

    GOOGLE = "google"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"


# Provider configuration with defaults
LLM_CONFIG = {
    LLMProvider.GOOGLE: {
        "model": "gemini-2.0-flash-lite",
        "env_key": "GOOGLE_API_KEY",
        "temperature": 0.2,
    },
    LLMProvider.OPENAI: {
        "model": "gpt-4o-mini",
        "env_key": "OPENAI_API_KEY",
        "temperature": 0.2,
    },
    LLMProvider.ANTHROPIC: {
        "model": "claude-3-haiku-20240307",
        "env_key": "ANTHROPIC_API_KEY",
        "temperature": 0.2,
    },
    LLMProvider.OLLAMA: {
        "model": "llama3.2",
        "base_url": "http://localhost:11434",
        "temperature": 0.2,
    },
}


def get_available_providers() -> list[LLMProvider]:
    """Get list of providers with valid API keys configured."""
    available = []
    for provider, config in LLM_CONFIG.items():
        if provider == LLMProvider.OLLAMA:
            # Ollama doesn't need API key
            available.append(provider)
        elif os.getenv(config.get("env_key", "")):
            available.append(provider)
    return available


def get_llm_client(
    provider: LLMProvider = LLMProvider.GOOGLE,
    model_override: Optional[str] = None,
    temperature_override: Optional[float] = None,
) -> Any:
    """
    Get an LLM client for the specified provider.

    Args:
        provider: The LLM provider to use
        model_override: Override the default model
        temperature_override: Override the default temperature

    Returns:
        LangChain-compatible LLM instance

    Raises:
        ValueError: If provider not supported or API key missing
    """
    config = LLM_CONFIG.get(provider)
    if not config:
        raise ValueError(f"Unsupported provider: {provider}")

    model = model_override or config["model"]
    temperature = (
        temperature_override
        if temperature_override is not None
        else config["temperature"]
    )

    if provider == LLMProvider.GOOGLE:
        from langchain_google_genai import GoogleGenerativeAI

        api_key = os.getenv(config["env_key"])
        if not api_key:
            raise ValueError("GOOGLE_API_KEY not set")
        return GoogleGenerativeAI(
            model=model, temperature=temperature, google_api_key=api_key
        )

    elif provider == LLMProvider.OPENAI:
        from langchain_openai import ChatOpenAI

        api_key = os.getenv(config["env_key"])
        if not api_key:
            raise ValueError("OPENAI_API_KEY not set")
        return ChatOpenAI(model=model, temperature=temperature, api_key=api_key)

    elif provider == LLMProvider.ANTHROPIC:
        from langchain_anthropic import ChatAnthropic

        api_key = os.getenv(config["env_key"])
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY not set")
        return ChatAnthropic(model=model, temperature=temperature, api_key=api_key)

    elif provider == LLMProvider.OLLAMA:
        from langchain_community.llms import Ollama

        return Ollama(
            model=model,
            temperature=temperature,
            base_url=config.get("base_url", "http://localhost:11434"),
        )

    raise ValueError(f"Provider not implemented: {provider}")


# Default provider from environment or fallback to Google
def get_default_provider() -> LLMProvider:
    """Get the default LLM provider from environment."""
    # DEFAULT_LLM_PROVIDER is the public application setting. LLM_PROVIDER is
    # retained as a backwards-compatible fallback for older deployments.
    provider_name = os.getenv(
        "DEFAULT_LLM_PROVIDER", os.getenv("LLM_PROVIDER", "gemini")
    ).lower()
    if provider_name == "gemini":
        provider_name = "google"
    try:
        return LLMProvider(provider_name)
    except ValueError:
        logger.warning(f"Unknown LLM_PROVIDER '{provider_name}', using Google")
        return LLMProvider.GOOGLE


async def check_ai_service_health() -> dict:
    """
    Check if the AI service is healthy and responsive.

    Returns:
        dict with status, provider, and optional error message
    """
    import asyncio

    provider = get_default_provider()
    result = {
        "status": "unknown",
        "provider": provider.value,
        "model": LLM_CONFIG[provider]["model"],
    }

    try:
        # Try to get the client - this validates API key
        client = get_llm_client(provider)

        # Quick test with minimal token usage
        def sync_test():
            try:
                response = client.invoke("Say 'ok'")
                return True, response[:50] if response else "empty"
            except Exception as e:
                return False, str(e)

        # Run with timeout
        loop = asyncio.get_event_loop()
        success, response = await asyncio.wait_for(
            loop.run_in_executor(None, sync_test), timeout=10.0
        )

        if success:
            result["status"] = "healthy"
            result["response_sample"] = response
        else:
            result["status"] = "degraded"
            result["error"] = response

    except asyncio.TimeoutError:
        result["status"] = "timeout"
        result["error"] = "AI service did not respond within 10 seconds"
    except ValueError as e:
        result["status"] = "misconfigured"
        result["error"] = str(e)
    except Exception as e:
        result["status"] = "error"
        result["error"] = str(e)

    return result
