"""Diff endpoint identity, quota, and request-size checks."""

from unittest.mock import AsyncMock

import pytest

from app.api.routers import diff


@pytest.mark.asyncio
async def test_diff_requires_verified_guest_or_authenticated_user(client):
    response = await client.post(
        "/api/v1/diff/analyze",
        json={
            "old_content": "old",
            "new_content": "new",
            "file_path": "src/example.py",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_diff_rejects_oversized_content(client):
    response = await client.post(
        "/api/v1/diff/analyze",
        json={
            "old_content": "x" * 5_001,
            "new_content": "new",
            "file_path": "src/example.py",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_guest_diff_uses_shared_chat_quota(client, monkeypatch):
    guest = await client.post("/api/v1/guest/sessions")
    assert guest.status_code == 201
    enforce_limit = AsyncMock()
    monkeypatch.setattr(diff, "enforce_chat_limit", enforce_limit)

    response = await client.post(
        "/api/v1/diff/analyze",
        json={
            "old_content": "old value\n",
            "new_content": "new value\n",
            "file_path": "src/example.py",
            "skip_ai_explanation": True,
        },
        headers={"X-Guest-Session-ID": guest.json()["token"]},
    )

    assert response.status_code == 200
    assert enforce_limit.await_count == 2
    assert enforce_limit.await_args_list[0].args[0].startswith("guest-ip:")
    assert enforce_limit.await_args_list[1].args[0].startswith("guest:")
