"""Guest API contracts. Run with CODERAG_TEST_POSTGRES_URL for PostgreSQL."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import Repository


@pytest.mark.asyncio
async def test_issued_guest_owns_repo_across_rotation(client, db_session):
    first = await client.post("/api/v1/guest/sessions")
    assert first.status_code == 201
    header = {"X-Guest-Session-ID": first.json()["token"]}
    other = await client.post("/api/v1/guest/sessions")
    other_header = {"X-Guest-Session-ID": other.json()["token"]}
    with patch("app.api.routers.repos._start_background_ingestion"):
        result = await client.post(
            "/api/v1/ingest",
            headers=header,
            json={"repo_url": "https://github.com/example/repo"},
        )
    assert result.status_code == 200
    repo = await db_session.scalar(
        select(Repository).where(Repository.id == result.json()["repo_id"])
    )
    assert repo.user_id is None and repo.guest_id
    assert (await client.get("/api/v1/repos", headers=other_header)).json()[
        "repos"
    ] == []
    rotation = await client.post("/api/v1/guest/rotate", headers=header)
    assert rotation.status_code == 200
    assert (await client.get("/api/v1/repos", headers=header)).status_code == 401
    fresh = {"X-Guest-Session-ID": rotation.json()["token"]}
    assert (await client.get("/api/v1/repos", headers=fresh)).json()["active"][
        "id"
    ] == repo.id


@pytest.mark.asyncio
async def test_guest_access_ends_at_database_expiration(client, db_session):
    from app.core.database import GuestIdentity

    credential = (await client.post("/api/v1/guest/sessions")).json()["token"]
    guest = (await db_session.scalars(select(GuestIdentity))).one()
    guest.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db_session.commit()
    response = await client.get(
        "/api/v1/repos", headers={"X-Guest-Session-ID": credential}
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_guest_credential_required_for_ingestion(client):
    with patch("app.api.routers.repos._start_background_ingestion") as dispatch:
        response = await client.post(
            "/api/v1/ingest", json={"repo_url": "https://github.com/example/repo"}
        )
    assert response.status_code == 401
    dispatch.assert_not_called()


@pytest.mark.asyncio
async def test_queue_failure_leaves_durable_pending_ingestion(client, db_session):
    from sqlalchemy import select

    from app.core.database import Repository

    guest = await client.post("/api/v1/guest/sessions")

    def unavailable(*_args, **_kwargs):
        raise ConnectionError("test broker unavailable")

    with patch(
        "app.api.routers.repos._start_background_ingestion", side_effect=unavailable
    ):
        response = await client.post(
            "/api/v1/ingest",
            headers={"X-Guest-Session-ID": guest.json()["token"]},
            json={"repo_url": "https://github.com/example/repo"},
        )

    assert response.status_code == 200
    repo = await db_session.scalar(select(Repository))
    assert repo is not None
    assert repo.status == "pending"


@pytest.mark.asyncio
async def test_owner_constraint_requires_one_principal(db_session):
    db_session.add(Repository(name="Unowned"))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_only_current_guest_credentials_authorize(client):
    from app.services.auth import create_refresh_token, create_access_token
    from app.services.guest_identity import GUEST_LIFETIME
    from app.core.config import settings
    import jwt
    from uuid import uuid4

    subject = str(uuid4())
    issued = (await client.post("/api/v1/guest/sessions")).json()["token"]
    expired = jwt.encode(
        {
            "sub": subject,
            "type": "guest",
            "generation": 1,
            "exp": datetime.now(timezone.utc) - GUEST_LIFETIME,
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    for token in (
        subject,
        "invalid",
        expired,
        issued + "invalid",
        create_refresh_token({"sub": subject}),
        create_access_token({"sub": subject}),
    ):
        response = await client.get(
            "/api/v1/repos", headers={"X-Guest-Session-ID": token}
        )
        assert response.status_code == 401


async def test_issuing_another_guest_does_not_reset_ingestion_ip_quota(
    client, monkeypatch
):
    from app.api import rate_limiter

    monkeypatch.setattr(rate_limiter, "INGEST_RATE_LIMIT", 1)
    with patch("app.api.routers.repos._start_background_ingestion") as dispatch:
        for expected in (200, 429):
            token = (await client.post("/api/v1/guest/sessions")).json()["token"]
            response = await client.post(
                "/api/v1/ingest",
                headers={"X-Guest-Session-ID": token},
                json={"repo_url": "https://github.com/example/repo"},
            )
            assert response.status_code == expected
        dispatch.assert_called_once()
