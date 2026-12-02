"""Celery task for repository ingestion."""

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.tasks import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="app.tasks.ingest_task.ingest_repository_task",
    max_retries=settings.MAX_INGESTION_TASK_RETRIES,
    default_retry_delay=60,
    acks_late=True,
)
def ingest_repository_task(
    self,
    repo_id: str,
    url: str,
    local_path: str,
    force_reindex: bool = False,
):
    """Ingest repository and index chunks in Qdrant."""
    import asyncio

    try:
        self.update_state(
            state="PROGRESS",
            meta={
                "step": "cloning",
                "progress": 10,
                "message": "Cloning repository...",
            },
        )

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            result = loop.run_until_complete(
                _run_ingestion(
                    repo_id=repo_id,
                    url=url,
                    local_path=local_path,
                    force_reindex=force_reindex,
                    task=self,
                )
            )
            return result
        finally:
            from app.core.database import async_engine

            loop.run_until_complete(async_engine.dispose())
            loop.close()

    except Exception as exc:
        logger.error(f"Ingestion task failed for repo {repo_id}: {exc}", exc_info=True)
        from app.services.ingest import IngestionRejectedError

        if isinstance(exc, IngestionRejectedError):
            raise
        # Celery owns the terminal FAILURE record. Storing an arbitrary progress
        # dictionary as FAILURE makes its JSON result backend unable to deserialize
        # the exception when the task is retried.
        raise self.retry(exc=exc)


async def _run_ingestion(
    repo_id: str,
    url: str,
    local_path: str,
    force_reindex: bool,
    task,
):
    from sqlalchemy import select, update
    from app.core.database import AsyncSessionLocal, GuestIdentity, Repository

    async with AsyncSessionLocal() as guard:
        repo = await guard.get(Repository, repo_id)
        if repo is None:
            return {"repo_id": repo_id, "status": "removed"}
        # A repository row is also the durable outbox record. Claim it once so
        # duplicate broker deliveries cannot run two indexers concurrently.
        if not await claim_repository_for_ingestion(guard, repo_id):
            await guard.refresh(repo)
            return {"repo_id": repo_id, "status": repo.status}

        # Recheck after committing the claim. If expiration cleanup won the
        # race, no checkout or vector artifact is recreated. Otherwise retain
        # the shared principal lock through the index write.
        repo = await guard.get(Repository, repo_id)
        if repo is None:
            return {"repo_id": repo_id, "status": "removed"}
        if repo.guest_id:
            guest = await guard.scalar(
                select(GuestIdentity)
                .where(
                    GuestIdentity.id == repo.guest_id,
                    GuestIdentity.expires_at > datetime.now(timezone.utc),
                )
                .with_for_update(read=True)
            )
            if guest is None:
                await guard.execute(
                    update(Repository)
                    .where(Repository.id == repo_id)
                    .values(status="failed", updated_at=datetime.now(timezone.utc))
                )
                await guard.commit()
                return {"repo_id": repo_id, "status": "expired"}
        return await _index_repository(
            repo_id,
            repo.url,
            repo.local_path,
            force_reindex,
            task,
            bool(repo.guest_id),
            repo.source_revision,
        )


async def claim_repository_for_ingestion(db, repo_id: str, *, now=None) -> bool:
    """Atomically ensure only one broker delivery starts this repository job."""
    from sqlalchemy import update
    from app.core.database import Repository

    result = await db.execute(
        update(Repository)
        .where(
            Repository.id == repo_id,
            Repository.status.in_(["pending", "queued"]),
        )
        .values(
            status="cloning",
            updated_at=now or datetime.now(timezone.utc),
        )
    )
    await db.commit()
    return result.rowcount == 1


async def _index_repository(
    repo_id, url, local_path, force_reindex, task, is_guest, expected_revision=None
):
    """Run the actual ingestion pipeline."""
    from app.services.ingest import get_latest_commit_hash, load_and_index_repo
    from app.services.rag_engine import create_vector_db
    from app.core.database import AsyncSessionLocal, Repository
    from sqlalchemy import update

    try:
        task.update_state(
            state="PROGRESS",
            meta={
                "step": "cloning",
                "progress": 20,
                "message": "Cloning repository...",
            },
        )

        task.update_state(
            state="PROGRESS",
            meta={
                "step": "chunking",
                "progress": 50,
                "message": "Parsing and chunking code...",
            },
        )

        async with AsyncSessionLocal() as session:
            await session.execute(
                update(Repository)
                .where(Repository.id == repo_id)
                .values(status="indexing", updated_at=datetime.now(timezone.utc))
            )
            await session.commit()

        cache_path = os.path.join(os.path.dirname(local_path), "cache.json")
        stats_path = os.path.join(os.path.dirname(local_path), "stats.json")
        os.makedirs(os.path.dirname(local_path), exist_ok=True)

        texts = load_and_index_repo(
            url,
            local_path,
            cache_path,
            force_reindex,
            guest=is_guest,
            expected_revision=expected_revision,
        )
        if not texts:
            from app.services.ingest import IngestionRejectedError

            raise IngestionRejectedError("No code chunks extracted from repository")

        from app.services.ingest import IngestionRejectedError

        estimated_embedding_tokens = sum(
            len(document.page_content.encode("utf-8")) for document in texts
        )
        if estimated_embedding_tokens > settings.MAX_REPO_EMBEDDING_TOKENS:
            raise IngestionRejectedError(
                "Repository exceeds the per-repository embedding-token limit"
            )

        source_revision = None
        if not url.startswith("upload://"):
            source_revision = get_latest_commit_hash(local_path)
            if not source_revision:
                raise IngestionRejectedError(
                    "Could not determine the indexed repository revision"
                )
            if expected_revision and source_revision != expected_revision:
                raise IngestionRejectedError(
                    "Repository checkout changed while its index was being retried"
                )
            for document in texts:
                document.metadata["source_revision"] = source_revision

        # Persist the pin before the expensive vector write. If a worker exits
        # and Celery retries, the checkout must remain on the same commit.
        async with AsyncSessionLocal() as session:
            await session.execute(
                update(Repository)
                .where(Repository.id == repo_id)
                .values(
                    source_revision=source_revision,
                    updated_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

        # Create vector DB
        task.update_state(
            state="PROGRESS",
            meta={
                "step": "embedding",
                "progress": 70,
                "message": f"Generating embeddings for {len(texts)} chunks...",
            },
        )

        if create_vector_db(texts, repo_id) != len(texts):
            raise ValueError("Dense indexing was incomplete.")

        with open(stats_path, "w", encoding="utf-8") as stats_file:
            json.dump({"chunk_count": len(texts)}, stats_file)

        # Mark as ready
        async with AsyncSessionLocal() as session:
            await session.execute(
                update(Repository)
                .where(Repository.id == repo_id)
                .values(
                    status="ready",
                    vector_collection_name=repo_id,
                    source_revision=source_revision,
                    updated_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

        task.update_state(
            state="PROGRESS",
            meta={
                "step": "complete",
                "progress": 100,
                "message": "Ingestion complete!",
            },
        )

        return {
            "repo_id": repo_id,
            "status": "ready",
            "chunks": len(texts),
            "collection": repo_id,
        }

    except Exception as exc:
        # Allow Celery's retry and the durable dispatcher to retry transient
        # failures. Exhausted tasks remain visibly failed for an operator/user.
        from app.services.ingest import IngestionRejectedError

        retries = getattr(getattr(task, "request", None), "retries", 0)
        max_retries = getattr(task, "max_retries", 3)
        next_status = (
            "failed"
            if isinstance(exc, IngestionRejectedError) or retries >= max_retries
            else "pending"
        )
        async with AsyncSessionLocal() as session:
            await session.execute(
                update(Repository)
                .where(Repository.id == repo_id)
                .values(status=next_status, updated_at=datetime.now(timezone.utc))
            )
            await session.commit()
        raise


async def dispatch_pending_repositories(db, enqueue, *, now=None, limit=100) -> int:
    """Publish pending repository rows, which remain durable if Redis is down."""
    from sqlalchemy import select, update
    from app.core.database import Repository

    now = now or datetime.now(timezone.utc)
    stale_before = now - timedelta(minutes=5)
    await db.execute(
        update(Repository)
        .where(
            Repository.status == "queued",
            Repository.updated_at < stale_before,
        )
        .values(status="pending", updated_at=now)
    )
    await db.commit()

    rows = (
        await db.scalars(
            select(Repository)
            .where(Repository.status == "pending")
            .order_by(Repository.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    ).all()
    pending = [(row.id, row.url, row.local_path) for row in rows]
    for row in rows:
        row.status = "queued"
        row.updated_at = now
    await db.commit()

    dispatched = 0
    for repo_id, url, local_path in pending:
        try:
            enqueue(repo_id, url, local_path, False)
            dispatched += 1
        except Exception as exc:
            logger.warning(
                "Ingestion dispatch deferred for repository %s (%s)",
                repo_id,
                type(exc).__name__,
            )
            await db.execute(
                update(Repository)
                .where(
                    Repository.id == repo_id,
                    Repository.status == "queued",
                    Repository.updated_at == now,
                )
                .values(status="pending", updated_at=now)
            )
            await db.commit()
    return dispatched


@celery_app.task(name="app.tasks.ingest_task.dispatch_pending_repositories_task")
def dispatch_pending_repositories_task():
    """Retry durable repository dispatches while the broker is available."""
    import asyncio

    from app.core.database import AsyncSessionLocal, async_engine

    async def run():
        try:
            async with AsyncSessionLocal() as session:
                return await dispatch_pending_repositories(
                    session,
                    lambda repo_id,
                    url,
                    path,
                    force_reindex: ingest_repository_task.delay(
                        repo_id=repo_id,
                        url=url,
                        local_path=path,
                        force_reindex=force_reindex,
                    ),
                )
        finally:
            await async_engine.dispose()

    return asyncio.run(run())


@celery_app.task(name="app.tasks.ingest_task.cleanup_stale_repos_task")
def cleanup_stale_repos_task():
    """Periodic task to clean up stale repositories."""
    import asyncio
    from app.core.database import async_engine, recover_stale_repos_async

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(recover_stale_repos_async())
        logger.info("Stale repos cleanup completed.")
        return {"status": "ok"}
    finally:
        loop.run_until_complete(async_engine.dispose())
        loop.close()
