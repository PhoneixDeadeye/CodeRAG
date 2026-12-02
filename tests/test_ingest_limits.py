"""ZIP uploads consume the same tenant and source-IP ingest quotas."""

from io import BytesIO
from unittest.mock import AsyncMock, patch
import zipfile

import pytest
from sqlalchemy import select
from fastapi import HTTPException

from app.api.routers import repos
from app.core.database import Repository


@pytest.mark.asyncio
async def test_zip_ingestion_enforces_tenant_and_ip_quotas(
    client, db_session, monkeypatch, tmp_path
):
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("src/example.py", "def answer():\n    return 42\n")
    archive.seek(0)

    enforce_limit = AsyncMock()
    monkeypatch.setattr(repos, "enforce_ingest_limit", enforce_limit)
    monkeypatch.setattr(repos.settings, "DATA_DIR", str(tmp_path))
    reserve_budget = AsyncMock()
    monkeypatch.setattr(repos, "reserve_provider_tokens", reserve_budget)
    with patch("app.api.routers.repos._start_background_ingestion") as dispatch:
        response = await client.post(
            "/api/v1/repos/upload",
            files={"file": ("example.zip", archive, "application/zip")},
        )

    assert response.status_code == 200
    assert enforce_limit.await_count == 2
    assert enforce_limit.await_args_list[0].args == ("test-user-id",)
    assert enforce_limit.await_args_list[1].args[0].startswith("upload-ip:")
    reserve_budget.assert_awaited_once_with(
        "test-user-id",
        "embedding",
        repos.settings.MAX_REPO_EMBEDDING_TOKENS
        * repos.settings.MAX_PROVIDER_ATTEMPTS
        * (repos.settings.MAX_INGESTION_TASK_RETRIES + 1),
    )
    dispatch.assert_called_once()
    repository = await db_session.scalar(
        select(Repository).where(Repository.id == response.json()["repo_id"])
    )
    assert repository is not None
    assert repository.status == "queued"


@pytest.mark.asyncio
async def test_zip_embedding_budget_exhaustion_returns_429_before_dispatch(
    client, db_session, monkeypatch, tmp_path
):
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("src/example.py", "def answer():\n    return 42\n")
    archive.seek(0)

    monkeypatch.setattr(repos, "enforce_ingest_limit", AsyncMock())
    monkeypatch.setattr(repos.settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        repos,
        "reserve_provider_tokens",
        AsyncMock(
            side_effect=HTTPException(
                status_code=429, detail="embedding budget exhausted"
            )
        ),
    )
    with patch("app.api.routers.repos._start_background_ingestion") as dispatch:
        response = await client.post(
            "/api/v1/repos/upload",
            files={"file": ("example.zip", archive, "application/zip")},
        )

    assert response.status_code == 429
    dispatch.assert_not_called()
    repository = await db_session.scalar(select(Repository))
    assert repository is not None
    assert repository.status == "failed"
    assert not (
        tmp_path / "users" / "test-user-id" / "repos" / repository.id / "source"
    ).exists()
