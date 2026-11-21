"""Exercise ownership migration and rollback on an isolated PostgreSQL schema."""

import asyncio
import os
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


def exercise(connection):
    schema = f"migration_test_{uuid4().hex}"
    connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    previous = "c7e4d1b2a930"
    command.upgrade(config, previous)
    command.upgrade(config, "head")
    command.downgrade(config, previous)
    connection.execute(
        text(
            "INSERT INTO users (id,email,hashed_password) VALUES ('known','known@example.test','unused')"
        )
    )
    connection.execute(
        text("""
        INSERT INTO repositories (id,user_id,local_path) VALUES
        ('normal','known','data/users/known/repos/normal/source'),
        ('collision','known','data/guests/known/repos/collision/source'),
        ('orphan',NULL,NULL)
    """)
    )
    command.upgrade(config, "head")
    rows = connection.execute(
        text("SELECT id,user_id,guest_id FROM repositories ORDER BY id")
    ).all()
    assert rows[1] == ("normal", "known", None)
    assert rows[0][1] is None and rows[0][2]
    assert rows[2][1] is None and rows[2][2] == rows[0][2]
    assert connection.scalar(text("SELECT generation FROM guest_identities")) == 0
    try:
        command.downgrade(config, previous)
    except RuntimeError as exc:
        assert "archive the guest data" in str(exc)
    else:
        raise AssertionError("Downgrade must preserve guest-owned data")


async def main():
    url = os.environ["CODERAG_TEST_POSTGRES_URL"]
    if not url.startswith("postgresql+asyncpg://"):
        raise ValueError("Use a disposable PostgreSQL test database")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            # Every schema operation and fixture insert is transactional.
            async with conn.begin() as transaction:
                await conn.run_sync(exercise)
                await transaction.rollback()
    finally:
        await engine.dispose()
    print(
        "PASS: fresh upgrade, empty downgrade, legacy owner preservation, quarantine and guarded rollback"
    )


if __name__ == "__main__":
    asyncio.run(main())
