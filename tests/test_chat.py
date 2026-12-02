"""
Chat Tests
Tests for chat functionality and session management.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from langchain_core.documents import Document
from unittest.mock import AsyncMock, MagicMock

from app.core.config import settings
from app.api.main import app
from app.api.routers import chat
from app.core.database import ChatMessage, Repository, User
from app.services.auth import get_optional_user


@pytest.mark.asyncio
async def test_chat_requires_repo(client: TestClient):
    """Test that chat without repo gives appropriate error."""
    guest = await client.post("/api/v1/guest/sessions")
    assert guest.status_code == 201
    response = await client.post(
        "/api/v1/chat",
        json={"query": "What does this code do?"},
        headers={"X-Guest-Session-ID": guest.json()["token"]},
    )
    # Should return error since no repo is ingested in test
    assert response.status_code in [400, 404, 500]


@pytest.mark.asyncio
async def test_chat_requires_verified_guest_or_authenticated_user(client):
    response = await client.post("/api/v1/chat", json={"query": "Explain this"})

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_multi_repo_chat_caps_cost_and_rejects_duplicate_repositories(client):
    too_many = await client.post(
        "/api/v1/chat",
        json={
            "query": "Compare these repositories",
            "repo_ids": [f"repo-{n}" for n in range(settings.MAX_REPOS_PER_CHAT + 1)],
        },
    )
    duplicates = await client.post(
        "/api/v1/chat",
        json={"query": "Compare", "repo_ids": ["repo-a", "repo-a"]},
    )

    assert too_many.status_code == 422
    assert duplicates.status_code == 422


@pytest.mark.asyncio
async def test_chat_empty_query(client: TestClient):
    """Test that empty query is rejected."""
    response = await client.post("/api/v1/chat", json={"query": ""})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_chat_query_too_long(client: TestClient):
    """Test that very long query is rejected."""
    long_query = "x" * 6000  # Over 5000 char limit
    response = await client.post("/api/v1/chat", json={"query": long_query})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_chat_persists_frontend_ready_commit_pinned_sources(
    client, db_session, monkeypatch
):
    user = User(
        id="test-user-id", email="citation@example.com", hashed_password="fixture"
    )
    repository = Repository(
        id="citation-repo",
        user_id=user.id,
        name="citation-repo",
        url="https://github.com/example/repo",
        local_path="/tmp/citation-repo/source",
        vector_collection_name="citation-repo",
        source_revision="a" * 40,
        status="ready",
    )
    db_session.add_all([user, repository])
    await db_session.commit()

    async def provide_user():
        return user

    monkeypatch.setitem(app.dependency_overrides, get_optional_user, provide_user)
    monkeypatch.setattr(chat, "enforce_chat_limit", AsyncMock())
    monkeypatch.setattr(chat, "reserve_provider_tokens", AsyncMock())
    chain = MagicMock()
    monkeypatch.setattr(chat.rag_engine, "get_cached_qa_chain", lambda _name: chain)
    monkeypatch.setattr(
        chat.rag_engine,
        "invoke_chain_with_retry",
        AsyncMock(
            return_value={
                "answer": "It returns 42.",
                "source_documents": [
                    Document(
                        page_content="return 42",
                        metadata={
                            "source": "src/example.py",
                            "start_line": 3,
                            "end_line": 3,
                        },
                    )
                ],
            }
        ),
    )

    response = await client.post(
        "/api/v1/chat",
        json={"query": "What does it return?", "repo_id": repository.id},
    )

    assert response.status_code == 200
    source = response.json()["source_documents"][0]
    assert source["source"] == "src/example.py"
    assert source["start_line"] == 3
    assert source["github_link"].endswith(f"/blob/{'a' * 40}/src/example.py#L3")
    stored_assistant_message = await db_session.scalar(
        select(ChatMessage).where(ChatMessage.role == "assistant")
    )
    assert stored_assistant_message.sources[0]["source"] == "src/example.py"
    assert stored_assistant_message.sources[0]["github_link"] == source["github_link"]


@pytest.mark.asyncio
async def test_feedback_submission(client: TestClient):
    """Test submitting feedback."""
    response = await client.post(
        "/api/v1/feedback",
        json={
            "question": "How do I use this function?",
            "answer": "Here is how you use it...",
            "rating": 5,
            "comment": "Very helpful!",
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "success"


@pytest.mark.asyncio
async def test_feedback_without_comment(client: TestClient):
    """Test feedback can be submitted without comment."""
    response = await client.post(
        "/api/v1/feedback",
        json={"question": "Test question", "answer": "Test answer", "rating": 3},
    )
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_feedback_rejects_invalid_rating_and_oversized_content(
    client: TestClient,
):
    """Public feedback must not accept unbounded or invalid payloads."""
    invalid_rating = await client.post(
        "/api/v1/feedback",
        json={"question": "Question", "answer": "Answer", "rating": 6},
    )
    assert invalid_rating.status_code == 422

    oversized_question = await client.post(
        "/api/v1/feedback",
        json={"question": "x" * 16_001, "answer": "Answer", "rating": 5},
    )
    assert oversized_question.status_code == 422


@pytest.mark.asyncio
async def test_session_lifecycle(client: TestClient):
    """Test full session lifecycle: create, get, delete."""
    # Create
    create_resp = await client.post(
        "/api/v1/sessions", json={"name": "Lifecycle Test Session"}
    )
    assert create_resp.status_code == 200
    session_id = create_resp.json()["session_id"]

    # Get
    get_resp = await client.get(f"/api/v1/sessions/{session_id}")
    assert get_resp.status_code == 200

    # Delete
    delete_resp = await client.delete(f"/api/v1/sessions/{session_id}")
    assert delete_resp.status_code == 200

    # Verify deleted
    verify_resp = await client.get(f"/api/v1/sessions/{session_id}")
    assert verify_resp.status_code == 404


@pytest.mark.asyncio
async def test_add_message_to_session(client: TestClient):
    """Test adding messages to a session."""
    # Create session
    create_resp = await client.post(
        "/api/v1/sessions", json={"name": "Message Test Session"}
    )
    session_id = create_resp.json()["session_id"]

    # Add user message
    user_msg = await client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"role": "user", "content": "Hello AI!"},
    )
    assert user_msg.status_code == 200

    # Add assistant message
    ai_msg = await client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={
            "role": "assistant",
            "content": "Hello! How can I help?",
            "sources": [
                {
                    "page_content": "def answer(): pass",
                    "metadata": {"source": "src/app.py"},
                    "github_link": "https://github.com/example/repo/blob/"
                    + "a" * 40
                    + "/src/app.py#L1",
                }
            ],
        },
    )
    assert ai_msg.status_code == 200

    # Verify messages
    session = await client.get(f"/api/v1/sessions/{session_id}")
    messages = session.json()["messages"]
    assert len(messages) == 2
    assert messages[1]["sources"][0]["metadata"]["source"] == "src/app.py"


@pytest.mark.asyncio
async def test_invalid_message_role(client: TestClient):
    """Test that invalid message role is rejected."""
    # Create session
    create_resp = await client.post(
        "/api/v1/sessions", json={"name": "Invalid Role Test"}
    )
    session_id = create_resp.json()["session_id"]

    # Try invalid role
    response = await client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"role": "bot", "content": "Invalid role"},  # Should be user or assistant
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_export_session_json(client: TestClient):
    """Test exporting session as JSON."""
    # Create session with messages
    create_resp = await client.post("/api/v1/sessions", json={"name": "Export Test"})
    session_id = create_resp.json()["session_id"]

    await client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"role": "user", "content": "Test message"},
    )

    # Export
    export_resp = await client.get(f"/api/v1/sessions/{session_id}/export?format=json")
    assert export_resp.status_code == 200


@pytest.mark.asyncio
async def test_export_session_markdown(client: TestClient):
    """Test exporting session as Markdown."""
    # Create session
    create_resp = await client.post("/api/v1/sessions", json={"name": "MD Export Test"})
    session_id = create_resp.json()["session_id"]

    # Export
    export_resp = await client.get(
        f"/api/v1/sessions/{session_id}/export?format=markdown"
    )
    assert export_resp.status_code == 200
