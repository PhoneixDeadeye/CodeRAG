"""GitHub OAuth Router — Login and Callback for GitHub authentication.

Enables users to connect their GitHub account for private repo access.
"""

import logging
import secrets
import json
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import (
    get_db,
    User,
    Organization,
    GitHubToken,
    RefreshToken,
    generate_uuid,
)
from app.core.encryption import encrypt_token
from app.services.auth import (
    create_access_token,
    create_refresh_token,
    get_current_user,
    get_refresh_token_claims,
    hash_refresh_token,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/auth/github", tags=["GitHub OAuth"])

_OAUTH_STATE_TTL_SECONDS = 10 * 60
_AUTH_CODE_TTL_SECONDS = 2 * 60

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"
GITHUB_EMAILS_URL = "https://api.github.com/user/emails"


async def _verified_primary_email(
    client: httpx.AsyncClient, access_token: str
) -> str | None:
    """Return only GitHub's verified primary email; profile email is not proof."""
    try:
        response = await client.get(
            GITHUB_EMAILS_URL,
            headers={
                "Authorization": f"token {access_token}",
                "Accept": "application/json",
            },
        )
    except httpx.RequestError as exc:
        logger.warning("GitHub email lookup failed: %s", type(exc).__name__)
        return None

    if response.status_code != 200:
        logger.warning("GitHub email lookup returned HTTP %s", response.status_code)
        return None

    try:
        emails = response.json()
    except ValueError:
        return None
    if not isinstance(emails, list):
        return None

    for entry in emails:
        if not isinstance(entry, dict):
            continue
        email = entry.get("email")
        if (
            entry.get("primary") is True
            and entry.get("verified") is True
            and isinstance(email, str)
            and email.strip()
        ):
            return email.strip().lower()
    return None


async def _store_one_time_value(
    prefix: str, value: str, payload: dict, ttl: int
) -> None:
    """Store OAuth state in Redis so callbacks work across API workers."""
    import redis.asyncio as redis

    client = redis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        stored = await client.set(
            f"coderag:{prefix}:{value}", json.dumps(payload), ex=ttl, nx=True
        )
        if not stored:
            raise HTTPException(status_code=503, detail="Unable to start OAuth flow")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("OAuth Redis store failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503, detail="OAuth service is temporarily unavailable"
        )
    finally:
        await client.aclose()


async def _consume_one_time_value(prefix: str, value: str) -> dict | None:
    """Atomically retrieve and delete an expiring OAuth value."""
    import redis.asyncio as redis

    client = redis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        payload = await client.getdel(f"coderag:{prefix}:{value}")
        return json.loads(payload) if payload else None
    except Exception as exc:
        logger.error("OAuth Redis consume failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503, detail="OAuth service is temporarily unavailable"
        )
    finally:
        await client.aclose()


def _authorization_url(state: str) -> str:
    params = {
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": settings.GITHUB_REDIRECT_URI,
        "scope": "repo read:user user:email",
        "state": state,
    }
    return f"{GITHUB_AUTHORIZE_URL}?{urlencode(params)}"


async def _start_oauth_flow(user_id: str | None) -> str:
    if not settings.GITHUB_CLIENT_ID:
        raise HTTPException(
            status_code=501,
            detail="GitHub OAuth is not configured. Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET.",
        )
    state = secrets.token_urlsafe(32)
    await _store_one_time_value(
        "oauth-state", state, {"user_id": user_id}, _OAUTH_STATE_TTL_SECONDS
    )
    return _authorization_url(state)


@router.get("/login")
async def github_login():
    """Start a GitHub sign-in flow for a new or logged-out user."""
    return RedirectResponse(url=await _start_oauth_flow(None))


@router.post("/connect")
async def connect_github(current_user: User = Depends(get_current_user)):
    """Start an authenticated GitHub-account linking flow."""
    return {"authorization_url": await _start_oauth_flow(current_user.id)}


@router.get("/callback")
async def github_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """Handle GitHub OAuth callback."""
    if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_CLIENT_SECRET:
        raise HTTPException(status_code=501, detail="GitHub OAuth is not configured.")

    # State is single-use, has a short Redis TTL, and works across workers.
    state_data = await _consume_one_time_value("oauth-state", state)
    if not state_data:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    # Exchange code for token
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            GITHUB_TOKEN_URL,
            data={
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET,
                "code": code,
                "redirect_uri": settings.GITHUB_REDIRECT_URI,
            },
            headers={"Accept": "application/json"},
        )

        if token_response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Failed to exchange code for GitHub access token",
            )

        token_data = token_response.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=502,
                detail=f"GitHub OAuth error: {token_data.get('error_description', 'Unknown error')}",
            )

        # Get GitHub user info
        user_response = await client.get(
            GITHUB_USER_URL,
            headers={
                "Authorization": f"token {access_token}",
                "Accept": "application/json",
            },
        )

        if user_response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Failed to fetch GitHub user info",
            )

        github_user = user_response.json()
        verified_email = await _verified_primary_email(client, access_token)

    raw_github_id = github_user.get("id")
    if not isinstance(raw_github_id, (str, int)) or not str(raw_github_id).isdigit():
        raise HTTPException(
            status_code=502, detail="GitHub returned an invalid user ID"
        )

    github_id = str(raw_github_id)
    github_username = github_user.get("login")
    avatar_url = github_user.get("avatar_url")
    # Never use the profile email as an identity claim. If GitHub has no
    # verified primary address, use a stable provider-scoped placeholder.
    email = verified_email or f"github-{github_id}@users.github.coderag"

    # Find or create user
    user_id = state_data.get("user_id")
    if user_id:
        # Link GitHub to existing user
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=400, detail="Account no longer exists")
        existing_github_user = await db.scalar(
            select(User).where(User.github_id == github_id)
        )
        if existing_github_user and existing_github_user.id != user.id:
            raise HTTPException(
                status_code=409, detail="GitHub account is already linked"
            )
        user.github_id = github_id
        user.avatar_url = avatar_url
    else:
        # Check if user exists by GitHub ID
        result = await db.execute(select(User).where(User.github_id == github_id))
        user = result.scalar_one_or_none()

        if not user:
            # A verified GitHub email still does not prove ownership of an
            # existing CodeRAG account. Require a signed-in user to link it.
            if verified_email:
                result = await db.execute(
                    select(User).where(User.email == verified_email)
                )
                if result.scalar_one_or_none():
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "A CodeRAG account already uses this verified email. "
                            "Sign in first, then connect GitHub from account settings."
                        ),
                    )

            # Create a new user whose identity is bound to the immutable GitHub
            # account ID. The provider-scoped placeholder avoids relying on an
            # unverified or mutable profile email.
            from passlib.context import CryptContext

            pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

            username = github_username or f"github-{github_id}"
            new_org = Organization(name=f"{username}'s Workspace")
            user = User(
                id=generate_uuid(),
                email=email,
                hashed_password=pwd_context.hash(secrets.token_urlsafe(32)),
                github_id=github_id,
                avatar_url=avatar_url,
                organization=new_org,
                organization_role="owner",
            )
            db.add(new_org)
            db.add(user)

    # Store only an encrypted GitHub token, replacing an older account token.
    github_token = await db.scalar(
        select(GitHubToken)
        .where(GitHubToken.user_id == user.id)
        .order_by(GitHubToken.created_at.desc())
        .limit(1)
    )
    if github_token:
        github_token.encrypted_access_token = encrypt_token(access_token)
        github_token.github_username = github_username
        github_token.scopes = token_data.get("scope", "")
    else:
        db.add(
            GitHubToken(
                id=generate_uuid(),
                user_id=user.id,
                encrypted_access_token=encrypt_token(access_token),
                github_username=github_username,
                scopes=token_data.get("scope", ""),
            )
        )
    await db.commit()

    # Generate a short-lived, single-use authorization code.
    # The frontend exchanges this code for a JWT via the /exchange endpoint.
    # This avoids placing sensitive JWTs directly in the browser URL bar.
    auth_code = secrets.token_urlsafe(48)
    await _store_one_time_value(
        "oauth-code", auth_code, {"user_id": user.id}, _AUTH_CODE_TTL_SECONDS
    )

    logger.info(f"GitHub OAuth completed for user {user.id} ({github_username})")

    frontend_url = settings.FRONTEND_URL.rstrip("/")
    return RedirectResponse(
        url=f"{frontend_url}/auth/callback?code={auth_code}&github=true"
    )


@router.post("/exchange")
async def exchange_code(
    code: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """Exchange a one-time authorization code for a JWT.

    This allows the OAuth callback to redirect with a short-lived code
    instead of placing the actual access token in the URL.
    """
    entry = await _consume_one_time_value("oauth-code", code)
    if not entry:
        raise HTTPException(
            status_code=400, detail="Invalid or expired authorization code"
        )

    user = await db.get(User, entry["user_id"])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is unavailable")

    access_token = create_access_token(data={"sub": user.email})
    refresh_token = create_refresh_token(data={"sub": user.email})
    claims = get_refresh_token_claims(refresh_token)
    if not claims or not claims.get("exp") or not claims.get("jti"):
        raise HTTPException(status_code=500, detail="Failed to issue session")
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            jti=str(claims["jti"]),
            expires_at=datetime.fromtimestamp(claims["exp"], tz=timezone.utc),
        )
    )
    await db.commit()
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.get("/status")
async def github_connection_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Check if the current user has a linked GitHub account."""
    result = await db.execute(
        select(GitHubToken)
        .where(GitHubToken.user_id == current_user.id)
        .order_by(GitHubToken.created_at.desc())
        .limit(1)
    )
    token = result.scalar_one_or_none()

    return {
        "connected": current_user.github_id is not None,
        "github_id": current_user.github_id,
        "github_username": token.github_username if token else None,
        "avatar_url": current_user.avatar_url,
    }


@router.delete("/disconnect")
async def disconnect_github(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Disconnect GitHub account from user."""
    current_user.github_id = None
    current_user.avatar_url = None

    # Remove stored tokens
    result = await db.execute(
        select(GitHubToken).where(GitHubToken.user_id == current_user.id)
    )
    tokens = result.scalars().all()
    for token in tokens:
        await db.delete(token)

    await db.commit()

    logger.info(f"GitHub disconnected for user {current_user.id}")
    return {"message": "GitHub account disconnected"}
