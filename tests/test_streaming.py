"""
Streaming SSE Endpoint Tests

Uses the mocked conftest (always-authenticated user).
Tests SSE format, error handling, and event structure.
"""

import pytest
import json
from app.core.database import ChatSession, Repository, GuestIdentity
from sqlalchemy import select


@pytest.mark.asyncio
class TestStreamingSSE:
    """Tests for the streaming chat endpoint SSE format."""

    async def test_stream_returns_event_stream_content_type(self, client):
        """Response should have text/event-stream media type."""
        guest = await client.post("/api/v1/guest/sessions")
        response = await client.post(
            "/api/v1/chat/stream",
            json={"query": "hello"},
            headers={"X-Guest-Session-ID": guest.json()["token"]},
        )
        assert response.status_code == 200
        assert "text/event-stream" in response.headers.get("content-type", "")

    async def test_stream_sse_lines_are_valid_json(self, client):
        """Each SSE data line should contain valid JSON with a 'type' field."""
        guest = await client.post("/api/v1/guest/sessions")
        response = await client.post(
            "/api/v1/chat/stream",
            json={"query": "test query"},
            headers={"X-Guest-Session-ID": guest.json()["token"]},
        )
        body = response.text
        events = []
        for line in body.strip().split("\n"):
            line = line.strip()
            if not line or not line.startswith("data: "):
                continue
            payload = line[6:]
            parsed = json.loads(payload)
            assert "type" in parsed, f"SSE event missing 'type': {parsed}"
            events.append(parsed)

        # Should have at least one event
        assert len(events) > 0, "No SSE events received"

    async def test_stream_error_or_done_when_no_repo(self, client):
        """Without a repo, should get error or done event (not crash)."""
        guest = await client.post("/api/v1/guest/sessions")
        response = await client.post(
            "/api/v1/chat/stream",
            json={"query": "test"},
            headers={"X-Guest-Session-ID": guest.json()["token"]},
        )
        assert response.status_code == 200
        body = response.text
        events = [
            json.loads(line[6:])
            for line in body.strip().split("\n")
            if line.strip().startswith("data: ")
        ]
        event_types = [e.get("type") for e in events]
        assert any(t in ("error", "done") for t in event_types), (
            f"Expected error/done event, got types: {event_types}"
        )

    async def test_stream_rejects_anonymous_generation(self, client):
        response = await client.post(
            "/api/v1/chat/stream", json={"query": "test query"}
        )

        assert response.status_code == 401

    async def test_guest_cannot_resume_another_guests_session(self, client, db_session):
        """A guessed guest session ID must not reveal another guest's repo."""
        await client.post("/api/v1/guest/sessions")
        owner = await db_session.scalar(select(GuestIdentity.id))
        other = await client.post("/api/v1/guest/sessions")
        repo = Repository(
            id="guest-owned-repo",
            guest_id=owner,
            name="Private guest repo",
            url="https://github.com/example/private",
            status="ready",
            vector_collection_name="guest-owned-repo",
        )
        session = ChatSession(
            id="guest-owned-session",
            repo_id=repo.id,
            name="Guest chat",
        )
        db_session.add_all([repo, session])
        await db_session.commit()

        response = await client.post(
            "/api/v1/chat/stream",
            json={"query": "show private code", "session_id": session.id},
            headers={"X-Guest-Session-ID": other.json()["token"]},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Session not found."
