# Release status

**Public launch is on hold.** This is the first remediation checkpoint after the audit and roadmap. No production deployment, release tag, live model evaluation or restore drill has occurred.

| Change | Verification | Residual risk |
|---|---|---|
| Git history and comparisons now require the repository owner's account (`b23498d`). | `python -m pytest -q tests/test_git_history_access.py` — 3 passed, including a real local Git checkout. | Guest access to stored history requires a verified guest ownership model. Other guest-capable routes remain in scope for audit finding 02. |
| API bearer resolution rejects refresh tokens and newly issued access tokens carry an explicit purpose (`cf5742f`). | `python -m pytest -q tests/test_token_purpose.py` in the final suite. | Old access tokens without a purpose retain their original lifetime. Mutable subjects and concurrent refresh rotation remain open. |
| Repository path validation uses resolved directory ancestry (`576a365`). | `python -m pytest -q tests/test_repo_paths.py` in the final suite. | Independent recursive readers require their own root, symlink and resource controls. |
| Production environment variants are excluded from Git and both image contexts (`ae22d87`). | `python -m pytest -q tests/test_secret_packaging.py` in the final suite. | This verifies Git behavior and ignore rules. An image-content scan and a production boot still require a container runtime. |

Backend baseline: 115 passed, 1 skipped. After repairs: **121 passed, 1 skipped** (`HF_HUB_OFFLINE=1 DISTRIBUTED_RATE_LIMITING=false python -m pytest -q --tb=short`). The skipped external flow requires a running backend. Frontend unit tests remained **22 passed** (`npm --prefix frontend test -- --run --maxWorkers=1`). Ruff checked app, tests and scripts successfully and reported **86 files already formatted**.

The full Playwright, dependency, coverage, Lighthouse and retrieval baselines are recorded in AUDIT.md with commands and test conditions. Those baseline measurements precede the four fixes. There is no measured improvement yet in dependency severity, browser success rate, retrieval quality or performance. See PLAN.md for the remaining acceptance gates and external prerequisites.
