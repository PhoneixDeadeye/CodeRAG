# 0001. Require account ownership for persisted Git history

**Status:** Accepted for the first authorization repair.

**Context.** Commit comparisons and file timelines read from the server's checkout. Repository IDs identify resources. The existing guest header comes from local storage and shares a namespace with account IDs. It cannot establish account ownership.

**Decision.** Resolve the authenticated account and filter by both account ID and repository ID before opening Git. Return 401 for a missing account credential and 404 when the account cannot see the repository. Keep the text-only diff operation available separately. Preserve comparison and timeline behavior for owners.

**Consequence.** Anonymous clients lose access to stored repository history. A future verified guest principal can gain access to its own repositories once guest ownership is represented separately and tested against PostgreSQL. The same distinction must be applied to the remaining repository readers before public launch.

**Verification.** Run `python -m pytest tests/test_git_history_access.py -q`. The fixture creates a real two-commit repository and checks owner access, cross-owner denial and missing credentials through the HTTP endpoints.
