"""Issue bounded guest credentials and validate their current database generation."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import Depends, Header, HTTPException
from jose import JWTError, jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import GuestIdentity, get_db

GUEST_LIFETIME = timedelta(hours=24)


def _response(guest: GuestIdentity) -> dict:
    expires = guest.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    claims = {
        "type": "guest",
        "sub": guest.id,
        "generation": guest.generation,
        "exp": expires,
    }
    return {
        "token": jwt.encode(claims, settings.SECRET_KEY, algorithm="HS256"),
        "expires_at": expires,
    }


async def issue(db: AsyncSession) -> dict:
    guest = GuestIdentity(
        id=str(uuid4()),
        generation=1,
        expires_at=datetime.now(timezone.utc) + GUEST_LIFETIME,
    )
    db.add(guest)
    await db.commit()
    return _response(guest)


def _invalid():
    return HTTPException(status_code=401, detail="Guest session expired or invalid.")


async def credential(
    token: str | None = Header(None, alias="X-Guest-Session-ID"),
    db: AsyncSession = Depends(get_db),
) -> GuestIdentity | None:
    if token is None:
        return None
    try:
        claims = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=["HS256"],
            options={"require_exp": True, "require_sub": True},
        )
        if claims.get("type") != "guest" or type(claims.get("generation")) is not int:
            raise _invalid()
        guest_id = str(UUID(claims["sub"]))
    except (JWTError, ValueError, TypeError) as exc:
        raise _invalid() from exc
    guest = await db.scalar(
        select(GuestIdentity).where(
            GuestIdentity.id == guest_id,
            GuestIdentity.generation == claims["generation"],
            GuestIdentity.expires_at > datetime.now(timezone.utc),
        )
    )
    if guest is None:
        raise _invalid()
    return guest


async def rotate(db: AsyncSession, guest: GuestIdentity | None) -> dict:
    if guest is None:
        raise _invalid()
    result = await db.execute(
        update(GuestIdentity)
        .where(
            GuestIdentity.id == guest.id,
            GuestIdentity.generation == guest.generation,
            GuestIdentity.expires_at > datetime.now(timezone.utc),
        )
        .values(generation=GuestIdentity.generation + 1)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise _invalid()
    await db.refresh(guest)
    response = _response(guest)
    await db.commit()
    return response
