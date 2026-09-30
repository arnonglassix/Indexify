# Local portal company access: incident and recovery

Company-user access was added on 2026-09-09; see `operations-upgrade.md`. Dedicated `#/login/COMPANY_ID` links use server-side user sessions and stay in user mode after logout/expiry. Do not apply automatic operator recovery to those sessions. The original local operator workflow and fresh/stale/denied recovery coverage below remain in place.

Recorded 2026-09-08 at the user's request.

## Symptom and confirmed cause

Companies appeared in the Codex browser but not Chrome. Chrome showed `Failed to load companies: Valid credentials are required`. The companies were not deleted: the backend still had gamida, bug, and electra-safety. BUG had roborock and bambulab indexes.

Browser profiles and origins have separate localStorage. Configuring access in Codex does not configure Chrome; localhost and 127.0.0.1 also have separate storage. A stored nonempty key can be stale. In this incident the operator_keys.json key was rejected, while the running server's authorized bootstrap response supplied a valid key. Do not assume the file is authoritative over the running server (environment settings may override it).

## Fix and invariants

- On local portal startup, use the existing `/v1/admin/session/bootstrap` recovery mechanism even when a global key is already stored. Overwrite stale saved global keys with the server-authorized values, then load companies using those returned values directly. Using stale React callback closures can issue requests with the old key.
- The backend remains responsible for authorization: local bootstrap requires its existing enablement/loopback/origin policy. Do not disable authentication or enable bootstrap on remote servers to mask this problem. If recovery is disallowed, retain ordinary sign-in.
- Invalidate earlier company-list requests when recovery succeeds, so a delayed 401 cannot replace recovered companies. Clear obsolete error notices after success.
- Delay the initial missing-credentials dialog while recovery is pending.
- Distinguish missing credentials and request failures from a successfully loaded empty company list.
- Load company data when the company-management screen opens directly, not only when navigating through Home.
- Build the frontend after changes: the server serves scripts/admin-portal/dist at `/portal/`. An already open Chrome tab needs a reload to use the new code.

## Verification

Regression scenarios in scripts/admin-portal/e2e/portal.spec.ts cover a fresh browser, stale keys rejected with 401, persistence after reload, and servers that refuse bootstrap. Verify a company heading is visible, not merely that keys exist or a URL opens. Never claim to have verified Chrome unless its actual UI was inspected; fixture-based browser tests are separate evidence.

Useful command: `npm run test:e2e --prefix scripts/admin-portal -- --workers=1 --timeout=60000 --grep "local browser|stale local|failure preserves"`.

No credentials belong in this document or in the tests. Use synthetic fixture keys only.

Validation on 2026-09-08: production build and ESLint passed; all six selected browser cases reported passed (fresh/stale credentials and bootstrap-denied sign-in on desktop/mobile). Chrome itself was not connected for direct verification. Browser runner cleanup may hang after reporting passed cases; distinguish individual test results from a clean process exit.

## Docker recurrence and permanent local recovery (2026-09-09)

Docker returned `Administrator credentials are required` for saved browser credentials, although the effective container operator key listed all three companies. Windows browser traffic reaches the container through Docker networking, so the native loopback bootstrap cannot repair it. Do not widen the backend bootstrap policy or treat a global search API key as an administrator.

The Windows launcher now starts `scripts/docker-local-session.cjs` using Node.js. This host process binds only `127.0.0.1:18777`, validates the exact Host and the two production portal Origins (`http://127.0.0.1:8777`, `http://localhost:8777`), and requires a POST with a custom header. Other origins, missing/null origins, and ordinary form submissions cannot obtain credentials. Responses are never cached or logged. It uses the user's existing local Docker authority to call the authenticated bootstrap inside the running container, respecting environment overrides, without rotating keys.

On every local page opening/reload, the portal tries native bootstrap first and then the host helper. It replaces stale saved keys and loads companies with the newly authorized values. Remote portals do not use this helper. If both mechanisms deny recovery, ordinary sign-in remains available. The helper needs the local launcher after Windows restarts; there is no Windows logon autostart. It stays running across browser closes and Docker restarts. The launcher validates the helper's project and verifies authenticated company access before opening the browser.

Coverage: `tests/docker-local-session.test.cjs` verifies host/origin/method/header restrictions, successful loopback-origin sessions, and sanitized failure responses. `scripts/admin-portal/e2e/portal.spec.ts` adds Docker-denied native bootstrap with fresh/stale browser recovery, reloads, delayed 403 responses, and denied-helper sign-in, on desktop/mobile. Tests use synthetic credentials only.

Actual verification: the in-app browser displayed Gamida, BUG and Electra with their indexes after session recovery. The user then explicitly confirmed that all three companies also appeared in Chrome after opening the updated portal URL. Chrome UI was not directly inspected by the agent (the Chrome connector was unavailable). Initial stale-key error flashes are suppressed while local recovery is pending; screens mount after recovery completes.

Final regression run: all 12 selected browser tests passed with a clean exit, including the delayed recovery/loading-screen assertions, fresh/stale credentials, reloads and denied recovery on desktop/mobile. The production build, ESLint and host-helper security tests passed. The backend bootstrap enablement, loopback and administrator role policies were not changed.


## Portal HTTP 404 is separate from sign-in (2026-09-16)

A recurring `{"detail":"Not Found"}` on `/portal/` was caused by the generated entry point being renamed externally in the checkout, while company authentication/APIs remained healthy. Serving a separately published local runtime through the existing `PORTAL_DIST_HOST` override resolved that failure; the launcher and all six company checks passed with no changes to authentication. See `portal-static-recovery.md` before rotating keys or changing sessions for this symptom.

## The portal signs in by itself after Windows starts (2026-09-30)

After a reboot Docker Desktop (HKCU Run) and the containers (`restart: unless-stopped`) come up by themselves, but the host helper that gives the portal its local administrator session started only from the desktop launcher. A portal opened directly then showed "sign-in required", with a 401 and `ERR_CONNECTION_REFUSED` in the console.

- **Start at logon.** `scripts/install-local-signin.ps1` adds a shortcut to the user's own Startup folder and starts the helper once (`-Remove` deletes the shortcut, `-NoStart` only adds it). It needs no administrator rights and adds no service, scheduled task or registry entry. The helper is lazy: it runs `docker compose exec` only when the portal asks, so starting it before Docker is ready is safe. Its restrictions are unchanged: loopback bind, exact Host and Origin, custom POST header, nothing secret in logs.
- **One starter.** `scripts/start-local-signin.ps1` is the logic that lived inside `start_holycow_docker.ps1` (health check of service, version and project, hidden `node`, wait). The launcher and the Startup shortcut both call it.
- **The portal says why.** `api.restoreLocalSession` throws a `LocalSessionError` with a reason: `helper_down`, `server_not_ready` (the helper answers 503 with `code: backend_not_ready`), `denied` or `not_local`. The sign-in panel on Home names the case, offers "try again now", and the portal retries every 3 s for 90 s without asking the server's own bootstrap again each time.
- **One sign-in panel.** Company ID and key, a person's own account (no page reload), or the system administrator behind a fold. The settings dialog no longer opens by itself; it keeps the language and the key fields.
- **A company key needs its company.** `portalRequest` now sends `x-company-id` taken from the `/companies/{id}/` path segment. Before, the status, search-quality and history screens were refused for a company administrator's key while working for an account.

Tests: `tests/local-signin-install.test.cjs`, `tests/docker-local-session.test.cjs` (the 503 code), and in `e2e/portal.spec.ts` the absent-service, refused-service and key-mode journeys.
