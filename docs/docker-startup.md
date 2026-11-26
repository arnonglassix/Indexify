# Local Docker startup and desktop shortcut

## New-machine installation (2026-10-28)

The checkout now resides at `C:/Users/arnonl/CodeApp/Indexify`. Docker Desktop
4.97.0 was installed through WinGet (installer hash verified), WSL 3.0.3 through
the Windows installer, and Node.js 22.23.4 under
`%LOCALAPPDATA%/Indexify/tools/node` (official archive SHA-256 verified).
The Docker installer enabled Windows features and reported that a restart is
required. Engine/application readiness must be checked separately from successful
installation; do not assume the September machine's Docker volumes exist here.

`scripts/install-indexify-shortcut.ps1` creates **Indexify Docker.lnk** on the
current user's Desktop, with a multi-size icon matching the existing portal SVG.
It invokes `start_holycow_docker.ps1 -NoBuild`, which starts Docker if needed,
starts the database/backend, verifies HTTP readiness and authenticated local
company access, then opens the portal. Compose builds a missing backend image on
the first run. The launcher supports both per-user and Program Files Docker
installations, and adds the standalone Node directory to its own PATH.
The unrelated **HOLYCOW HUB.lnk** and the earlier native launcher are preserved.

This machine's native runtime has one company configuration and 833 catalog
files under `IndexifyRuntime/local-state` and `local-catalogs`. Its PostgreSQL
`companies` and `products` tables both contained zero rows. A successful logical
database export (8,710 bytes) was saved under `IndexifyRuntime/local-backups`.
Private `.env` host-mount overrides reuse those runtime folders and backups;
`RETRIEVAL_DISABLE_AUTOMATION=true` and `AUTO_HEAL_ENABLED=false` preserve the
native runtime's disabled background work. PostgreSQL's new Docker volume is
separate from the native cluster. This is not recovery of the former machine's
production database. The local runtime is excluded from Git and Docker's build
context because it contains private state, a Python environment and a database.

Validation: five Node startup/publication/session tests passed; both PowerShell
scripts parsed; the generated shortcut target/arguments/icon were read back;
`docker compose config --quiet`, loopback/mount inspection, portal production
build/publication and runtime preflight passed.

**Completed on 2026-10-29 after the Windows reboot.** Docker engine 29.9.2
responded; the first `holycow-backend:local` image built successfully and both
Compose services became healthy. The standard launcher completed with
`-NoBuild -NoBrowser -NoErrorDialog`: database connectivity, `/health`, `/ready`,
portal HTTP 200 and authenticated company access all passed. Launching the actual
Desktop shortcut then completed successfully with the browser-opening step.
Read-only Chrome smoke checks at 1440x1000 and 390x844 verified automatic sign-in,
the configured company status, one main heading, no horizontal overflow, no
JavaScript errors and zero write requests. The only configured company on this
migrated machine is `test`; the two-company
live suite's ronlight/gamida precondition is absent. No customer data was seeded
and no crawl, AI QA run or Glassix write was performed.

For the 2026-09-27 launcher/security update and its current Docker Desktop blocker, read `security-startup-2026-09-27.md`. The launcher now checks and, when necessary, rebuilds/publishes the portal even with `-NoBuild`; Compose defaults the local API/portal bind to 127.0.0.1. A targeted, preserving socket recovery replaces unconditional cold-start cleanup. The latest live Docker engine did not become ready, so the September 16 live health result below must not be read as a current September 27 verification.

Brand update on 2026-09-09: the product is now **Indexify**. Desktop **Indexify.lnk** starts the same verified launcher, with the same arguments, hidden window and project directory as the original **HOLYCOW Docker.lnk**. Both shortcuts remain available; **HOLYCOW HUB.lnk** remains untouched. Launcher messages now use Indexify. The final branding image was built and authenticated company access passed through the standard launcher. Internal Compose names and startup/storage paths are unchanged. See `indexify-brand.md`.

The desktop shortcut **HOLYCOW Docker.lnk** starts this project through `start_holycow_docker.ps1 -NoBuild`. It starts Docker Desktop when necessary, reuses the installed backend image, builds/publishes the portal only when its local runtime is missing or stale, starts `pgvector` and `holycow-backend`, waits for Docker health checks, verifies database readiness and the portal, and opens `http://127.0.0.1:8777/portal/` in the default browser. Repeated clicks during startup are prevented by a per-project mutex. Normal desktop startup avoids rebuilding/downloading image dependencies. Run the script without `-NoBuild` when image dependencies change.

The existing **HOLYCOW HUB.lnk** belongs to a separate project under Downloads and must not be replaced.

Run the launcher from PowerShell with `-NoBrowser` for unattended verification, `-NoBuild` to reuse a verified image, or `-NoErrorDialog` for CLI-only error reporting. Logs are saved under `state/logs/docker-start-*.log`. The shortcut runs its console hidden, and failures display the log path. It does not install Windows logon autostart.

Persistent application files are mounted from `state`, `out_catalogs`, and `runtime_backups`. PostgreSQL uses the existing Compose named volume. Never use `docker compose down -v`, prune volumes, or replace these locations to solve startup errors.

Keep API authentication enabled and preserve the loopback/origin restrictions on local session bootstrap. Docker networking can differ from a native localhost server; check actual credentials against the running server instead of assuming the operator key file takes precedence over environment settings. Read `portal-access-recovery.md` before altering this behavior.

The launcher also starts a Node.js host helper on `127.0.0.1:18777` for automatic local sign-in. Node.js must be installed (available on this computer). It obtains an authenticated session through the local Docker CLI and serves it only to the exact local production portal Origins. The launcher checks actual authenticated company access before opening the browser; secrets remain in memory, outside URLs and logs. The helper is started again by the shortcut after Windows restarts. If this port is occupied by another application/project, startup fails explicitly. No backend authentication or container loopback restrictions were weakened. See the Docker recurrence section in `portal-access-recovery.md`.

On 2026-09-09 Docker Desktop startup encountered a pre-existing failed-update recovery message: the previous Docker version had been restored and the app offered Continue/Quit. Continuing with the restored version does not require reinstalling Docker or deleting project data. Check free disk space if a future update/build fails; do not delete unrelated user files.

That startup also failed on an inaccessible stale `sailor-ingest.sock`. With Docker fully stopped, the runtime socket directory was preserved as `C:/Users/arnonl/AppData/Local/Docker/run-before-recovery-20260909`, allowing Docker to create a fresh `run` directory. No images, containers, application files or database volumes were reset. The engine then started successfully (29.7.2).

The backend Dockerfiles obtain the static rclone binary from `rclone/rclone:1.75.1`. An initial attempt to install it with apt flooded the build with repeated delayed-index warnings; copying the official binary avoids that issue and preserves cached Python/Playwright layers. The launcher writes build output directly to the startup log to avoid slowing verbose builds with per-line PowerShell processing.

The Debian browser-dependency download also returned a package with a SHA-256 mismatch over HTTP. The main Dockerfile uses HTTPS Debian package sources and keeps normal signature/hash validation enabled. Python package installation and browser installation are separate layers so a browser-download retry does not reinstall Python dependencies.

## Verified outcome (2026-09-09)

Latest operations/company-user upgrade validation, approximately 11:30 Asia/Jerusalem: the launcher built and started the updated image successfully with `-NoBrowser -NoErrorDialog`. Authenticated live checks verified three companies, real product/index counts and the new operations, quality, history and team endpoints. The in-app browser displayed the new all-company dashboard after local-session recovery. No real users were seeded and cloud scheduling remains disabled. See `operations-upgrade.md` for onboarding and verified test results. Earlier validations follow.

- Updated image built successfully; `holycow-backend` and `pgvector` reported healthy. The existing optional `admin-portal` development container also remained running; use the updated served portal on port 8777.
- HTTP health/readiness and authenticated API checks passed against the running container. Companies: gamida, bug, electra-safety. BUG indexes: roborock, bambulab. One existing local backup was visible; rclone v1.75.1 executed successfully in the container. Cloud scheduling remains disabled without a configured destination.
- The launcher was executed successfully with Windows PowerShell 5.1 (the same interpreter used by the shortcut), using `-NoBuild -NoBrowser -NoErrorDialog`. Desktop shortcut target/script paths were checked.
- The Codex in-app browser loaded the new portal but its stored access keys received `Administrator credentials are required`. This is distinct from server/data availability; authenticated API checks succeeded with the running container's effective operator credentials. Do not weaken Docker authentication or loopback bootstrap checks to hide a browser credential problem. Actual Chrome contents were not inspected in this session.

- Follow-up repair: automatic host-authorized local session recovery now restores the company list. The in-app browser displayed all three companies, and the user confirmed they also appeared in Chrome after opening the updated URL. The launcher retries readiness and authenticated access during cold-start delays before opening a browser; it does not report success based only on a running container.

- Final startup validation on 2026-09-09 at 10:34:45 (Asia/Jerusalem): the updated launcher completed successfully under Windows PowerShell 5.1 with `-NoBrowser -NoErrorDialog`, after building the final image, waiting for health/readiness, and verifying a real administrator session plus authenticated company listing. Browser launch was deliberately omitted during this automated check; the desktop shortcut continues to call this same launcher with `-NoBuild`.

## Application code is mounted, not only baked (2026-09-13)

`docker-compose.yml` mounts `backend/`, `pipeline/`, the portal `dist/` and
`scripts/evaluate_search.py` into the backend container read-only, over the copies
baked into the image.

Why: the image is ~2.5 GB and a cold rebuild re-downloads pip wheels and the
Playwright browser. On a machine with little free disk that rebuild has twice
filled the WSL2 virtual disk mid-build, which remounts read-only and takes the
database down with it. Mounting means this machine always runs the committed code,
a `docker compose up` cannot silently resurrect an older build, and a code change
needs only a restart.

What still needs a real rebuild: anything in the image itself -- `requirements.txt`,
system packages, the Playwright browser, the Dockerfile. The Dockerfile still copies
the application in, so an image built elsewhere runs standalone with no mounts.

After changing the portal, run `npm run build` in `scripts/admin-portal`; the
container serves `dist/` from the host. If that directory is missing the portal
returns 404 until it is built.

## Media runtime update (2026-09-16)

The running `holycow-backend:local` now includes Pillow, pypdfium2 and bundled
imageio-ffmpeg from `requirements-media.txt`. To avoid a cold browser/Python
rebuild on this low-space machine, the local dependency image was built on the
existing backend image and tagged for the existing Compose service. Both regular
Dockerfiles include the same requirements for future clean builds. The earlier
image is retained as `holycow-backend:pre-media-20260916`; application code and
portal assets still come from the read-only host mounts described above.

The backend was recreated with its existing named data/model volumes; PostgreSQL
and persistent data were not replaced. Health, PostgreSQL readiness, authenticated
listing of six companies, portal HTTP 200, new media inventory endpoints and all
three media dependencies passed. All six companies select `gemini-3.8-flash` for
media, with connection verification pending and existing indexes disabled. See
`media-knowledge.md` for the real-provider video limitation and one-index pilot.
The standard Windows launcher also passed with `-NoBuild -NoBrowser
-NoErrorDialog`, including its authenticated local-session and company checks.

Presentation preparation additionally mounts the `presentation_jobs` temporary
queue volume into the backend. The optional `presentation-converter` service is
under the `presentations` Compose profile and has no network access. It has not
been installed: host free space is below the required 3GB. Use
`scripts/install-presentations.ps1` once that requirement is met; normal launch
continues without attempting to build LibreOffice. See `presentation-knowledge.md`.


## Crawl UX refresh (2026-09-16)

The source-selection/media-results backend update was loaded through the existing code mounts and a backend-only restart after verifying all six company crawls were idle. Authenticated inventory checks passed for all six companies and the portal returned HTTP 200. The portal was rebuilt after responsive table changes; no database volumes or company records were replaced.

During browser checks, the generated `scripts/admin-portal/dist/index.html` was renamed externally to `index [conflicted 4].html`, causing HTTP 404 after an otherwise successful build. The entry point was restored by verifying every referenced asset exists and writing the same generated content to `index.html` with a fresh modification time. The conflicted copy was preserved. HTTP 200 and the full 14-case targeted browser run remained successful afterward. If this recurs, investigate the external file synchronization process; do not reset application data or weaken authentication.


## Durable portal runtime after recurring 404 (2026-09-16)

The temporary entry-point restoration above later failed again. The local `PORTAL_DIST_HOST` override now binds `%USERPROFILE%/IndexifyRuntime/portal` read-only, outside the synced checkout. A successful portal build publishes assets there and atomically replaces its entry point last through `scripts/admin-portal/scripts/publish-local.cjs`. Other hosts without the override retain the existing build/mount behavior. An earlier AppData candidate appeared empty inside Docker and is not used.

The normal launcher passed unchanged with `-NoBuild -NoBrowser -NoErrorDialog`; all six companies, portal HTML/assets, database readiness and local administrator access were verified. Seven live portal checks remained HTTP 200 during a fresh build/publication. See `portal-static-recovery.md` for evidence, tests and recovery instructions. No persistent company/database volumes were replaced.

## The update dialog on every start, and pCloud (2026-09-29)

**Update dialog.** Docker Desktop showed "An error occurred while applying the update.
The previous version of Docker Desktop has been restored" on every start. The cause was
`C:\ProgramData\DockerDesktop\update-state.json`. It still recorded the failed update of
2026-09-23 ("Insufficient disk space for update. Available: 1517 MB, Required: 3339 MB")
with `"Failed": true`, and Docker Desktop reads it at start to decide whether to show
the recovery dialog.

- The folder is writable only by administrators. With the user's approval (UAC), the
  file was renamed, not deleted, to `update-state.failed-20260929-130014.json`.
- Automatic updates were already off in `%APPDATA%\Docker\settings-store.json`
  (`AutoDownloadUpdates: false`, `DisableUpdate: true`).
- The next start showed no dialog. If it returns, look for a new `update-state.json`
  with `"Failed": true` before anything else.

**Socket lock.** The same start hit the known `docker-secrets-engine` socket lock again.
- The folder was moved aside as `docker-secrets-engine-stale-20260929-125523`.
- The launcher had stopped with "The Docker socket directory could not be verified",
  because the failure it found in the log (15 minutes back) came from before that
  folder was moved. It now restarts Docker Desktop in that case (`607b575`).
- The durable fix is still the user's: an ESET exclusion for `%LOCALAPPDATA%\Docker`
  and `%LOCALAPPDATA%\docker-secrets-engine`.

**pCloud.** pCloud synchronises the Desktop, and so this checkout.
- **Cost:** it used about 25,000 CPU seconds that day, and the full test suite took 35
  minutes instead of about 10.
- **Test failures:** tests failed with `PermissionError` on renames inside `artifacts/`.
- **Renamed files:** a file that was deleted and then created again was renamed to
  `name [conflicted].py`. The `.coverage` copies in the root and the earlier portal
  `index [conflicted N].html` are the same effect.
- **Workaround:** run pytest with `--basetemp` and `COVERAGE_FILE` outside the Desktop,
  and after creating files check for `[conflicted]` copies.
- **Durable fix (the user's):** exclude this project, or at least `artifacts/`,
  `state/` and `.coverage`, from pCloud.

## Disk full, compaction, and the socket recovery that followed (2026-09-30)

C: reached 0 bytes free while tests ran, which stops writes, breaks files and can take the database down. What was found and done:
- **Where the space had gone.** The Windows pagefile was 15.6 GB after memory pressure (Docker, Chrome, the test suite together). `docker_data.vhdx` was 15.5 GB and held about 8 GB, because the file never shrinks by itself. `%APPDATA%\Claude\vm_bundles` is 10.7 GB and is not this project's.
- **Compaction (approved by the user, UAC).** Stop the containers (`docker compose stop`, volumes untouched), end Docker Desktop, `wsl --shutdown`, then as administrator `diskpart`: select the vdisk, `attach vdisk readonly`, `compact vdisk`, `detach vdisk`. The file went from 15.5 to 14.0 GB and free space from 26 MB to about 4.4 GB (the pagefile shrinking with the memory pressure accounts for most of that). Nothing was deleted.
- **The forced stop leaves the two broken AF_UNIX socket folders again** (`Docker\run` and `docker-secrets-engine`; the privileged `com.docker.backend` cannot be ended without administrator rights, so the launcher's own recovery runs out of retries). What worked: one elevated script that stops `com.docker.service`, ends the Docker processes, runs `wsl --shutdown`, renames both folders aside (`-stale-<timestamp>`, never deleted), recreates `Docker\run` and starts the service; then the normal launcher.
- **Prevention.** Run pytest and Playwright with their temp folders outside the synchronised Desktop (`--basetemp`, `COVERAGE_FILE`, `PLAYWRIGHT_OUTPUT_DIR`) and delete them afterwards; check free space before a long run. The durable fixes are still the user's: an ESET exclusion for `%LOCALAPPDATA%\Docker` and `docker-secrets-engine`, excluding the project from pCloud, and freeing space on C:.

### Company status ingestion diagnosis (2026-10-29)

The company `test` showed `No valid products or pages to ingest` after an ingest
attempt. Read-only inspection inside Docker confirmed that the mount is visible,
but neither an active manifest nor a legacy `companies/test` catalog exists.
The sole saved run `_runs/acee2e1805f947d691fcbac590f761f3` contains 412 pages:
2,155 parsed sections, 1,858 after 297 repeated sections are removed, zero parse
errors. `measure_company` for that staging root reports `needs_heal=false`.
These are staged crawl files, not a published/searchable catalog. Startup health
and the earlier browser smoke checks establish service readiness, not published
search content. The normal ingest against the active root correctly finds zero
eligible rows. Do not activate an arbitrary staged run automatically: project
instructions require explicit user approval for publication. Approval was requested for publishing the saved pages into local search only; no publication was performed during diagnosis.
**Approved trial publication completed (2026-10-29).** The user approved local
publication and said these are trial data to delete later. No deletion was requested
now. The existing transactional `search_service.publish_catalog` published only
company `test` from the inspected run, after the normal quality gate passed and
the real fastembed 0.8.0 multilingual model was confirmed. It committed 1,858
page sections, all with vectors; 411 distinct source URLs remain after repeated
sections were removed from the 412 saved pages. There are zero product/media
rows in this publication. The active version is
`acee2e1805f947d691fcbac590f761f3`; no publication journal remains pending.
The existing schedule/job services recorded `mcp_ready` and a
`ready / approved_local_trial_recovery` event. The Glassix publication hook was
not invoked; no new crawl or external generative AI call ran.

Verified in the running API: no active error, `phase=null`, status `mcp_ready`,
1,858 searchable rows. Chrome verification entered the company through its actual
Home **open workspace** button, waited for **מצב החברה**, confirmed zero active
error banners and the displayed 1,858 count. This replaces the earlier hash-only
smoke's weaker check, which could observe Home before the company finished opening.
Keep the trial data until the user asks to delete it; the historical failed ingest
event remains in the diagnostic job history.
## External browser and standalone Node resolution (2026-11-02)

The user reported a startup popup at 12:56:50 saying Node.js was required.
The standalone Node installation was present and executable when inspected; the
original error could not be reproduced on the next standard launcher run.
Both the launcher and the standalone sign-in starter now prefer the absolute
`%LOCALAPPDATA%/Indexify/tools/node/node.exe` path explicitly, before PATH lookup.
The existing PATH addition still makes sibling npm available for portal builds.
A fresh Windows PowerShell 5.1 run with PATH restricted to Windows system folders
passed portal preflight, Compose readiness and authenticated company access.
The local-session/startup/runtime Node tests and PowerShell parsing passed.

The user wants Indexify in their normal external browser, not the in-app browser.
Chrome was opened and the actual **WYZE → מקורות ידע** screen was verified with
its prepared source and empty credential fields. A direct deep link initially
showed no open company after bootstrap; navigating via Home → WYZE → sources
worked. Do not claim that fresh-profile deep-link recovery was fixed here.
No user credentials were entered and no crawl was started.

## Shortcut recovery and explicit Chrome launch (2026-11-03)

The actual desktop shortcut points to the correct checkout and passes `-NoBuild`.
The latest failed user run logged a missing Node.js runtime, although the absolute
per-user executable was present at inspection. `scripts/resolve-node.ps1` now
provides shared resolution for the launcher and logon helper: the per-user runtime
(environment and Windows known-folder location), migrated sibling `.tools`, system
installation and PATH. The chosen directory also supplies npm on PATH.

A real Windows PowerShell 5.1 launch reproduced a second, deterministic failure:
Compose writes successful `Container ... Running` progress to stderr, and the
source-browser starter's `Stop` preference terminated startup before company-access
verification or browser opening. That native call now temporarily uses `Continue`
and decides success by the process exit code, restoring the caller preference.
An optional source-browser failure remains a warning rather than hiding the portal.

`scripts/open-indexify-browser.ps1` explicitly opens the portal in installed Chrome,
as requested, after readiness and authenticated company access. No sign-in or
network exposure policy was changed. A Windows PowerShell 5.1 run with `-NoBrowser`
passed, followed by a normal run with browser opening (both exit 0). Windows
reported a Chrome window titled Indexify. The UI inspection helper then stopped
because it could not reliably determine the browser URL; page content was not
independently inspected. Three existing startup/session/runtime Node tests passed,
and all five changed PowerShell scripts parsed. No reboot was tested.
