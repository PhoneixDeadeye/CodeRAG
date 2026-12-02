import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
from fastapi import HTTPException
import logging

logger = logging.getLogger("CodeRAG")


def validate_safe_path(base_path: str, requested_path: str) -> str:
    """Validate that requested path is within base directory (prevent path traversal)."""
    base_real = os.path.realpath(base_path)
    # Ensure requested path doesn't have leading slashes that might reset join point
    safe_req = requested_path.lstrip("/\\")
    requested_real = os.path.realpath(os.path.join(base_path, safe_req))

    if not Path(requested_real).is_relative_to(base_real):
        logger.warning(f"Path traversal attempt detected: {requested_path}")
        raise HTTPException(
            status_code=403, detail="Access denied: Path traversal detected"
        )

    return requested_real


def generate_github_link(
    repo_url: str,
    file_path: str,
    start_line: int = 0,
    end_line: int = 0,
    source_revision: str | None = None,
) -> str:
    """Build a source link pinned to the exact commit used for indexing."""
    if (
        not repo_url
        or not source_revision
        or not re.fullmatch(r"[0-9a-fA-F]{40}", source_revision)
    ):
        return ""

    try:
        parsed = urlsplit(repo_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "github.com"
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            return ""
    except ValueError:
        return ""

    repo_parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(repo_parts) != 2:
        return ""
    owner, repository = repo_parts
    if repository.endswith(".git"):
        repository = repository[:-4]
    if not owner or not repository:
        return ""

    clean_path = file_path.replace("\\", "/").lstrip("/")
    path_parts = clean_path.split("/")
    if not clean_path or any(part in {"", ".", ".."} for part in path_parts):
        return ""
    encoded_path = "/".join(quote(part, safe="") for part in path_parts)
    base = (
        "https://github.com/"
        f"{quote(owner, safe='')}/{quote(repository, safe='')}/blob/"
        f"{source_revision.lower()}/{encoded_path}"
    )
    if isinstance(start_line, int) and start_line > 0:
        link = base + f"#L{start_line}"
        if isinstance(end_line, int) and end_line > start_line:
            link += f"-L{end_line}"
        return link
    return base
