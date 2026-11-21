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
    if user:
        owner = Repository.user_id == user.id
    elif guest_session_id:
        owner = Repository.guest_id == guest_session_id
    else:
        return None

    query = select(Repository).where(owner)
    if repo_id:
        query = query.where(Repository.id == repo_id)
    else:
        query = query.where(Repository.status == "ready").order_by(
            Repository.updated_at.desc()
        )
    return await db.scalar(query.limit(1))
