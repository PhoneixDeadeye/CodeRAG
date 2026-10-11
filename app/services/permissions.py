"""Compatibility helpers for API-key storage and role enforcement."""

import hashlib
from typing import Iterable

from app.services.rbac import require_role as require_organization_role


def hash_api_key(token: str) -> str:
    """Return the stable lookup digest for an API key without persisting it."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def require_role(roles: Iterable[str]):
    """Return the canonical organization-role dependency for legacy callers."""
    return require_organization_role(*roles)
