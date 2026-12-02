"""Repository inputs are bounded before source parsing and embedding."""

import pytest

from app.core.config import settings
from app.services.ingest import IngestionRejectedError, check_repository_checkout


def test_checkout_size_limit_applies_to_account_ingestion(tmp_path, monkeypatch):
    (tmp_path / "source.py").write_bytes(b"x" * 33)
    monkeypatch.setattr(settings, "MAX_REPO_CHECKOUT_BYTES", 32)

    with pytest.raises(IngestionRejectedError, match="configured size"):
        check_repository_checkout(str(tmp_path))


def test_checkout_file_count_limit_applies_to_all_ingestion(tmp_path, monkeypatch):
    for name in ("one.py", "two.py", "three.py"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    monkeypatch.setattr(settings, "MAX_REPO_CHECKOUT_BYTES", 1024)
    monkeypatch.setattr(settings, "MAX_REPO_CHECKOUT_ENTRIES", 2)

    with pytest.raises(IngestionRejectedError, match="configured size"):
        check_repository_checkout(str(tmp_path))


def test_checkout_symlink_is_rejected_before_parsing(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.py"
    outside.write_text("private = True", encoding="utf-8")
    try:
        (tmp_path / "source.py").symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is unavailable: {exc}")

    with pytest.raises(IngestionRejectedError, match="symbolic links"):
        check_repository_checkout(str(tmp_path))
