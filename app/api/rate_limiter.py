import time
import os
from collections import defaultdict
from typing import Dict, List
from fastapi import HTTPException, status

from app.core.config import settings


class RateLimiter:
    def __init__(self):
        # user_id -> list of timestamps
        self.requests: Dict[str, List[float]] = defaultdict(list)

    def cleanup_old_requests(self, window_seconds: int) -> None:
        """Remove expired requests to prevent memory leaks."""
        now = time.time()
        for user_id in list(self.requests.keys()):
            user_requests = self.requests[user_id]
            # Remove old requests
            self.requests[user_id] = [
                req for req in user_requests if req >= now - window_seconds
            ]
            # Remove empty entries
            if not self.requests[user_id]:
                del self.requests[user_id]

    def is_allowed(self, user_id: str, limit: int, window_seconds: int) -> bool:
        # Periodic cleanup (every 100 requests)
        if sum(len(reqs) for reqs in self.requests.values()) % 100 == 0:
            self.cleanup_old_requests(window_seconds)

        now = time.time()
        user_requests = self.requests[user_id]

        # Remove old requests
        while user_requests and user_requests[0] < now - window_seconds:
            user_requests.pop(0)

        if len(user_requests) >= limit:
            return False

        user_requests.append(now)
        return True

    def get_remaining(self, user_id: str, limit: int, window_seconds: int) -> int:
        """Get remaining requests for a user."""
        now = time.time()
        user_requests = self.requests.get(user_id, [])

        # Count valid requests within window
        valid_requests = [req for req in user_requests if req >= now - window_seconds]
        return max(0, limit - len(valid_requests))


# Global instances
chat_limiter = RateLimiter()
ingest_limiter = RateLimiter()

# Configuration from environment
CHAT_RATE_LIMIT = int(os.getenv("CHAT_RATE_LIMIT", "50"))
INGEST_RATE_LIMIT = int(os.getenv("INGEST_RATE_LIMIT", "5"))
RATE_LIMIT_WINDOW = 3600  # 1 hour in seconds


def check_chat_limit(tenant_id: str) -> None:
    """Check if tenant has exceeded chat rate limit."""
    if not chat_limiter.is_allowed(
        tenant_id, limit=CHAT_RATE_LIMIT, window_seconds=RATE_LIMIT_WINDOW
    ):
        remaining = chat_limiter.get_remaining(
            tenant_id, CHAT_RATE_LIMIT, RATE_LIMIT_WINDOW
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Chat rate limit exceeded ({CHAT_RATE_LIMIT} requests/hour). Please try again later.",
            headers={"X-RateLimit-Remaining": str(remaining)},
        )


def check_ingest_limit(tenant_id: str) -> None:
    """Check if tenant has exceeded ingestion rate limit."""
    if not ingest_limiter.is_allowed(
        tenant_id, limit=INGEST_RATE_LIMIT, window_seconds=RATE_LIMIT_WINDOW
    ):
        remaining = ingest_limiter.get_remaining(
            tenant_id, INGEST_RATE_LIMIT, RATE_LIMIT_WINDOW
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Ingestion rate limit exceeded ({INGEST_RATE_LIMIT} repos/hour). Please try again later.",
            headers={"X-RateLimit-Remaining": str(remaining)},
        )


# Login Rate Limiting (Brute Force Protection)
login_limiter = RateLimiter()
LOGIN_RATE_LIMIT = int(os.getenv("LOGIN_RATE_LIMIT", "10"))
LOGIN_RATE_LIMIT_WINDOW = 60  # 1 minute


def check_login_limit(ip_address: str) -> None:
    """Check if IP has exceeded login attempt rate limit."""
    if not login_limiter.is_allowed(
        ip_address, limit=LOGIN_RATE_LIMIT, window_seconds=LOGIN_RATE_LIMIT_WINDOW
    ):
        remaining = login_limiter.get_remaining(
            ip_address, LOGIN_RATE_LIMIT, LOGIN_RATE_LIMIT_WINDOW
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts ({LOGIN_RATE_LIMIT} per minute). Please try again later.",
            headers={"X-RateLimit-Remaining": str(remaining)},
        )


# Production enforcement uses Redis so limits are shared by all Uvicorn
# workers and Celery-adjacent API instances. The in-memory functions above
# remain useful for standalone development and focused unit tests.
_redis_client = None
_redis_retry_after = 0.0


def _enforce_local_limit(
    limiter: RateLimiter, identifier: str, limit: int, window_seconds: int, detail: str
) -> None:
    if not limiter.is_allowed(identifier, limit, window_seconds):
        remaining = limiter.get_remaining(identifier, limit, window_seconds)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"X-RateLimit-Remaining": str(remaining)},
        )


async def _enforce_distributed_limit(
    namespace: str,
    identifier: str,
    limit: int,
    window_seconds: int,
    fallback_limiter: RateLimiter,
    detail: str,
) -> None:
    """Atomically enforce a fixed-window quota, shared through Redis."""
    global _redis_client, _redis_retry_after

    if not settings.DISTRIBUTED_RATE_LIMITING:
        _enforce_local_limit(
            fallback_limiter, identifier, limit, window_seconds, detail
        )
        return

    # Avoid making every local-development request wait for a missing Redis
    # server. Production fails closed below instead of using this fallback.
    if settings.ENV != "production" and time.monotonic() < _redis_retry_after:
        _enforce_local_limit(
            fallback_limiter, identifier, limit, window_seconds, detail
        )
        return

    try:
        if _redis_client is None:
            import redis.asyncio as redis

            _redis_client = redis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )

        window = int(time.time() // window_seconds)
        key = f"coderag:rate-limit:{namespace}:{window}:{identifier}"
        count = await _redis_client.incr(key)
        if count == 1:
            await _redis_client.expire(key, window_seconds)

        remaining = max(0, limit - count)
        if count > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={"X-RateLimit-Remaining": str(remaining)},
            )
        return
    except HTTPException:
        raise
    except Exception as exc:
        # A public deployment already treats Redis as a readiness dependency.
        # Failing closed avoids an outage becoming an unbounded cost/abuse path.
        if settings.ENV == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiting is temporarily unavailable. Please try again shortly.",
            ) from exc

        # Local development and test runs intentionally work without Redis.
        _redis_client = None
        _redis_retry_after = time.monotonic() + 30
        _enforce_local_limit(
            fallback_limiter, identifier, limit, window_seconds, detail
        )


async def enforce_chat_limit(tenant_id: str) -> None:
    await _enforce_distributed_limit(
        "chat",
        tenant_id,
        CHAT_RATE_LIMIT,
        RATE_LIMIT_WINDOW,
        chat_limiter,
        f"Chat rate limit exceeded ({CHAT_RATE_LIMIT} requests/hour). Please try again later.",
    )


async def enforce_ingest_limit(tenant_id: str) -> None:
    await _enforce_distributed_limit(
        "ingest",
        tenant_id,
        INGEST_RATE_LIMIT,
        RATE_LIMIT_WINDOW,
        ingest_limiter,
        f"Ingestion rate limit exceeded ({INGEST_RATE_LIMIT} repos/hour). Please try again later.",
    )


async def enforce_login_limit(ip_address: str) -> None:
    await _enforce_distributed_limit(
        "login",
        ip_address,
        LOGIN_RATE_LIMIT,
        LOGIN_RATE_LIMIT_WINDOW,
        login_limiter,
        f"Too many login attempts ({LOGIN_RATE_LIMIT} per minute). Please try again later.",
    )
