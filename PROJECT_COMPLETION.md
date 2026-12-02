# CodeRAG project status

**Updated 2 December 2026. CodeRAG is not complete or ready for public deployment.** The previous version of this document called the project production-ready and 100% complete; that claim was unsupported and has been removed. The authoritative release plan is [PLAN.md](PLAN.md), and command-level evidence and limitations are recorded in [REPORT.md](REPORT.md).

## Implemented and locally verified

- FastAPI backend, React frontend, guest/account identity, OAuth account-linking protections, and repository-level authorization.
- Shared Redis rate limiting for chat, diff, login, and ingestion paths; anonymous model generation requires a signed guest identity.
- Per-principal and global daily estimated-token reservations for chat, streaming, diff, and ingestion. Bounded app/task retries are included; provider SDK retries are disabled. These ceilings are not dollar-based cost accounting.
- Database-backed ingestion work states with periodic dispatch, duplicate worker claims, stale queue recovery, and retry handling.
- Repository checkout size/count limits and symlink/reparse-point rejection before parsing or embedding.
- Repository deletion that removes vector, sparse, filesystem, and transcript artifacts, and records incomplete cleanup for retry.
- Local backend/frontend tests, frontend production build, zero-warning strict lint, and npm dependency audit. Frontend session-switching and autocomplete race regressions have focused tests; exact results and commands are in REPORT.md.
- Cross-tenant chat and streaming denials are resolved before quota consumption. Repository-version controls and validated GitHub revision links have regression tests.
- The current revision passes the local Chromium desktop and mobile browser journeys against a fake provider and disposable SQLite database. Firefox/WebKit and the production-like Compose browser job still need CI evidence.
- Chat’s floating quick-action button no longer covers the send button. Guest-session rate-limit failures now give a safe, actionable retry message.
- A declared MIT license, security reporting instructions, contribution guide, changelog, and GitHub issue/PR templates are present.

## Public release blockers

- No production host, domain, secrets, or provider credential is configured. The last recorded Gemini credential was rejected; no live model evaluation has been performed.
- The original US$1 test-spend limit remains. No public infrastructure or paid model calls have been made.
- Token reservations are conservative estimates and do not guarantee a dollar spend cap. Exact usage and price reconciliation, a monthly hard spend limit, and live Redis verification remain open.
- Forced re-index creates a distinct repository version. The sidebar selects by version ID and shows its indexed commit; citations link to that commit. Users can archive, integrity-check/restore, or explicitly confirm permanent deletion of a version. Live staging and cross-service verification are still required.
- Durable queue recovery and deletion have source-level tests but need PostgreSQL/Redis/Celery/Qdrant outage and worker-loss integration tests against the exact release image.
- Latest backend `app/core` coverage is 89.66%; CI enforces its 85% floor. The frontend has 93 passing tests across 22 files. CI measures all frontend `.ts`/`.tsx` sources and enforces an 80% statement floor on seven individually listed client foundation modules; each exceeds 90%. Full frontend source coverage is 50.14%, below the plan's 80% whole-frontend target.
- Runtime and both platform Python lock audits, full npm audit, Semgrep, and full-history Gitleaks are clean; Bandit has no High findings. Trivy source/lock and exact-image scans remain unverified on this revision.
- The full four-project browser matrix, PostgreSQL migration upgrade/downgrade, Redis/Celery/Qdrant outage drills, licensed retrieval evaluation, public staging, backup restore, rollback, and operations monitoring remain incomplete.
- Paid subscription activation is intentionally disabled pending a verified and idempotent payment webhook.

Do not use this repository's historical feature checklist as a launch approval. Public release remains on hold until the remaining gates in PLAN.md have evidence and external prerequisites are supplied.
