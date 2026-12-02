"""GitHub OAuth flow tests that do not call external services."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.routers import oauth
from app.core.database import GitHubToken, Organization, User


class FakeResponse:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def json(self):
        return self._body


class FakeGitHubClient:
    def __init__(self, *, profile_email=None, emails=None):
        self.profile_email = profile_email
        self.emails = emails or []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, *_args, **_kwargs):
        return FakeResponse(
            {"access_token": "github-access-token", "scope": "repo,user:email"}
        )

    async def get(self, url, **_kwargs):
        if url == oauth.GITHUB_USER_URL:
            return FakeResponse(
                {
                    "id": 123,
                    "login": "test-user",
                    "email": self.profile_email,
                    "avatar_url": "https://avatars.example.test/123",
                }
            )
        assert url == oauth.GITHUB_EMAILS_URL
        return FakeResponse(self.emails)


def setup_oauth_callback(monkeypatch, *, profile_email=None, emails=None, user_id=None):
    monkeypatch.setattr(oauth.settings, "GITHUB_CLIENT_ID", "test-client")
    monkeypatch.setattr(oauth.settings, "GITHUB_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(
        oauth.httpx,
        "AsyncClient",
        lambda: FakeGitHubClient(profile_email=profile_email, emails=emails),
    )
    monkeypatch.setattr(
        oauth,
        "_consume_one_time_value",
        AsyncMock(return_value={"user_id": user_id}),
    )
    monkeypatch.setattr(oauth, "_store_one_time_value", AsyncMock())
    monkeypatch.setattr(oauth, "encrypt_token", lambda _token: "encrypted-token")


async def create_user(db_session, *, user_id, email, github_id=None):
    organization = Organization(name=f"{user_id}'s Workspace")
    user = User(
        id=user_id,
        email=email,
        hashed_password="test-hash",
        github_id=github_id,
        organization=organization,
        organization_role="owner",
    )
    db_session.add(organization)
    db_session.add(user)
    await db_session.flush()
    return user


@pytest.mark.asyncio
async def test_github_login_redirects_to_authorization_url():
    """The public sign-in endpoint starts an unbound OAuth flow."""
    with patch.object(
        oauth,
        "_start_oauth_flow",
        new=AsyncMock(return_value="https://github.com/login"),
    ) as start_flow:
        response = await oauth.github_login()

    assert response.status_code == 307
    assert response.headers["location"] == "https://github.com/login"
    start_flow.assert_awaited_once_with(None)


@pytest.mark.asyncio
async def test_connect_github_binds_current_user():
    """Settings connections bind OAuth state to the authenticated user."""
    user = User(id="user-1", email="user@example.com", hashed_password="hash")
    with patch.object(
        oauth,
        "_start_oauth_flow",
        new=AsyncMock(return_value="https://github.com/connect"),
    ) as start_flow:
        response = await oauth.connect_github(user)

    assert response == {"authorization_url": "https://github.com/connect"}
    start_flow.assert_awaited_once_with("user-1")


@pytest.mark.asyncio
async def test_unverified_profile_email_is_not_used_for_github_account(
    db_session, monkeypatch
):
    setup_oauth_callback(
        monkeypatch,
        profile_email="victim@example.com",
        emails=[{"email": "victim@example.com", "primary": True, "verified": False}],
    )

    response = await oauth.github_callback("code", "state", db_session)

    assert response.status_code == 307
    user = await db_session.scalar(select(User).where(User.github_id == "123"))
    assert user is not None
    assert user.email == "github-123@users.github.coderag"
    assert user.email != "victim@example.com"


@pytest.mark.asyncio
async def test_verified_primary_email_is_used_for_new_github_account(
    db_session, monkeypatch
):
    setup_oauth_callback(
        monkeypatch,
        profile_email="unverified-profile@example.com",
        emails=[
            {
                "email": "Verified.Person@example.com",
                "primary": True,
                "verified": True,
            }
        ],
    )

    await oauth.github_callback("code", "state", db_session)

    user = await db_session.scalar(select(User).where(User.github_id == "123"))
    assert user is not None
    assert user.email == "verified.person@example.com"


@pytest.mark.asyncio
async def test_verified_email_collision_requires_explicit_account_link(
    db_session, monkeypatch
):
    existing = await create_user(
        db_session, user_id="existing-user", email="person@example.com"
    )
    setup_oauth_callback(
        monkeypatch,
        emails=[{"email": "person@example.com", "primary": True, "verified": True}],
    )

    with pytest.raises(HTTPException) as error:
        await oauth.github_callback("code", "state", db_session)

    assert error.value.status_code == 409
    assert existing.github_id is None
    assert await db_session.scalar(select(GitHubToken)) is None


@pytest.mark.asyncio
async def test_explicit_link_binds_github_to_authenticated_user_not_email_match(
    db_session, monkeypatch
):
    owner = await create_user(db_session, user_id="owner", email="owner@example.com")
    other = await create_user(db_session, user_id="other", email="other@example.com")
    setup_oauth_callback(
        monkeypatch,
        profile_email="other@example.com",
        emails=[{"email": "other@example.com", "primary": True, "verified": True}],
        user_id=owner.id,
    )

    response = await oauth.github_callback("code", "state", db_session)

    assert response.status_code == 307
    assert owner.github_id == "123"
    assert other.github_id is None
    assert (
        await db_session.scalar(select(User).where(User.email == "other@example.com"))
        == other
    )


@pytest.mark.asyncio
async def test_explicit_link_rejects_github_account_owned_by_another_user(
    db_session, monkeypatch
):
    owner = await create_user(db_session, user_id="owner", email="owner@example.com")
    other = await create_user(
        db_session,
        user_id="other",
        email="other@example.com",
        github_id="123",
    )
    setup_oauth_callback(monkeypatch, user_id=owner.id)

    with pytest.raises(HTTPException) as error:
        await oauth.github_callback("code", "state", db_session)

    assert error.value.status_code == 409
    assert owner.github_id is None
    assert other.github_id == "123"
