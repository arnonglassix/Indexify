# Source-scoped automatic browser service — 2026-11-02

The user requested a real local Byparr browser connection inside the crawl, saved
per source, with a manual window only when automatic verification cannot finish.
The earlier BrowserLoginDemo remains under an explicitly labelled demonstration
fold; it is not the real connection workflow.

## Runtime and flow

- Compose profile `browser`, service `source-browser`, runs an Indexify adapter
  built from the official Byparr image pinned at SHA-256
  `874f719518f617d03a60e03411fc5d090647e1a877041e81f8dc965927c7deb6`.
  No Byparr API or debugging port is published. The adapter uses upstream's
  browser/challenge routines and owns its context lifecycle: upstream `/v1`
  creates a new context for each request and cannot provide our persistence alone.
- Sources opt in with `local_browser_enabled`. It is enabled for the existing
  WYZE/Sendix source. The source's actual `vendors` mirror carries the setting.
  The normal crawler selects LocalBrowserSession, makes a bounded automatic
  Byparr attempt and verifies actual rendered content before accepting HTML.
- Contexts/cookies/local storage are isolated by company, source and a fingerprint
  of the origin, credentials and access settings. Byparr keeps one active browser
  to bound desktop memory and restores other sources from private saved state.
  Cross-source and cross-company cookie reuse is prohibited.
- An unresolved challenge falls back to the host's dedicated Chrome connection.
  A verified saved Chrome profile is opened headlessly. A visible window appears
  when help is needed; waiting requests reuse the same window and prompt ID.
  The portal shows the request once per source/prompt, not on every poll.
- The user completes verification/sign-in, opens an article, and chooses
  **בדוק ושמור חיבור**. A password form, security placeholder, unsuccessful HTTP
  response, wrong origin or insufficient readable article text does not verify.
  The waiting crawl resumes in the same connection. Waiting is bounded to five
  minutes, plus a bounded in-flight browser request; stopping the crawler does
  not delete the source's connection.
- WAF-policy/IP blocks and rate limiting remain explicit failures rather than
  triggering a useless manual-verification loop. No solver guarantees remote
  access; a successful service test is not a successful WYZE sign-in.

## Network and credentials

Native Chrome/Byparr TLS is preserved using a private authenticated loopback
forward proxy, with public-address validation and DNS pinning at CONNECT. It does
not terminate TLS, replace browser TLS, or disable certificate verification.
Tunnels have time/byte bounds and bounded concurrent connections; rendered HTML
is limited separately to 8 MB. WebSockets and service workers remain blocked.
The proxy has an ephemeral random credential, not a website password, and is
neither an open proxy nor a browser control interface.

Browser requests remain scoped to the source origin. Official Cloudflare
verification frames on `challenges.cloudflare.com` have a narrow HTTPS/path/frame
exception. Main-frame redirects and source-frame form submissions to that origin
are refused; account authorization and owner-approved access headers are not
forwarded there. Other cross-origin scripts/images cannot receive source cookies
or authorization through our header plan. The source owner's approved header is
added only to the intended origin. Ordinary crawler HTTP fetches retain their
existing pinned public transport. Scoped cookies from rendered pages also reach
the crawler's HTTP session for subsequent same-source document fetches.

Management commands use the existing authenticated portal backend, tenant/role,
named-source and CSRF checks. Viewers cannot open/control browsers. No local
operator key or portal cookie fallback was added. Private filesystem queues carry
bounded UUID commands; UI responses never contain HTML, cookies or credentials.
Worker diagnostics redact failures instead of writing browser/fill exceptions.

## Startup, storage and recovery

`scripts/start-local-signin.ps1` now invokes `scripts/start-local-browser.ps1`, so
the existing launcher/logon path starts the host worker and the already-built
Byparr service. It never pulls/builds images on logon. The actual reboot path has
not been tested; direct startup, PowerShell parsing and existing startup tests
were checked. A code update requires restarting the relevant worker, after
checking that no crawl/manual browser interaction is active.

The private `.env` sets `BROWSER_STATE_HOST` to the `local_browser` subdirectory
of the existing host state mount. Compose exposes only this directory to the
Byparr adapter, plus read-only source modules. No persistent data volume is removed.

- `STATE_ROOT/local_browser/requests/{local,byparr}` and `responses`: bounded,
  transient IPC, excluded from backups; old responses expire automatically.
- `sources`, `byparr_sources`, heartbeat files: safe status/fingerprints.
- `sessions/COMPANY` and `byparr_sessions/COMPANY`: private scoped website state.
  Tenant configuration/data backups include these trees and exclude other tenants.
- `%LOCALAPPDATA%/Indexify/source-browser/profiles/COMPANY/HASH`: Chrome profiles,
  outside Git/build contexts. A scoped state export supports backups/restoration;
  raw profile databases are not archived. Restores remain staging-only.

Cookie persistence does not prove validity indefinitely. Saved state is tied to
the settings fingerprint and bounded by 24-hour reuse; pages are checked again.
Cross-origin login remains unsupported. Binary-first protected sources have not
had a live pilot; existing document collection is otherwise retained.

## Validation

- Actual Byparr image + intercepted fixture: automatic fetch, cookie reuse, state
  restoration after browser restart, tenant/source isolation, and real crawler IPC
  all passed. No customer URL, credential, crawl, AI or Glassix call was used.
- A separate credential-free `https://example.com/` connection returned HTTP 200
  through the native-TLS proxy. This validates transport, not Cloudflare clearance.
- Host Chrome fixtures passed persistence/restart, background reuse and isolation.
  Proxy tests passed authentication rejection, private DNS rejection, pinned
  destination forwarding, unchanged TLS bytes and verification-frame boundaries.
- New backend tests passed CSRF, named-source and tenant enforcement and backup
  inclusion/exclusion. Error catalog/envelope checks passed. The related 97-case
  crawl/auth/network/backup selection passed with existing golden behavior retained.
- Mocked desktop/mobile UI checks passed automatic enrollment, one-time manual
  prompting, verified continuation and the labelled demo. Initial runs hit Chrome
  teardown timeouts; explicit page cleanup and a desktop rerun passed.
- Production read-only mobile walk passed with zero writes. A cold desktop run
  timed out while restoring the pre-existing local portal session; this is tracked
  separately from browser-source authentication. Do not call that first run green.
  The final desktop rerun passed in 17.6 seconds with zero writes, including the
  actual WYZE source card, one heading and no layout failures.

The services are installed and WYZE's automatic mode is enabled. A real WYZE
crawl/sign-in has not been verified in this delivery; no new live crawl,
publication, AI check or Glassix action was started.

## Approved single-page WYZE probe — 2026-11-03

After resuming, backend health/readiness/portal returned 200; both browser
heartbeats were current, automatic mode was enabled, and no crawl was active.
The user explicitly approved a one-page live access check without publication.

The first attempt exposed a real cross-user IPC defect: root-owned backend
commands were written mode 0600, while the unprivileged Byparr worker runs as
UID 1000. It could not read them and silently discarded the unreadable request.
The command writer now transfers ownership of only Byparr command files to
UID/GID 1000 before their atomic publication, retaining mode 0600. Host commands,
profiles and tenant state permissions are unchanged. No broad chmod or root
browser execution was introduced.

Three targeted bridge tests passed, including the new ownership regression.
An actual root-backend to UID-1000-worker metadata-only IPC check answered.
Retrying the same single Sendix page returned awaiting_user, no HTML and no
accepted knowledge. The host fallback opened its source-specific Chrome window
and returned awaiting_user. Saved credential login is currently disabled for
this source. Account login and article access are not yet verified; the user
must complete sign-in/open an article and use the existing verify/save control.
No bulk crawl, content publication, AI call or Glassix write ran.

The desktop inspection helper failed to initialize (missing kernel assets), so
window contents were not independently inspected through that helper. The host
worker's real open/navigation response, not the demo, confirms its waiting state.

## Sendix configuration/bootstrap and automatic reuse (2026-11-03)

The user's Chrome screenshot shows Sendix's own `Failed to load configuration`
message at a hash `message/view/msg9/...` route. An isolated actual Byparr probe
identified a local cause: the browser guard refused Sendix's cross-origin
`sendix.backend.wyze1.info/Services/API/v4/API.asmx/GetSessionDetails` request,
configuration assets and the ordinary reCAPTCHA iframe. No credentials were
entered in the diagnostic browser.

The Sendix adapter now permits only the exact HTTPS frontend/backend pair,
source-frame API requests under `/Services/API/v4/API.asmx/` and read-only assets
under `/data/v4/`. Backend main-frame navigation, other tenants, unrelated paths
and arbitrary sibling domains remain refused. The owner's access header never
follows the backend request. Browser-generated backend session authorization is
retained for that explicit API scope. Scoped saved state includes only these two
origins; default single-origin behavior is preserved for all other sources.
Official Google/reCAPTCHA HTTPS frames can render with the same frame/path and
credential-stripping safeguards as the existing verification-frame handling.

A second actual probe returned 200 for the configuration files and
GetSessionDetails and rendered `מרכז המידע` without the configuration error.
HomepageWidgets, ContentTree and AutoCompleteSuggestions still returned 403.
There was no visible password form, no account sign-in and no accepted content.
Do not call this a successful authenticated crawl or complete Cloudflare access.
WYZE's saved form-login option remains disabled; the user was asked whether the
credentials had already been filled in the portal, without asking for a password
in chat.

The real page and CAPTCHA exceeded the previous 256-process/thread budget. The
service keeps its 2 GB memory limit and isolation but now allows 512 PIDs. The
proxy admits at most 32 clients before spawning threads and suppresses socket
cancellation traces; pinned/public-only TLS transport is unchanged. A live retest
with that budget rendered the knowledge-center shell without the configuration
error; the same three backend API endpoints still returned 403.

Automatic Byparr now waits for rendered form/content instead of spending the whole
deadline waiting for network idle on a polling SPA. It can seed its connection
from a source-scoped local connection verified and saved earlier, with the same
fingerprint and 24-hour validity checks; it never imports raw browser profiles.
Content must still pass fresh verification. Reopening a restored configuration
error performs a real reload, since changing only the URL hash does not reload
the application. Such an error cannot verify as article content.

Host recovery also identifies and restarts only a stale worker for the exact
script and state directory, waits for a fresh heartbeat and reports a failure
instead of silently spawning another process against a locked service file.
Private atomic writes retry transient Windows sharing locks, and heartbeat I/O
errors no longer permanently kill the liveness thread. Profiles are preserved.

Thirteen browser/network/IPC tests passed, including cross-origin rejection,
source-cookie boundaries, connection admission, Windows write-lock recovery,
cached-error reload and real Chrome fixture persistence/isolation. Ruff and
PowerShell parsing passed. Live account login and knowledge collection remain
unverified. No bulk crawl, publication, AI call or Glassix write was performed.

The actual Byparr fixture/crawler-IPC probe also passed automatic fetch, cookie
reuse, restart restoration, tenant/source isolation, host-verified state reuse
and completion while the page continuously polls. The production host worker and
Byparr service were reloaded with the fixes. The user then confirmed filling the
credentials; safe inspection found enabled form login and username/password
presence in both the indexes and vendors configuration. No values were printed.
A real single-page automatic attempt with that saved configuration returned
`awaiting_user`, no accepted HTML, in 35.9 seconds. Do not infer successful account
login merely because credential presence and service readiness now pass.

Further diagnosis identified `cf-mitigated: challenge` and HTML on the backend's
GetSessionDetails 403. This is a separate Cloudflare challenge for the paired
backend, before account authentication. Byparr now makes at most one automatic
auxiliary-page verification attempt in the same source context and reloads the
source afterwards. While that page is owned by the worker, the guard temporarily
allows only a GET/HEAD document at the exact GetSessionDetails endpoint and that
backend's `/cdn-cgi/challenge-platform/` requests. Account POSTs, unrelated paths,
other tenants and arbitrary origins stay denied; authorization/owner headers are
stripped from auxiliary navigation. The scope is removed in a finally block and
the auxiliary page is closed. No shared browser profile or remote control port
is introduced. Jobs are bounded to 90 seconds with a 105-second IPC wait.

The extended actual-Byparr intercepted fixture passed the backend challenge flow
end to end: the frontend receives a fixture API challenge, Byparr arms only the
paired verification scope, invokes the solver once, reloads the source, accepts
the fixture article and removes that scope. Persistence, isolation, polling and
host-state transfer stayed green. Thirteen focused non-GUI tests passed; the
cached-error/Chrome persistence case had passed separately. Ruff passed.

Final live result after reloading the service with the automatic backend step:
credentials were present and the service was available, but the same single
Sendix page returned `blocked / challenge`, no HTML, after 51.3 seconds. This is
an actual unsuccessful clearance, not a verified sign-in. No bulk crawl, index
publication, AI call or Glassix write ran. Byparr is automatic and tested, but
remote Cloudflare access for this source remains a live limitation.

## Reliability and recent upstream research — 2026-11-03

The source card now shows loading/security/sign-in/content-check stages, a safe
failure reason and remaining cooldown. Readable content and verified account
sign-in are separate claims. Missing credentials, missing success indicators,
thin pages and configuration failures are no longer presented as a successful
account login. A configuration error is rejected regardless of word count.
Stale loading status becomes a timed-out failure instead of spinning forever.

The frontend and exact Sendix backend share a persisted cooldown. Numeric and
HTTP-date Retry-After are honored without shortening an existing pause. New
open/verify/fetch commands are refused during cooldown, including commands
already queued for the host worker; close remains available. Pending/active
commands are checked before enqueuing another request. This is duplicate
suppression, not a distributed transactional rate limiter: simultaneous writers
can still race before the worker's serialized execution. Do not scale workers.

Byparr acknowledges commands and checks their remaining age and cancellation.
The caller cancels timed-out jobs and removes commands still in the queue.
Expired jobs return an explicit result. Temporary responses/ACKs/cancellations
are removed after five minutes. Context eviction has a ten-second close bound,
and live context reuse expires after 24 hours. Sessions remain scoped by source,
company and credential fingerprint. No private browser profile is imported.

Research checked primary upstream pages on 3 November:
- https://github.com/ThePhaseless/Byparr/pull/444 (opened 1 November): still open;
  dependency update, not demonstrated WYZE access. Its author also describes
  unwanted external egress-IP lookups in a broader dependency update. We did not
  adopt that unmerged dependency set or enable external IP discovery.
- https://github.com/ThePhaseless/Byparr/pull/441 (opened 25 October): still open;
  proposed protocol fallback and concurrency limits, not a verified Sendix fix.
  Indexify already limits the worker to one active browser context.
- https://github.com/ThePhaseless/Byparr/releases: the pinned release remains
  3.0.4. Keep the Dockerfile digest for reproducibility; do not replace it with
  an unreviewed moving tag as a supposed fix.

Validation: 31 focused Python tests passed; TypeScript, ESLint and Ruff passed.
Four desktop/mobile source-card tests passed after rebuilding the preview (the
first run incorrectly exercised the previous build). The actual Byparr fixture
passed persistence/restart, tenant/source isolation, pipeline IPC and the paired
backend verification scenario. All website responses in that probe are fixtures.
No additional live WYZE request was made during this reliability upgrade.

Remaining: real Sendix account login and article extraction are unverified.
The six-stage request is not fully achieved while that access remains blocked.
There is no claimed guarantee against IP blocking, no identity rotation, and no
automatic retry loop. Real login-flow discovery and full crawl validation must
wait for accessible content; preserve last-good results meanwhile.

Deployment: portal build/publication and runtime preflight passed. Backend and
source-browser were restarted; the host source worker was refreshed. Both browser
heartbeats are available; health/readiness/portal return 200. A repeated Byparr
fixture hit its old five-second polling assertion while builds/UI tests ran;
that readiness check now allows 15 seconds (polling remains continuous, so an
incorrect network-idle wait still fails). The complete fixture then passed.
The first live portal walk could not restore access because the local sign-in
helper was stopped. Starting it through start-local-signin.ps1 restored its
authenticated session response to HTTP 200; no keys were printed or changed.
The full live smoke was run again and is NOT green: desktop timed out restoring
access; mobile visited all hub/WYZE screens with one heading each and no writes,
but recorded two aborted operations GETs during navigation. A separate fresh
Chrome diagnostic subsequently completed local sign-in and company loading with
no pending requests. Do not describe the full live smoke as passed.
A final read-only fresh-Chrome check waited for company loading, navigated to
WYZE content and verified that the source-browser card renders. Its first poll
was still loading at capture; service availability is independently verified by
the backend status response. No command button was clicked.
