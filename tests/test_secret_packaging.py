"""Release-policy checks independent of actual credentials."""

from pathlib import Path
from subprocess import run


def test_deployment_env_files_are_excluded_from_git_and_image_contexts():
    root = Path(__file__).resolve().parents[1]
    for name in (".env.production", "frontend/.env.staging"):
        assert (
            run(["git", "check-ignore", "--no-index", "-q", name], cwd=root).returncode
            == 0
        )
    assert (
        run(
            ["git", "check-ignore", "--no-index", "-q", ".env.example"], cwd=root
        ).returncode
        == 1
    )
    for context in (root, root / "frontend"):
        rules = (context / ".dockerignore").read_text(encoding="utf-8").splitlines()
        assert {".env", ".env.*", "**/.env", "**/.env.*"} <= set(rules)


def test_runtime_images_limit_source_and_run_unprivileged():
    root = Path(__file__).resolve().parents[1]
    backend = (root / "Dockerfile").read_text()
    frontend = (root / "frontend/Dockerfile").read_text()
    assert "COPY --chown=coderag:coderag . ." not in backend
    assert "COPY app ./app" in backend
    assert "--require-hashes" in backend
    assert "USER coderag" in backend
    assert "USER nginx" in frontend
