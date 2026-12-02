import os
from urllib.parse import urlparse

import json
import re
from typing import Annotated
from pydantic_settings import BaseSettings, SettingsConfigDict, NoDecode

from pydantic import Field, field_validator, model_validator

from typing import List, Dict, Optional

DEFAULT_CHAT_MODELS = {
    "gemini": "gemini-3.5-flash-lite",
    "openai": None,
    "anthropic": None,
    "ollama": None,
    "fake": "deterministic-chat-v1",
}


class Settings(BaseSettings):
    # App Info
    APP_NAME: str = "CodeRAG SaaS API"
    APP_VERSION: str = "4.0"
    # Set ENV=production for a public deployment.  Production validation is
    # intentionally strict so a container cannot start with development URLs
    # or a wildcard browser trust boundary.
    ENV: str = "development"
    DEBUG: bool = False

    # Paths
    # Use environment variable for DATA_DIR if set, otherwise default to relative "data"
    DATA_DIR: str = os.getenv("DATA_DIR", os.path.abspath("data"))

    # Security
    # Load CORS origins from env as CSV or JSON, default to dev list
    CORS_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]

    # The browser origin used after OAuth succeeds.  This must be explicit:
    # CORS order is not a safe way to choose a redirect destination.
    FRONTEND_URL: str = "http://localhost:5173"
    # Applied in production by FastAPI's TrustedHostMiddleware.  Include the
    # public host names only (without scheme or paths).
    TRUSTED_HOSTS: Annotated[List[str], NoDecode] = [
        "localhost",
        "127.0.0.1",
        "testserver",
        "test",
    ]

    GIT_HOST_ALLOWLIST: Annotated[List[str], NoDecode] = [
        "github.com",
        "www.github.com",
    ]

    @field_validator(
        "CORS_ORIGINS", "TRUSTED_HOSTS", "GIT_HOST_ALLOWLIST", mode="before"
    )
    @classmethod
    def parse_list_setting(cls, value, info):
        if isinstance(value, str):
            value = value.strip()
            value = json.loads(value) if value.startswith("[") else value.split(",")
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{info.field_name} requires a list of strings")
        items = [v.strip() for v in value if v.strip()]
        return (
            items if info.field_name == "CORS_ORIGINS" else [v.lower() for v in items]
        )

    @field_validator("ENV")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        environment = value.strip().lower()
        if environment not in {"development", "test", "production"}:
            raise ValueError("ENV must be development, test, or production")
        return environment

    @field_validator("DEFAULT_LLM_PROVIDER")
    @classmethod
    def validate_default_llm_provider(cls, value: str) -> str:
        provider = value.strip().lower()
        if provider not in DEFAULT_CHAT_MODELS:
            raise ValueError(
                "DEFAULT_LLM_PROVIDER must be gemini, openai, anthropic, ollama, or fake"
            )
        return provider

    @model_validator(mode="after")
    def validate_production_settings(self):
        """Reject settings that make a public deployment unsafe or unusable."""
        if self.CHAT_MODEL is None:
            self.CHAT_MODEL = DEFAULT_CHAT_MODELS[self.DEFAULT_LLM_PROVIDER]
        if self.CHAT_MODEL is None:
            raise ValueError(
                "Set CHAT_MODEL to a model available on the selected provider"
            )
        if self.GLOBAL_DAILY_CHAT_TOKENS < self.TENANT_DAILY_CHAT_TOKENS:
            raise ValueError(
                "GLOBAL_DAILY_CHAT_TOKENS must be at least TENANT_DAILY_CHAT_TOKENS"
            )
        if self.GLOBAL_DAILY_EMBEDDING_TOKENS < self.TENANT_DAILY_EMBEDDING_TOKENS:
            raise ValueError(
                "GLOBAL_DAILY_EMBEDDING_TOKENS must be at least TENANT_DAILY_EMBEDDING_TOKENS"
            )
        worst_case_embedding_reservation = (
            self.MAX_REPO_EMBEDDING_TOKENS
            * self.MAX_PROVIDER_ATTEMPTS
            * (self.MAX_INGESTION_TASK_RETRIES + 1)
        )
        if self.TENANT_DAILY_EMBEDDING_TOKENS < worst_case_embedding_reservation:
            raise ValueError(
                "TENANT_DAILY_EMBEDDING_TOKENS must cover a repository's worst-case retry reservation"
            )
        if self.ENV != "production":
            return self

        def is_placeholder(value: Optional[str]) -> bool:
            normalized = (value or "").strip().lower()
            return not normalized or normalized.startswith(
                ("your_", "replace_", "change_this", "example_")
            )

        if self.DEBUG:
            raise ValueError("DEBUG must be false in production")
        frontend = urlparse(self.FRONTEND_URL)
        if frontend.scheme != "https" or not frontend.netloc:
            raise ValueError("FRONTEND_URL must be an absolute HTTPS URL in production")
        if not self.CORS_ORIGINS or "*" in self.CORS_ORIGINS:
            raise ValueError(
                "CORS_ORIGINS must list explicit HTTPS origins in production"
            )
        for origin in self.CORS_ORIGINS:
            parsed = urlparse(origin)
            if parsed.scheme != "https" or not parsed.netloc:
                raise ValueError(
                    "CORS_ORIGINS entries must be absolute HTTPS URLs in production"
                )
            if parsed.hostname in {"localhost", "127.0.0.1"}:
                raise ValueError(
                    "CORS_ORIGINS must not include local development hosts in production"
                )
        if not self.TRUSTED_HOSTS or "*" in self.TRUSTED_HOSTS:
            raise ValueError(
                "TRUSTED_HOSTS must list explicit public host names in production"
            )
        if any(host in {"localhost", "127.0.0.1"} for host in self.TRUSTED_HOSTS):
            raise ValueError(
                "TRUSTED_HOSTS must not include local development hosts in production"
            )
        if not self.ENABLE_HSTS:
            raise ValueError("ENABLE_HSTS must be true in production")
        if not self.DISTRIBUTED_RATE_LIMITING:
            raise ValueError("DISTRIBUTED_RATE_LIMITING must be true in production")
        if is_placeholder(self.SECRET_KEY):
            raise ValueError(
                "SECRET_KEY must be a generated, non-placeholder value in production"
            )
        if self.DEFAULT_LLM_PROVIDER == "fake" and not self.ALLOW_FAKE_PROVIDER:
            raise ValueError(
                "Synthetic production smoke tests require ALLOW_FAKE_PROVIDER=true"
            )
        if self.DEFAULT_LLM_PROVIDER != "fake" and is_placeholder(self.GOOGLE_API_KEY):
            raise ValueError(
                "GOOGLE_API_KEY is required for Gemini embeddings in production"
            )

        provider_keys = {
            "gemini": self.GOOGLE_API_KEY,
            "openai": self.OPENAI_API_KEY,
            "anthropic": self.ANTHROPIC_API_KEY,
        }
        if self.DEFAULT_LLM_PROVIDER in provider_keys and is_placeholder(
            provider_keys[self.DEFAULT_LLM_PROVIDER]
        ):
            raise ValueError(
                f"{self.DEFAULT_LLM_PROVIDER.upper()} API key is required for the default LLM provider in production"
            )

        redirect = urlparse(self.GITHUB_REDIRECT_URI)
        if bool(self.GITHUB_CLIENT_ID) != bool(self.GITHUB_CLIENT_SECRET):
            raise ValueError(
                "Set both GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET, or neither"
            )
        if self.GITHUB_CLIENT_ID and (
            is_placeholder(self.GITHUB_CLIENT_ID)
            or is_placeholder(self.GITHUB_CLIENT_SECRET)
        ):
            raise ValueError(
                "GitHub OAuth credentials must not use example values in production"
            )
        if (self.GITHUB_CLIENT_ID or self.GITHUB_CLIENT_SECRET) and (
            redirect.scheme != "https" or not redirect.netloc
        ):
            raise ValueError(
                "GITHUB_REDIRECT_URI must be an absolute HTTPS URL in production"
            )
        return self

    # Limits
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 10MB
    MAX_DEP_FILE_SIZE: int = 2 * 1024 * 1024  # 2MB
    # Bounds source ingestion before parsing, embedding, or vector writes.
    MAX_REPO_CHECKOUT_BYTES: Annotated[int, Field(ge=1_048_576, le=1_073_741_824)] = (
        64 * 1024 * 1024
    )
    MAX_REPO_CHECKOUT_ENTRIES: Annotated[int, Field(ge=100, le=100_000)] = 10_000
    MAX_REPOS_PER_CHAT: Annotated[int, Field(ge=1, le=25)] = 5
    MAX_CHAT_OUTPUT_TOKENS: Annotated[int, Field(ge=64, le=8_192)] = 1_024
    # Provider SDK retries are disabled; these bounded application attempts are
    # included in token reservations so an outage cannot multiply spend unseen.
    MAX_PROVIDER_ATTEMPTS: Annotated[int, Field(ge=1, le=5)] = 3
    MAX_INGESTION_TASK_RETRIES: Annotated[int, Field(ge=0, le=5)] = 3
    MAX_REPO_EMBEDDING_TOKENS: Annotated[int, Field(ge=1_000, le=5_000_000)] = 250_000
    TENANT_DAILY_CHAT_TOKENS: Annotated[int, Field(ge=1_000, le=100_000_000)] = 500_000
    GLOBAL_DAILY_CHAT_TOKENS: Annotated[int, Field(ge=10_000, le=1_000_000_000)] = (
        5_000_000
    )
    TENANT_DAILY_EMBEDDING_TOKENS: Annotated[int, Field(ge=1_000, le=1_000_000_000)] = (
        10_000_000
    )
    GLOBAL_DAILY_EMBEDDING_TOKENS: Annotated[
        int, Field(ge=10_000, le=1_000_000_000)
    ] = 100_000_000
    DISTRIBUTED_RATE_LIMITING: bool = True

    # Model configuration
    CHAT_MODEL: str | None = None
    OPENAI_CHAT_MODEL: str = "gpt-4o-mini"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    ANTHROPIC_CHAT_MODEL: str | None = None
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    JUDGE_MODEL: str = "gemini-3.5-flash-lite"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    ENABLE_RERANKER: bool = True
    ALLOW_FAKE_PROVIDER: bool = False
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    @field_validator(
        "CHAT_MODEL",
        "EMBEDDING_MODEL",
        "JUDGE_MODEL",
        "RERANKER_MODEL",
        "OPENAI_CHAT_MODEL",
        "OPENAI_EMBEDDING_MODEL",
        "ANTHROPIC_CHAT_MODEL",
    )
    @classmethod
    def validate_model_identifier(cls, name, info):
        if info.field_name == "CHAT_MODEL" and name == "":
            return None
        if name is not None and not re.fullmatch(r"[\w][\w./:-]{0,159}", name):
            raise ValueError(
                "Supply a nonempty provider model identifier without spaces"
            )
        return name

    GOOGLE_API_KEY: Optional[str] = None

    # Multi-LLM Providers
    OPENAI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    DEFAULT_LLM_PROVIDER: str = "gemini"  # gemini | openai | anthropic
    ENABLE_HSTS: bool = False

    # GitHub OAuth
    GITHUB_CLIENT_ID: Optional[str] = None
    GITHUB_CLIENT_SECRET: Optional[str] = None
    GITHUB_REDIRECT_URI: str = "http://localhost:5173/api/v1/auth/github/callback"

    # Billing (Stripe)
    STRIPE_SECRET_KEY: Optional[str] = None
    STRIPE_WEBHOOK_SECRET: Optional[str] = None

    # Celery / Redis
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    REDIS_URL: str = "redis://localhost:6379/0"

    # Observability
    LOG_LEVEL: str = "INFO"
    SENTRY_DSN: Optional[str] = None
    OTEL_ENDPOINT: Optional[str] = None

    # Auth Security
    # CRITICAL: No default value. Must be set in env or .env.
    SECRET_KEY: str

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if v == "supersecretkey_change_me_in_prod" or v.strip().lower().startswith(
            ("replace_", "change_this", "your_", "example_")
        ):
            error_msg = (
                "\n"
                "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!\n"
                "CRITICAL ERROR: Refusing to start with untrusted SECRET_KEY!\n"
                "You are using the default insecure SECRET_KEY: 'supersecretkey_change_me_in_prod'\n"
                "For your security, you MUST set the SECRET_KEY environment variable.\n"
                'Example generation: python -c "import secrets; print(secrets.token_urlsafe(32))"\n'
                "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!\n"
            )
            # Log to stderr to ensure it's seen
            import sys

            print(error_msg, file=sys.stderr)
            raise ValueError(
                "Insecure default SECRET_KEY detected. Application startup aborted."
            )
        if len(v) < 32:
            raise ValueError(
                f"SECRET_KEY too short ({len(v)} chars). Minimum 32 characters required. "
                'Generate with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )
        return v

    # Regex Patterns
    LANGUAGE_PATTERNS: Dict[str, List[str]] = {
        "python": [r"class\s+([a-zA-Z0-9_]+)", r"def\s+([a-zA-Z0-9_]+)"],
        "typescript": [
            r"class\s+([a-zA-Z0-9_]+)",
            r"function\s+([a-zA-Z0-9_]+)",
            r"const\s+([a-zA-Z0-9_]+)\s*=",
            r"interface\s+([a-zA-Z0-9_]+)",
            r"type\s+([a-zA-Z0-9_]+)\s*=",
        ],
        "javascript": [
            r"class\s+([a-zA-Z0-9_]+)",
            r"function\s+([a-zA-Z0-9_]+)",
            r"const\s+([a-zA-Z0-9_]+)\s*=",
        ],
        "java": [
            r"class\s+([a-zA-Z0-9_]+)",
            r"interface\s+([a-zA-Z0-9_]+)",
            r"enum\s+([a-zA-Z0-9_]+)",
            r"(?:public|private|protected|static|\s) +[\w\<\>\[\]]+\s+([a-zA-Z0-9_]+)\s*\(",
        ],
        "go": [r"func\s+([a-zA-Z0-9_]+)\s*\(", r"type\s+([a-zA-Z0-9_]+)\s+struct"],
        "rust": [
            r"fn\s+([a-zA-Z0-9_]+)\s*\(",
            r"struct\s+([a-zA-Z0-9_]+)",
            r"enum\s+([a-zA-Z0-9_]+)",
            r"trait\s+([a-zA-Z0-9_]+)",
        ],
        "cpp": [
            r"class\s+([a-zA-Z0-9_]+)",
            r"struct\s+([a-zA-Z0-9_]+)",
            r"void\s+([a-zA-Z0-9_]+)\s*\(",
            r"int\s+([a-zA-Z0-9_]+)\s*\(",
        ],
        "c": [
            r"struct\s+([a-zA-Z0-9_]+)",
            r"(?:void|int|char|float|double)\s+([a-zA-Z0-9_]+)\s*\(",
        ],
    }

    model_config = SettingsConfigDict(
        env_file=".env", case_sensitive=True, extra="ignore"
    )


settings = Settings()

# Ensure Data Dir exists
os.makedirs(settings.DATA_DIR, exist_ok=True)
