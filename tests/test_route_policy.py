"""Compare the reviewed route matrix with FastAPI's actual registrations."""

from pathlib import Path

from fastapi.routing import iter_route_contexts

from app.api.main import app


def test_every_route_has_its_reviewed_policy():
    doc = Path(__file__).resolve().parents[1] / "docs" / "authorization.md"
    policies = {}
    for line in doc.read_text(encoding="utf-8").splitlines():
        if line.startswith("| `"):
            endpoint, guard, *_ = (
                cell.strip().strip("`") for cell in line.strip("|").split("|")
            )
            assert endpoint not in policies
            policies[endpoint] = guard
    observed = set()
    for route in iter_route_contexts(app.routes):
        dependencies = {
            d.call.__name__
            for d in getattr(getattr(route, "dependant", None), "dependencies", [])
        }
        for method in getattr(route, "methods", None) or ["WS"]:
            key = f"{method} {route.path}"
            observed.add(key)
            assert key in policies, f"Document and review the policy for {key}"
            guard = policies[key]
            if guard not in {"public", "handshake"}:
                assert set(guard.split(" + ")) <= dependencies, key
            if guard == "handshake":
                assert (
                    method == "WS"
                    and route.endpoint.__name__ == "websocket_ingestion_progress"
                )
    # Documentation endpoints can be disabled by production settings.
    assert set(policies) - observed <= {
        f"{m} {p}"
        for m in ("GET", "HEAD")
        for p in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")
    }
