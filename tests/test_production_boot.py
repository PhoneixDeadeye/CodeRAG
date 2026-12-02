"""Run production settings in a new interpreter, isolated from developer dotenv files."""

import os
from pathlib import Path
import subprocess
import sys


def production_process(tmp_path, code, **overrides):
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA"}
    }
    env.update(
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        ENV="production",
        ENABLE_HSTS="true",
        FRONTEND_URL="https://code.example.org",
        CORS_ORIGINS="https://code.example.org",
        TRUSTED_HOSTS="code.example.org",
        GIT_HOST_ALLOWLIST="github.com,www.github.com",
        SECRET_KEY="synthetic-process-only-test-credential-12345",
        GOOGLE_API_KEY="disposable-offline-fixture",
    )
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=90,
    )


def test_deployment_environment_boots_and_checks_real_probe_host(tmp_path):
    result = production_process(
        tmp_path,
        """
from fastapi.testclient import TestClient
from app.api.main import app
from app.core.config import settings
assert settings.GIT_HOST_ALLOWLIST == ['github.com', 'www.github.com']
client = TestClient(app)
assert client.get('/healthz', headers={'Host':'code.example.org'}).status_code == 200
assert client.get('/healthz', headers={'Host':'unknown.example.org'}).status_code == 400
""",
    )
    assert result.returncode == 0, result.stderr


def test_production_debug_rejected(tmp_path):
    result = production_process(
        tmp_path, "from app.core.config import settings", DEBUG="true"
    )
    assert result.returncode != 0 and "DEBUG must be false" in result.stderr
