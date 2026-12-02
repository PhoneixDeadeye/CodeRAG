# Production deployment guide

CodeRAG is deployed as a single-host Compose stack: the React/Nginx frontend, FastAPI API, Celery worker and beat process, PostgreSQL, Redis, and Qdrant. Only the frontend is published, and it is bound to `127.0.0.1:5173`; a TLS reverse proxy is required in front of it.

## Before you deploy

- Use a supported Linux host with Docker Engine and Docker Compose v2, at least 4 vCPU, 8 GB RAM, and persistent disk for PostgreSQL, Qdrant, and repository data.
- Point a DNS name such as `app.example.com` at the server and obtain a TLS certificate.
- Create a GitHub OAuth App only if GitHub sign-in/private repository access is needed. Its callback URL must be exactly `https://app.example.com/api/v1/auth/github/callback`.
- Do not publish ports for PostgreSQL, Redis, Qdrant, or the API. They are intentionally private Compose services.

## Create the production environment file

Copy `.env.example` to a file outside source control, for example `.env.production`. Never commit it. Use generated values, not the example placeholders.

```dotenv
ENV=production
ENABLE_HSTS=true

FRONTEND_URL=https://app.example.com
CORS_ORIGINS=https://app.example.com
TRUSTED_HOSTS=app.example.com

SECRET_KEY=replace_with_a_real_32_plus_character_random_value
POSTGRES_USER=coderag
POSTGRES_PASSWORD=replace_with_a_unique_url_safe_password
POSTGRES_DB=coderag

DEFAULT_LLM_PROVIDER=gemini
CHAT_MODEL=gemini-3.5-flash-lite
EMBEDDING_MODEL=gemini-embedding-001
JUDGE_MODEL=gemini-3.5-flash-lite
GOOGLE_API_KEY=replace_with_a_real_google_key
CHAT_RATE_LIMIT=10
INGEST_RATE_LIMIT=5
MAX_REPOS_PER_CHAT=5
MAX_REPO_CHECKOUT_BYTES=67108864
MAX_REPO_CHECKOUT_ENTRIES=10000
MAX_CHAT_OUTPUT_TOKENS=1024
MAX_REPO_EMBEDDING_TOKENS=250000
MAX_PROVIDER_ATTEMPTS=3
MAX_INGESTION_TASK_RETRIES=3
TENANT_DAILY_CHAT_TOKENS=500000
GLOBAL_DAILY_CHAT_TOKENS=5000000
TENANT_DAILY_EMBEDDING_TOKENS=10000000
GLOBAL_DAILY_EMBEDDING_TOKENS=100000000

# Leave both blank when GitHub OAuth is not used.
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
GITHUB_REDIRECT_URI=https://app.example.com/api/v1/auth/github/callback
```

The daily token settings are conservative estimated reservations per account/guest plus a global ceiling. They are not a dollar-spend guarantee; set provider-side spending limits and tune these values to the selected model's pricing.

Generate secrets without punctuation that would need URL encoding in a database URL:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

For OpenAI or Anthropic, set `DEFAULT_LLM_PROVIDER` to `openai` or `anthropic` and supply its matching key. `GOOGLE_API_KEY` remains required because the retrieval index uses Gemini embeddings. At production startup the API rejects non-HTTPS browser origins, wildcards, local host names, placeholder keys, a missing active-provider key, and missing HSTS. This is deliberate: correct the environment rather than weakening those checks.

## Deploy

```bash
docker compose --env-file .env.production pull postgres redis qdrant
docker compose --env-file .env.production up --build -d
docker compose --env-file .env.production ps
docker compose --env-file .env.production logs --tail=100 backend migrate celery-worker
```

The `migrate` job runs Alembic before API/worker services start. Do not run multiple Compose projects against the same database during a release. Production readiness checks the configured provider through its model metadata API. For a private deterministic smoke run, set DEFAULT_LLM_PROVIDER=fake, CHAT_MODEL=deterministic-chat-v1 and ALLOW_FAKE_PROVIDER=true, and clear all provider keys. See [the model lifecycle decision](docs/adr/0003-model-lifecycle.md) for the re-index and model-change procedure.

> **Existing Qdrant data:** this release aligns the Qdrant server and Python client on the 1.20 line. A fresh deployment can start directly. If you have a volume created by the older 1.8 image, do not jump directly to this image: Qdrant guarantees only consecutive minor-version upgrades and does not support downgrades. Rebuild the index from source repositories or perform staged upgrades from a verified backup first.

## Terminate TLS at the host

The Compose frontend listens only on `127.0.0.1:5173`. Configure Caddy, Nginx, a cloud load balancer, or an equivalent TLS terminator to forward the public site to that address. It must preserve `Host`, `X-Forwarded-For`, and `X-Forwarded-Proto`.

Example Caddyfile:

```caddy
app.example.com {
    reverse_proxy 127.0.0.1:5173
}
```

Caddy obtains and renews certificates automatically when DNS and ports 80/443 are reachable. If using another proxy, redirect port 80 to HTTPS and allow only ports 80/443 through the host firewall. Do not make port 5173 publicly reachable.

## Validate the release

Run this from an Internet-connected machine after DNS and TLS are live:

```bash
python3 scripts/verify_deployment.py --url https://app.example.com
```

It checks the public health endpoint and browser security headers. The container runs `python -m app.core.probe /readyz` against loopback with the Host from FRONTEND_URL. Include that hostname in TRUSTED_HOSTS. Readiness checks PostgreSQL, Redis and Qdrant. The reverse proxy forwards the original Host to /healthz and /readyz. The /health and /ready aliases remain available. DEBUG must be false in production.

Then manually verify these user paths:

1. Register, log in, refresh the page, and log out.
2. Ingest a small public repository and wait for its background job to complete.
3. Ask a question, inspect cited source links, and test streamed answers.
4. If enabled, complete GitHub sign-in and confirm private-repository linking.

## Operating the service

Useful commands:

```bash
docker compose --env-file .env.production logs -f --tail=200 backend celery-worker
docker compose --env-file .env.production ps
docker compose --env-file .env.production exec postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > coderag-$(date +%F).sql
```

Back up PostgreSQL daily, and back up the Docker volumes `postgres_data`, `qdrant_data`, and `data` together. A database-only restore is insufficient because Qdrant vectors and ingestion artifacts live in separate volumes. Test a restore before relying on a backup policy.

Monitor `/health` through your load balancer, container health status, worker queue latency, database storage, and error reporting. `/metrics` is intentionally not proxied by the frontend; scrape it only from a private monitoring network if you publish it separately.

## Upgrade and rollback

1. Take a verified backup.
2. Pull the desired source/image revision and run the deploy command above.
3. Watch `migrate` and `backend` logs until all services are healthy.
4. Run the public verification command and smoke test the key user paths.

Database migrations are forward-only by default. Roll back application code only after confirming that the previous version supports the upgraded schema; otherwise restore the coordinated PostgreSQL/Qdrant/data backup in a maintenance window.

## Release gates

GitHub Actions runs backend lint/format/tests, frontend lint/tests/build and dependency audit, Compose validation, image builds, and a Python dependency audit on every push and pull request. Treat a failed gate as a release blocker.
