"""The repository row retains ingestion work when Redis is unavailable."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.core.database import GuestIdentity, Repository, recover_stale_repositories
from app.tasks.ingest_task import (
    claim_repository_for_ingestion,
    dispatch_pending_repositories,
)


async def _pending_repo(
    db_session, *, status="pending", updated_at=None, created_at=None
):
    guest = GuestIdentity(
        id=str(uuid4()),
        generation=1,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    repo = Repository(
        id=str(uuid4()),
        guest_id=guest.id,
        name="dispatch-test",
        url="https://github.com/example/dispatch-test",
        local_path="/tmp/dispatch-test/source",
        vector_collection_name=None,
        status=status,
        updated_at=updated_at or datetime.now(timezone.utc),
        created_at=created_at or datetime.now(timezone.utc),
    )
    db_session.add_all([guest, repo])
    await db_session.commit()
    return repo


@pytest.mark.asyncio
async def test_pending_ingestion_is_queued_once(db_session):
    repo = await _pending_repo(db_session)
    published = []

    def enqueue(repo_id, url, local_path, force_reindex):
        published.append((repo_id, url, local_path, force_reindex))

    assert await dispatch_pending_repositories(db_session, enqueue) == 1
    assert await db_session.get(Repository, repo.id)
    assert (await db_session.get(Repository, repo.id)).status == "queued"
    assert await dispatch_pending_repositories(db_session, enqueue) == 0
    assert len(published) == 1


@pytest.mark.asyncio
async def test_broker_failure_keeps_pending_row_for_retry(db_session):
    repo = await _pending_repo(db_session)

    def unavailable(*_args):
        raise ConnectionError("broker unavailable")

    assert await dispatch_pending_repositories(db_session, unavailable) == 0
    assert (await db_session.get(Repository, repo.id)).status == "pending"

    published = []
    assert (
        await dispatch_pending_repositories(
            db_session, lambda *args: published.append(args)
        )
        == 1
    )
    assert len(published) == 1


@pytest.mark.asyncio
async def test_stale_queue_claim_is_recovered_and_republished(db_session):
    now = datetime.now(timezone.utc)
    repo = await _pending_repo(
        db_session, status="queued", updated_at=now - timedelta(minutes=6)
    )
    published = []

    count = await dispatch_pending_repositories(
        db_session, lambda *args: published.append(args), now=now
    )

    assert count == 1
    assert len(published) == 1
    assert (await db_session.get(Repository, repo.id)).status == "queued"


@pytest.mark.asyncio
async def test_duplicate_delivery_cannot_claim_an_active_repository(db_session):
    repo = await _pending_repo(db_session, status="queued")

    assert await claim_repository_for_ingestion(db_session, repo.id)
    assert not await claim_repository_for_ingestion(db_session, repo.id)
    await db_session.refresh(repo)
    assert repo.status == "cloning"


@pytest.mark.asyncio
async def test_stale_worker_loss_is_retried_once_then_failed(db_session):
    now = datetime.now(timezone.utc)
    retryable = await _pending_repo(
        db_session,
        status="indexing",
        updated_at=now - timedelta(days=1, minutes=1),
        created_at=now - timedelta(days=1, hours=1),
    )
    exhausted = await _pending_repo(
        db_session,
        status="cloning",
        updated_at=now - timedelta(days=2, minutes=1),
        created_at=now - timedelta(days=3),
    )

    assert await recover_stale_repositories(db_session, now=now) == (1, 1)
    await db_session.refresh(retryable)
    await db_session.refresh(exhausted)
    assert retryable.status == "pending"
    assert exhausted.status == "failed"
