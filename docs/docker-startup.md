# Local Docker startup and desktop shortcut

Brand update on 2026-09-09: the product is now **Indexify**. Desktop **Indexify.lnk** starts the same verified launcher, with the same arguments, hidden window and project directory as the original **HOLYCOW Docker.lnk**. Both shortcuts remain available; **HOLYCOW HUB.lnk** remains untouched. Launcher messages now use Indexify. The final branding image was built and authenticated company access passed through the standard launcher. Internal Compose names and startup/storage paths are unchanged. See `indexify-brand.md`.

The desktop shortcut **HOLYCOW Docker.lnk** starts this project through `start_holycow_docker.ps1 -NoBuild`. It starts Docker Desktop when necessary, reuses the installed backend/portal image, starts `pgvector` and `holycow-backend`, waits for Docker health checks, verifies database readiness and the portal, and opens `http://127.0.0.1:8777/portal/` in the default browser. Repeated clicks during startup are prevented by a per-project mutex. Normal desktop startup avoids rebuilding/downloading dependencies. Run the script without `-NoBuild` after code changes to build the updated application.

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
