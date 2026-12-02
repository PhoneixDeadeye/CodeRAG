# Route authorization matrix

The policy column names the required FastAPI dependencies or an explicit public or WebSocket exception. The inventory test checks every registered method, including HEAD and WebSocket. A test name identifies the closest current evidence. Inventory coverage alone does not establish runtime isolation. See REPORT.md for PostgreSQL evidence and outstanding release gates.

| Route | Policy | Identity and ownership boundary | Evidence in tests/ |
|---|---|---|---|
| `GET /` | public | Public service metadata or operational status. Restrict metrics and diagnostics at ingress. | test_route_policy |
| `GET /health` | public | Public service metadata or operational status. Restrict metrics and diagnostics at ingress. | test_route_policy |
| `GET /healthz` | public | Dependency-free liveness. | test_production_boot |
| `GET /readyz` | public | Internal dependency readiness. | test_production_boot |
| `GET /ready` | public | Public service metadata or operational status. Restrict metrics and diagnostics at ingress. | test_route_policy |
| `GET /health/ai` | public | Public service metadata or operational status. Restrict metrics and diagnostics at ingress. | test_route_policy |
| `GET /health/cache` | public | Public service metadata or operational status. Restrict metrics and diagnostics at ingress. | test_route_policy |
| `GET /metrics` | public | Public service metadata or operational status. Restrict metrics and diagnostics at ingress. | test_route_policy |
| `GET /docs` | public | Public API documentation when enabled. | test_route_policy |
| `HEAD /docs` | public | Public API documentation when enabled. | test_route_policy |
| `GET /redoc` | public | Public API documentation when enabled. | test_route_policy |
| `HEAD /redoc` | public | Public API documentation when enabled. | test_route_policy |
| `GET /openapi.json` | public | Public API documentation when enabled. | test_route_policy |
| `HEAD /openapi.json` | public | Public API documentation when enabled. | test_route_policy |
| `GET /docs/oauth2-redirect` | public | Public API documentation when enabled. | test_route_policy |
| `HEAD /docs/oauth2-redirect` | public | Public API documentation when enabled. | test_route_policy |
| `POST /api/v1/auth/register` | public | Authentication bootstrap. Login verifies a password, refresh and logout use the presented refresh credential. | test_auth_flow |
| `POST /api/v1/auth/login` | public | Authentication bootstrap. Login verifies a password, refresh and logout use the presented refresh credential. | test_auth_flow |
| `POST /api/v1/auth/refresh` | public | Authentication bootstrap. Login verifies a password, refresh and logout use the presented refresh credential. | test_auth_flow |
| `POST /api/v1/auth/logout` | public | Authentication bootstrap. Login verifies a password, refresh and logout use the presented refresh credential. | test_auth_flow |
| `GET /api/v1/auth/me` | get_current_user | Current account only. | test_auth |
| `GET /api/v1/settings/profile` | get_current_user | Current account only. | test_auth |
| `PATCH /api/v1/settings/profile` | get_current_user | Current account only. | test_auth |
| `PATCH /api/v1/settings/preferences` | get_current_user | Current account only. | test_auth |
| `POST /api/v1/auth/api-keys` | _check_role | Role and organization-scoped API key access. | test_route_policy |
| `GET /api/v1/auth/api-keys` | _check_role | Role and organization-scoped API key access. | test_route_policy |
| `DELETE /api/v1/auth/api-keys/{key_id}` | _check_role | Role and organization-scoped API key access. | test_route_policy |
| `GET /api/v1/config` | get_optional_user | Current account repository or anonymous empty context. | test_repos |
| `GET /api/v1/repos` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `POST /api/v1/ingest` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `GET /api/v1/files` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `GET /api/v1/file/{file_path:path}` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `POST /api/v1/diff` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `GET /api/v1/symbols` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `POST /api/v1/search` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `POST /api/v1/analyze-dependencies` | get_optional_user + get_guest_session_id | Account or verified guest. Scope repository SQL by the matching owner column before accessing documents. Anonymous listing can be empty. | test_guest_identity |
| `POST /api/v1/chat` | get_optional_user + get_guest_session_id | Authenticated account or verified guest is required before quota enforcement and generation. Scope repository SQL by the matching owner column before accessing documents. | test_guest_identity |
| `POST /api/v1/chat/stream` | get_optional_user + get_guest_session_id | Authenticated account or verified guest is required before quota enforcement and generation. Scope repository SQL by the matching owner column before accessing documents. | test_guest_identity |
| `POST /api/v1/repos/{repo_id}/archive` | get_current_user | Account. Scope the archive transition to user_id and preserve the immutable indexed version. | test_repository_versions |
| `POST /api/v1/repos/{repo_id}/restore` | get_current_user | Account. Scope the restore transition to user_id and verify the source and complete vector index before activation. | test_repository_versions |
| `DELETE /api/v1/repos/{repo_id}` | get_current_user | Account. Scope repository deletion to user_id. Upload creates a repository under this account. | test_repos |
| `POST /api/v1/repos/upload` | get_current_user | Account. ZIP embedding work consumes tenant and source-IP ingestion quotas; upload creates a repository under this account. | test_ingest_limits |
| `GET /api/v1/sessions` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `POST /api/v1/sessions` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `GET /api/v1/sessions/{session_id}` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `DELETE /api/v1/sessions/{session_id}` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `POST /api/v1/sessions/{session_id}/messages` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `GET /api/v1/sessions/{session_id}/export` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `GET /api/v1/export/sessions/{session_id}/markdown` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `GET /api/v1/export/sessions/{session_id}/html` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `GET /api/v1/export/sessions/{session_id}/json` | get_current_user | Account. Filter session by user_id before accessing messages or serializing content. Creation resolves any repository by account. | test_chat |
| `GET /api/v1/guest/status` | public | Returns capabilities or issues a fresh server-selected identity under an IP quota. | test_guest_identity |
| `POST /api/v1/guest/sessions` | public | Returns capabilities or issues a fresh server-selected identity under an IP quota. | test_guest_identity |
| `POST /api/v1/guest/rotate` | credential | Current unexpired guest. Compare-and-swap its credential generation. | test_guest_identity |
| `POST /api/v1/guest/merge` | get_current_user | Account. Import client-provided messages. Any attached repository must already belong to this account. | test_guest |
| `WS /api/v1/ws/ingest/{repo_id}` | handshake | Account token in WebSocket handshake. Check active user and repo.user_id before accepting. | test_route_policy |
| `POST /api/v1/diff/analyze` | get_optional_user + get_guest_session_id | Authenticated account or verified guest is required; shared chat quota enforced before optional model call. Content is capped at 5,000 characters per side. | test_route_policy |
| `POST /api/v1/chat/upload` | get_optional_user | Supplied diff or uploaded content only. No stored repository lookup. Model cost control remains open for diff analysis. | test_route_policy |
| `POST /api/v1/diff/compare-commits` | _owned_git_repository | Account. Resolve repository by ID and user_id before reading the Git checkout. | test_git_history_access |
| `GET /api/v1/diff/file-history/{repo_id}` | _owned_git_repository | Account. Resolve repository by ID and user_id before reading the Git checkout. | test_git_history_access |
| `POST /api/v1/feedback` | get_optional_user | Anonymous or account feedback submission. Attribute from verified account only. | test_route_policy |
| `GET /api/v1/admin/analytics/overview` | _check_role | Role and current organization. Scope users, sessions, repositories and usage to the organization. See audit for role escalation finding. | test_route_policy |
| `GET /api/v1/admin/analytics/usage` | _check_role | Role and current organization. Scope users, sessions, repositories and usage to the organization. See audit for role escalation finding. | test_route_policy |
| `GET /api/v1/admin/users` | _check_role | Role and current organization. Scope users, sessions, repositories and usage to the organization. See audit for role escalation finding. | test_route_policy |
| `PATCH /api/v1/admin/users/{user_id}/role` | _check_role | Role and current organization. Scope users, sessions, repositories and usage to the organization. See audit for role escalation finding. | test_route_policy |
| `DELETE /api/v1/admin/users/{user_id}` | _check_role | Role and current organization. Scope users, sessions, repositories and usage to the organization. See audit for role escalation finding. | test_route_policy |
| `GET /api/v1/billing/plans` | public | Public plan catalog. | test_route_policy |
| `POST /api/v1/billing/subscribe` | _check_role | Organization admin/owner; paid activation blocked until verified payment confirmation is implemented. | test_route_policy |
| `GET /api/v1/billing/invoices` | get_current_user | Account. Scope billing to account organization. See audit for outstanding paid-plan authorization. | test_route_policy |
| `GET /api/v1/billing/current` | get_current_user | Account. Scope billing to account organization. See audit for outstanding paid-plan authorization. | test_route_policy |
| `POST /api/v1/billing/cancel` | _check_role | Role and organization subscription. | test_route_policy |
| `GET /api/v1/settings/api-keys` | get_current_user | Account. Own API keys or GitHub binding. | test_route_policy |
| `POST /api/v1/settings/api-keys` | get_current_user | Account. Own API keys or GitHub binding. | test_route_policy |
| `DELETE /api/v1/settings/api-keys/{key_id}` | get_current_user | Account. Own API keys or GitHub binding. | test_route_policy |
| `POST /api/v1/auth/github/connect` | get_current_user | Account. Own API keys or GitHub binding. | test_route_policy |
| `GET /api/v1/auth/github/status` | get_current_user | Account. Own API keys or GitHub binding. | test_route_policy |
| `DELETE /api/v1/auth/github/disconnect` | get_current_user | Account. Own API keys or GitHub binding. | test_route_policy |
| `GET /api/v1/auth/github/login` | public | OAuth bootstrap or exchange. Callback verifies state and provider response, exchange consumes a temporary code. See audit for account linking. | test_oauth |
| `GET /api/v1/auth/github/callback` | public | OAuth bootstrap or exchange. Callback verifies state and provider response, exchange consumes a temporary code. See audit for account linking. | test_oauth |
| `POST /api/v1/auth/github/exchange` | public | OAuth bootstrap or exchange. Callback verifies state and provider response, exchange consumes a temporary code. See audit for account linking. | test_oauth |
