"""Normal HTTP requests by two account holders and two server-issued guests."""

from unittest.mock import patch

import pytest
from sqlalchemy import func, select

from app.api.main import app
from app.core.database import ChatSession, Repository, User
from app.services.auth import create_access_token, get_current_user


@pytest.mark.asyncio
async def test_repository_and_conversation_boundaries(client, db_session, tmp_path):
    app.dependency_overrides.pop(get_current_user)
    headers = []
    for i in range(2):
        user = User(email=f"owner-{i}@example.test", hashed_password="unused")
        db_session.add(user)
        await db_session.flush()
        headers.append(
            {"Authorization": "Bearer " + create_access_token({"sub": user.email})}
        )
    for _ in range(2):
        issued = await client.post("/api/v1/guest/sessions")
        headers.append({"X-Guest-Session-ID": issued.json()["token"]})

    owned = []
    with patch("app.api.routers.repos._start_background_ingestion"):
        for i, header in enumerate(headers):
            result = await client.post(
                "/api/v1/ingest",
                headers=header,
                json={"repo_url": "https://github.com/example/repo"},
            )
            assert result.status_code == 200
            repo = await db_session.get(Repository, result.json()["repo_id"])
            path = tmp_path / str(i)
            path.mkdir()
            (path / "sample.py").write_text(f"value = {i}", encoding="utf-8")
            repo.local_path = str(path)
            repo.status = "ready"
            session = ChatSession(repo_id=repo.id, user_id=repo.user_id, name="Scoped")
            db_session.add(session)
            await db_session.commit()
            owned.append((repo.id, session.id))

    with patch("app.services.rag_engine.get_cached_qa_chain") as chain:
        for i, header in enumerate(headers):
            own_repo, _ = owned[i]
            visible = await client.get("/api/v1/repos", headers=header)
            assert [r["id"] for r in visible.json()["repos"]] == [own_repo]
            for j, (rid, sid) in enumerate(owned):
                read = await client.get(
                    "/api/v1/file/sample.py", params={"repo_id": rid}, headers=header
                )
                if i == j:
                    assert (
                        read.status_code == 200
                        and read.json()["content"] == f"value = {i}"
                    )
                    continue
                assert read.status_code == 404
                for path, payload in (
                    ("diff", {"file1": "sample.py", "file2": "sample.py"}),
                    ("analyze-dependencies", {"file_path": "sample.py"}),
                ):
                    response = await client.post(
                        "/api/v1/" + path,
                        headers=header,
                        json={**payload, "repo_id": rid},
                    )
                    assert response.status_code == 404
                search = await client.post(
                    "/api/v1/search",
                    headers=header,
                    json={"query": "value", "repo_id": rid},
                )
                assert search.status_code == 200 and search.json()["results"] == []
                stream = await client.post(
                    "/api/v1/chat/stream",
                    headers=header,
                    json={"query": "hello", "session_id": sid},
                )
                assert stream.status_code == 404
                before = await db_session.scalar(select(func.count(ChatSession.id)))
                chat = await client.post(
                    "/api/v1/chat",
                    headers=header,
                    json={"query": "hello", "repo_id": rid},
                )
                assert chat.status_code in (400, 404)
                assert (
                    await db_session.scalar(select(func.count(ChatSession.id)))
                    == before
                )
                expected = 404 if i < 2 else 401
                history = await client.get(
                    f"/api/v1/diff/file-history/{rid}",
                    params={"file_path": "sample.py"},
                    headers=header,
                )
                assert history.status_code == expected
                symbols = await client.get(
                    "/api/v1/symbols", params={"repo_id": rid}, headers=header
                )
                assert symbols.json() == {"files": [], "symbols": []}
                for path in (
                    f"sessions/{sid}",
                    f"sessions/{sid}/export",
                    *(
                        f"export/sessions/{sid}/{fmt}"
                        for fmt in ("json", "html", "markdown")
                    ),
                ):
                    assert (
                        await client.get("/api/v1/" + path, headers=header)
                    ).status_code == expected
                message = await client.post(
                    f"/api/v1/sessions/{sid}/messages",
                    headers=header,
                    json={"role": "user", "content": "hello"},
                )
                assert message.status_code == expected
                assert (
                    await client.delete(f"/api/v1/repos/{rid}", headers=header)
                ).status_code == expected
    chain.assert_not_called()
    from app.api.rate_limiter import chat_limiter

    assert not chat_limiter.requests


async def test_usage_only_counts_current_organization(client, db_session):
    from datetime import datetime, timezone, timedelta
    from app.core.database import Organization, UsageLog

    app.dependency_overrides.pop(get_current_user)
    for count in (1, 2):
        org = Organization(name=f"Org {count}")
        db_session.add(org)
        await db_session.flush()
        user = User(
            email=f"admin-{count}@example.test",
            hashed_password="unused",
            organization_id=org.id,
            organization_role="admin",
        )
        db_session.add(user)
        await db_session.flush()
        for _ in range(count):
            db_session.add(
                UsageLog(
                    user_id=user.id,
                    organization_id=org.id,
                    event_type="chat",
                    created_at=datetime.now(timezone.utc) - timedelta(days=1),
                )
            )
    await db_session.commit()
    for expected in (1, 2):
        token = create_access_token({"sub": f"admin-{expected}@example.test"})
        response = await client.get(
            "/api/v1/admin/analytics/usage",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert sum(row["queries"] for row in response.json()) == expected
    guest = (await client.post("/api/v1/guest/sessions")).json()["token"]
    assert (
        await client.get(
            "/api/v1/admin/analytics/usage", headers={"X-Guest-Session-ID": guest}
        )
    ).status_code == 401
