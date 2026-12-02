# Release status

**Public launch is on hold.** No production deployment, release tag, live model evaluation or restore drill has occurred.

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

The browser-only startup blocker described in the earlier checkpoint has since been resolved. The Playwright configuration can use already-running external servers, and the full browser matrix now runs against the current frontend source and a disposable PostgreSQL/Redis/Qdrant-backed app stack. See the verification section below.

## Browser journey and frontend checkpoint, 27 November 2026

The full Playwright matrix completed with **76 passed, 4 skipped and 0 failed** across Chromium, Firefox, WebKit and mobile Chromium (80 cases total). The four skips are the explicitly disabled no-repository chat-generation journey; provider-backed response assertions remain covered by the deterministic service smoke. The E2E fixtures now dismiss the delayed first-run tour, use the app's real command-field and repository controls, open guest authentication through its actual profile control, and create/logout a disposable account.

The mobile account journey exposed two accessibility/usability defects and both are fixed: the mobile sidebar toggle now has an accessible name, expanded state and controlled-navigation relationship; the drawer now stacks above floating actions so it receives taps while open. The registration/logout journey passes on desktop and mobile. API list/config, diff analysis, chat route behavior and repository form validation also pass through the frontend proxy.

Reproduction used `E2E_EXTERNAL_SERVERS=1`, `PLAYWRIGHT_BASE_URL=http://127.0.0.1:5173`, and the installed Playwright browser directory, running `npm test -- --workers=2 --retries=0 --timeout=20000 --global-timeout=600000 --reporter=line`. The frontend Vite dev server served the current source; the backend used the previously built Linux image with a fresh disposable PostgreSQL, Redis and Qdrant stack. Test configuration used the fake provider and development Host settings. No external model calls or paid services were used.


## Account and billing hardening, 27 November 2026

Closed two additional security findings from the baseline audit. GitHub sign-in no longer treats the profile's email field as proof of identity. The callback looks up GitHub's verified primary email, uses a stable provider-scoped placeholder when none is available, and returns HTTP 409 when that verified email already belongs to a password account. Users must sign in and explicitly connect GitHub; the callback binds that connection to the user recorded in the single-use OAuth state and rejects a GitHub identity already linked elsewhere. Regression tests cover unverified profile email, verified primary email, existing-account collisions and explicit-link ownership.

Billing now requires an organization admin or owner for subscribe/cancel mutations. The paid-plan endpoint always refuses activation with HTTP 501 until verified, idempotent payment processing is implemented; Stripe configuration or a client-selected plan is not proof of payment. Tests prove a member receives HTTP 403 and an admin cannot create a paid subscription. `docs/authorization.md` now records the actual nested role guard.

Focused verification: `python -m pytest -q tests/test_billing.py tests/test_oauth.py --tb=short` — 9 passed. Full verification used the isolated local Python 3.11 test environment with `ENV=test`, `HF_HUB_OFFLINE=1`, `DISTRIBUTED_RATE_LIMITING=false` and a dummy `GOOGLE_API_KEY`: `python -m pytest -q --tb=short` — **160 passed, 1 skipped** in 61.61 seconds. The skip is the explicitly live-provider flow. Three LangChain deprecation warnings remain. Ruff check passed for the changed Python files. `git diff --check` passed. No live model, payment provider, or external service was called.

Public release remains blocked. Paid subscriptions intentionally do not work until a real payment webhook is implemented; GitHub OAuth with no verified primary address creates an account with a provider-scoped placeholder, so password recovery/email workflows need a deliberate product policy. The backend image scan, frontend image rebuild after the mobile fix, coverage gates, dependency remediation, provider model lifecycle, live model evaluation, restore/rollback drill, host configuration and public staging remain incomplete. Testing remains under the original US$1 cap; the user's correction was about 100% project completeness, not a request to raise the spend limit.

## Anonymous inference and queue-failure hardening, 27 November 2026

Chat, streamed chat and AI diff analysis now require an authenticated account or a valid server-issued guest credential before generation. Guest requests are limited by both guest identity and source IP using the shared chat quota. Diff payloads are capped at 5,000 characters per side and file paths at 256 characters. This closes the anonymous model-cost path; it does not replace a provider token/cost budget or a global monthly spend limit, which still needs a deliberate production policy.

The Redis fixed-window limiter now increments its counter and sets the first-request expiration atomically with a Lua script. This prevents a worker failure between separate `INCR` and `EXPIRE` commands from leaving an immortal rate-limit key. When Celery rejects an ingestion dispatch, the repository now records `failed` and the API returns a retryable HTTP 503 rather than leaving it marked `cloning`. This handles an immediate broker outage; a transactional outbox is still required to close the database/queue dual-write gap and prove recovery across ambiguous delivery failures.

Focused checks passed: 38 tests across chat, streaming, diff, guest identity, distributed rate limiting and route policy. The complete backend suite then passed **166 tests, 1 skipped** in 41.48 seconds, with three existing LangChain deprecation warnings. Ruff passed on all changed Python files. These are local tests with fake/mock providers and no paid calls. The most recent frontend checks remain 23 unit tests passed, a successful production build and lint with 0 errors / 38 warnings; the Playwright checkpoint is 76 passed / 4 intentional skips / 0 failed.

## Final local hardening checkpoint, 27 November 2026

ZIP upload now applies both organization and source-IP ingestion quotas before repository creation or archive extraction. Added a configurable `MAX_REPOS_PER_CHAT` limit (default 5, bounded to 25) and rejects repeated repository IDs so a single multi-repository request cannot fan out without limit. Corrected the `.env.example` quota description to say per-hour, matching the fixed-window implementation.

Final backend verification on this source state: **168 passed, 1 skipped** in 38.91 seconds using the local Python 3.11 test environment, fake provider configuration and no paid provider calls. The skip remains the explicit live-provider test. The focused new upload/config/chat tests passed (27 tests); all app, test and script Ruff checks passed, and all 107 checked Python files are formatted. Frontend `npm audit` reported **0 vulnerabilities** across 627 dependencies. Bandit 1.9.4 scanned 8,632 application lines and reported no High findings (2 Medium and 7 Low remain). `pip-audit` could not complete its vulnerability-service query in this environment, so current Python advisory status is still unverified; no clean scan is claimed. `git diff --check` passed.

The separate browser suite remains the earlier full matrix result (76 passed, 4 intentional skips, 0 failures); it was not rerun against a newly rebuilt container because the current backend image rebuild and frontend image rebuild are not available in this environment. The app code therefore has strong local source-level verification, but exact-image security, deployed-browser, staging, live model and recovery evidence remain release gates.

## Follow-up release hardening, 30 November 2026

The ingestion broker path now keeps `pending` work in PostgreSQL, periodically dispatches it through Celery Beat, reclaims old `queued` rows, and claims jobs atomically so duplicate messages do not start a second indexer. Transient failures return to `pending`; an exhausted task becomes `failed`. This is an at-least-once database outbox pattern; delivery and recovery have unit coverage, but the full outage behavior has not been exercised against live PostgreSQL and Redis in this checkout.

Repository deletion now uses a compare-and-set state claim, refuses active indexing, validates the assigned storage subtree, removes sparse/dense/file artifacts and linked chat transcripts, and marks partial cleanup `delete_failed` for a safe retry. New regression tests cover successful cleanup, active-job refusal, and a vector-store failure. Every account, guest, and ZIP checkout is bounded by configurable size and entry-count limits and rejects symlinks/reparse points before parsing or embedding. Policy-rejected inputs are terminal task failures rather than provider retries. The ZIP expanded-size cap now matches `MAX_REPO_CHECKOUT_BYTES` (64 MiB by default).

Verification on 30 November: the full backend suite passed **179 tests and skipped 1 explicitly live-provider test** in 162.44 seconds. The three warnings are upstream LangChain deprecations. Focused ingestion/deletion checks passed 37 tests; after a final cross-platform reparse-point portability adjustment, 5 checkout/guest-retention tests passed again. Ruff passed across app/tests/scripts; 109 Python files were formatted; `git diff --check` passed. Frontend Vitest passed **23 tests across 6 files**. The frontend production build completed (3,995 modules). ESLint exited 0 with **0 errors and 38 warnings**. `npm audit` reported **0 vulnerabilities across the current lockfile**.

Current scan/runtime limits: the Python test environment used for this run does not contain Bandit; the available `pip-audit` process did not return from its advisory-service request and was stopped, so Python dependency advisories are not verified. No Docker CLI/engine or local PostgreSQL/Redis/Qdrant stack was available, so the browser matrix and exact-image build/scan were not rerun on this source. The previous 76/4/0 Playwright result and 27 November private Compose smoke are historical evidence, not verification of these later changes. Backend coverage remains below plan thresholds (the last measured overall figure was 54%); the global provider token/dollar budget, verify/select/archive workflow for separate repository versions, immutable commit-backed citations, licensed evaluation, backup restore, rollback and operational monitoring are open. No public host/domain or valid model credential is configured, no live provider call or hosting spend occurred, and public launch remains on hold.

The opt-in live end-to-end test was also corrected to use the current registration, ingest, repository-list, chat, streaming, and deletion contracts. It requires both `CODERAG_RUN_LIVE_E2E=1` and an explicit `CODERAG_TEST_REPO_URL`; its default run was verified to skip with that reason. It was not executed against a live provider or repository under the current test budget.

## Release verification follow-up, 2 December 2026

This is the latest local checkpoint on `codex/launch-hardening`. It supersedes earlier local test counts and coverage measurements above; it is not a public-release approval.

### Changes and security findings

- Chat and streaming now resolve and authorize the selected repository/session before consuming request quotas. A cross-tenant denial therefore does not spend that caller's chat quota. Regression coverage asserts both the denial and the absence of limiter side effects.
- Repository version controls now select by stable repository ID, display the indexed commit, and support archive, integrity-checked restore, and explicitly confirmed permanent deletion. Commit links require HTTPS GitHub host/path validation and a complete 40-character commit ID.
- The previously skipped no-repository browser journey is now active. Playwright retries are disabled so CI does not hide flaky failures, and traces/videos are retained on failure. CI now runs the configured Chromium, Firefox, WebKit, and mobile Chromium projects against its fake-provider production Compose stack.
- The first current Node audit found Critical `GHSA-ghv9-86vm-4v8m` in `cross-spawn` 7.0.6, reachable through the dependency graph. A package override pins 7.1.2; a clean `npm ci` and subsequent full `npm audit` report zero vulnerabilities.
- Auditing the full Python development lock uncovered `PYSEC-2026-1845` in `pytest` 8.4.1. Updated to `pytest` 9.2.0 with compatible `pytest-asyncio` 1.5.0, regenerated both platform development locks, and extended CI to audit the Linux runtime lock plus both platform development locks. All three lock audits report no known vulnerabilities.
- Set the async fixture loop scope explicitly to `function`; the current test run has no pytest-asyncio configuration warning. Its three reported warnings are the existing LangChain deprecations.
- Gitleaks 8.30.1 scanned all refs and 48 commits with full redaction; it found no leaks.
- Daily token reservations now have focused route tests for chat, diff, and ingestion budget enforcement. These validate the local/mock behavior only; the Redis outage and accounting behavior still need an integration run. They are estimated token ceilings, not dollar limits.
- Frontend lifecycle cleanup removed all 26 React/ESLint warnings: tree collapse is derived without effect-driven state updates, stale session/autocomplete/file/search responses cannot replace the active view, a new chat aborts the previous stream, admin requests are cancelled when their filters change, elapsed time updates on a timer, and procedural 3D visuals use deterministic data. The quick-search modal aborts stale requests on query change and close. Toast and welcome hooks are separated from component modules for reliable hot reload; browser storage access is guarded.
- Global code search now implements escaped whole-word matching and filename sorting, removes the unsupported date sort, and uses keyboard-operable accessible option controls. Added regression tests for session/search/file request races, new-session handoff, cancellation, local chat commands/errors, and search/filter/sort/retry behavior. Current frontend tests pass **42 tests across 12 files**.
- Replaced outdated quick-run claims and aligned the README and run guide with the current Python/Node versions, deterministic fake-provider smoke mode, and explicit public-release hold.
- Added the MIT `LICENSE` already declared by README, security reporting instructions, contribution guide, changelog, and GitHub issue/PR templates.

### Local verification

| Area | Command/check | Result |
|---|---|---|
| Backend | `python -m pytest -q --tb=short` with `ENV=test`, offline Hugging Face, local rate limits, and the mocked test key | **199 passed, 1 explicitly live-provider test skipped**, 3 upstream LangChain deprecation warnings. No live provider call. |
| Backend coverage | `python -m coverage run --source=app -m pytest -q --tb=short`, then `python -m coverage report` | **57% overall** (4,763 statements); `app/core` **69%** (794 statements). The plan's 85% core floor is not met. |
| Frontend | `npm run test -- --run` | **42 passed across 12 files**. |
| Frontend coverage | `npm run test -- --run --coverage.enabled --coverage.provider=v8 --coverage.reporter=text-summary --coverage.include=src/**/*.{ts,tsx}` | Statements **32.39%** (864/2,667); branches 27.04%; functions 24.67%; lines 33.47%. The plan's 80% floor is not met. |
| Frontend lint/build | `npm run lint -- --max-warnings=0`; `npm run build` | Strict lint exits 0 with **0 warnings**. TypeScript and Vite build pass; Vite transformed 4,001 modules. |
| Node advisories | `npm audit --audit-level=high` after clean install | **0 vulnerabilities** across the full lockfile. |
| Python advisories | `scripts/audit_lock.py` on `requirements-linux.lock`, `requirements-linux-dev.lock`, and `requirements-win-dev.lock`, then `pip-audit --strict --no-deps --disable-pip` | **No known vulnerabilities across the runtime lock and both platform development locks**. Audit emits its advisory to prefer full dependency resolution/hash metadata; the repository's CI scans these materialized exact pins. |
| Git history secrets | `go run github.com/zricethezav/gitleaks/v8@v8.30.1 git --redact=100 --log-opts=--all .` | **No leaks found** across 48 commits and about 4.23 MB scanned. |
| Static analysis | `bandit -r app -lll`; Semgrep Python and OWASP Top 10 rules on `app frontend/src` | Bandit: **0 High**, 2 Medium and 7 Low. Semgrep: **0 findings** across 194 scanned files / 81 rules. |
| Python quality | `ruff check app tests scripts`; `ruff format --check app tests scripts`; `git diff --check` | All pass; 113 Python files are formatted. |
| Migration inventory | `alembic heads`; `alembic history` | One linear head at `a4c83d920f61`, the source-revision migration. No online PostgreSQL upgrade/downgrade was run here. |
| Browser suite | `npm test -- --list` | **80 cases discovered** across Chromium, Firefox, WebKit, and mobile Chromium. The browser cases were not executed locally. |

### Remaining release gates

- This workstation has no Docker CLI/engine or configured staging host. The Compose image build/smoke, the new browser run, exact-image Trivy scans, and PostgreSQL-backed migration/ownership job are configured in GitHub Actions but have not run for this working-tree revision. `alembic upgrade head --sql` cannot render the existing data-dependent guest-ownership preflight through Alembic's offline `MockConnection`; use the online PostgreSQL migration job to verify it.
- Full-history Gitleaks scanning is clean for this checkout. Trivy source/lock and exact-image scans are configured in CI but remain unverified on this working-tree revision.
- Coverage remains below the unchanged 85% backend-core / 80% frontend targets. CI currently runs tests but does not enforce those coverage floors; reaching the floors and adding non-masking threshold gates remain open work.
- `npm run test -- --list` reports 80 Playwright cases across the four configured browser projects. They are not locally verified against the current source; CI's production Compose/browser job must pass on the release commit.
- The 150-question, five-repository licensed gold set, human-reviewed RAG evaluation, retrieval ablations, Lighthouse/axe/manual accessibility checks, performance/load targets, and real-provider lifecycle query remain incomplete.
- Backup/restore, rollback, live Redis/Celery/Qdrant failure drills, cross-worker tracing/metrics, alerts/Sentry, and a public staging run remain unverified.
- No production host/domain or usable provider credential is configured. The authorized test-spend cap remains **US$1 total**; no paid model call or hosting spend has been made. The token limits are estimated-token reservations, not a hard USD billing cap.
- No release tag or deployment was created. Public launch remains blocked until the gates in PLAN.md have passing evidence and any remaining owner choices are supplied.

## Continued local verification, 2 December 2026

This checkpoint supersedes the earlier same-day local counts where noted. It covers the current working tree on `codex/launch-hardening`; it does not certify the unrun production Compose path or approve public release.

### Fixes and checks

- `SimpleCache` now protects shared state with a reentrant lock and distinguishes a cached `None` from a cache miss. Tests cover TTL expiry, cleanup, statistics, decorator keys, `None`, and concurrent access.
- Added core tests for token encryption, environment validation, container probes, structured API errors, and tracing with no collector configured. Full backend verification passed **211 tests, with 1 explicit live-provider skip**; `app/core` statement coverage measured **89.66% (720/803)**. CI now fails if that scope falls below the planned 85% floor.
- Frontend guest credential failures now use a safe typed error. A 429 says to wait and retry; network details are not exposed. The chat error banner preserves this message.
- The floating quick-action button moved above the chat composer after the browser test exposed that it intercepted the send button. Its open/close control now has an accessible name and expanded state.
- Browser checks now assert keyboard help opens/closes, `?` remains text while the chat input is focused, empty messages cannot be sent, and anonymous diff analysis is denied with 401. The previous diff browser test incorrectly expected a successful unauthenticated request.
- Guest identity issuance remains limited to 10 per minute by default. The environment setting is explicit in Compose and `.env.example`; the CI-only Compose browser environment raises it so fresh isolated test contexts do not consume the production-style limit.
- Local Playwright passed **42/42 cases** across Chromium desktop and mobile Chromium. The run used Vite and Uvicorn, a disposable SQLite database, and the deterministic fake provider. It does not validate PostgreSQL migrations, Redis/Celery/Qdrant, Firefox/WebKit, container images, or production CSP.
- Frontend Vitest passed **45 tests across 12 files**. Strict ESLint reported zero warnings; TypeScript and Vite built 4,001 modules. Current full-source frontend statement coverage is **32.87% (879/2,674)**, below the plan's 80% target.
- Ruff checks and format checks passed for the changed Python core and tests. Git diff whitespace checking passed; Git printed only its existing LF/CRLF working-copy notices. CI and Compose YAML both parsed successfully.

The authorized testing cap remains **US$1 total**. No paid provider call, hosting spend, push, release tag, or deployment occurred. Firefox/WebKit and the production-like Compose browser job, exact-image scans, online PostgreSQL migrations, frontend coverage target, licensed evaluation corpus, accessibility audit, load evidence, backup/restore, rollback, distributed observability, and staging remain open release gates.

## Frontend verification follow-up, 2 December 2026

This checkpoint supersedes the earlier frontend test count and coverage measurements above.

- Added API contract tests for request wrappers, guest headers, SSE parsing/errors, exports, and auth headers; auth tests for account restoration/refresh, merge failures, and modal registration/login; guest-session persistence; ingestion-job state transitions; password policy; welcome storage; deterministic visual randomness; and account settings. The login/welcome modals and settings navigation now expose accessible controls. Auth reopens with cleared credentials. Settings now trims API-key names and reports clipboard failures with a manual-copy fallback.
- Frontend Vitest passed **93 tests across 22 files**. Strict ESLint completed with zero warnings, including with generated coverage files present. TypeScript and Vite built the production frontend (4,001 modules). `git diff --check`, `package.json` parsing, and CI/Compose YAML parsing passed.
- The CI coverage command measures every frontend `.ts` and `.tsx` source file and enforces an 80% statement floor individually on seven client foundation modules: `src/lib/api.ts` (**90.27%**), `errors.ts` (**100%**), `guestCredential.ts` (**90.62%**), `guestSession.ts` (**98.04%**), `passwordPolicy.ts` (**100%**), `seededRandom.ts` (**100%**), and `welcomeStorage.ts` (**100%**). `src/lib/logger.ts` remains in the full-source report but is not included in those per-file floors. `AuthModal.tsx` is at **95.91%**, `WelcomeModal.tsx` at **100%**, and `SettingsPage.tsx` at **91.25%** statement coverage.
- Full frontend coverage is **50.14% statements (1,345/2,682)**, 41.97% branches, 40.15% functions, and 51.39% lines. The seven scoped floors pass, but pages and substantial UI components remain lightly or untested, so the plan's 80% whole-frontend target is still open.
- The complete Playwright suite passed **42/42** on the latest source across Chromium desktop and mobile Chromium. It used Vite, Uvicorn, a disposable SQLite database, and the deterministic fake provider; it does not validate Firefox/WebKit or the production Compose, PostgreSQL, Redis, Celery, and Qdrant path.

The public-release blockers and US$1 total testing cap stated above are unchanged. No live model call, hosting spend, push, tag, or deployment occurred.
