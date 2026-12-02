"""
Repository and File Tests
Tests for repository ingestion, file access, and search.
"""

import pytest
from fastapi.testclient import TestClient


async def _create_deletable_repo(db_session, tmp_path, *, status="ready"):
    from app.core.database import ChatMessage, ChatSession, Repository, User

    user_id = "test-user-id"
    repo_id = "repo-delete-test"
    root = tmp_path / "users" / user_id / "repos" / repo_id
    source = root / "source"
    source.mkdir(parents=True)
    (source / "main.py").write_text("print('private')\n", encoding="utf-8")
    (tmp_path / f"bm25_{repo_id}.json").write_text("{}", encoding="utf-8")

    user = User(id=user_id, email="delete@example.com", hashed_password="hashed")
    repo = Repository(
        id=repo_id,
        user_id=user_id,
        name="delete-test",
        url="https://github.com/example/delete-test",
        local_path=str(source),
        vector_collection_name=repo_id,
        status=status,
    )
    session = ChatSession(
        id="session-delete-test", user_id=user_id, repo_id=repo_id, name="private"
    )
    message = ChatMessage(
        id="message-delete-test",
        session_id=session.id,
        role="assistant",
        content="private source excerpt",
    )
    db_session.add_all([user, repo, session, message])
    await db_session.commit()
    return user_id, repo_id, root, tmp_path / f"bm25_{repo_id}.json"


@pytest.mark.asyncio
async def test_list_repos_empty(client: TestClient):
    """Test listing repos when none exist."""
    response = await client.get("/api/v1/repos")
    assert response.status_code == 200
    data = response.json()
    assert "repos" in data


@pytest.mark.asyncio
async def test_ingest_invalid_url(client: TestClient):
    """Test ingestion with non-GitHub URL fails."""
    response = await client.post(
        "/api/v1/ingest", json={"repo_url": "https://gitlab.com/user/repo"}
    )
    assert response.status_code == 422  # Validation error - only GitHub allowed


@pytest.mark.asyncio
async def test_ingest_invalid_format(client: TestClient):
    """Test ingestion with invalid URL format fails."""
    response = await client.post("/api/v1/ingest", json={"repo_url": "not-a-url"})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_files_no_repo(client: TestClient):
    """Test getting file tree when no repo exists returns 404 for authenticated user."""
    response = await client.get("/api/v1/files")
    # Authenticated user with no repos → 404
    # Guest with no ready repo → 200 with empty tree
    assert response.status_code in [200, 404]


@pytest.mark.asyncio
async def test_get_file_content_no_repo(client: TestClient):
    """Test getting file content when no repo exists."""
    response = await client.get("/api/v1/file/test.py")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_search_empty_query(client: TestClient):
    """Test search with empty query fails."""
    response = await client.post("/api/v1/search", json={"query": ""})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_search_query_too_long(client: TestClient):
    """Test search with very long query fails."""
    long_query = "x" * 1001  # Over 1000 char limit
    response = await client.post("/api/v1/search", json={"query": long_query})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_search_invalid_regex(client: TestClient):
    """Test search with invalid regex returns error."""
    response = await client.post(
        "/api/v1/search", json={"query": "[invalid(regex", "is_regex": True}
    )
    # Should return 400 for invalid regex or empty results if no repo
    assert response.status_code in [200, 400]


@pytest.mark.asyncio
async def test_symbols_no_repo(client: TestClient):
    """Test getting symbols when no repo exists."""
    response = await client.get("/api/v1/symbols")
    # Should return empty or 404
    assert response.status_code in [200, 404]
    if response.status_code == 200:
        data = response.json()
        assert "files" in data
        assert "symbols" in data


@pytest.mark.asyncio
async def test_analyze_dependencies_no_repo(client: TestClient):
    """Test dependency analysis when no repo exists."""
    response = await client.post(
        "/api/v1/analyze-dependencies", json={"file_path": "test.py"}
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_diff_no_repo(client: TestClient):
    """Test diff when no repo exists."""
    response = await client.post(
        "/api/v1/diff", json={"file1": "a.py", "file2": "b.py", "repo_id": "fake-id"}
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_config_endpoint(client: TestClient):
    """Test getting app configuration."""
    response = await client.get("/api/v1/config")
    assert response.status_code == 200
    data = response.json()
    assert "current_repo" in data
    assert "is_guest" in data


@pytest.mark.asyncio
async def test_delete_nonexistent_repo(client: TestClient):
    """Test deleting non-existent repo returns 404."""
    response = await client.delete("/api/v1/repos/nonexistent-id")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_repo_removes_all_owned_artifacts_and_transcripts(
    client, db_session, tmp_path, monkeypatch
):
    from qdrant_client import QdrantClient, models
    from sqlalchemy import select

    from app.core.config import settings
    from app.core.database import ChatMessage, ChatSession, Repository
    from app.services import rag_engine

    _, repo_id, root, sparse = await _create_deletable_repo(db_session, tmp_path)
    vectors = QdrantClient(":memory:")
    vectors.create_collection(
        repo_id,
        vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE),
    )
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(rag_engine, "get_qdrant_client", lambda: vectors)
    monkeypatch.setattr(rag_engine, "clear_qa_chain_cache", lambda _name: None)

    response = await client.delete(f"/api/v1/repos/{repo_id}")

    assert response.status_code == 200
    assert await db_session.get(Repository, repo_id) is None
    assert (
        await db_session.scalar(
            select(ChatSession).where(ChatSession.repo_id == repo_id)
        )
        is None
    )
    assert (
        await db_session.scalar(
            select(ChatMessage).where(ChatMessage.session_id == "session-delete-test")
        )
        is None
    )
    assert not root.exists()
    assert not sparse.exists()
    assert not vectors.collection_exists(repo_id)


@pytest.mark.asyncio
async def test_delete_repo_refuses_active_ingestion_without_side_effects(
    client, db_session, tmp_path, monkeypatch
):
    from app.core.config import settings
    from app.core.database import Repository

    _, repo_id, root, sparse = await _create_deletable_repo(
        db_session, tmp_path, status="indexing"
    )
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))

    response = await client.delete(f"/api/v1/repos/{repo_id}")

    assert response.status_code == 409
    assert (await db_session.get(Repository, repo_id)).status == "indexing"
    assert root.exists()
    assert sparse.exists()


@pytest.mark.asyncio
async def test_delete_repo_records_partial_cleanup_for_safe_retry(
    client, db_session, tmp_path, monkeypatch
):
    from qdrant_client import QdrantClient, models

    from app.core.config import settings
    from app.core.database import Repository
    from app.services import rag_engine

    _, repo_id, root, sparse = await _create_deletable_repo(db_session, tmp_path)
    vectors = QdrantClient(":memory:")
    vectors.create_collection(
        repo_id,
        vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE),
    )
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(rag_engine, "get_qdrant_client", lambda: vectors)
    monkeypatch.setattr(rag_engine, "clear_qa_chain_cache", lambda _name: None)

    def fail_delete(_collection):
        raise ConnectionError("vector store unavailable")

    monkeypatch.setattr(vectors, "delete_collection", fail_delete)
    response = await client.delete(f"/api/v1/repos/{repo_id}")

    assert response.status_code == 503
    assert (await db_session.get(Repository, repo_id)).status == "delete_failed"
    assert root.exists()
    assert sparse.exists()
    assert vectors.collection_exists(repo_id)
