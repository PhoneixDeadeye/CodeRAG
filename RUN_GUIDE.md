# Run CodeRAG locally

> **Release status:** this guide is for local development. Public deployment is still on hold; see [PLAN.md](PLAN.md) and [REPORT.md](REPORT.md).

## Start the full stack without paid provider calls

### Requirements

- Docker Engine and Docker Compose v2
- Git
- Python 3.11 and Node.js 22 only if you plan to run host-based development tools or tests

### Setup

1. Clone the repository and change into its directory.
2. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell, or `cp .env.example .env` in Bash).
3. Edit `.env` for the deterministic local smoke run:

   ```dotenv
   DEFAULT_LLM_PROVIDER=fake
   CHAT_MODEL=deterministic-chat-v1
   ALLOW_FAKE_PROVIDER=true
   ENABLE_RERANKER=false
   GOOGLE_API_KEY=
   SECRET_KEY=local-dev-secret-change-before-deploy-123456789
   POSTGRES_PASSWORD=local_dev_password_only
   ```

   Keep `ENV=development`. The fake provider uses deterministic embeddings and a fixed chat response. It makes no paid model calls and is useful for checking the user flow, but it does not evaluate answer quality. The token reservations are estimates, not a dollar-spend limit.

4. Start the database, queue, vector store, API, worker, and frontend:

   ```bash
   docker compose --env-file .env up --build -d
   docker compose --env-file .env ps
   ```

5. Open [http://localhost:5173](http://localhost:5173), register or select guest mode, ingest a small public repository, and ask a question.

View startup logs with `docker compose --env-file .env logs --tail=100 migrate backend celery-worker`. `docker compose --env-file .env down` stops the stack and preserves local data. Add `--volumes` only when you intentionally want to delete its local database, vector index, and repository data.

## Develop and run checks on the host

Use the platform-specific, hash-pinned Python development lock and the Node lockfile. Exact setup and offline test commands are in [CONTRIBUTING.md](CONTRIBUTING.md). The backend also requires PostgreSQL, Redis, and Qdrant; Compose starts these services together. Run frontend checks from `frontend/` with `npm ci`, `npm test -- --run`, `npm run lint`, `npm run build`, and `npm audit --audit-level=high`.

The Playwright suite covers Chromium, Firefox, WebKit, and mobile Chromium. For a local browser run, start the full stack first, install the root Node lockfile with `npm ci`, install browsers with `npx playwright install`, set `E2E_EXTERNAL_SERVERS=1`, and run `npm test` from the repository root. CI runs the suite against a clean fake-provider Compose stack.

## Use a live model

For live Gemini, set `DEFAULT_LLM_PROVIDER=gemini` and add a valid `GOOGLE_API_KEY`. A live model call can incur charges. The remaining authorized project test-spend cap is **US$1 total**, and application token reservations cannot guarantee a dollar cap; configure a provider-side spending limit before making any call.

## Public deployment

CodeRAG is not yet approved for public use. A production host and provider credentials are not configured, and the browser/Compose/migration run, coverage targets, licensed RAG evaluation, recovery drills, and operations evidence remain open. Read the detailed steps in [DEPLOYMENT.md](DEPLOYMENT.md), then close the gates in [PLAN.md](PLAN.md) using the evidence tracked in [REPORT.md](REPORT.md). A successful fake-provider smoke test does not satisfy those gates.
