"""Role-Based Access Control (RBAC) for CodeRAG.

Provides a FastAPI dependency that enforces role-based permissions on endpoints.
Roles: owner > admin > member > viewer > guest
"""

import logging

from fastapi import Depends, HTTPException, status

from app.core.database import User
from app.services.auth import get_current_user

logger = logging.getLogger(__name__)

# Organization roles are stored in lowercase. Keep this list and all checks
# canonical so a typo or legacy casing cannot accidentally grant access.
ROLE_HIERARCHY = {
    "guest": 0,
    "viewer": 1,
    "member": 2,
    "admin": 3,
    "owner": 4,
}


def get_role_level(role: str) -> int:
    """Get numeric level for a role. Unknown roles get -1."""
    return ROLE_HIERARCHY.get((role or "").lower(), -1)


def require_role(*allowed_roles: str):
    """FastAPI dependency that checks if the current user has one of the allowed roles.

    Usage:
        @router.get("/admin/users", dependencies=[Depends(require_role("admin", "owner"))])
        async def list_users(): ...

    Or as a parameter dependency:
        async def endpoint(user: User = Depends(require_role("admin"))):
            ...
    """
    normalized_allowed_roles = {role.lower() for role in allowed_roles}
    if not normalized_allowed_roles.issubset(ROLE_HIERARCHY):
        raise ValueError(f"Unknown role requested: {allowed_roles}")

    async def _check_role(
        current_user: User = Depends(get_current_user),
    ) -> User:
        user_role = (
            getattr(current_user, "organization_role", "member") or "member"
        ).lower()

        if user_role not in normalized_allowed_roles:
            logger.warning(
                f"RBAC denied: user={current_user.id} role={user_role} "
                f"required={allowed_roles}"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "insufficient_permissions",
                    "message": f"This action requires one of: {', '.join(allowed_roles)}",
                    "your_role": user_role,
                },
            )

        return current_user

    return _check_role


def require_admin():
    """Shortcut dependency for admin-only endpoints."""
    return require_role("admin", "owner")


def require_member():
    """Shortcut dependency for member+ endpoints."""
    return require_role("member", "admin", "owner")


def require_viewer():
    """Shortcut dependency for viewer+ endpoints (read-only access)."""
    return require_role("viewer", "member", "admin", "owner")
