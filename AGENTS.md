# Project memory

## Where to resume (end of 2026-09-30)

**State.** The last code commit is `6c5dc63` on `master` (notes only after it); everything is committed, deployed (backend restarted, portal published) and green: `ruff check`, the full suite (76.3%), 88 mocked browser cases, `npm run test:live` (2 passed, no write requests). `git status` shows only five untracked `" [conflicted N].coverage"` files from pCloud (harmless; deleting them was offered and not answered).

**Next: stage 8, the last of the 10.** Splitting the largest files, behaviour unchanged: `backend/services/search_service.py` (2,021 lines), `backend/services/automation_service.py` (1,243), `scripts/admin-portal/src/api.ts` (1,182), then `CompanyForm.tsx` (969) and `App.tsx` (719). Do it the way stage 9 was done and the user chose there: pin the behaviour first, split second, compare.
- `search_service.py`: the tests patch about 43 dotted names such as `backend.services.search_service.db_manager`, so anything moved must stay importable from `search_service`. The 42 curated questions (ronlight 72.1%, gamida 60.9%) and the PostgreSQL tests (`tests/integration`) are the guard.
- `api.ts`: the mocked specs (`npm run test:e2e`) and `npm run test:live` are the guard. Keep one `fetch` wrapper (it words network failures) and `apiError`.
- One commit per split, with the check that showed nothing changed.

**Decided with the user on 2026-09-30.**
- Stage 9: `crawl_site` with a golden comparison first (done). Stage 8: not yet asked; ask before starting if the plan changes.
- **Rerank measurement: "not now".** It needs 42 live Gemini calls. `RETRIEVAL_RERANK_ENABLED` stays off. Do not run it unless the user asks.
- A live AI QA check, a real crawl of a customer site, a publish, or anything sent to Glassix needs explicit approval.

**Only the user can do (still open).**
- An ESET exclusion for `%LOCALAPPDATA%\Docker` and `docker-secrets-engine` (the Docker socket lock keeps coming back).
- A pCloud exclusion for the project, at least `artifacts`, `state` and `.coverage` (it slows the suite ~3 times and renames recreated files to `name [conflicted].py`).
- Free space on C: (3.3 GB free, 99% used). Compacting Docker's disk needs their UAC approval.
- Restart Windows once and confirm the portal opens signed in (the logon shortcut `scripts/install-local-signin.ps1` was never tested across a real reboot).

**How to run the checks (this machine).**
- Python: `C:/Users/arnonl/AppData/Local/Programs/Python/Python312/python.exe`; pytest with `-p no:cacheprovider --basetemp=<dir outside the Desktop>` and `COVERAGE_FILE=<outside the Desktop>`; PostgreSQL tests through a small runner that builds `HOLYCOW_TEST_DATABASE_URL` from `.env` without printing it (11 tests, ~45 s).
- Portal (`scripts/admin-portal`): `npx tsc -b`, `npx eslint . --max-warnings 0`, `npx vite build --configLoader runner`, `npx playwright test --output=<dir outside the Desktop> --reporter=list` (a full run takes 5-8 min), then `npm run build` (publishes) and `node scripts/portal-runtime-ready.cjs`.
- Deploy the backend: it is bind-mounted, so `docker compose restart holycow-backend` and wait for `/health` and `/ready`.
- Editing quirks: several files use CRLF (edit with a script that keeps the endings); a bash heredoc with backslashes or many quotes gets mangled, so write scripts with the Write tool; new files may come back renamed `[conflicted]` by pCloud; the auto-mode classifier sometimes fails transiently, retry once.

## Portal round (2026-09-30): read this before changing the portal's screens or sign-in

Read `docs/upgrade-2026-09.md` (section "Portal round") and `docs/portal-access-recovery.md` (last section).
- **Sign-in.** The local sign-in service starts at Windows logon (`scripts/install-local-signin.ps1`, removable with `-Remove`). The portal has one sign-in panel and says why it could not sign in by itself.
- **One status screen, one list of companies, one header.** The company status is `CompanyStatus`, Home is the list of companies, and every screen starts with `PageHeader`. Before adding a button, screen or label, check that it does not repeat one; `npm run test:live` fails on repeated menu labels or icons, a screen without one main heading, English in the Hebrew interface, and any request that is not a read.
- **Run `npm run test:live` after any portal change.** It needs the server on 8777 and the local sign-in service. It never starts a crawl, publish, Glassix or AI call.
- **The launcher builds the portal when its source is newer than the published one.** A portal that does not compile therefore stops `start_holycow_docker.ps1` before Docker starts.
- **Disk.** On 2026-09-30 C: reached 0 bytes free (a 15.6 GB pagefile after memory pressure, and Docker's 15.5 GB disk file holding about 8 GB). Compacting Docker's disk (administrator approval, Docker stopped) returned about 4 GB. See `docs/docker-startup.md`.

## Upgrade status: where to resume (2026-09-30)

The plan is 10 stages, run in order, as the user confirmed.
- **Stages 1-7, 9 and 10 are done, deployed and measured** (7 in part: the polled routes were measured and the two heavy ones fixed). **Stage 8 remains:** splitting the largest files (`search_service.py` 2,021 lines, `automation_service.py` 1,243, `api.ts` 1,182). Not started.
- **Stage 4 (search):** committed `0cc7969` through `b868c45`, plus the deadline (`801147d`).
- **Stage 5 (lint):** the gate is whole families of ruff rules, with every rule left out listed in `pyproject.toml` with its count. `ruff format` was not adopted; the reasons are in the doc.
- **Stage 6 (errors):** every API failure is `{detail, error: {code, message, status}}` (`backend/core/errors.py`); the portal has Hebrew for each code (`src/errorCatalog.ts`), and `tests/test_error_envelope.py` keeps the two sets equal. To word a new sentence: add it to `KNOWN` and its Hebrew to the catalog.
- **Stage 7 (part):** the live crawl screen fetches its heavy lists every 10 s, not every 2.5 s (`src/listRefresh.ts`); the media inventory takes 0.6-0.95 s instead of 3.4 s.
- **Stage 9 (crawl engine):** `crawl_site` is a wrapper over the class `_SiteCrawl`. 46 golden scenarios (`tests/test_crawl_golden*.py`, snapshots in `tests/golden/crawl/`) pin everything a crawl does and reach every line of it. A change to the parser, the readable-page extraction or the engine that changes a crawl fails them on purpose: regenerate with `UPDATE_GOLDEN=1` and read the diff. No real site was crawled after the change.
- **Stage 10 (dialogs):** every dialog is `src/components/Dialog.tsx`; never write `modal-overlay` markup by hand. It handles focus, Tab, Escape and scroll lock.
- Read the matching sections of `docs/upgrade-2026-09.md` before changing any of these.

Read the stage 4 section of `docs/upgrade-2026-09.md` before changing search ranking.
- **Results.** On the 42 curated questions, search only:

  | Company | Before | After |
  |---|---|---|
  | ronlight | 52.9% (14/26 passed) | 72.1% (20/26) |
  | gamida | 18.8% (3/16) | 60.9% (9/16) |

  ronlight's page-title set went from a median of 4.6 s to 0.9 s.
- **Mechanisms, each with its own commit and measured numbers:**
  - rows of another embedding model are embedded again after start-up (gamida's 626 had never been searched by vector);
  - real top-k halves, with 40 candidates scored (`RETRIEVAL_CANDIDATE_BUDGET`);
  - accessory plurals;
  - catalog numbers inside a question;
  - whole-word model numbers, and sibling models ranked below the one asked;
  - Hebrew spellings of catalog names (`transliteration.py`);
  - the glued-prefix pass through per-company word lists (`company_vocabulary.py`).

**Stage 4 closing (2026-09-30).** Read the "One deadline per request" and "The text half and the write path" sections of `docs/upgrade-2026-09.md`.
- **Done:** one deadline per search (`backend/core/deadline.py`, `RETRIEVAL_SEARCH_DEADLINE_SECONDS`, default 15). Database statements are cancelled, the model-load wait is bounded, and the online steps are skipped when too little time is left.
- **Measured and left alone, with reasons in the doc:** the text half's `ts_rank_cd` (180-370 ms warm, not the 1-1.5 s once noted), the write path (embedding costs 125-290 ms per uncached text here; batching and thread counts do not help), and wiring `domain_reasoner` into the vector search (its Hebrew safety wording gives a false hit on a Garmin "height" question).
- **The rerank decision:** measuring it means an AI call per question (42); the user answered "not now" on 2026-09-30.

**How to measure.** Grade the curated questions as the QA screen does, in a separate process under `evaluating`, with nothing saved. Record before/after numbers in `docs/upgrade-2026-09.md`, and commit each change separately.

**Environment (2026-09-29).**
- **pCloud** synchronises this checkout. It slowed the suite about 3 times, caused `PermissionError` in `artifacts/`, and renamed recreated files to `name [conflicted].py`.
  - Run pytest with `--basetemp` and `COVERAGE_FILE` outside the Desktop.
  - After creating files, check for `[conflicted]` copies.
- **Docker Desktop's recurring update dialog** came from a stale `C:\ProgramData\DockerDesktop\update-state.json`, now renamed aside. See `docs/docker-startup.md`.

## Upgrade stages 1-3 and QA automation (2026-09-27)

Read `docs/upgrade-2026-09.md` before changing search speed, the embedding cache, the MCP handler or the crawl write path, and `docs/quality-checks.md` before changing the Search quality screen or its checks.

**Stages 1-2 are done, deployed and measured.**
- `/health` stays responsive during MCP searches (1,943 ms worst case before, 136 ms after).
- Embedding cache hits are about 8 times cheaper.
- Start-up no longer waits for the model load or the in-memory index; the next restart reached `/health` in 13 s.
- The full suite is green: 611 passed, 75.1% coverage.
- A `ruff check` gate runs in CI (`pyproject.toml`, `requirements-dev.txt`).
- Measurements never count as customer searches or teach learned terms (`search_quality.evaluating`).

**QA automation lives on the existing Search quality screen.** Companies save questions with an expected page address or catalog number, and optional key facts. They can:
- try a question and keep the right result with one click;
- review AI-suggested questions;
- import and export CSV/TSV;
- run background checks.

Search checks are free and repeat after every publish. AI-answer checks use two company-model calls per question and are for owners, admins and operators only.

The first live check on the curated questions in `backend/data/search-golden/` scored ronlight at 52.9% and gamida at 18.8%. The causes: catalog numbers inside sentences, Hebrew spellings of Latin model names, and Hebrew wording against English catalogs. These are the stage 4 targets. Do not run a live AI check without the user's approval.

**Another agent can work in this checkout at the same time.** Check `git status` before editing or committing, stage only your own changes, and do not restart the backend while its work is uncommitted without asking.

## Glassix past-result dismissal (2026-09-27)

Read `docs/glassix-simulation-2026-09-27.md` before changing Glassix push status or simulation. A completed push result can be dismissed through the portal without deleting its diagnostic counters or contacting Glassix. A later push shows its new result. The 27 September Ronlight result referenced the former `garmin_manuals` source and 104 failures; dismissing the message does not fix those old published rows or their category mapping.

## Glassix and customer-chat simulation (2026-09-27)

Read `docs/glassix-simulation-2026-09-27.md` before changing the two simulation screens, MCP source filters or agent prompts. Both simulators share company source/Glassix category selection; the chat has selectable/editable simulation prompts and uses the configured company AI model to choose a grounded answer or a clarification question. Factual answer text must come only from retrieved PGVector catalog/knowledge evidence, never model prose or web content. Preserve tenant/source scope, strict vector-availability failure, the explicit guided fallback and the separate opt-in Glassix publication switch. The simulation prompts do not alter agents configured inside Glassix.

The Glassix Knowledge Base card now exposes a read-only pull of existing Glassix categories followed by category and source selection. **שייך למקור** changes the draft mapping; **שמור** persists it without publishing. Keep the one-category-per-source mapping and the ability to map several sources to one category unless the user requests a data-model change. Category creation stays in Glassix; never imply Indexify creates remote categories.

## JIMMY Zendesk and Glassix RAG (2026-09-27)

Read `docs/jimmy-zendesk-2026-09-27.md` before changing Zendesk content collection, source titles, or Ronlight's Glassix page sync. JIMMY's HTML category returns a Cloudflare 403 while the public category article API is available. The reusable crawler fallback now stores article bodies with source, model section and subject in their title and Markdown. A live run inspected 133 articles, retained 105 text pages, published them to local search and created 105 Glassix snippets. Twenty-eight short/video-only pages remain below the source's text threshold; no video decoding was claimed. The whole-company Glassix push still reports 104 failures from the unrelated old `garmin_manuals` category mapping. Ronlight's JIMMY source is a knowledge source, not a product extraction index. Preserve last-good publication, category scoping and truthful reporting of partial results.

Calibration now verifies a recognized Zendesk public article API using readable-body checks before overriding a blocked HTML page's browser recommendation or page ceiling. The recipe and source-screen result expose counts and incomplete pagination. A read-only live JIMMY probe matched the crawl's 133 articles / 105 readable pages. This supports future Zendesk Help Center sources; do not claim arbitrary websites or Gemini-created adapters are self-healing. See the follow-up section in `docs/jimmy-zendesk-2026-09-27.md`.

The calibration dialog now extracts and displays one sample content or product page after **כייל ושמור**. The preview is read-only and never pushes to Glassix; a subsequent normal publication triggers automatic Glassix push only when `enabled` and the saved `auto_push` choice are true. Missing `auto_push` now defaults false, while Ronlight's explicit true setting was preserved. A live read-only JIMMY preview returned a model-titled, 83-word article. See the one-page preview section in the document for tests and limits.

## Local startup and security follow-up (2026-09-27)

Read `docs/security-startup-2026-09-27.md` before changing Windows/Docker startup, portal preflight or local port exposure. The launcher now builds/publishes a missing or stale portal as part of one startup, binds local services to loopback by default, and performs only targeted, preserving recovery for two observed Docker Desktop socket errors. Four Node tests, portal build, PowerShell parsing and Compose validation passed. Live Docker startup remained blocked by recurring socket locks and Docker's failed-update recovery (1,517 MB free versus 3,339 MB needed for staging); do not claim current backend/DB/HTTP/authenticated readiness. No persistent volumes or user files were removed. Keep exact error gating and bounded retries; do not restore unconditional Docker runtime deletion.

## Portal 404 recovery and local publication (2026-09-16)

Read `docs/portal-static-recovery.md` before changing portal build publication or diagnosing a portal `Not Found` response. The generated checkout `dist/index.html` repeatedly disappeared under `index [conflicted N].html`; copying it back only provided temporary recovery. `scripts/admin-portal/scripts/publish-local.cjs` now runs after a successful portal build when the existing `PORTAL_DIST_HOST` override is configured. It copies assets before atomically replacing the runtime entry point, retains old hashed assets for open tabs, and preserves the last working entry point on a failed build. Other hosts without this setting keep the normal build behavior. The private local `.env` contains the runtime path; never print its other values. Data volumes, authentication and external synchronization settings remain unchanged. Recovery is verified: the active read-only bind is `%USERPROFILE%/IndexifyRuntime/portal`. Docker saw an earlier AppData candidate as empty; it is not the active target. Portal and entry assets returned HTTP 200, authenticated checks found all six companies, the normal launcher passed, and seven checks remained HTTP 200 during a fresh build/publication. Publisher and local-session security tests, build, lint and Compose checks passed. Keep production serving from the configured runtime, not the checkout that can be renamed by an external sync process.

## Crawl UX delivery record

Read `docs/crawl-ux-upgrade.md` for the implemented inclusion settings, unified results and responsive table behavior. Saved `crawl_content_types` choices apply to both catalog indexes and knowledge sources, reach the actual crawler, invalidate partial page caches when changed and are protected by existing source/tenant permissions. The final pre-404-recovery verification passed 32 selection/portal-authorization tests and 14 desktop/mobile file, presentation, media, curation and mocked Glassix browser cases. These are fixture/integration checks, not proof of a live Gemini video or LibreOffice pilot. The user requests that completed work, current work, validation and remaining limitations all be recorded in project memory.

As of 2026-09-27, the **סחיבה חיה** source picker defaults to no selected indexes or knowledge sources. Manual selection survives refresh, switching companies clears it, and Start is disabled until a source is chosen. Desktop and mobile RTL browser cases, portal build and lint passed. See the live crawl source-selection follow-up in `docs/crawl-ux-upgrade.md`.

## UX workflow principle

The user reiterated on September 16 that diagnostic work must become automatic system behavior, not a hand-maintained source repair. Read `docs/pdf-crawl-recovery.md` for the Garmin/PDF-only investigation and ongoing delivery. Preserve PDF document extraction for both source kinds, bounded linked-manual discovery, canonical source filters, last-good display after interrupted crawls and honest collection counts. The live Garmin Israel index is currently blocked to local fetching; do not describe cached links or fixture checks as a complete live crawl.

PDF follow-up delivery is verified: current Ronlight source is `Garmin` (the user removed/replaced the earlier sources). It uses the Hebrew official manual index and PDF-only automatic discovery, not a seeded list. The automatic live run encountered one inaccessible page and zero files; the previous active catalog was retained. Thirty-six crawler/PDF tests, 17 live-page/curation cases, 35 media/live-page cases and desktop/mobile browser checks passed, plus portal build/lint. Backend and independent portal runtime were deployed and healthy. See the document for overlapping suites, intermediate fixes and remaining live-access limitation.

The user explicitly wants a coherent, task-oriented UX (2026-09-16). Extend the existing workflow instead of adding a separate button/screen for every capability. Crawl flow: choose index or knowledge source, select included content types, run, review unified collected results with type/source/status and contextual details. Images, videos and presentations belong alongside PDFs/documents in crawl results. Keep advanced provider/processing settings contextual and progressively disclosed. Apply this principle to future UI changes. Preserve the established Indexify UI style: reuse its cards, tables, typography, colors, buttons and responsive RTL behavior. Index and knowledge-source table rows must fit their card without horizontal scrolling; wrap text and compact actions while keeping every column accessible.

## Presentation knowledge

Read `docs/presentation-knowledge.md` before modifying presentation ingestion, rendering or recovery. Both catalog indexes and knowledge sources accept PPTX/PPSX/PPT/ODP and public Google Slides exports. Keep native text/notes distinct from visual media; hidden slides and notes remain excluded. The optional offline LibreOffice sidecar must retain no-network, macro-disabled, unprivileged settings. `scripts/install-presentations.ps1` enforces 3GB free before installation; do not remove user files/volumes to meet it. Source versions and slide previews belong in tenant data backups; the conversion queue does not. Gemini remains `gemini-3.8-flash`, gated by connection verification and each index's media toggle. Real renderer/Gemini presentation pilot is pending disk space/provider readiness; do not treat fixture tests as successful live conversion.

## Media knowledge

Connection activation UX (September 16): the company-admin **בדוק חיבור ופענוח** action is now visible directly beside the disabled media toggle, outside advanced settings. Preserve explicit progress/error/success, missing-key/admin guidance and protection against testing unsaved settings. The gate still requires a real image/video test; do not bypass it. A fresh CONSIST (`consist_ltd`) test returned Gemini temporary overload, with model `gemini-3.8-flash`, verification false and zero enabled sources confirmed afterward. Desktop/mobile fixture tests cover failure staying disabled, successful retry unlocking, dirty settings and no panel overflow; both passed, as did build and lint. The updated portal is published to the separate runtime and returns HTTP 200. No live Glassix test content was sent.

Read `docs/media-knowledge.md` before changing media crawling, Gemini extraction, media uploads, citations or recovery. Index-level `media_enabled` defaults off and requires a successful company image/video connection test. Preserve tenant/source isolation, streamed bounds, public-network fetch checks, durable quota/claims, late-result fencing, last-good results and `doc_type=media` without product inflation. Media settings contain credentials; comparisons and citations must redact them. Data backups export media queue/knowledge and retain uploads/previews, excluding `media_tmp`; restore only into new staging databases. The September 16 integration pilot passed with fixture AI and real isolated PGVector; real Gemini image decoding succeeded but live video verification remains blocked by provider 503 responses. Never describe that video pilot as passed or send test content to live Glassix. See the document for exact validation and deployment details.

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
