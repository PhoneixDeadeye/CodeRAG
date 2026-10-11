from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.database import User, Repository


async def resolve_chat_repo(
    db: AsyncSession,
    user: Optional[User],
    guest_session_id: Optional[str],
    repo_id: Optional[str],
) -> Optional[Repository]:
    """
    Resolve the repository to use for a chat session.

    A repository is only accessible to its authenticated owner or the guest
    session that created it. There is deliberately no public/demo fallback:
    repositories can contain private source code and secrets.
    """
    # 1. Explicit Repo ID
    if repo_id:
        if user:
            # User must own the repo
            result = await db.execute(
                select(Repository).filter(
                    Repository.id == repo_id, Repository.user_id == user.id
                )
            )
            repo = result.scalars().first()
            if repo:
                return repo

        elif guest_session_id:
            result = await db.execute(
                select(Repository).filter(
                    Repository.id == repo_id, Repository.user_id == guest_session_id
                )
            )
            repo = result.scalars().first()
            if repo:
                return repo

    # 2. Auto-select User's Latest Repo
    if user:
        result = await db.execute(
            select(Repository)
            .filter(Repository.user_id == user.id, Repository.status == "ready")
            .order_by(Repository.updated_at.desc())
        )
        repo = result.scalars().first()
        if repo:
            return repo

    # 3. Auto-select Guest's Latest Repo
    if guest_session_id:
        result = await db.execute(
            select(Repository)
            .filter(
                Repository.user_id == guest_session_id, Repository.status == "ready"
            )
            .order_by(Repository.updated_at.desc())
        )
        repo = result.scalars().first()
        if repo:
            return repo

    return None
