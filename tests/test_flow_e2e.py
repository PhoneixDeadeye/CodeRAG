"""Opt-in end-to-end journey against a live CodeRAG deployment.

This test performs real Git clone, embedding, chat, and streaming requests. Keep it
disabled in ordinary CI and set an explicitly budgeted small repository URL to run.
"""

import asyncio
import json
import os
import uuid

import httpx
import pytest

API_URL = os.getenv("API_URL", "http://localhost:8000/api/v1").rstrip("/")
LIVE_REPO_URL = os.getenv("CODERAG_TEST_REPO_URL")
LIVE_RUN_ENABLED = os.getenv("CODERAG_RUN_LIVE_E2E") == "1" and bool(LIVE_REPO_URL)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not LIVE_RUN_ENABLED,
    reason=(
        "Set CODERAG_RUN_LIVE_E2E=1 and CODERAG_TEST_REPO_URL to an explicitly "
        "budgeted small code repository."
    ),
)
async def test_live_registration_ingestion_cited_chat_and_stream():
    """Exercise the current public API contract without hard-coded repo assumptions."""
    api_root = API_URL.removesuffix("/api/v1")
    async with httpx.AsyncClient(timeout=45.0) as client:
        health = await client.get(f"{api_root}/health")
        assert health.status_code == 200, "CodeRAG health check failed"

        email = f"live-e2e-{uuid.uuid4().hex}@example.com"
        password = "CodeRAG-Test123!"
        registration = await client.post(
            f"{API_URL}/auth/register",
            json={"email": email, "password": password},
        )
        assert registration.status_code == 200, registration.text
        token = registration.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        ingestion = await client.post(
            f"{API_URL}/ingest",
            json={"repo_url": LIVE_REPO_URL, "repo_name": "live-e2e"},
            headers=headers,
        )
        assert ingestion.status_code == 200, ingestion.text
        repo_id = ingestion.json()["repo_id"]

        deadline = asyncio.get_running_loop().time() + float(
            os.getenv("CODERAG_LIVE_E2E_TIMEOUT", "300")
        )
        while asyncio.get_running_loop().time() < deadline:
            response = await client.get(f"{API_URL}/repos", headers=headers)
            assert response.status_code == 200, response.text
            repo = next(
                (item for item in response.json()["repos"] if item["id"] == repo_id),
                None,
            )
            assert repo is not None, "Ingested repository disappeared from the account"
            if repo["status"] == "ready":
                break
            assert repo["status"] not in {"failed", "delete_failed"}, (
                f"Repository ingestion ended in {repo['status']}"
            )
            await asyncio.sleep(2)
        else:
            pytest.fail("Repository ingestion did not reach ready before the timeout")

        chat = await client.post(
            f"{API_URL}/chat",
            json={
                "query": "What is the purpose of this repository?",
                "repo_id": repo_id,
            },
            headers=headers,
        )
        assert chat.status_code == 200, chat.text
        chat_body = chat.json()
        assert chat_body["answer"].strip(), "Chat returned an empty answer"
        assert chat_body["source_documents"], "Chat returned no source citations"
        session_id = chat_body["session_id"]
        assert session_id, "Authenticated chat did not create a session"

        events = []
        async with client.stream(
            "POST",
            f"{API_URL}/chat/stream",
            json={
                "query": "Summarize one important implementation detail.",
                "repo_id": repo_id,
                "session_id": session_id,
            },
            headers=headers,
        ) as stream:
            assert stream.status_code == 200
            async for line in stream.aiter_lines():
                if not line.startswith("data: "):
                    continue
                events.append(json.loads(line[6:]))

        assert any(event.get("type") == "token" for event in events), (
            "Stream emitted no answer tokens"
        )
        assert any(event.get("type") == "sources" for event in events), (
            "Stream emitted no source citations"
        )
        assert any(event.get("type") == "done" for event in events), (
            "Stream did not finish cleanly"
        )
        assert not any(event.get("type") == "error" for event in events), (
            "Stream returned an error event"
        )

        cleanup = await client.delete(f"{API_URL}/repos/{repo_id}", headers=headers)
        assert cleanup.status_code == 200, cleanup.text
