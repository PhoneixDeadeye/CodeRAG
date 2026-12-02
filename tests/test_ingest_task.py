"""Failure semantics for background repository ingestion."""

import pytest

from app.tasks import ingest_task


def test_retry_does_not_write_an_invalid_failure_result(monkeypatch):
    async def fail_ingestion(**_kwargs):
        raise RuntimeError("index unavailable")

    monkeypatch.setattr(ingest_task, "_run_ingestion", fail_ingestion)

    states = []

    def update_state(**kwargs):
        states.append(kwargs)

    def retry(*, exc):
        raise exc

    monkeypatch.setattr(
        ingest_task.ingest_repository_task, "update_state", update_state
    )
    monkeypatch.setattr(ingest_task.ingest_repository_task, "retry", retry)
    with pytest.raises(RuntimeError, match="index unavailable"):
        ingest_task.ingest_repository_task.run("repo", "upload://repo", "/tmp/repo")

    assert states == [
        {
            "state": "PROGRESS",
            "meta": {
                "step": "cloning",
                "progress": 10,
                "message": "Cloning repository...",
            },
        }
    ]
