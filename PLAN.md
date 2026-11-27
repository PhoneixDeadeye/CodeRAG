# CodeRAG release plan

Baseline and file-level evidence are in AUDIT.md (working tree based on 820280f). Estimates below are engineering days for implementation and verification, not a promised calendar or measured duration. New features follow the public-release gates. Tests accompany each behavior change in the same reviewable commit.

## P0 — before public ingress

| Order | Work and estimated effort | Dependencies | Acceptance |
|---|---|---|---|
| 1 | Repository authorization and filesystem policy, 2–4 days | Audit 01–04 | One server-verified principal at every read/write boundary. PostgreSQL integration covers owners A/B, unauthenticated clients, verified guests and revoked credentials across chat, stream, export, file, diff, history, socket and deletion. Denial produces no side effects. Paths and symlinks stay within an assigned root. |
| 2 | Guest ownership, sign-in import and token migration, 3–5 days | Principal design from 1 | ADR covers guest lifetime, old client IDs and existing rows. A new guest ingests under enforced FKs and transfers an owned conversation atomically. Access and refresh purposes are disjoint. Concurrent refresh has one winner. Email changes and expired/revoked credentials cannot transfer access. |
| 3 | Production boot, build context, model routing and secret handling, 2–3 days | Disposable production-like host | Example environment parsed in a new process. Both images build from a clean checkout without secrets or local envs. Compose starts, probe hosts pass, unknown hosts fail. A configured fake provider serves both chat paths. Budgeted staging check returns cited text from the supported model. |
| 4 | Dependency remediation, 3–8 days | Baseline integration tests and fake providers | Split development tooling, lock transitive dependencies, migrate affected APIs, and run pip-audit, npm audit, Bandit, Semgrep and Trivy against the checkout and exact images. Resolve Critical/High findings. Triage aliases, reachability and parser failures explicitly. Redacted history scan with narrowly documented synthetic fixtures. |
| 5 | Limit cost and paid-plan transitions, 2–4 days | 1, 2 and dedicated provider config | Enforce per-principal plus global token/embedding limits on chat, diff and every ingest path. Exhaustion returns a useful 429 and makes zero provider calls. Disable paid activation until authorized, idempotent payment confirmation is implemented and tested. |
| 6 | Durable ingest, deletion and recovery, 4–7 days | 1–4 and real broker, SQL and vector store | Broker loss cannot strand a ready-looking repository. Re-delivery after each batch does not duplicate chunks. New revisions publish only after successful verification. Delete clears sparse, dense and file artifacts. Restore one previous snapshot and reopen its source citation. |

## P1 — before adopting paying teams

| Order | Work and estimated effort | Dependencies | Acceptance |
|---|---|---|---|
| 7 | Reliable chat, citations, code viewer and export, 3–5 days | 1–3, 6 | Two-turn SSE conversation survives reload. Cancel/unmount stops activity, provider failure is distinct from an answer, partial delivery incurs no automatic duplicate charge. Cited lines match an immutable commit; Monaco opens under production CSP. HTML, Markdown and JSON survive Unicode and literal markup. |
| 8 | Evaluation corpus and scoring, 5–10 days plus human review | Stable chunk metadata from 6–7 | Pin five licensed upstream revisions across the requested languages. Version 150+ questions with expected answers, exact paths/lines, type, language and provenance. Include multi-file, diff, ambiguous, unanswerable and adversarial questions. Independently review a stratified sample and adjudicate differences. |
| 9 | Retrieval and generation experiments, 3–6 days | 8, fixed provider and budget | Compare sparse/dense/hybrid/reranked variants and chunking/top-k under identical splits. Report bootstrap intervals, MRR, recall, hit-rate, nDCG, citation support, refusal accuracy, fabricated paths, cost and latency. Version the judge rubric, report human agreement and analyze ten worst cases. Require recorded evidence before changing defaults. |
| 10 | Service integration, contracts, property tests and coverage, 4–8 days | Begins with 1, continues through 9 | CI starts PostgreSQL, Qdrant and a real Celery worker/Redis broker. Test fresh and upgrade migrations, job failure, outages, empty/oversize/binary repositories and URL/path/redaction invariants. Enforce >=85% backend core and >=80% frontend on an explicitly listed scope including previously unimported files. |
| 11 | Product journeys and accessibility, 3–6 days | 6–7 | Guest and account journeys reach a cited answer and export. Progress, cancellation, retries, rate limits, offline state and deletion give actionable feedback. Mobile and keyboard users can complete onboarding and use the viewer. Pass axe plus manual keyboard/focus/contrast checks; all four Lighthouse categories >=90 on the specified pages and device profile. |
| 12 | Operations, performance and release pipeline, 4–7 days | 3–7 and staging resources | ADRs record deployment and Qdrant tenancy choices. Demonstrate trace continuity, Prometheus export across workers, queue/LLM metrics, dashboards, alerts and Sentry. Record ingest throughput, TTFT/total p50/p95/p99 and cost under a named load. Automate staging smoke, snapshot/restore and rollback by image digest. |
| 13 | Clean-clone adoption and release evidence, 2–4 days | 8–12 | Time a clean clone through setup, run the documented commands and verify demo, CI badges, API docs, ADRs, vulnerability contact, release notes, license and config table. Gate PRs on deterministic E2E, coverage and fast eval; schedule full evaluation and load checks. Only tag/publish the exact verified revision. |

## P2 — after the gates pass

Start with a bounded pre-indexed demo and a repository overview (1–3 days after revisions and quotas are stable). Both shorten first use and can share one read-only fixture. Follow with verified private GitHub ingest and signed webhook resync (3–5 days after job idempotency). CLI, MCP and shareable links introduce additional clients or access models; prioritize them using measured adoption and support demand.

## Decisions and external prerequisites

The current testing budget is US$1 total across infrastructure and model calls. Run development tests locally with fake providers. Revisit hosting and production spending after the project is complete. Any live model test must fit within the remaining balance, including input, output, embeddings and retries.

Public staging needs a deployment account, domain and secret provisioning. Human-validated evaluation needs a reviewer independent of the scorer. A release owner must confirm licensing and the security-reporting contact. Defer paid capacity, irreversible data migration and a public tag until the corresponding tests pass and the owner has supplied those choices.

## Implementation status on the launch-hardening branch

The guest namespace, signed issuance and rotation, owner constraint, quarantine migration, expiry cleanup, route inventory and core tenant-denial tests are implemented. The positive chat test uses real PostgreSQL and Qdrant. The migration drill covers upgrade and guarded downgrade. See REPORT.md for commands and observed failures before the fixes. Worker disk isolation during clone and operational monitoring of cleanup still need verification on the deployment host.

Production settings parsing and probe Host handling now pass fresh-process tests. A production-like private Compose stack passed proxy probes, guest issuance, registration, upload and indexing through Celery, cited chat, SSE streaming and export with the deterministic provider. The Linux backend and non-root frontend images built from a clean checkout. The frontend scan found zero High/Critical issues. The backend image scan timed out during nested image export and remains incomplete. The supplied Gemini key was rejected during the metadata check. The latest backend suite passed 153 tests at 54% overall coverage, while Chromium E2E could not start its API server because no PostgreSQL service was available on the Windows host. Image IDs and reproducible smoke evidence are recorded in REPORT.md.
