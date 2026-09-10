# Operations, search quality, history and user access

Implementation plan requested on 2026-09-09:

1. Add a tenant-scoped operations dashboard using real publication/crawl status, search counters and backup history, with actionable links and explicit unavailable states.
2. Persist bounded per-company search outcomes; expose empty queries and latency/errors. Add expected-SKU test cases, repeatable evaluations and comparison to the previous run, plus the existing learned-term correction flow.
3. Track company settings, index definitions, schedules, feature flags and AI settings with actor/time, redacted before/after views and an optimistic-concurrency protected restore. Preserve previous history and record restores as new changes.
4. Connect existing company users to durable expiring sessions, logout, password changes and server-enforced owner/admin/editor/viewer roles. Never return operator/company keys in a user session. Preserve the existing local operator recovery workflow.
5. Test isolation, expired/revoked sessions, CSRF, editor/viewer restrictions, change/restore conflicts, search evaluation and browser flows. Rebuild Docker once the final implementation is verified and update project memory.

The implementation uses `STATE_ROOT/portal_operations.sqlite3` for portal operations. Existing catalogs and PostgreSQL publication remain authoritative. User password hashes and portal session tokens never enter configuration history or search telemetry. Index/AI recovery credentials are retained in private history snapshots and redacted from comparisons. Cloud backup connection is outside this upgrade's scope.

## Company onboarding and access

Open a company in the operator portal, select **Team**, and create its initial **owner** with an email and password of at least 10 characters. The Team screen displays a dedicated link: `/portal/#/login/COMPANY_ID`. Owners and administrators can add colleagues, edit names/roles, deactivate users and reset passwords. Users can change their own password and sign out from the top bar. No email invitation is sent automatically.

| Role | Company capabilities |
| --- | --- |
| Owner | All company screens, indexes/crawls, search evaluation, configuration restore, team and full recovery backups; can appoint owners |
| Administrator | Company settings, indexes/crawls, search evaluation, configuration restore and non-owner team accounts |
| Catalog editor | Company status/search, add/edit indexes and URLs, calibration, catalog ingestion/crawl, learning corrections and evaluations |
| Viewer | Own company status and search |

Full backups contain recovery credentials, so browser users must be owners to create/list/download them. Existing trusted operator/company-administrator API keys retain their compatibility behavior. Operators alone control global settings, global/cloud backups and company creation/deletion. Tenant identifiers are checked across route, query, headers and request body; saved operator keys cannot override a user cookie. Last-owner protection is serialized with team writes.

The dedicated login page does not attempt local operator bootstrap. User mode persists after logout/expiry and across reloads. On the operator's own loopback computer, **Local computer administrator** explicitly exits user mode and returns to the existing host-authorized workflow. Ordinary remote company users never receive access to the host session helper. Links use the current server address: `127.0.0.1` only works on the host computer. External company access requires a reachable deployment address and HTTPS; this upgrade does not publish the local server to the Internet.

## Authentication implementation

Opaque random session IDs are stored as SHA-256 digests with company/user, CSRF token, credential fingerprint and a 12-hour absolute expiration. Cookies are HttpOnly and SameSite=Strict, Secure when HTTPS is used. Sessions survive backend restarts using the persistent state mount. Every request rechecks the user, role, active company and password fingerprint. Logout revokes the session; user changes revoke that user's sessions. Mutation requests require a CSRF header and same-origin checks. Login has identity/IP attempt limits. Session responses use no-store and contain no API keys. Passwords use salted PBKDF2-HMAC-SHA256 with 600,000 iterations; old 100,000-iteration records upgrade on successful login.

Design references: [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) and [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).

## Operations and search quality

Operator status is `#/hub/status`; company status is `#/company/COMPANY_ID/status`. Status reads the actual PostgreSQL product count, active publication manifest, crawl schedule/queue, index definitions, verified backup metadata and search outcomes. A database failure is shown as unavailable/unverified, not zero products. Alerts link directly to the appropriate company action, filtered by role. Polling pauses while hidden.

Quality is `#/company/COMPANY_ID/quality`. Metrics show the last seven days: search count, errors, empty results, p95 latency and frequently empty queries. Events are company-scoped, limited to 500 query characters and 10,000 events per company; events older than 90 days are pruned when recording new searches. Common email/credential patterns are masked, but free-text searches should still be treated as private company data. Metrics begin with this upgrade; historic counters are not invented.

Each company can save up to 50 query/expected-SKU examples. Evaluations use actual company search and report rank within five results, top-one accuracy, reciprocal rank, latency/errors and returned identifiers. Runs do not train learned terms, invoke online fallback or contaminate tenant customer metrics. Comparison is shown only against a previous run with exactly the same examples. Thirty runs are retained, with ten exposed in the UI. The existing query-correction control is available alongside empty queries.

## Configuration history and recovery

History is `#/company/COMPANY_ID/history`. Tracked groups are company business details, indexes including URLs/recipes/authentication, crawl scheduling, feature flags and company AI configuration. Actor/time and redacted before/after/current comparisons are recorded. Password/account and access-key operations use security auditing instead of restorable secret history. Tracking starts with new writes; it does not reconstruct earlier versions.

The writer records a pending revision before mutation, completes it after successful persistence and marks failures without offering them as valid restore targets. No-op writes create no retained revision. File replacement is atomic. Restore requires a current fingerprint from the preview; concurrent changes cause HTTP 409. Restores call the same writers and append a new revision referencing the source. Runtime crawl/publication fields and current company access keys are preserved. History is retained without automatic trimming, so monitor persistent state growth.

Configuration locks and team update locks assume the current single backend process; SQLite transactions coordinate metadata writes. Do not scale file-based configuration to multiple backend workers without adding cross-process writer coordination. Business file and history writes are not a distributed transaction; an interrupted pending/failed revision remains visible for diagnosis and is not restorable.

Company archives also include `state/portal_operations/COMPANY_ID.json` containing only that company's metrics, evaluation examples/runs and revisions. Portal browser sessions are excluded so recovery does not revive signed-in users. These are portable table exports for reviewed recovery, not an automatic live database import; see the backup recovery contract.

## Regression coverage

- `tests/test_portal_operations.py`: real cookies/CSRF, tenant isolation, role restrictions, revocation, independent index/team administration, legacy password upgrade, owner backups, configuration restore/conflicts and search outcomes/evaluations.
- Existing administrator, company-user, index, schedule, AI, learning and backup tests cover compatibility.
- `scripts/admin-portal/e2e/operations.spec.ts`: isolated desktop/mobile login → index → reload → quality → preview/conflict/restore → logout, plus viewer controls. Browser tests use synthetic responses; server authorization is tested separately with the real FastAPI stack.
- Preserve the fresh/stale/denied Docker operator-session browser cases and `tests/docker-local-session.test.cjs` whenever changing access.

## Verified deployment — 2026-09-09, 11:30 Asia/Jerusalem

- 64 focused server tests passed (operations/access/users/backups), plus 14 index/schedule/AI/learning compatibility tests. The host-session Node test also passed. Existing embedding-library pooling warnings remain unrelated to this upgrade.
- Production frontend build and ESLint passed. All 24 distinct desktop/mobile browser scenarios passed after correcting an old ambiguous Search button locator and rerunning the four operations scenarios with a 60-second allowance for the multi-screen Windows journey. The final focused run passed all four in 1.2 minutes.
- The normal Windows launcher built the updated Docker image, started the existing persistent services, verified health/readiness and authenticated company access, and completed successfully. The desktop shortcut continues using this launcher; no volume reset was performed.
- Read-only checks against the running image verified all three companies and operations/quality/history/user endpoints. Searchable products/indexes were gamida 626/6, bug 41/2, electra-safety 0/3. No production user accounts or evaluation fixtures were created; each company currently has zero users and needs its initial owner created through Team. Quality/history start empty and accumulate new activity.
- The in-app browser displayed all three companies on the real operations dashboard after automatic local access recovery. It correctly reported Gamida's prior interrupted crawl and Electra's unpublished catalog. These existing catalog conditions were not altered by the upgrade.
- Cloud scheduling remains disabled; no remote account or destination is connected. The local deployment was not published externally.
