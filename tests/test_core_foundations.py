import json
import logging
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import FastAPI


def test_cache_ttl_stats_cleanup_and_missing_default(monkeypatch):
    from app.core import cache

    now = [10.0]
    monkeypatch.setattr(cache.time, "time", lambda: now[0])
    store = cache.SimpleCache(default_ttl=5)
    store.set("old", "value", ttl=2)
    store.set("active", "value")

    assert store.get("active") == "value"
    assert store.get("missing") is None
    assert store.get("missing", "fallback") == "fallback"
    assert store.stats() == {
        "total_items": 2,
        "active_items": 2,
        "expired_items": 0,
        "memory_estimate_kb": store.stats()["memory_estimate_kb"],
    }

    now[0] = 12.0
    assert store.get("old", "expired") == "expired"
    assert store.stats()["total_items"] == 1

    store.set("expires-during-cleanup", 1, ttl=1)
    now[0] = 14.0
    assert store.stats()["expired_items"] == 1
    store.cleanup()
    assert store.stats()["total_items"] == 1
    store.delete("active")
    store.delete("absent")
    assert store.stats()["active_items"] == 0
    store.clear()
    assert store.stats()["total_items"] == 0


def test_cache_decorator_stabilizes_kwargs_and_caches_none(monkeypatch):
    from app.core import cache

    cache.clear_cache()
    calls = []

    @cache.cached(ttl=30, key_prefix="test")
    def calculate(*, left, right):
        calls.append((left, right))
        return None if left == 0 else left + right

    assert calculate(left=2, right=3) == 5
    assert calculate(right=3, left=2) == 5
    assert calls == [(2, 3)]
    assert calculate(left=0, right=1) is None
    assert calculate(left=0, right=1) is None
    assert calls == [(2, 3), (0, 1)]
    assert calculate.cache_stats()["active_items"] == 2

    calculate.cache_clear()
    assert calculate.cache_stats()["total_items"] == 0
    assert calculate(left=2, right=3) == 5
    assert calls[-1] == (2, 3)


def test_cache_concurrent_access_is_safe():
    from app.core.cache import SimpleCache

    store = SimpleCache()

    def access(index):
        key = f"item-{index}"
        store.set(key, index)
        assert store.get(key) == index
        store.stats()

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(access, range(200)))

    assert store.stats()["total_items"] == 200


def test_token_encryption_round_trip_and_invalid_ciphertext(monkeypatch, caplog):
    from app.core.config import settings
    from app.core.encryption import decrypt_token, encrypt_token

    monkeypatch.setattr(settings, "SECRET_KEY", "test-secret-key-for-encryption" * 2)
    encrypted = encrypt_token("ghp_sensitive_test_token")
    assert encrypted != "ghp_sensitive_test_token"
    assert decrypt_token(encrypted) == "ghp_sensitive_test_token"

    with caplog.at_level(logging.WARNING, logger="app.core.encryption"):
        assert decrypt_token("not-a-fernet-token") == ""
    assert "InvalidToken" in caplog.text
    assert "not-a-fernet-token" not in caplog.text


def test_environment_validator_reports_missing_values_and_strict_secret(
    monkeypatch, caplog
):
    from app.core.env_validator import EnvValidator

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("SECRET_KEY", "supersecretkey_change_me_in_prod")
    validator = EnvValidator()

    with caplog.at_level(logging.WARNING):
        assert not validator.validate_all(strict=True)

    summary = validator.get_summary()
    assert any("GOOGLE_API_KEY" in error for error in summary["errors"])
    assert any("SECRET_KEY" in error for error in summary["errors"])
    assert summary["warnings"]
    assert "Environment validation failed" in caplog.text


def test_environment_validator_success_and_exit_policy(monkeypatch):
    from app.core.env_validator import EnvValidator, validate_environment

    monkeypatch.setenv("GOOGLE_API_KEY", "offline-fixture")
    monkeypatch.setenv("SECRET_KEY", "a" * 48)
    assert EnvValidator().validate_all(strict=True)
    assert validate_environment(strict=True, exit_on_error=False)

    monkeypatch.delenv("GOOGLE_API_KEY")
    assert not validate_environment(exit_on_error=False)
    with pytest.raises(SystemExit) as exc:
        validate_environment(exit_on_error=True)
    assert exc.value.code == 1


def test_environment_validator_primitives(monkeypatch):
    from app.core.env_validator import EnvValidator

    validator = EnvValidator()
    monkeypatch.delenv("EXAMPLE_REQUIRED", raising=False)
    assert validator.require("EXAMPLE_REQUIRED", "used by tests") is None
    assert "used by tests" in validator.errors[0]

    monkeypatch.setenv("EXAMPLE_DEFAULT", "default")
    assert (
        validator.warn_if_default("EXAMPLE_DEFAULT", "default", "example") == "default"
    )
    assert "example" in validator.warnings[0]
    monkeypatch.setenv("EXAMPLE_DEFAULT", "configured")
    assert validator.warn_if_default("EXAMPLE_DEFAULT", "default") == "configured"

    monkeypatch.setenv("GOOGLE_API_KEY", "offline-fixture")
    assert validator.validate_google_api_key()
    assert validator.validate_secret_key()


def test_probe_checks_allowed_paths_and_uses_proxy_host(monkeypatch):
    from app.core import probe

    requests = []

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return Response()

    monkeypatch.setenv("FRONTEND_URL", "https://stage.example.test/path")
    monkeypatch.setattr(probe, "urlopen", fake_urlopen)

    probe.check("/healthz")
    probe.check("/readyz")
    assert [request.full_url for request, _ in requests] == [
        "http://127.0.0.1:8000/healthz",
        "http://127.0.0.1:8000/readyz",
    ]
    assert [request.get_header("Host") for request, _ in requests] == [
        "stage.example.test",
        "stage.example.test",
    ]
    assert all(timeout == 8 for _, timeout in requests)


def test_probe_rejects_unknown_paths_and_failed_responses(monkeypatch):
    from app.core import probe

    with pytest.raises(ValueError, match="Choose /healthz or /readyz"):
        probe.check("/health")

    class FailedResponse:
        status = 503

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(probe, "urlopen", lambda *_args, **_kwargs: FailedResponse())
    with pytest.raises(RuntimeError, match="HTTP 503"):
        probe.check("/readyz")


@pytest.mark.asyncio
async def test_structured_api_error_includes_request_id():
    from app.core.errors import api_error_handler, not_found

    request = SimpleNamespace(state=SimpleNamespace(request_id="req-123"))
    response = await api_error_handler(request, not_found("repository", "repo-1"))
    body = json.loads(response.body)

    assert response.status_code == 404
    assert body["success"] is False
    assert body["error"] == {
        "code": "NOT_FOUND",
        "message": "Not Found",
        "details": "repository not found: repo-1",
        "request_id": "req-123",
    }


@pytest.mark.asyncio
async def test_unexpected_error_hides_internal_details(caplog):
    from app.core.errors import generic_exception_handler

    request = SimpleNamespace(state=SimpleNamespace(request_id="req-456"))
    with caplog.at_level(logging.ERROR, logger="app.core.errors"):
        response = await generic_exception_handler(
            request, RuntimeError("private database detail")
        )
    body = json.loads(response.body)

    assert response.status_code == 500
    assert body["error"]["details"] == (
        "An unexpected error occurred. Please contact support."
    )
    assert "private database detail" not in body["error"]["details"]
    assert body["error"]["request_id"] == "req-456"
    assert "Unhandled exception" in caplog.text


def test_tracing_is_a_noop_without_collector(monkeypatch, caplog):
    from app.core.tracing import setup_tracing

    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    with caplog.at_level(logging.INFO, logger="app.core.tracing"):
        setup_tracing(FastAPI())

    assert "tracing disabled" in caplog.text
