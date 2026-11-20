from fastapi import HTTPException
import pytest

from app.core.utils import validate_safe_path


def test_file_root_uses_directory_boundaries(tmp_path):
    root = tmp_path / "sample"
    root.mkdir()
    assert validate_safe_path(str(root), "src/file.py") == str(root / "src" / "file.py")
    with pytest.raises(HTTPException) as denied:
        validate_safe_path(str(root), "../sample-other/file.py")
    assert denied.value.status_code == 403
