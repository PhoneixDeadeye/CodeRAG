# Changelog

Notable changes are recorded here. This project has not published a production
release; all work remains under `Unreleased` until the release gates pass.
Earlier hardening notes are preserved in [CHANGES.md](CHANGES.md).

## Unreleased — 2026-12-02

### Added

- Repository version selection by stable repository ID, pinned commit display,
  archive, integrity-checked restore, and confirmed permanent deletion.
- Persisted source citations in chat history and exports.
- Frontend regression coverage for repository version selection, safe commit
  links, and delete confirmation.
- Browser E2E execution against the production Compose stack in CI, across the
  configured desktop and mobile projects, with first-failure diagnostics.
- Security reporting, contribution, changelog, and MIT license files.

### Changed

- GitHub commit links now require a validated GitHub host, repository path, and
  full commit hash.
- Chat quotas are checked only after repository/session ownership is verified,
  so denied cross-tenant requests do not consume quota.
- Patched the transitive `cross-spawn` dependency to 7.1.2.
- Updated the development test tools to patched, compatible versions after the Python lock audit found an advisory in pytest 8.4.1.
- Enabled the no-repository chat browser journey and removed test retries that
  could hide flaky failures.
