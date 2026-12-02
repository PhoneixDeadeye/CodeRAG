import time
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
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


class TokenBudgetLimiter:
    """Atomic daily tenant and global reservations for provider token estimates."""

    def __init__(self):
        self.used: Dict[tuple[str, str, str], int] = defaultdict(int)

    def reserve(
        self,
        day: str,
        category: str,
        principal_id: str,
        amount: int,
        tenant_limit: int,
        global_limit: int,
    ) -> tuple[bool, int]:
        principal_key = (day, category, principal_id)
        global_key = (day, category, "global")
        tenant_used = self.used[principal_key]
        global_used = self.used[global_key]
        if tenant_used + amount > tenant_limit or global_used + amount > global_limit:
            return False, min(tenant_limit - tenant_used, global_limit - global_used)
        self.used[principal_key] += amount
        self.used[global_key] += amount
        return True, min(
            tenant_limit - self.used[principal_key],
            global_limit - self.used[global_key],
        )

    def clear(self) -> None:
        self.used.clear()


# Global instances
chat_limiter = RateLimiter()
ingest_limiter = RateLimiter()
provider_token_budget = TokenBudgetLimiter()
MAX_RETRIEVED_CONTEXT_BYTES = 10 * 2_000
CHAT_PROMPT_OVERHEAD_BYTES = 8_192


def estimate_chat_token_reservation(
    query: str, history_contents: List[str], repository_count: int = 1
) -> int:
    """Conservatively bound query embedding plus worst-case chat prompt/retries."""
    query_bytes = len(query.encode("utf-8"))
    history_bytes = sum(len(content.encode("utf-8")) for content in history_contents)
    output_tokens = settings.MAX_CHAT_OUTPUT_TOKENS
    # ConversationalRetrievalChain can call the model once to condense history
    # and once to answer. Context is bounded by ten 2,000-character chunks.
    prompt_bytes = (
        2 * (query_bytes + history_bytes + CHAT_PROMPT_OVERHEAD_BYTES)
        + MAX_RETRIEVED_CONTEXT_BYTES
        + 2 * output_tokens
    )
    per_repo_reservation = prompt_bytes + query_bytes
    return (
        max(1, repository_count) * per_repo_reservation * settings.MAX_PROVIDER_ATTEMPTS
    )


# Configuration from environment
CHAT_RATE_LIMIT = int(os.getenv("CHAT_RATE_LIMIT", "10"))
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
        # Keep INCR and first-request expiry in one Redis script. Two separate
        # commands can leave an immortal key if the process dies between them.
        count = await _redis_client.eval(
            "local count = redis.call('INCR', KEYS[1]); "
            "if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]); end; "
            "return count",
            1,
            key,
            window_seconds,
        )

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


async def reserve_provider_tokens(
    principal_id: str, category: str, estimated_tokens: int
) -> None:
    """Reserve conservative token units under both tenant and global daily caps.

    Reservations are intentionally not refunded when a provider attempt fails:
    retries may already have consumed tokens, and an overestimate is safer than
    allowing an unmetered retry path. This is a token ceiling, not a dollar meter.
    """
    global _redis_client, _redis_retry_after

    if estimated_tokens <= 0:
        return
    limits = {
        "chat": (
            settings.TENANT_DAILY_CHAT_TOKENS,
            settings.GLOBAL_DAILY_CHAT_TOKENS,
        ),
        "embedding": (
            settings.TENANT_DAILY_EMBEDDING_TOKENS,
            settings.GLOBAL_DAILY_EMBEDDING_TOKENS,
        ),
    }
    if category not in limits:
        raise ValueError("Unsupported provider budget category")
    tenant_limit, global_limit = limits[category]
    now = datetime.now(timezone.utc)
    day = now.strftime("%Y%m%d")
    reset_at = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    reset_after = max(1, int((reset_at - now).total_seconds()))
    detail = f"Daily {category} token budget is exhausted. Try again after the UTC day resets."

    if not settings.DISTRIBUTED_RATE_LIMITING or (
        settings.ENV != "production" and time.monotonic() < _redis_retry_after
    ):
        allowed, remaining = provider_token_budget.reserve(
            day,
            category,
            principal_id,
            estimated_tokens,
            tenant_limit,
            global_limit,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={
                    "Retry-After": str(reset_after),
                    "X-RateLimit-Remaining": str(max(0, remaining)),
                },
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

        principal_digest = sha256(principal_id.encode("utf-8")).hexdigest()
        hash_tag = f"{{{category}:{day}}}"
        tenant_key = f"coderag:token-budget:{hash_tag}:tenant:{principal_digest}"
        global_key = f"coderag:token-budget:{hash_tag}:global"
        result = await _redis_client.eval(
            "local requested = tonumber(ARGV[1]); "
            "local tenant_limit = tonumber(ARGV[2]); "
            "local global_limit = tonumber(ARGV[3]); "
            "local ttl = tonumber(ARGV[4]); "
            "local tenant_used = tonumber(redis.call('GET', KEYS[1]) or '0'); "
            "local global_used = tonumber(redis.call('GET', KEYS[2]) or '0'); "
            "if tenant_used + requested > tenant_limit or "
            "global_used + requested > global_limit then "
            "return {0, math.min(tenant_limit - tenant_used, "
            "global_limit - global_used)}; end; "
            "tenant_used = redis.call('INCRBY', KEYS[1], requested); "
            "global_used = redis.call('INCRBY', KEYS[2], requested); "
            "if tenant_used == requested then redis.call('EXPIRE', KEYS[1], ttl); end; "
            "if global_used == requested then redis.call('EXPIRE', KEYS[2], ttl); end; "
            "return {1, math.min(tenant_limit - tenant_used, "
            "global_limit - global_used)}",
            2,
            tenant_key,
            global_key,
            estimated_tokens,
            tenant_limit,
            global_limit,
            reset_after + 60,
        )
        allowed, remaining = int(result[0]), int(result[1])
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={
                    "Retry-After": str(reset_after),
                    "X-RateLimit-Remaining": str(max(0, remaining)),
                },
            )
    except HTTPException:
        raise
    except Exception as exc:
        if settings.ENV == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Provider budget service is temporarily unavailable.",
            ) from exc
        _redis_client = None
        _redis_retry_after = time.monotonic() + 30
        allowed, remaining = provider_token_budget.reserve(
            day,
            category,
            principal_id,
            estimated_tokens,
            tenant_limit,
            global_limit,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={
                    "Retry-After": str(reset_after),
                    "X-RateLimit-Remaining": str(max(0, remaining)),
                },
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
