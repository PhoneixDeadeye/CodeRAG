"""Guest-history import ownership and payload-boundary tests."""

import pytest

from app.core.database import Repository


@pytest.mark.asyncio
async def test_guest_merge_rejects_repository_owned_by_another_user(client, db_session):
    foreign_repo = Repository(
        id="foreign-repo",
        user_id="different-user",
        name="Private repository",
        url="https://github.com/example/private",
        status="ready",
        vector_collection_name="foreign-repo",
    )
    db_session.add(foreign_repo)
    await db_session.commit()

    response = await client.post(
        "/api/v1/guest/merge",
        json={
            "guest_session_id": "guest-session",
            "repo_id": foreign_repo.id,
            "messages": [{"role": "user", "content": "Keep this message"}],
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_guest_merge_rejects_unbounded_history(client):
    messages = [{"role": "user", "content": "Message"}] * 101

    response = await client.post(
        "/api/v1/guest/merge",
        json={"guest_session_id": "guest-session", "messages": messages},
    )

    assert response.status_code == 422
