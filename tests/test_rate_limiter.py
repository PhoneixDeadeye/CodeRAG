"""
Rate Limiter Tests
Covers: hitting limit → 429 response → recovery after window
"""

import pytest
import time
from app.api import rate_limiter
from app.api.rate_limiter import RateLimiter, check_login_limit, check_chat_limit
from fastapi import HTTPException


class TestRateLimiterCore:
    """Unit tests for the RateLimiter class."""

    def test_allows_under_limit(self):
        limiter = RateLimiter()
        for _ in range(5):
            assert limiter.is_allowed("test_ip", limit=5, window_seconds=60)

    def test_blocks_at_limit(self):
        limiter = RateLimiter()
        for _ in range(5):
            limiter.is_allowed("block_ip", limit=5, window_seconds=60)
        assert not limiter.is_allowed("block_ip", limit=5, window_seconds=60)

    def test_different_keys_are_independent(self):
        limiter = RateLimiter()
        for _ in range(5):
            limiter.is_allowed("ip_a", limit=5, window_seconds=60)
        # ip_a is at limit, but ip_b should still work
        assert limiter.is_allowed("ip_b", limit=5, window_seconds=60)

    def test_remaining_count(self):
        limiter = RateLimiter()
        limiter.is_allowed("count_ip", limit=10, window_seconds=60)
        limiter.is_allowed("count_ip", limit=10, window_seconds=60)
        remaining = limiter.get_remaining("count_ip", 10, 60)
        assert remaining == 8

    def test_recovers_after_window(self):
        limiter = RateLimiter()
        # Use a 1-second window
        for _ in range(3):
            limiter.is_allowed("recover_ip", limit=3, window_seconds=1)
        assert not limiter.is_allowed("recover_ip", limit=3, window_seconds=1)

        # Wait for window to expire
        time.sleep(1.1)
        assert limiter.is_allowed("recover_ip", limit=3, window_seconds=1)


class TestLoginRateLimit:
    """Integration tests for login rate limit enforcement."""

    def test_check_login_limit_passes_under_limit(self):
        """Should not raise for normal usage."""
        # Use unique IP to avoid interference
        check_login_limit("unit_test_safe_ip_123")

    def test_check_login_limit_raises_429(self):
        """Should raise HTTPException 429 when limit exceeded."""
        unique_ip = f"rate_test_{time.time()}"
        # Exhaust the limit (default is 10/min)
        for _ in range(10):
            check_login_limit(unique_ip)

        with pytest.raises(HTTPException) as exc_info:
            check_login_limit(unique_ip)
        assert exc_info.value.status_code == 429
        assert "Too many login attempts" in exc_info.value.detail


class TestChatRateLimit:
    """Integration tests for chat rate limit enforcement."""

    def test_check_chat_limit_passes_under_limit(self):
        check_chat_limit("unit_test_chat_user_123")

    def test_check_chat_limit_raises_429(self):
        unique_user = f"chat_test_{time.time()}"
        for _ in range(rate_limiter.CHAT_RATE_LIMIT):
            check_chat_limit(unique_user)

        with pytest.raises(HTTPException) as exc_info:
            check_chat_limit(unique_user)
        assert exc_info.value.status_code == 429


class TestDistributedRateLimit:
    """Production rate limits must be shared between API workers."""

    @pytest.mark.asyncio
    async def test_redis_limit_is_enforced_across_requests(self, monkeypatch):
        class FakeRedis:
            def __init__(self):
                self.counts = {}
                self.expirations = {}

            async def eval(self, _script, numkeys, key, seconds):
                assert numkeys == 1
                self.counts[key] = self.counts.get(key, 0) + 1
                if self.counts[key] == 1:
                    self.expirations[key] = seconds
                return self.counts[key]

        fake_redis = FakeRedis()
        monkeypatch.setattr(rate_limiter, "_redis_client", fake_redis)
        monkeypatch.setattr(rate_limiter, "_redis_retry_after", 0.0)
        monkeypatch.setattr(rate_limiter.settings, "DISTRIBUTED_RATE_LIMITING", True)

        for _ in range(2):
            await rate_limiter._enforce_distributed_limit(
                "test", "tenant", 2, 60, RateLimiter(), "limited"
            )

        assert len(fake_redis.expirations) == 1
        assert next(iter(fake_redis.expirations.values())) == 60

        with pytest.raises(HTTPException) as exc_info:
            await rate_limiter._enforce_distributed_limit(
                "test", "tenant", 2, 60, RateLimiter(), "limited"
            )
        assert exc_info.value.status_code == 429


class TestProviderTokenBudget:
    @pytest.mark.asyncio
    async def test_daily_budget_enforces_principal_and_global_caps(self, monkeypatch):
        monkeypatch.setattr(rate_limiter.settings, "DISTRIBUTED_RATE_LIMITING", False)
        monkeypatch.setattr(rate_limiter.settings, "TENANT_DAILY_CHAT_TOKENS", 10)
        monkeypatch.setattr(rate_limiter.settings, "GLOBAL_DAILY_CHAT_TOKENS", 15)
        rate_limiter.provider_token_budget.clear()

        await rate_limiter.reserve_provider_tokens("tenant-a", "chat", 6)
        with pytest.raises(HTTPException) as tenant_error:
            await rate_limiter.reserve_provider_tokens("tenant-a", "chat", 5)
        assert tenant_error.value.status_code == 429
        assert tenant_error.value.headers["Retry-After"]

        await rate_limiter.reserve_provider_tokens("tenant-b", "chat", 7)
        with pytest.raises(HTTPException) as global_error:
            await rate_limiter.reserve_provider_tokens("tenant-c", "chat", 3)
        assert global_error.value.status_code == 429
        assert "Daily chat token budget" in global_error.value.detail

    @pytest.mark.asyncio
    async def test_redis_budget_reserves_tenant_and_global_atomically(
        self, monkeypatch
    ):
        class FakeRedis:
            def __init__(self):
                self.counts = {}
                self.expirations = {}

            async def eval(
                self,
                _script,
                numkeys,
                tenant_key,
                global_key,
                amount,
                tenant_limit,
                global_limit,
                ttl,
            ):
                assert numkeys == 2
                amount = int(amount)
                tenant_used = self.counts.get(tenant_key, 0)
                global_used = self.counts.get(global_key, 0)
                if tenant_used + amount > int(
                    tenant_limit
                ) or global_used + amount > int(global_limit):
                    return [
                        0,
                        min(
                            int(tenant_limit) - tenant_used,
                            int(global_limit) - global_used,
                        ),
                    ]
                self.counts[tenant_key] = tenant_used + amount
                self.counts[global_key] = global_used + amount
                self.expirations[tenant_key] = int(ttl)
                self.expirations[global_key] = int(ttl)
                return [
                    1,
                    min(
                        int(tenant_limit) - self.counts[tenant_key],
                        int(global_limit) - self.counts[global_key],
                    ),
                ]

        fake_redis = FakeRedis()
        monkeypatch.setattr(rate_limiter, "_redis_client", fake_redis)
        monkeypatch.setattr(rate_limiter, "_redis_retry_after", 0.0)
        monkeypatch.setattr(rate_limiter.settings, "DISTRIBUTED_RATE_LIMITING", True)
        monkeypatch.setattr(rate_limiter.settings, "TENANT_DAILY_CHAT_TOKENS", 10)
        monkeypatch.setattr(rate_limiter.settings, "GLOBAL_DAILY_CHAT_TOKENS", 15)

        await rate_limiter.reserve_provider_tokens("tenant-a", "chat", 7)
        await rate_limiter.reserve_provider_tokens("tenant-b", "chat", 7)
        with pytest.raises(HTTPException) as exc_info:
            await rate_limiter.reserve_provider_tokens("tenant-c", "chat", 2)

        assert exc_info.value.status_code == 429
        assert len(fake_redis.expirations) == 3

    @pytest.mark.asyncio
    async def test_production_budget_fails_closed_when_redis_is_down(self, monkeypatch):
        class OfflineRedis:
            async def eval(self, *_args):
                raise ConnectionError("redis unavailable")

        monkeypatch.setattr(rate_limiter, "_redis_client", OfflineRedis())
        monkeypatch.setattr(rate_limiter, "_redis_retry_after", 0.0)
        monkeypatch.setattr(rate_limiter.settings, "ENV", "production")
        monkeypatch.setattr(rate_limiter.settings, "DISTRIBUTED_RATE_LIMITING", True)

        with pytest.raises(HTTPException) as exc_info:
            await rate_limiter.reserve_provider_tokens("tenant-a", "chat", 1)

        assert exc_info.value.status_code == 503
        assert "budget service" in exc_info.value.detail

    def test_chat_reservation_grows_for_history_and_repository_fanout(self):
        short = rate_limiter.estimate_chat_token_reservation("help", [])
        long = rate_limiter.estimate_chat_token_reservation(
            "help", ["context" * 1000], repository_count=3
        )
        assert long > short
