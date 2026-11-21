"""User feedback endpoint."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
from typing import Optional
from app.core.database import get_db, User, Feedback
from app.services.auth import get_optional_user
import logging

router = APIRouter(prefix="/api/v1", tags=["feedback"])
logger = logging.getLogger("CodeRAG")


class FeedbackRequest(BaseModel):
    """Bounded feedback payload suitable for direct public submission."""

    question: str = Field(min_length=1, max_length=16_000)
    answer: str = Field(min_length=1, max_length=32_000)
    rating: int = Field(ge=1, le=5)
    comment: Optional[str] = Field(default=None, max_length=4_000)


@router.post("/feedback")
async def submit_feedback(
    feedback: FeedbackRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    """Submit user feedback for a chat response.

    Works for both authenticated users and guests.
    Guest feedback is stored without user association.
    """
    new_feedback = Feedback(
        organization_id=user.organization_id if user else None,
        user_id=user.id if user else None,
        question=feedback.question,
        answer=feedback.answer,
        rating=feedback.rating,
        comment=feedback.comment,
    )
    try:
        db.add(new_feedback)
        await db.commit()
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=500, detail="Failed to save feedback. Please try again."
        )
    return {"status": "success"}
