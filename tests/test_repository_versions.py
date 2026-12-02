import json
from unittest.mock import Mock

import pytest

from app.api.routers import repos
from app.core.database import Repository, User


async def _owned_repository(db_session, *, status, local_path=None):
    user = User(
        id="test-user-id", email="versions@example.com", hashed_password="fixture"
    )
    repository = Repository(
        id="version-repo",
        user_id=user.id,
        name="version-repo",
        url="https://github.com/example/repo",
        local_path=local_path or "C:/data/users/test-user-id/repos/version-repo/source",
        vector_collection_name="version-repo",
        source_revision="a" * 40,
        status=status,
    )
    db_session.add_all([user, repository])
    await db_session.commit()
    return repository


@pytest.mark.asyncio
async def test_archive_preserves_the_index_and_source_for_later_restore(
    client, db_session
):
    repository = await _owned_repository(db_session, status="ready")

    response = await client.post(f"/api/v1/repos/{repository.id}/archive")

    assert response.status_code == 200
    await db_session.refresh(repository)
    assert repository.status == "archived"
    assert repository.source_revision == "a" * 40
    assert repository.vector_collection_name == "version-repo"


@pytest.mark.asyncio
async def test_restore_requires_a_complete_vector_index_and_source_tree(
    client, db_session, monkeypatch, tmp_path
):
    monkeypatch.setattr(repos.settings, "DATA_DIR", str(tmp_path))
    repo_dir = tmp_path / "users" / "test-user-id" / "repos" / "version-repo"
    source_dir = repo_dir / "source"
    source_dir.mkdir(parents=True)
    (repo_dir / "stats.json").write_text(
        json.dumps({"chunk_count": 4}), encoding="utf-8"
    )
    repository = await _owned_repository(
        db_session, status="archived", local_path=str(source_dir)
    )

    qdrant = Mock()
    qdrant.collection_exists.return_value = True
    qdrant.count.return_value.count = 4
    monkeypatch.setattr(repos.rag_engine, "get_qdrant_client", lambda: qdrant)

    response = await client.post(f"/api/v1/repos/{repository.id}/restore")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    await db_session.refresh(repository)
    assert repository.status == "ready"
    qdrant.count.assert_called_once_with("version-repo", exact=True)


@pytest.mark.asyncio
async def test_restore_keeps_an_incomplete_index_archived(
    client, db_session, monkeypatch, tmp_path
):
    monkeypatch.setattr(repos.settings, "DATA_DIR", str(tmp_path))
    repo_dir = tmp_path / "users" / "test-user-id" / "repos" / "version-repo"
    source_dir = repo_dir / "source"
    source_dir.mkdir(parents=True)
    (repo_dir / "stats.json").write_text(
        json.dumps({"chunk_count": 4}), encoding="utf-8"
    )
    repository = await _owned_repository(
        db_session, status="archived", local_path=str(source_dir)
    )

    qdrant = Mock()
    qdrant.collection_exists.return_value = True
    qdrant.count.return_value.count = 2
    monkeypatch.setattr(repos.rag_engine, "get_qdrant_client", lambda: qdrant)

    response = await client.post(f"/api/v1/repos/{repository.id}/restore")

    assert response.status_code == 409
    await db_session.refresh(repository)
    assert repository.status == "archived"
