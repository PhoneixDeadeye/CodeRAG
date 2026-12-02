from pathlib import Path

import pytest

from scripts.audit_lock import audit_packages


def test_materializes_pinned_requirements_and_verified_wheels(tmp_path: Path):
    lock = tmp_path / "requirements.lock"
    lock.write_text(
        "fastapi==0.123.4 \\\n    --hash=sha256:abc\n"
        "torch @ https://example.test/torch-2.15.0+cpu-cp311-cp311-win_amd64.whl"
        "#sha256=def ; python_version == '3.11'\n",
        encoding="utf-8",
    )

    assert list(audit_packages(lock)) == ["fastapi==0.123.4", "torch==2.15.0"]


def test_rejects_non_pinned_package_versions(tmp_path: Path):
    lock = tmp_path / "requirements.lock"
    lock.write_text("fastapi>=0.123\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Expected an exact version"):
        list(audit_packages(lock))


def test_rejects_wheels_without_sha256(tmp_path: Path):
    lock = tmp_path / "requirements.lock"
    lock.write_text(
        "torch @ https://example.test/torch-2.15.0-cp311-cp311-win_amd64.whl\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Unverified wheel identity"):
        list(audit_packages(lock))
