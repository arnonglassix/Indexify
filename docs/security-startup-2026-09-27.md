# Local startup and security update — 2026-09-27

## Delivered

- `start_holycow_docker.ps1` checks the actual configured portal runtime before starting Docker. A missing entry point, missing referenced asset, or source newer than the published entry point triggers one `npm run build`; the build publishes to `PORTAL_DIST_HOST` through the existing atomic publisher. `-NoBuild` still skips rebuilding the large Docker image, but no longer leaves a missing or stale portal behind. The launcher checks the completed runtime again before proceeding.
- `scripts/admin-portal/scripts/portal-runtime-ready.cjs` implements that check without printing `.env` or other settings. It checks source/public/build configuration timestamps and referenced entry assets. `tests/portal-runtime-ready.test.cjs` covers missing, incomplete, current and stale runtime cases.
- Compose now binds the backend portal/API to `127.0.0.1:8777` by default and the optional development portal to `127.0.0.1:3000`. An intentional network deployment can set `INDEXIFY_BIND_HOST` explicitly for the backend. No authentication or CORS rule was relaxed.
- The launcher no longer stops Docker processes and deletes socket directories on every cold start. It detects only the observed `sailor-ingest.sock` and `docker-secrets-engine/engine.sock` access errors from a recent Docker Desktop attempt. On a matching error, it stops the failed Desktop processes, verifies the exact directory, renames that directory to a timestamped `-stale-` sibling for diagnosis, and retries once per directory. Repeated failure now stops with a clear error. Images, containers, WSL disk, PostgreSQL volumes and Indexify data are not touched.
- When Docker Desktop presents its specific failed-update dialog saying the previous version was restored and is ready, the launcher selects **Continue**. It does not install an update or select a reset action.

## Verification and current limit

- Node tests: 4 passed (`portal-runtime-ready`, `publish-portal`, `docker-local-session`). Portal ESLint passed. PowerShell launcher parsed successfully. `docker compose config --quiet` passed, and its resolved backend bind was `127.0.0.1:8777:8777`.
- The portal production build succeeded and the configured separate runtime was published. A follow-up runtime preflight returned ready. This verifies static files on disk, not an HTTP response from a running backend.
- A live `-NoBuild -NoBrowser -NoErrorDialog` launcher attempt reproduced the known `sailor-ingest.sock` lock. The new targeted recovery detected it and preserved the failed `Docker/run` directory. A later attempt detected and preserved the separate `docker-secrets-engine` directory. Docker Desktop then reported an update staging failure: 1,517 MB available versus 3,339 MB required. **Continue** on the restored version was exercised, but socket access errors recurred during subsequent starts. The Docker engine did not become ready, so the backend, database, authenticated company listing and HTTP portal were **not** verified in this session. The Compose port change has not been applied to a running container.
- No cloud backup destination, provider media test, crawler, company records or persistent volume was changed. No user files were removed to free disk space. Preserved stale socket directories remain under the local Docker application-data directory; they are diagnostic copies, not Indexify company data.

## Next operational check

After Docker Desktop's own disk/update and recurring socket lock are resolved, run `start_holycow_docker.ps1 -NoBuild -NoBrowser -NoErrorDialog`. It will reuse the published portal, start the two required services, check health/readiness and verify authenticated company access before reporting success. Do not use a Docker factory reset or delete persistent volumes as a startup shortcut. See `docs/docker-startup.md`, `docs/portal-static-recovery.md` and `docs/portal-access-recovery.md` for the standing contracts.
