# Contributing to CodeRAG

Thank you for helping improve CodeRAG. Keep changes focused and reviewable, and
include a test for each behavior change.

## Development setup

- Python 3.11
- Node.js 22 (the version used by CI)
- Docker Compose v2 for the full service and browser integration stack

Create and activate a virtual environment, then install the platform lock with
hash checking:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-win-dev.lock
```

On Linux, use `python3.11 -m venv .venv` and install
`requirements-linux-dev.lock`. Install frontend dependencies from the lockfile:

```powershell
cd frontend
npm ci
```

## Checks

Run the backend suite with the offline test configuration. The dummy provider
key is used by mocks; it is not a usable credential and must not be replaced by
a real key for ordinary tests.

```powershell
$env:ENV = 'test'
$env:HF_HUB_OFFLINE = '1'
$env:DISTRIBUTED_RATE_LIMITING = 'false'
$env:GOOGLE_API_KEY = 'test-key-not-used'
python -m pytest -q --tb=short
python -m ruff check app tests scripts
python -m ruff format --check app tests scripts
```

In a POSIX shell, set the same values before running the commands:

```bash
export ENV=test
export HF_HUB_OFFLINE=1
export DISTRIBUTED_RATE_LIMITING=false
export GOOGLE_API_KEY=test-key-not-used
python -m pytest -q --tb=short
python -m ruff check app tests scripts
python -m ruff format --check app tests scripts
```

From `frontend/`, run `npm test -- --run`, `npm run lint`, `npm run build`, and
`npm audit --audit-level=high`. The browser suite runs against the production
Compose stack in GitHub Actions. For a local browser run, start that stack with
the deterministic fake provider first, then run `npm ci`,
`npx playwright install`, and `npm test` from the repository root. On Linux,
`npx playwright install --with-deps` also installs required system libraries.

The live-provider test is opt-in. Do not set its opt-in variables or use paid
provider credentials unless the repository owner has authorized the test and
confirmed the remaining spend limit. The current test allowance is US$1 total.

## Change and review expectations

- Use focused commits with conventional prefixes such as `fix:`, `feat:`,
  `test:`, `docs:`, or `chore:`.
- Update API, deployment, plan, and changelog documentation when behavior or
  configuration changes.
- For schema changes, include an Alembic migration and test upgrades against
  PostgreSQL in CI. Never edit a deployed migration in place.
- Do not commit secrets, `.env` files, local databases, generated indexes, or
  private source code. Redact credentials and repository contents from logs.
- Preserve failed-test evidence. Do not skip or weaken a failing check to make
  a workflow green.
- Open a pull request with the relevant checks, known limitations, and any
  required operator action. Do not deploy or publish a release from an
  unverified revision.
