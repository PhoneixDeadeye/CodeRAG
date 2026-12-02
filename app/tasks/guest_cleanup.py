"""Remove expired guest artifacts, retaining the SQL record until deletion succeeds."""

import asyncio
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import (
    AsyncSessionLocal,
    ChatMessage,
    ChatSession,
    GuestIdentity,
    Repository,
    async_engine,
)
from app.services import rag_engine
from app.tasks import celery_app


async def purge_expired_guests(db: AsyncSession, data_dir: Path, vectors) -> int:
    # Generation zero is migration quarantine and must be reviewed manually.
    guests = (
        await db.scalars(
            select(GuestIdentity)
            .where(
                GuestIdentity.expires_at <= datetime.now(timezone.utc),
                GuestIdentity.generation > 0,
            )
            .order_by(GuestIdentity.expires_at)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
    ).all()
    root = data_dir.resolve()
    for guest in guests:
        guest_id = str(UUID(guest.id))
        guest_dir = root / "guests" / guest_id
        if guest_dir.resolve() != guest_dir:
            raise ValueError("Guest storage contains a redirected directory")
        repos = (
            await db.scalars(select(Repository).where(Repository.guest_id == guest.id))
        ).all()
        for repo in repos:
            rid = str(UUID(repo.id))
            if repo.vector_collection_name != rid:
                raise ValueError("Unexpected collection name for guest repository")
            if vectors.collection_exists(rid):
                vectors.delete_collection(rid)
            (root / f"bm25_{rid}.json").unlink(missing_ok=True)
            rag_engine.clear_qa_chain_cache(rid)
            sessions = select(ChatSession.id).where(
                ChatSession.repo_id == rid, ChatSession.user_id.is_(None)
            )
            await db.execute(
                delete(ChatMessage).where(ChatMessage.session_id.in_(sessions))
            )
            await db.execute(delete(ChatSession).where(ChatSession.id.in_(sessions)))
            await db.execute(
                delete(Repository).where(
                    Repository.id == rid, Repository.guest_id == guest_id
                )
            )
        if guest_dir.is_dir():
            shutil.rmtree(guest_dir)
        await db.delete(guest)
    await db.commit()
    return len(guests)


@celery_app.task(name="app.tasks.guest_cleanup.cleanup_expired")
def cleanup_expired():
    async def run():
        try:
            async with AsyncSessionLocal() as db:
                return await purge_expired_guests(
                    db, Path(settings.DATA_DIR), rag_engine.get_qdrant_client()
                )
        finally:
            await async_engine.dispose()

    return asyncio.run(run())
