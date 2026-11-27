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

## Reverified baseline, 21 November 2026

The measured source is the contributor checkpoint `f3bdd0d` on `codex/launch-hardening`, branched from `c11327c` with the local budget safeguard `057ae2c`. The checkpoint includes the previously uncommitted product and test sources. Gitleaks scanned its staged diff (250,501 bytes) and found zero matches. No hosted deployment or paid model call was made.

| Measurement | Command at checkpoint | Observed output |
|---|---|---|
| Python suite and statement coverage | `python -m coverage run --source=app -m pytest -q -rs --tb=short`, then `python -m coverage report` and `python -m coverage report --include="*/app/core/*"` | 121 passed, 1 skipped, 1 SDK warning. The skipped test requires explicit live-provider opt-in. Backend 4,284 statements, 2,294 missed, 46%. Core 712 statements, 239 missed, 66%. The previous core measurement (711 statements, 246 missed, 65%) predates the authorization and path fixes and their tests. |
| Frontend unit/coverage | `npm --prefix frontend test -- --run --maxWorkers=1 --coverage.enabled --coverage.provider=v8 --coverage.reporter=text-summary "--coverage.include=src/**/*.{ts,tsx}"` | Vitest and coverage-v8 4.1.12. 5 files, 22 passed. Statements 438/2,412 (18.15%), branches 12.81%, functions 12.76%, lines 18.97%. |
| Production assets | `npm --prefix frontend run build` | TypeScript and Vite passed. Entry 333.30 kB, gzip 103.63 kB. Chat 187.42 kB, gzip 56.54 kB. |
| Browser suite | `npm test -- --reporter=line --workers=3 --retries=0 --timeout=20000 --global-timeout=600000` | 16 passed, 56 failed, 8 skipped, 2.9 minutes. Firefox and WebKit launch failures and Chromium guest journey failures persist. |
| Dependencies | `trivy fs --scanners vuln --severity HIGH,CRITICAL --skip-dirs .venv --skip-dirs node_modules --skip-dirs frontend/node_modules --skip-dirs data --skip-dirs vectorstore .`, then `npm --prefix frontend audit --json` | Trivy 0.76.2, requirements.txt 4 Critical and 43 High. Frontend lock 0 High/Critical. npm audit 0 at every severity. |
| Lighthouse | `python -m http.server 24879 --bind 127.0.0.1 --directory frontend/dist`, then `lighthouse http://127.0.0.1:24879 --quiet --chrome-flags="--headless" --output=json` | Lighthouse 12.8.2, local mobile profile. Both Edge and Playwright Chromium lacked a usable largest-contentful-paint event in simulated throttling (NO_LCP). No comparable performance score to the historical 69. Accessibility 84, best practices 96, SEO 100. A separate Edge run with `--throttling-method=devtools` measured performance 58, accessibility 84, best practices 96 and SEO 100. |
| Sparse retrieval | `python -c "from unittest.mock import mock_open,patch; import scripts.benchmark_retrieval as b; patch.object(b,'open',mock_open(),create=True).start(); b.run_retrieval_benchmark()"` | 54 files, 409 chunks, 12 questions. Hit@1/3/5/10 = 0.50/0.75/0.8333/1.00, MRR 0.6696. The prior source indexed 408 chunks and obtained 0.6716. The corpus is the changing application source. The patched report writer preserves the original result file. |

Use npm.cmd on Windows. For the Python suite set ENV=test, HF_HUB_OFFLINE=1, DISTRIBUTED_RATE_LIMITING=false, and a disposable nonempty GOOGLE_API_KEY for the mocked model factory. For the browser suite use CI=1, clear provider keys, put the repository virtual environment on PATH and set SQL_ALCHEMY_DATABASE_URL to sqlite+aiosqlite:/// followed by an absolute temporary file path. Initialize that file with `python -c "import sys; from sqlalchemy import create_engine; from app.core.database import Base; Base.metadata.create_all(create_engine('sqlite:///'+sys.argv[1]))" <absolute-file-path>` before running Playwright. Keep the database outside its output directory. Install matching @vitest/coverage-v8 to reproduce the frontend coverage run. These are local measurements on a Windows workstation.

## Guest ownership and production boot checkpoint

Guest repositories previously used the account-owner column for a browser-selected ID. The branch now issues 24-hour signed tokens, checks the current generation and expiry, rate-limits issuance and guest activity, and uses separate PostgreSQL owner foreign keys with an exclusive-owner constraint. Sign-in discards server guest access. See [the ownership decision](docs/adr/0002-guest-ownership.md) and [the route matrix](docs/authorization.md). Commits 0166749, abc06c6, 679352a, 1825f5b and 166492b cover storage, HTTP, the browser client, fixtures and route inventory.

The initial identity tests reported three failures. The first run on PostgreSQL then exposed incompatible UTC timestamp binds. A separate denial test observed five persisted chats after a request that started with four. Commit 429de80 moved the authorization check before persistence. The positive HTTP retrieval test next failed with HTTP 503 because the cached chain copied only serializable fields. Commit 8c2967f preserved its runtime callbacks. Commit 631c932 added expiry cleanup and parsing limits. Generation-zero quarantine preserves uncertain legacy data for review.

The service contract run passed **12 tests** using a disposable PostgreSQL 18.7 database and a separate Qdrant 1.20.1 server. The browser was represented by HTTP clients. Only the model and embeddings were deterministic substitutes. Two distinct Qdrant collections contained different markers. Each guest's actual HTTP chat result cited only its own marker. The four-principal test exercised each owner/foreign-owner pairing, including files, symbols, diffs, search, chat, history, message writes, exports and deletion. Another test counted organization-scoped usage. The cleanup test used Qdrant's in-process implementation. A dedicated migration drill passed fresh upgrade, empty downgrade, preservation of a legitimate account row, quarantine of two legacy rows and refusal of a data-losing downgrade.

Reproduce on an empty disposable database by setting SQL_ALCHEMY_DATABASE_URL and CODERAG_TEST_POSTGRES_URL to its asyncpg URL and CODERAG_TEST_QDRANT_URL to the private Qdrant service. Run the following from the repository root:

```sh
python -m alembic upgrade head
python -m scripts.check_guest_migration
python -m pytest -q tests/test_guest_identity.py tests/test_guest_retention.py tests/test_tenant_boundaries.py tests/test_token_purpose.py tests/integration/test_rag_flow.py::test_guest_retrieval_returns_only_its_own_chunks
```

Commit 3bc4303 repaired CSV environment parsing, added /healthz and /readyz, set the real probe Host, corrected the Qdrant HTTP readiness probe, fixed Nginx build-time upstream resolution, and tracked the documented verifier. Before the repair both fresh-process production tests failed. Afterwards `python -m pytest -q tests/test_production_boot.py tests/test_config.py tests/test_route_policy.py` passed 16 tests. The simulated reverse proxy supplied the public Host and an unknown Host received 400. This is application-level evidence only. The full clean-image release check is separate.

Google's model metadata endpoint rejected the configured credential with HTTP 400, reason API_KEY_INVALID, on 21 November. No live inference or embedding call was made. Live token latency and cost remain unmeasured.

## Production-like image smoke, 27 November 2026

A clean checkout was built with the Linux hash-locked dependencies into backend image `coderag-backend:smoke25` (image ID `4260ab1e63a5`). The pinned, non-root frontend image is `coderag_verify25-frontend:latest` (image ID `a8b319426414`). Trivy reported zero High/Critical findings for the frontend image. The backend image scan did not complete because the nested Docker image export exceeded Trivy's timeout. Do not count that scan as a pass.

The private Compose stack used fresh PostgreSQL, Redis, and Qdrant volumes, the production configuration, and the deterministic fake model. `scripts/smoke_stack.py` passed through the Nginx proxy. It checked `/healthz` and `/readyz`, created a guest, registered an account, uploaded and indexed a tiny ZIP with the real Celery worker, asked a question with a source citation, consumed a streamed answer, and exported the chat. The worker health check passed. No external model request was made.

The first smoke exposed a Celery failure-path bug. Ingestion stored a custom dictionary as a terminal `FAILURE` result, which broke the Redis JSON result decoder during retry. Commit `d1d37cc` leaves terminal failure serialization to Celery. The retry regression test passes. The frontend also ignored the session identifier from SSE and automatically retried an interrupted stream through a second provider request. Commit `994f026` persists the streamed session identifier and reports interrupted streams for a deliberate user retry. The frontend production build completed and the latest Vitest run passed 23 tests across six files.

Reproduce the offline end-to-end check with a clean private Compose project, then run `python scripts/smoke_stack.py` inside the backend container. The deployed public-browser path, five consecutive CI runs, complete browser matrix, backend image scan, coverage targets, real Gemini query, full retrieval corpus, backup restore, rollback, staging and public deployment remain open.

## Follow-up verification, 27 November 2026

After the smoke fixes, `python -m pytest -q --tb=short --cov=app --cov-report=term` passed 153 tests and skipped the one explicitly live-provider test. Overall application coverage was 54%. The requested backend-core coverage floor remains unmet. The six-file Vitest suite passed 23 tests. `npm run lint` and `npm run build` both passed.

The Chromium Playwright runner was retried with all three browser binaries installed and the hash-synced Python environment. Its configured backend web server failed during startup because it connects to PostgreSQL on localhost, where this Windows host has no PostgreSQL service. The clean image smoke above covers the application workflow through real PostgreSQL, Redis and Qdrant, but the browser test suite has not yet been run against a browser-reachable Compose stack. The former browser baseline of 56 failed tests is therefore not considered resolved.
