# Portal static-file recovery — 2026-09-16

## Observed failure

The backend and all six company APIs remained available while `/portal/` returned `{"detail":"Not Found"}`. The generated `scripts/admin-portal/dist/index.html` was repeatedly renamed externally to `index [conflicted N].html` (observed through version 5). Restoring the exact generated content after validating its asset references temporarily restored HTTP 200, but it disappeared again after the earlier delivery. The responsible external process has not been conclusively identified; no synchronization application has been disabled or reconfigured.

## Implemented publication

The existing Compose `PORTAL_DIST_HOST` override selects a read-only host directory for `/app/scripts/admin-portal/dist`. The local private `.env` selects a runtime directory outside the checkout. `npm run build` now runs `scripts/publish-local.cjs` after TypeScript and Vite succeed. The publisher reads only the configured target from the environment or `.env`, validates entry-point assets, copies files excluding conflict copies, and replaces the runtime entry point last through an atomic rename. A missing/broken build does not replace the working entry point. Old hashed assets remain available to already-open tabs. No configured override means publication is skipped, preserving normal standalone/CI/Docker builds.

The target and source must be separate directories; nested targets and symbolic links in the source are rejected. This is static application output only. Company data, PostgreSQL, uploads, backups, sessions, keys and provider settings are not migrated. The `.env` change preserves unrelated settings and must never be printed as troubleshooting output.

## Current recovery state

VERIFIED. The first candidate under `%LOCALAPPDATA%/Indexify/portal` contained the files on Windows but appeared empty inside the Docker bind. That candidate is preserved and is not active. The configured active runtime is `%USERPROFILE%/IndexifyRuntime/portal`; Docker sees its files through the existing read-only mount. The private `.env` selects it through `PORTAL_DIST_HOST`.

Verification passed: portal HTML and all three entry-point assets returned HTTP 200; authenticated inventory calls found all six companies; the unchanged Windows launcher completed with `-NoBuild -NoBrowser -NoErrorDialog`, including database readiness and authenticated local company access. A fresh `npm run build` successfully published to the active runtime, and seven live checks throughout that rebuild remained HTTP 200. Provider/vision activation was not changed.

All six company crawls were verified idle before recreating only `holycow-backend` with its existing persistent volumes. Neither PostgreSQL nor its volumes were recreated. Tests `tests/publish-portal.test.cjs` cover conflict renaming, missing entry/assets, last-good preservation, old asset retention, path separation and configuration selection. Those two tests plus `tests/docker-local-session.test.cjs` passed; portal build, lint and Compose validation also passed.


## Future builds and recovery

Continue using `npm run build` in `scripts/admin-portal`. On this host the configured publisher updates the independent runtime automatically. Do not repoint Compose back to the synced checkout as a 404 workaround. If the runtime is lost, rebuild with the same `PORTAL_DIST_HOST` setting before starting the backend. The runtime contains generated static files only and can be rebuilt; it is not company data. The publisher is included in the portal Docker build context; without a configured target it does nothing beyond the regular Vite build. Do not print the private `.env` during diagnostics.
