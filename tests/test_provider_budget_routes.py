"""Budget exhaustion must happen before generation or durable chat writes."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.routers import chat, diff, repos, streaming
from app.core.database import ChatSession, GuestIdentity, Repository


async def _guest_with_ready_repository(client, db_session):
    issued = await client.post("/api/v1/guest/sessions")
    assert issued.status_code == 201
    guest = await db_session.scalar(select(GuestIdentity))
    assert guest is not None
    repo = Repository(
        id="budget-test-repository",
        guest_id=guest.id,
        name="budget-test",
        url="https://github.com/example/budget-test",
        local_path="/tmp/budget-test/source",
        vector_collection_name="budget-test-repository",
        status="ready",
    )
    db_session.add(repo)
    await db_session.commit()
    return issued.json()["token"], repo


@pytest.mark.asyncio
async def test_chat_budget_rejection_precedes_provider_and_session_writes(
    client, db_session, monkeypatch
):
    token, _ = await _guest_with_ready_repository(client, db_session)
    monkeypatch.setattr(chat, "enforce_chat_limit", AsyncMock())
    monkeypatch.setattr(
        chat,
        "reserve_provider_tokens",
        AsyncMock(
            side_effect=HTTPException(status_code=429, detail="budget exhausted")
        ),
    )
    get_chain = Mock()
    monkeypatch.setattr(chat.rag_engine, "get_cached_qa_chain", get_chain)

    response = await client.post(
        "/api/v1/chat",
        json={"query": "Explain this repository", "repo_id": "budget-test-repository"},
        headers={"X-Guest-Session-ID": token},
    )

    assert response.status_code == 429
    get_chain.assert_not_called()
    assert await db_session.scalar(select(ChatSession)) is None


@pytest.mark.asyncio
async def test_stream_budget_rejection_precedes_provider_and_session_writes(
    client, db_session, monkeypatch
):
    token, _ = await _guest_with_ready_repository(client, db_session)
    monkeypatch.setattr(streaming, "enforce_chat_limit", AsyncMock())
    monkeypatch.setattr(
        streaming,
        "reserve_provider_tokens",
        AsyncMock(
            side_effect=HTTPException(status_code=429, detail="budget exhausted")
        ),
    )
    get_chain = Mock()
    monkeypatch.setattr(streaming.rag_engine, "get_cached_qa_chain", get_chain)

    response = await client.post(
        "/api/v1/chat/stream",
        json={"query": "Explain this repository", "repo_id": "budget-test-repository"},
        headers={"X-Guest-Session-ID": token},
    )

    assert response.status_code == 429
    get_chain.assert_not_called()
    assert await db_session.scalar(select(ChatSession)) is None


@pytest.mark.asyncio
async def test_diff_budget_rejection_precedes_generation(client, monkeypatch):
    issued = await client.post("/api/v1/guest/sessions")
    monkeypatch.setattr(diff, "enforce_chat_limit", AsyncMock())
    monkeypatch.setattr(
        diff,
        "reserve_provider_tokens",
        AsyncMock(
            side_effect=HTTPException(status_code=429, detail="budget exhausted")
        ),
    )
    generate = AsyncMock()
    monkeypatch.setattr(diff, "generate_ai_explanation", generate)

    response = await client.post(
        "/api/v1/diff/analyze",
        json={
            "old_content": "old",
            "new_content": "new",
            "file_path": "src/example.py",
        },
        headers={"X-Guest-Session-ID": issued.json()["token"]},
    )

    assert response.status_code == 429
    generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_remote_ingest_budget_rejection_precedes_repository_creation(
    client, db_session, monkeypatch
):
    issued = await client.post("/api/v1/guest/sessions")
    monkeypatch.setattr(repos, "enforce_ingest_limit", AsyncMock())
    monkeypatch.setattr(
        repos,
        "reserve_provider_tokens",
        AsyncMock(
            side_effect=HTTPException(status_code=429, detail="budget exhausted")
        ),
    )
    dispatch = Mock()
    monkeypatch.setattr(repos, "_start_background_ingestion", dispatch)

    response = await client.post(
        "/api/v1/ingest",
        json={"repo_url": "https://github.com/example/budget-test"},
        headers={"X-Guest-Session-ID": issued.json()["token"]},
    )

    assert response.status_code == 429
    dispatch.assert_not_called()
    assert await db_session.scalar(select(Repository)) is None
