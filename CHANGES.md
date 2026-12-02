# CodeRAG hardening changes

This file records recent release-hardening work. It is not a release approval; see [PLAN.md](PLAN.md) and [REPORT.md](REPORT.md) for open gates and verification evidence.

## 30 November 2026

- Added a database-backed pending/queued ingestion outbox with a periodic dispatcher, stale-queue reclaim, and atomic worker claims. Transient broker failures retain work for retry.
- Added retryable stale-job recovery and a regression suite for broker failures and duplicate delivery.
- Made repository deletion claim its state atomically, reject active indexing, and clean vector, sparse, file, and transcript data. Partial cleanup remains visible and retryable.
- Enforced repository size and entry-count limits and rejected symlinks/reparse points before parsing or embeddings for account, guest, and ZIP ingestion.
- Made deterministic checkout-policy failures terminal instead of spending retries on inputs that cannot be accepted.
- Updated the opt-in live end-to-end test to current auth/ingest/status/chat/stream/delete API contracts; it now requires an explicit repository URL and budgeted opt-in.
- Added per-principal and global daily token reservations for chat, stream, diff, and both ingestion paths. Reservations include bounded generation, embedding, and Celery retry attempts and fail closed if Redis is unavailable in production.
- Replaced the old “100% complete / production-ready” project summary with an evidence-based status and explicit release blockers.

## 2 December 2026

- Added shared daily token reservation caps for chat, streaming, diff, and repository embeddings, including bounded retry attempts. These are estimated token units, not a dollar cap.
- Stored each indexed Git commit, pinned retries to the same checkout, generated immutable GitHub citations, and preserved cited sources with chat history and exports.
- Added ID-based version selection, re-indexing without replacing the old version, soft archive, integrity-checked restore, and confirmed permanent deletion controls.
- Fixed streaming chat to resolve a selected repository before admitting generation. Focused backend checks and the frontend unit suite pass; exact external service and full-system gates remain open.
- Moved chat and streaming rate-limit checks after tenant ownership validation so denied cross-tenant requests do not consume quota.
- Validated GitHub commit links against HTTPS host, repository path, and full commit hash; added repository-version and delete-confirmation UI tests.
- Added the previously skipped no-repository Playwright journey and wired all configured browser projects into the fake-provider CI stack.
- Pinned patched `cross-spawn` 7.1.2 after the dependency audit found a Critical advisory.
- Resolved the Python development-lock advisory by updating `pytest` to 9.2.0 and compatible `pytest-asyncio` to 1.5.0; CI now audits the runtime lock and both platform development locks.
- Set the pytest-asyncio fixture loop scope explicitly to `function`, removing its upcoming-default configuration warning.
- Replaced the stale quick-run guide and aligned README setup steps with the current Python 3.11/Node 22 locks and a no-provider local Compose smoke path.
- Latest local checks: 199 backend tests passed with one explicit live-provider skip; 29 frontend tests passed; production build passed; npm and all three Python lock audits reported zero known vulnerabilities; Gitleaks found no secrets in 48 commits. Coverage targets remain unmet.

## 27 November 2026

- Hardened GitHub OAuth identity linking and restricted billing mutations to organization administrators/owners. Paid plan activation remains disabled without verified payment processing.
- Required a valid account or signed guest identity for chat, streaming, and AI diff generation. Added shared rate limits, ZIP upload quotas, bounded diff inputs, and a cap on multi-repository chat fanout.
- Made Redis rate-limit counter increment and expiry atomic.
- Fixed SSE session handling and mobile sidebar accessibility issues. A prior Playwright run passed 76 cases, skipped 4, and failed 0 against the then-tested frontend/backend stack; it has not been rerun against the current source state.

## Current limitations

- The database-backed dispatcher is at-least-once and has local state-transition tests. Recovery with a live PostgreSQL/Redis/Celery stack, atomic content revision replacement, and restore/rollback still need verification.
- Token ceilings are estimates, not a dollar spend cap. Provider usage reconciliation, public staging, live model evaluation, full dependency/image scanning, coverage targets, and operations runbooks remain open.
- No production deployment, live paid model call, or public release has occurred.
