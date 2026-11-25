import pytest

from app.core.database import ChatMessage, ChatSession, Repository, User


@pytest.mark.parametrize("fmt", ["html", "markdown", "json"])
async def test_export_repository_chat_with_unicode_title(client, db_session, fmt):
    user = User(
        id="test-user-id", email="export@example.com", hashed_password="fixture"
    )
    db_session.add(user)
    await db_session.flush()
    repo = Repository(name="sample & examples", user_id=user.id, url="upload://sample")
    db_session.add(repo)
    await db_session.flush()
    session = ChatSession(name="日本語 <notes>", repo_id=repo.id, user_id=user.id)
    db_session.add(session)
    await db_session.flush()
    session_id = session.id
    db_session.add(
        ChatMessage(session_id=session_id, role="user", content="literal <text>")
    )
    await db_session.commit()
    db_session.expunge_all()

    result = await client.get(f"/api/v1/export/sessions/{session_id}/{fmt}")
    assert result.status_code == 200
    assert "filename*=UTF-8''" in result.headers["Content-Disposition"]
    if fmt == "html":
        assert "日本語 &lt;notes&gt;" in result.text
        assert "sample &amp; examples" in result.text
        assert "literal &lt;text&gt;" in result.text
    elif fmt == "markdown":
        assert "sample & examples" in result.text
    else:
        assert result.json()["session"]["repository"]["name"] == "sample & examples"
