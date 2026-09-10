# Project memory

## Product name — Indexify

The user renamed the **product itself** to **Indexify** on 2026-09-09, including portal branding, browser title/favicon, public API/MCP display metadata and sales materials. Read `docs/indexify-brand.md` for scope and verification. Preserve lowercase `holycow_*` MCP tool IDs, storage keys, environment variables, database names, Docker service names and existing launcher paths for compatibility; this is a public branding change, not a data migration.

## Product sales video

Read `docs/marketing-video.md` before revising the sales video. The user's final brief is 90 seconds in Hebrew, an enthusiastic male narrator, futuristic "2028" design, animated transitions and a sales story aimed at importers/distributors with large catalogs. Emphasize the business problem, Vector DB/PGVector and MCP connectivity to compatible AI agents/bots. Use the product name Indexify. Latest revision assets live in `artifacts/marketing-video-v4/`, using the user's nine numbered MP3s from `indexify_experienced_sales` in numeric order. Preserve the approved 90-second duration with pitch-preserving acceleration; v4 requires about 17% after silence trimming. The new script differs, so use v4's updated captions and source provenance. Do not substitute a generated voice. Earlier versions remain preserved in the v3, v2 and original marketing-video artifact directories. Use the actual portal UI with clearly labeled illustrative data; never seed marketing fixtures into production or expose customer credentials.

## Docker startup / desktop launcher

Read `docs/docker-startup.md` before changing Windows/Docker startup. `start_holycow_docker.ps1` and the desktop **HOLYCOW Docker.lnk** launch this project, wait for database/backend health, and open the portal. Preserve the separate existing **HOLYCOW HUB.lnk**. Use the current Compose services `pgvector` and `holycow-backend`; older dashboard/mongo service names are obsolete for this stack. Never delete persistent volumes to fix startup. Keep this memory updated with verified startup results.

## Company list / local browser access

Read `docs/portal-access-recovery.md` before changing portal authentication, startup, company listing, or troubleshooting missing companies. This records the September 2026 Chrome/local-storage incident. Preserve regression coverage for both fresh and stale browser credentials. Never put real credentials in documentation, code, URLs, or test fixtures.

Docker local sign-in uses `scripts/docker-local-session.cjs`, started by the Windows launcher. Preserve its loopback bind, exact Host/Origin allowlist, custom POST header, no-store/no-secret-logging behavior and authenticated Docker bootstrap. Do not expose it remotely or relax backend administrator checks. The launcher must verify authenticated company access before opening the portal. Keep fresh/stale/reload/denied-session browser tests and `tests/docker-local-session.test.cjs` passing.

## Company backups / automatic cloud backup

Read `docs/company-backups.md` before changing company backups, cloud uploads, scheduling or recovery. The September 2026 implementation adds configuration/data ZIP exports, per-company and operator-wide history/download/verification, and an operator-only automatic cloud scheduler. The portal routes are `#/company/COMPANY_ID/backups` and `#/hub/backups`.

Preserve raw index URLs, recipes, authentication, company keys, AI settings, schedules, feature flags, users, hashed-name query learning files and tenant crawler-site login sessions. Company portal sign-in sessions are a different mechanism and must be excluded from exports. Include tenant operations/history exports. Data backups also capture active catalogs/documents and tenant-filtered PostgreSQL rows, including embeddings. A failed database export must never produce a successful data backup. Never allow a company administrator to read another company's or an all-company archive.

Cloud transport uses host-configured rclone (S3/Drive/OneDrive, optionally crypt). Credentials remain outside portal settings and archives. Mark uploads successful only after reading the uploaded ZIP back and comparing SHA-256. Preserve durable scheduling, 15-minute failure retries, cross-process exclusion, and interrupted-run recovery. Do not enable remote uploads until the user has selected and connected a cloud account. As of 2026-09-09, portable rclone is installed locally, but no cloud account/destination has been connected and automatic cloud backup is not enabled.

Archives and schedule state live under `runtime_backups/companies` (override `BACKUP_ROOT`). Keep backups, `.localdb`, and artifacts out of Git and Docker build contexts. Container backups need a persistent volume. `scripts/backup_runtime.py --restore` verifies and extracts only into an empty staging directory; it does not restore the live database or overwrite active company data. Recovery instructions and scope limitations are in the backup document and each archive.

Regression coverage: `tests/test_company_backups.py`, `tests/test_backup_restore.py`, `scripts/admin-portal/e2e/backups.spec.ts`, plus the existing fresh/stale/denied-bootstrap portal tests. Use isolated fixture credentials and storage. Local Python is `C:/Users/arnonl/AppData/Local/Programs/Python/Python312/python.exe`; the WindowsApps `python` alias does not work here. Default pytest temp/cache directories can be inaccessible: use a new, verified unique directory under `artifacts/` for `--basetemp` and `-p no:cacheprovider`. Rebuild the portal after frontend changes.

## Company users, operations, quality and configuration history

Read `docs/operations-upgrade.md` before changing these features. Company login is `/portal/#/login/COMPANY_ID`; initial owners are created in the company Team screen by the operator. Owners/admins manage company indexes and colleagues independently; editors manage catalog work; viewers search/read status. Full credential-bearing backups require a company owner when using browser sessions. Never fall back from an expired/revoked company-user cookie to saved operator keys. Logout must retain user-login mode. Preserve CSRF/origin checks, server-side tenant/role validation and last-owner protection.

Portal metadata is durable SQLite at `STATE_ROOT/portal_operations.sqlite3`, including opaque session digests, bounded search events, quality cases/runs and configuration revisions. Portal sessions are excluded from company archives. History comparison redacts index/AI credentials; restore checks the current fingerprint, preserves runtime/access-key fields and records a new revision. Existing file writers and locks assume a single backend process. Document any scaling or recovery changes. Keep `tests/test_portal_operations.py` and desktop/mobile `e2e/operations.spec.ts` passing alongside existing access regression tests.
