from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import ChatSession, Repository, User, get_db
from app.tasks.ingest_task import ingest_repository_task
from app.services.auth import get_optional_user, get_current_user, get_guest_session_id
from pydantic import BaseModel, HttpUrl, field_validator
from typing import Optional
from datetime import datetime, timezone
import uuid
import os
import shutil
import logging
import re
import json
import zipfile
import tempfile
import stat
from pathlib import Path, PurePosixPath
from app.core.config import settings
from app.core.security import validate_repo_url

import app.services.rag_engine as rag_engine
from app.api.rate_limiter import enforce_ingest_limit, reserve_provider_tokens

router = APIRouter(prefix="/api/v1", tags=["repos"])
logger = logging.getLogger("CodeRAG")

logger = logging.getLogger("CodeRAG")


def _start_background_ingestion(
    repo_id: str, url: str, local_path: str, force_reindex: bool
):
    """Fire-and-forget ingestion using Celery task queue."""
    ingest_repository_task.delay(
        repo_id=repo_id,
        url=url,
        local_path=local_path,
        force_reindex=force_reindex,
    )


async def _dispatch_ingestion(
    db: AsyncSession, repo: Repository, force_reindex: bool
) -> bool:
    """Try immediate dispatch; the durable pending row is retried by Celery beat."""
    from sqlalchemy import update

    queued_at = datetime.now(timezone.utc)
    claimed = await db.execute(
        update(Repository)
        .where(Repository.id == repo.id, Repository.status == "pending")
        .values(status="queued", updated_at=queued_at)
    )
    await db.commit()
    if claimed.rowcount != 1:
        return False

    try:
        _start_background_ingestion(repo.id, repo.url, repo.local_path, force_reindex)
    except Exception as exc:
        await db.execute(
            update(Repository)
            .where(
                Repository.id == repo.id,
                Repository.status == "queued",
                Repository.updated_at == queued_at,
            )
            .values(status="pending", updated_at=datetime.now(timezone.utc))
        )
        await db.commit()
        logger.warning(
            "Ingestion dispatch deferred for repository %s (%s)",
            repo.id,
            type(exc).__name__,
        )
        return False
    return True


# -- Models --
class IngestRequest(BaseModel):
    repo_url: HttpUrl
    repo_name: Optional[str] = None
    force_reindex: bool = False

    @field_validator("repo_url")
    @classmethod
    def validate_github_url(cls, v):
        """Ensure only safe allowlisted repository URLs are accepted."""
        url_str = str(v)
        validate_repo_url(url_str)
        return v


# -- Helpers --
def get_user_repo_path(user_id: str, repo_id: str) -> str:
    return os.path.join(settings.DATA_DIR, "users", user_id, "repos", repo_id, "source")


def get_user_vector_path(user_id: str, repo_id: str) -> str:
    return os.path.join(
        settings.DATA_DIR, "users", user_id, "repos", repo_id, "vectors"
    )


def get_guest_repo_path(guest_id: str, repo_id: str) -> str:
    """Guest repos are stored in a separate directory."""
    return os.path.join(
        settings.DATA_DIR, "guests", guest_id, "repos", repo_id, "source"
    )


def get_guest_vector_path(guest_id: str, repo_id: str) -> str:
    return os.path.join(
        settings.DATA_DIR, "guests", guest_id, "repos", repo_id, "vectors"
    )


# -- Endpoints --
@router.get("/config")
async def get_config(
    db: AsyncSession = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    """Returns SaaS configuration and active repo."""
    from sqlalchemy import select, desc

    if user:
        result = await db.execute(
            select(Repository)
            .where(Repository.user_id == user.id)
            .order_by(desc(Repository.updated_at))
        )
        active_repo = result.scalars().first()
    else:
        active_repo = None

    return {
        "current_repo": active_repo.id if active_repo else None,
        "is_guest": user is None,
        "use_local_llm": False,
    }


def _get_repo_chunk_count(repo: Repository) -> int:
    """Helper to get chunk count from stats file."""
    try:
        if not repo.local_path:
            return 0
        stats_path = os.path.join(os.path.dirname(repo.local_path), "stats.json")
        if os.path.exists(stats_path):
            with open(stats_path, "r") as f:
                return json.load(f).get("chunk_count", 0)
    except Exception:
        return 0
    return 0


@router.get("/repos")
async def list_repos(
    db: AsyncSession = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
    guest_id: Optional[str] = Depends(get_guest_session_id),
):
    """List repositories."""
    from sqlalchemy import select, desc

    repos = []
    active_repo = None

    if user:
        result = await db.execute(
            select(Repository).where(Repository.user_id == user.id)
        )
        repos = result.scalars().all()

        result_active = await db.execute(
            select(Repository)
            .where(Repository.user_id == user.id)
            .order_by(desc(Repository.updated_at))
        )
        active_repo = result_active.scalars().first()
    else:
        if guest_id:
            result = await db.execute(
                select(Repository).where(Repository.guest_id == guest_id)
            )
            repos = result.scalars().all()

            result_active = await db.execute(
                select(Repository)
                .where(Repository.guest_id == guest_id)
                .order_by(desc(Repository.updated_at))
            )
            active_repo = result_active.scalars().first()

    return {
        "repos": [
            {
                "id": r.id,
                "name": r.name,
                "url": r.url,
                "source_revision": r.source_revision,
                "status": r.status,
                "created_at": r.created_at,
                "updated_at": r.updated_at,
                "chunk_count": _get_repo_chunk_count(r),
            }
            for r in repos
        ],
        "active": {
            "id": active_repo.id,
            "name": active_repo.name,
            "url": active_repo.url,
            "source_revision": active_repo.source_revision,
            "status": active_repo.status,
            "created_at": active_repo.created_at,
            "updated_at": active_repo.updated_at,
            "chunk_count": _get_repo_chunk_count(active_repo),
        }
        if active_repo
        else None,
        "is_guest": user is None,
    }


@router.post("/repos/{repo_id}/archive")
async def archive_repository(
    repo_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Soft-archive a ready indexed version while preserving its evidence."""
    from sqlalchemy import select, update

    repo = await db.scalar(
        select(Repository).where(
            Repository.id == repo_id, Repository.user_id == user.id
        )
    )
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    result = await db.execute(
        update(Repository)
        .where(
            Repository.id == repo_id,
            Repository.user_id == user.id,
            Repository.status == "ready",
        )
        .values(status="archived", updated_at=datetime.now(timezone.utc))
    )
    await db.commit()
    if result.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Only a ready repository version can be archived.",
        )
    return {"status": "archived", "repo_id": repo_id}


@router.post("/repos/{repo_id}/restore")
async def restore_repository(
    repo_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Restore an archived version only when its source and complete index remain."""
    from sqlalchemy import select, update

    repo = await db.scalar(
        select(Repository).where(
            Repository.id == repo_id,
            Repository.user_id == user.id,
            Repository.status == "archived",
        )
    )
    if not repo:
        raise HTTPException(status_code=404, detail="Archived repository not found")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", user.id) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,128}", repo.id
    ):
        raise HTTPException(status_code=409, detail="The repository path is invalid.")
    data_root = Path(settings.DATA_DIR).resolve()
    expected_repo_dir = data_root / "users" / user.id / "repos" / repo.id
    expected_source = expected_repo_dir / "source"
    if any(
        directory.is_symlink()
        for directory in (
            data_root / "users",
            data_root / "users" / user.id,
            data_root / "users" / user.id / "repos",
            expected_repo_dir,
            expected_source,
        )
    ):
        raise HTTPException(status_code=409, detail="The repository path is unsafe.")
    if (
        not repo.local_path
        or Path(repo.local_path).resolve() != expected_source.resolve()
        or not expected_source.is_dir()
    ):
        raise HTTPException(
            status_code=409,
            detail="The indexed source checkout is missing; re-ingest this revision.",
        )
    if not repo.vector_collection_name or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,128}", repo.vector_collection_name
    ):
        raise HTTPException(status_code=409, detail="The repository index is invalid.")

    stats_path = expected_repo_dir / "stats.json"
    if stats_path.is_symlink():
        raise HTTPException(
            status_code=409, detail="The repository index metadata is unsafe."
        )
    try:
        expected_chunks = int(json.loads(stats_path.read_text("utf-8"))["chunk_count"])
        client = rag_engine.get_qdrant_client()
        if not client.collection_exists(repo.vector_collection_name):
            raise HTTPException(
                status_code=409,
                detail="The vector index is missing; re-ingest this revision.",
            )
        indexed_chunks = client.count(repo.vector_collection_name, exact=True).count
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="Repository index verification is unavailable."
        ) from exc
    if expected_chunks <= 0 or indexed_chunks < expected_chunks:
        raise HTTPException(
            status_code=409,
            detail="The vector index is incomplete; re-ingest this revision.",
        )

    result = await db.execute(
        update(Repository)
        .where(
            Repository.id == repo_id,
            Repository.user_id == user.id,
            Repository.status == "archived",
        )
        .values(status="ready", updated_at=datetime.now(timezone.utc))
    )
    await db.commit()
    if result.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Repository state changed while it was being restored.",
        )
    return {"status": "ready", "repo_id": repo_id}


@router.post("/ingest")
async def ingest_repo(
    request: IngestRequest,
    connection: Request,
    db: AsyncSession = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
    guest_id: Optional[str] = Depends(get_guest_session_id),
):
    """Start ingestion process for a new repository or re-index an existing one."""
    from sqlalchemy import select

    owner_id = user.id if user else guest_id
    if not owner_id:
        raise HTTPException(status_code=401, detail="Start a guest session or sign in.")

    if not user:
        await enforce_ingest_limit(f"guest-ip:{connection.client.host}")
    tenant_id = (user.organization_id or user.id) if user else f"guest:{owner_id}"
    await enforce_ingest_limit(tenant_id)

    existing_repo = None
    if user:
        result = await db.execute(
            select(Repository).where(
                Repository.user_id == user.id,
                Repository.url == str(request.repo_url),
                Repository.status != "archived",
            )
        )
        existing_repo = result.scalars().first()

    if existing_repo and not request.force_reindex:
        return {
            "status": "success",
            "message": "Repo already exists",
            "repo_id": existing_repo.id,
        }

    budget_principal = user.id if user else f"guest:{owner_id}"
    await reserve_provider_tokens(
        budget_principal,
        "embedding",
        settings.MAX_REPO_EMBEDDING_TOKENS
        * settings.MAX_PROVIDER_ATTEMPTS
        * (settings.MAX_INGESTION_TASK_RETRIES + 1),
    )

    repo_id = str(uuid.uuid4())
    raw_name = request.repo_name or str(request.repo_url).split("/")[-1]
    repo_name = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", raw_name)

    if user:
        local_path = get_user_repo_path(user.id, repo_id)
    else:
        local_path = get_guest_repo_path(owner_id, repo_id)

    vector_collection_name = repo_id

    new_repo = Repository(
        id=repo_id,
        organization_id=user.organization_id if user else None,
        user_id=user.id if user else None,
        guest_id=None if user else owner_id,
        name=repo_name,
        url=str(request.repo_url),
        local_path=local_path,
        vector_collection_name=vector_collection_name,
        status="pending",
    )
    db.add(new_repo)
    await db.commit()

    # Fire-and-forget background ingestion (no Celery/Redis required)
    dispatched = await _dispatch_ingestion(db, new_repo, request.force_reindex)

    return {
        "status": "success",
        "message": (
            "Ingestion started" if dispatched else "Ingestion queued for retry"
        ),
        "repo_id": repo_id,
        "is_guest": user is None,
    }


@router.delete("/repos/{repo_id}")
async def delete_repo(
    repo_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Delete a repository and all associated data."""
    from sqlalchemy import select, update

    result = await db.execute(
        select(Repository).where(
            Repository.user_id == user.id, Repository.id == repo_id
        )
    )
    repo = result.scalars().first()

    if not repo:
        raise HTTPException(status_code=404, detail="Repo not found")

    # Claim deletion with a compare-and-set. The ingestion worker uses the same
    # pending/queued -> cloning transition, so exactly one operation wins a race.
    deletable_states = [
        "pending",
        "queued",
        "ready",
        "failed",
        "delete_failed",
        "archived",
    ]
    claimed = await db.execute(
        update(Repository)
        .where(
            Repository.user_id == user.id,
            Repository.id == repo_id,
            Repository.status.in_(deletable_states),
        )
        .values(status="deleting", updated_at=datetime.now(timezone.utc))
    )
    await db.commit()
    if claimed.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Repository ingestion is active. Retry deletion after it finishes.",
        )
    await db.refresh(repo)

    try:
        collection = repo.vector_collection_name
        if collection:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", collection):
                raise ValueError("Repository has an invalid vector collection name")
            client = rag_engine.get_qdrant_client()
            if client.collection_exists(collection):
                client.delete_collection(collection)
            rag_engine.clear_qa_chain_cache(collection)
            (Path(settings.DATA_DIR) / f"bm25_{collection}.json").unlink(
                missing_ok=True
            )

        data_root = Path(settings.DATA_DIR).resolve()
        expected_repo_dir = data_root / "users" / user.id / "repos" / repo.id
        # Do not let a corrupt row or an unexpected symlink redirect recursive
        # cleanup outside this account's storage subtree.
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", user.id) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,128}", repo.id
        ):
            raise ValueError("Repository owner or ID is invalid")
        for directory in (
            data_root / "users",
            data_root / "users" / user.id,
            data_root / "users" / user.id / "repos",
            expected_repo_dir,
        ):
            if directory.is_symlink():
                raise ValueError("Repository storage path contains a symlink")
        if not expected_repo_dir.resolve().is_relative_to(data_root):
            raise ValueError("Repository storage path is outside DATA_DIR")
        expected_source = expected_repo_dir / "source"
        if (
            repo.local_path
            and Path(repo.local_path).resolve() != expected_source.resolve()
        ):
            raise ValueError("Repository path is outside its assigned storage root")
        if expected_repo_dir.exists():
            shutil.rmtree(expected_repo_dir)

        # Chat transcripts can contain source excerpts. Delete those with the
        # repository so removing a private repository removes its derived data.
        sessions = await db.scalars(
            select(ChatSession).where(ChatSession.repo_id == repo.id)
        )
        for session in sessions:
            await db.delete(session)
        await db.delete(repo)
        await db.commit()
        return {"status": "success"}
    except Exception as exc:
        await db.rollback()
        repo = await db.get(Repository, repo_id)
        if repo is not None:
            repo.status = "delete_failed"
            await db.commit()
        logger.exception("Repository deletion incomplete for %s", repo_id)
        raise HTTPException(
            status_code=503,
            detail="Repository deletion is incomplete. Retry deletion to finish cleanup.",
        ) from exc


MAX_ZIP_SIZE = 100 * 1024 * 1024  # 100 MB limit
MAX_ZIP_FILES = 10_000
MAX_ZIP_EXTRACTED_SIZE = settings.MAX_REPO_CHECKOUT_BYTES
MAX_ZIP_COMPRESSION_RATIO = 100


@router.post("/repos/upload")
async def upload_repo_zip(
    connection: Request,
    file: UploadFile = File(...),
    repo_name: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Upload a ZIP file containing a repository."""
    if not file.filename or not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only ZIP files are accepted")

    # ZIP ingestion can trigger the same expensive embedding work as a remote
    # clone, so it must consume the per-organization quota as well.
    await enforce_ingest_limit(user.organization_id or user.id)
    client_host = connection.client.host if connection.client else "unknown"
    await enforce_ingest_limit(f"upload-ip:{client_host}")

    repo_id = str(uuid.uuid4())
    raw_name = repo_name or file.filename.replace(".zip", "")
    safe_name = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", raw_name)

    local_path = get_user_repo_path(user.id, repo_id)
    vector_collection_name = repo_id

    new_repo = Repository(
        id=repo_id,
        organization_id=user.organization_id,
        user_id=user.id,
        name=safe_name,
        url=f"upload://{safe_name}",
        local_path=local_path,
        vector_collection_name=vector_collection_name,
        status="extracting",
    )
    db.add(new_repo)
    await db.commit()

    tmp_path: Optional[str] = None
    try:
        os.makedirs(local_path, exist_ok=True)

        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
            tmp_path = tmp.name
            uploaded_size = 0
            while content := await file.read(1024 * 1024):
                uploaded_size += len(content)
                if uploaded_size > MAX_ZIP_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail=f"ZIP file is too large (max {MAX_ZIP_SIZE // 1024 // 1024}MB)",
                    )
                tmp.write(content)

        with zipfile.ZipFile(tmp_path, "r") as zip_ref:
            members = zip_ref.infolist()
            if len(members) > MAX_ZIP_FILES:
                raise HTTPException(
                    status_code=400, detail="ZIP contains too many files"
                )

            expected_size = sum(member.file_size for member in members)
            if expected_size > MAX_ZIP_EXTRACTED_SIZE:
                raise HTTPException(
                    status_code=400, detail="ZIP expands beyond the allowed size"
                )

            destination_root = Path(local_path).resolve()
            extracted_size = 0
            for member in members:
                member_path = PurePosixPath(member.filename.replace("\\", "/"))
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise HTTPException(
                        status_code=400, detail="ZIP contains an unsafe path"
                    )
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise HTTPException(
                        status_code=400, detail="ZIP contains symbolic links"
                    )
                if (
                    member.compress_size
                    and member.file_size / member.compress_size
                    > MAX_ZIP_COMPRESSION_RATIO
                ):
                    raise HTTPException(
                        status_code=400, detail="ZIP compression ratio is too high"
                    )

                destination = (destination_root / Path(*member_path.parts)).resolve()
                if (
                    destination != destination_root
                    and destination_root not in destination.parents
                ):
                    raise HTTPException(
                        status_code=400, detail="ZIP contains an unsafe path"
                    )

                if member.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue

                destination.parent.mkdir(parents=True, exist_ok=True)
                with (
                    zip_ref.open(member, "r") as source,
                    open(destination, "wb") as target,
                ):
                    while chunk := source.read(1024 * 1024):
                        extracted_size += len(chunk)
                        if extracted_size > MAX_ZIP_EXTRACTED_SIZE:
                            raise HTTPException(
                                status_code=400,
                                detail="ZIP expands beyond the allowed size",
                            )
                        target.write(chunk)

        new_repo.status = "pending"
        await reserve_provider_tokens(
            user.id,
            "embedding",
            settings.MAX_REPO_EMBEDDING_TOKENS
            * settings.MAX_PROVIDER_ATTEMPTS
            * (settings.MAX_INGESTION_TASK_RETRIES + 1),
        )
        await db.commit()

        # Fire-and-forget background ingestion (upload:// URL handled by ingest.py)
        dispatched = await _dispatch_ingestion(db, new_repo, True)

        return {
            "status": "success",
            "message": (
                "ZIP uploaded and indexing started"
                if dispatched
                else "ZIP uploaded and queued for retry"
            ),
            "repo_id": repo_id,
            "repo_name": safe_name,
        }

    except HTTPException:
        new_repo.status = "failed"
        await db.commit()
        shutil.rmtree(local_path, ignore_errors=True)
        raise
    except Exception as e:
        new_repo.status = "failed"
        await db.commit()
        logger.error(f"ZIP upload error: {e}")
        raise HTTPException(
            status_code=500, detail="Failed to process ZIP file. Please try again."
        )
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
