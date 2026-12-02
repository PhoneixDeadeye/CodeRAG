from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest

from qdrant_client import QdrantClient, models

from app.core.database import GuestIdentity, Repository


async def test_expiry_removes_only_expired_guest_artifacts(db_session, tmp_path):
    from app.tasks.guest_cleanup import purge_expired_guests

    vectors = QdrantClient(":memory:")
    identities = []
    for days in (-1, 1):
        guest = GuestIdentity(
            id=str(uuid4()),
            expires_at=datetime.now(timezone.utc) + timedelta(days=days),
        )
        db_session.add(guest)
        await db_session.flush()
        rid = str(uuid4())
        root = tmp_path / "guests" / guest.id / "repos" / rid
        (root / "source").mkdir(parents=True)
        sparse = tmp_path / f"bm25_{rid}.json"
        sparse.write_text("fixture", encoding="utf-8")
        repo = Repository(
            id=rid,
            guest_id=guest.id,
            vector_collection_name=rid,
            local_path=str(root / "source"),
        )
        db_session.add(repo)
        vectors.create_collection(
            rid,
            vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE),
        )
        identities.append((guest.id, rid, root, sparse))
    await db_session.commit()
    assert await purge_expired_guests(db_session, tmp_path, vectors) == 1
    assert await purge_expired_guests(db_session, tmp_path, vectors) == 0
    for index, (gid, rid, root, sparse) in enumerate(identities):
        keep = index == 1
        assert (await db_session.get(GuestIdentity, gid) is not None) == keep
        assert (await db_session.get(Repository, rid) is not None) == keep
        assert (
            root.exists() == sparse.exists() == vectors.collection_exists(rid) == keep
        )


def test_checkout_size_checked_before_embedding(tmp_path):
    from app.services.ingest import check_guest_checkout

    with (tmp_path / "fixture.bin").open("wb") as file:
        file.truncate(64 * 1024 * 1024 + 1)
    with pytest.raises(ValueError, match="configured size or file-count limit"):
        check_guest_checkout(str(tmp_path))
