"""GitHub OAuth flow tests that do not call external services."""

from unittest.mock import AsyncMock, patch

import pytest

from app.api.routers import oauth
from app.core.database import User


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
