import git
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.main import app
from app.core.database import Repository


async def test_persisted_git_history_requires_login():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        history = await client.get(
            "/api/v1/diff/file-history/fixture", params={"file_path": "sample.py"}
        )
        diff = await client.post(
            "/api/v1/diff/compare-commits",
            params={"repo_id": "fixture", "commit1": "HEAD", "commit2": "HEAD"},
        )
    assert history.status_code == diff.status_code == 401


@pytest.mark.parametrize(
    "owner, expected", [("test-user-id", 200), ("other-owner", 404)]
)
async def test_history_and_compare_enforce_repository_owner(
    client, db_session, tmp_path, owner, expected
):
    checkout = git.Repo.init(tmp_path)
    author = git.Actor("Fixture Author", "fixture@example.test")
    source = tmp_path / "sample.py"
    commits = []
    for value in (1, 2):
        source.write_text(f"value = {value}\n", encoding="utf-8")
        checkout.index.add(["sample.py"])
        commits.append(
            checkout.index.commit(
                f"revision {value}", author=author, committer=author
            ).hexsha
        )
    checkout.close()
    repo = Repository(id="fixture-repo", user_id=owner, local_path=str(tmp_path))
    db_session.add(repo)
    await db_session.commit()
    history = await client.get(
        "/api/v1/diff/file-history/fixture-repo", params={"file_path": "sample.py"}
    )
    diff = await client.post(
        "/api/v1/diff/compare-commits",
        params={"repo_id": repo.id, "commit1": commits[0], "commit2": commits[1]},
    )
    assert history.status_code == diff.status_code == expected
    if expected == 200:
        assert len(history.json()["commits"]) == 2
        assert "+value = 2" in diff.json()["diff"]
