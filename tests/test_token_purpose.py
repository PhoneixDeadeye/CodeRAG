from app.core.database import User
from app.services.auth import (
    _get_user_for_token,
    create_access_token,
    create_refresh_token,
)


async def test_bearer_resolution_accepts_access_and_rejects_refresh(db_session):
    user = User(email="token-purpose@example.test", hashed_password="unused")
    db_session.add(user)
    await db_session.commit()
    claims = {"sub": user.email}
    assert await _get_user_for_token(create_access_token(claims), db_session) is user
    assert await _get_user_for_token(create_refresh_token(claims), db_session) is None
