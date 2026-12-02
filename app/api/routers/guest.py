"""
Guest session management endpoints.

This module handles guest session data, including merging guest sessions
into authenticated user accounts when a user logs in.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from app.api.rate_limiter import enforce_login_limit
from app.services import guest_identity
from app.core.database import GuestIdentity
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db, User, Repository, ChatSession, ChatMessage
from app.services.auth import get_current_user
from pydantic import BaseModel, Field
from typing import List, Literal, Optional
from datetime import datetime, timezone
import logging
from sqlalchemy import select

router = APIRouter(prefix="/api/v1/guest", tags=["guest"])
logger = logging.getLogger("CodeRAG")


# -- Models --
class GuestMessage(BaseModel):
    """A message from a guest session to be merged."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16_000)
    timestamp: Optional[int] = None  # Unix timestamp from client


class GuestMergeRequest(BaseModel):
    """Request to merge guest session data into user account."""

    guest_session_id: str = Field(min_length=1, max_length=256)
    messages: List[GuestMessage] = Field(min_length=1, max_length=100)
    repo_id: Optional[str] = Field(default=None, max_length=128)


class GuestMergeResponse(BaseModel):
    """Response after merging guest data."""

    status: str
    session_id: str
    messages_imported: int


# -- Endpoints --
@router.post("/sessions", status_code=201)
async def start_guest(
    request: Request, response: Response, db: AsyncSession = Depends(get_db)
):
    await enforce_login_limit(f"guest-issue:{request.client.host}")
    response.headers["Cache-Control"] = "no-store"
    return await guest_identity.issue(db)


@router.post("/rotate")
async def rotate_guest(
    response: Response,
    guest: GuestIdentity | None = Depends(guest_identity.credential),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    return await guest_identity.rotate(db, guest)


@router.post("/merge", response_model=GuestMergeResponse)
async def merge_guest_session(
    request: GuestMergeRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Merge guest session data into authenticated user account.

    This endpoint is called when a guest user logs in and wants to
    preserve their current chat session. The guest messages are
    imported into a new server-side session.

    Only the current session is merged (per user requirements).
    """
    if request.repo_id:
        repo_result = await db.execute(
            select(Repository).where(
                Repository.id == request.repo_id,
                Repository.user_id == user.id,
            )
        )
        if repo_result.scalar_one_or_none() is None:
            # A foreign repository ID must not be attachable to a user's
            # session, even if the database happens to permit the FK.
            raise HTTPException(status_code=404, detail="Repository not found")

    # Create a new chat session for the merged data
    new_session = ChatSession(
        organization_id=user.organization_id,
        user_id=user.id,
        repo_id=request.repo_id,
        name=f"Imported from Guest - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
    )

    try:
        db.add(new_session)
        await db.flush()

        # Import messages
        messages_imported = 0
        for msg in request.messages:
            if msg.role not in ["user", "assistant"]:
                continue  # Skip invalid roles

            if not msg.content or not msg.content.strip():
                continue  # Skip empty messages

            chat_msg = ChatMessage(
                session_id=new_session.id, role=msg.role, content=msg.content.strip()
            )
            db.add(chat_msg)
            messages_imported += 1

        await db.commit()

        logger.info("Imported %d client-provided messages", messages_imported)

        return GuestMergeResponse(
            status="success",
            session_id=new_session.id,
            messages_imported=messages_imported,
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Failed to merge guest session: {e}")
        raise HTTPException(
            status_code=500, detail="Failed to merge session. Please try again."
        )


@router.get("/status")
async def guest_status():
    """
    Check guest mode status.

    This is a simple endpoint that confirms the API is accessible
    without authentication. Useful for frontend to verify guest mode.
    """
    return {
        "status": "guest_mode_available",
        "features": ["chat", "file_browse", "search", "repo_ingest"],
        "persistence": False,
        "message": "Log in to save your work and access history",
    }
