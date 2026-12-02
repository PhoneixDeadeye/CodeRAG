"""Run inside the backend container of a disposable fake-provider Compose stack."""

import io
import json
from secrets import token_hex, token_urlsafe
import time
from urllib.parse import urlsplit
from zipfile import ZipFile

import httpx

from app.core.config import settings


def main():
    if settings.DEFAULT_LLM_PROVIDER != "fake" or not settings.ALLOW_FAKE_PROVIDER:
        raise RuntimeError("The deployment smoke requires the deterministic provider.")
    headers = {"Host": urlsplit(settings.FRONTEND_URL).hostname}
    with httpx.Client(
        base_url="http://frontend:8080", headers=headers, timeout=30
    ) as api:
        assert api.get("/healthz").raise_for_status().json()["status"] == "healthy"
        assert api.get("/readyz").raise_for_status().json()["status"] == "ready"

        guest = api.post("/api/v1/guest/sessions").raise_for_status().json()["token"]
        guest_headers = {"X-Guest-Session-ID": guest}
        assert (
            api.get("/api/v1/repos", headers=guest_headers)
            .raise_for_status()
            .json()["repos"]
            == []
        )

        account = {
            "email": f"smoke-{token_hex(8)}@example.com",
            "password": "Aa1!" + token_urlsafe(16),
        }
        auth = api.post("/api/v1/auth/register", json=account).raise_for_status().json()
        api.headers["Authorization"] = "Bearer " + auth["access_token"]
        archive = io.BytesIO()
        with ZipFile(archive, "w") as fixture:
            fixture.writestr(
                "fixture.py", 'def greet():\n    return "smoke greeting"\n'
            )
        upload = api.post(
            "/api/v1/repos/upload",
            files={"file": ("fixture.zip", archive.getvalue(), "application/zip")},
        )
        repo_id = upload.raise_for_status().json()["repo_id"]
        deadline = time.monotonic() + 180
        while True:
            repos = api.get("/api/v1/repos").raise_for_status().json()["repos"]
            repo = next(repo for repo in repos if repo["id"] == repo_id)
            if repo["status"] == "ready":
                break
            if repo["status"] == "failed" or time.monotonic() >= deadline:
                raise RuntimeError(
                    f"Worker did not index the uploaded fixture. Last status {repo['status']}"
                )
            time.sleep(1)

        question = {"repo_id": repo_id, "query": "What does greet return?"}
        answer = api.post("/api/v1/chat", json=question).raise_for_status().json()
        assert answer["answer"] == "Deterministic smoke-test answer."
        assert any(
            doc["metadata"]["source"].endswith("fixture.py")
            for doc in answer["source_documents"]
        )
        session_id = answer["session_id"]
        stream = api.post(
            "/api/v1/chat/stream", json={**question, "session_id": session_id}
        ).raise_for_status()
        events = [
            json.loads(line[6:])
            for line in stream.iter_lines()
            if line.startswith("data: ")
        ]
        assert events[0] == {"type": "session_id", "content": session_id}
        assert events[-1]["type"] == "done"
        assert (
            "".join(e["content"] for e in events if e["type"] == "token")
            == answer["answer"]
        )
        assert any(e["type"] == "sources" and e["content"] for e in events)
        exported = (
            api.get(f"/api/v1/export/sessions/{session_id}/json")
            .raise_for_status()
            .json()
        )
        assert [m["role"] for m in exported["messages"]] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
        print(
            "Passed proxy probes, guest issuance, registration, ZIP indexing, cited chat, streaming and export."
        )


if __name__ == "__main__":
    main()
