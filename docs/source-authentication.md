# Source website sign-in and WYZE preparation — 2026-11-02

## Sendix normal-Chrome sign-in correction — 2026-11-05

The user can access Sendix from their normal Chrome but the isolated crawler
window fails. Sendix's sign-in button now calls the local host helper's fixed
`/source-login/sendix` action. It opens the standard installed Chrome with only
`--new-tab https://sendix.wyze1.info/#/`, using normal Chrome profile selection.
No personal profile is imported and no cookies, credentials or browser storage
are read or copied. The helper accepts only exact local portal Origins/Host and
the existing custom request header; no arbitrary URL/command can be supplied.

The sign-in dialog separates regular website access from automatic crawler
access. Isolated crawler controls remain under Advanced and their verification
and cooldown rules are unchanged. A real normal-Chrome launch displayed the
Sendix knowledge home without configuration error or challenge. This does not
verify isolated crawler login or full Sendix collection. Three Node tests and
four desktop/mobile source-flow fixtures passed, plus TypeScript/ESLint/build.

The source editor now has **נדרשים שם משתמש וסיסמה**, website username/password
fields and optional login URL/selectors. This applies to knowledge sources and
catalog indexes through their existing shared editor. Saving settings never logs
into a site, crawls it, calls AI or publishes content. Existing tenant permissions
and `auth_crawling_enabled` remain enforced. Passwords stay in the existing private
source configuration (and private configuration backups/history); they are not
browser portal passwords. This work does not introduce at-rest encryption.

The vendor API, template API and source health response omit saved passwords,
including legacy copies inside calibration recipes. They return `password_set`.
An unchanged empty password field keeps the prior password only for the same
company/source, username and login origin. A changed identity requires a new
password. Unchecking the option saves `auth_config=null`. History comparisons
retain their existing whole-auth-config redaction.

An administrator can prepare an incomplete source, whose public status is
`credentials_required` / **נדרשים פרטי כניסה**. It cannot start a crawl: the engine
validates the selected source before creating output or opening a network session.
An incomplete source does not prevent selecting another complete source.

## Runtime behavior

Authentication now runs in the crawl's own Playwright context, so cookies,
localStorage and in-memory sessionStorage survive navigation between pages. A
visible password form must disappear (plus an optional success selector); the
mere presence of a cookie is not considered successful authentication. Failures
use credential-free messages and stop authenticated crawling, rather than falling
back to an unauthenticated HTTP page. A password form encountered during page
collection also stops collection. No CAPTCHA or second-factor bypass is provided.
There is no interactive OTP handoff/import of a user's personal browser profile.

Login is restricted to the source's first start URL origin. The public-network
guard remains active. Cross-origin navigations, XHR/fetch, non-read methods and
Authorization-bearing requests are blocked for authenticated sources; static CDN
assets can still load. HTTP downloads receive host-scoped cookies rather than an
unscoped cookie dictionary. Auth setting changes invalidate extraction caches by
hash; plaintext credentials are not written into those cache metadata files.

After successful authentication the source's cookies and same-origin localStorage
are saved under `STATE_ROOT/auth_sessions/companies/COMPANY_ID/HASH_browser.json`.
These are private bearer credentials, excluded from API responses and logs. Writes
are atomic and use owner-only file mode where supported. Parent-domain cookies are
narrowed to the intended source host. Cache entries are tied to the exact login
configuration fingerprint and limited to 24 hours. A later crawl tries the saved
state first; a rejected/expired login falls back to saved username/password. A
changed password prevents reusing the previous state. sessionStorage is kept only
within a crawl; sites relying exclusively on it sign in again on the next run.
Unscoped CLI runs do not reuse company sessions. Tenant configuration backups
already include this auth_sessions subtree; portal-user sessions remain excluded.

URLs with a `#/...` fragment retain their route identity, unlike ordinary document
anchors. They automatically use Playwright. This lets WYZE article routes such as
`#/object/view/36588` remain distinct rather than collapsing into the home page.
Existing 46 golden crawl scenarios stayed unchanged.

## Prepared company and limits

At the user's explicit request, the local application now contains company
`wyze`, display name **WYZE**, content data type, and source **מרכז הידע של Sendix**:

- Start/login URL: `https://sendix.wyze1.info/#/`.
- Allowed host: `sendix.wyze1.info`; browser enabled; whole-site scope bounded to
  200 pages and depth 4; minimum 25 words; ordinary collection types enabled and
  media decoding disabled.
- Sign-in required; username/password empty; public status **נדרשים פרטי כניסה**.
- No scheduled crawl was enabled and no real source crawl or publication was run.

Read-only browser navigation reached WYZE's home page and one rendered article;
no credentials were supplied. This is not proof of successful authenticated WYZE
crawling, coverage of its private articles or its login selectors. The site's
actual login and any additional verification still require the user's credentials
and an explicitly authorized live run. If its login origin differs, do not widen
credential forwarding silently; establish the intended login destination first.

## Validation

- Before and after: all 46 existing golden crawl scenarios passed.
- Related backend regression selection passed (86 cases: golden, content-source,
  portal-operation and backup tests). An initial new browser fixture was repaired
  to model hashchange rendering; its final tests passed.
- Eight new source-auth tests passed, including real isolated Chrome fixture
  login/rejection, SPA storage, reusable/expired sessions, credential changes,
  tenant partitioning and incomplete-source refusal before network access.
- The API credential/history tests verify write-only responses and preservation
  on masked round trips. No real source account is used in tests.
- Desktop/mobile mocked UI checks passed for password fields, masked reload,
  password replacement, disabling sign-in and no horizontal overflow. Existing
  calibration preview checks also passed.
- Ruff, portal ESLint, TypeScript, production build and runtime preflight passed.
  The backend was restarted after checking that no crawl was active.
- The original live suite requires ronlight/gamida, absent on this migrated
  machine. The actual prepared WYZE source was verified in the running portal.

## Login feedback and stalled attempt (2026-11-02)

The user supplied credentials and manually started a WYZE crawl. The process and
Chromium remained alive, but the run log was empty and no pages were collected.
This did not establish successful sign-in. The attempt was cancelled; its source
configuration and credentials were retained. No replacement live crawl was run.

The catalog CLI now enables its structured INFO events, and the launcher writes
an initial preparation message before Python begins. Login emits fixed-field,
flushed events for connecting, submitting, verified fresh login, verified saved
session, and failure. No username, password, cookie, request body or exception
text enters these events. The most recent authentication event survives log-tail
truncation and remains company scoped. The source list and live crawl screen show
these states, plus actual queue-based page progress; login waits do not invent a
percentage. A stopped attempt awaiting verification explicitly remains unverified.

An authenticated source skips public sitemap/help-center discovery before login.
Its browser transport shares a 90-second login network deadline, clipping socket
timeouts and rejecting subsequent requests after expiration. DNS pinning, public
address checks, certificate verification and same-origin credential restrictions
remain enforced. This bounds network waits; it is not proof of the original hang's
exact cause. Existing page navigation limits remain in effect after login.

Manual cancellation now finalizes without the scheduler, fenced against ingestion
or healing, and clears stale source status when cancelling an interrupted attempt.
Verification passed: 77 auth/network/golden cases (including all 46 unchanged
golden scenarios), 23 automation cases, desktop/mobile mocked sign-in feedback,
ESLint, Ruff and the portal production build. Live WYZE sign-in is still unverified.

Deployment: after confirming the crawler was stopped, the backend was restarted
and `/health`, `/ready` and the published portal answered successfully. The
interrupted attempt was cancelled through the API; Chrome shows **בוטל**, the
new feedback card, and explicitly no verified sign-in. A read-only production
walk passed on desktop and mobile with `INDEXIFY_LIVE_COMPANIES=wyze`, one heading
per screen, no overflow, no application failures and zero write requests. The
live suite now accepts this company override, retaining its old default pair.
The first mobile walk reported an aborted operations request during navigation;
its screen checks and zero-write check passed. A fresh mobile walk passed fully
(1 case), so the aborted navigation request did not recur. Historical interrupted
run notes remain in the operations history; no current crawl is running.

## WYZE security interstitial and missing runtime auth (2026-11-02)

A later user-started run reported one page / 46 words / queue exhausted. The
user supplied the captured text: Cloudflare's "Performing security verification"
and "Verification successful. Waiting for ... to respond" interstitial, not a
knowledge article or proof of account login.

Root cause of absent login events: company files hold both editable `indexes`
and the `vendors` mirror consumed by the crawler. The mirror omitted auth_config,
so saved credentials never reached build_vendor_configs despite the editor and
normalization tests passing. The mirror now preserves auth_config. The API
credential regression now reads the actually saved file through
build_vendor_configs and verifies the account and secret survive. The private
WYZE configuration was re-saved, and a safe boolean-only inspection confirmed
runtime auth, username, password and browser present.

Security interstitial detection now recognizes the user's exact modern wording
and classic challenge pages. A bounded wait permits the site's own automatic
verification to finish; it does not solve CAPTCHAs or change network restrictions.
Persistent verification stops login before credentials are filled, or stops page
collection before content/cache writes, with a distinct `blocked` event. HTTP
challenge failures without a functioning public Help Center fallback also fail
the run. Last-good publication remains untouched; blocked/failed progress bars
are hidden instead of implying successful collection.

One previous golden edge expectation deliberately changed from successful queue
exhaustion after unresolved challenges to an explicit access error. Its archived
snapshot is retained; the test now asserts failure and absence of challenge
content. Other golden expectations are unchanged. Fixtures cover persistent
verification, automatic verification finishing before login, ordinary Cloudflare
help text remaining content, credential delivery from the stored mirror, and
desktop/mobile blocked feedback. Initial fixture failures were corrected (HTML
script escaping, optional output file and waiting longer than the idle poll).
The user has account credentials only and no contact with the site administrator.
No guarantee that a site-controlled Cloudflare restriction is removed is made.

Live verification after the configuration repair: a login-only probe (no crawl,
collection, AI, publication or Glassix call) failed before any credential submission
event. A separate read-only guarded browser fetch showed title `Just a moment...`,
recognized Cloudflare markup, zero password inputs and no login buttons. Thus
remote access remains blocked and authenticated WYZE access is not verified.
The generic login timeout path now checks for a visible challenge before naming
the result, so it reports `blocked` when a challenge remains on screen.

The portal's historical "No valid products or pages to ingest" message is now
translated, with a matching error-envelope code. The first live portal walk found
that existing untranslated message; it did not establish any successful ingestion.
Desktop/mobile mocked blocked feedback passed. The automatic-verification fixture
passed after fixing its nested script escaping; the other source/golden cases and
the saved-configuration credential regression passed.
Final deployment verification: source/error-envelope tests, Ruff, ESLint and the
production build passed. The updated backend and portal return HTTP 200 for
health/readiness/portal. The final read-only live walk passed both desktop and
mobile (2 cases, zero write requests), including the translated historical error.

## Browser sign-in simulation and solver research (2026-11-02)

At the user's request to simulate the proposed browser flow, the source feedback
card now includes **הדמיית התחברות בדפדפן**. It opens the shared Dialog component,
allows selecting a source, and walks through browser opening, manual sign-in,
article verification and continuation. Both success and persistent block can be
simulated. All stages are explicitly labelled simulation: no window/session,
credential transmission, cookies, actual verification or crawl is created. It
does not change the real run feedback. Only source name and hostname enter the
demo; it receives no saved credentials. A real desktop-browser-to-crawler session
bridge remains unimplemented.

The user also requested ideas from CapMonster Cloud and the Byparr GitHub topic.
Primary sources reviewed:
- https://github.com/CapMonsterCloud/capmonster-captcha-solver-docs
- https://docs.capmonster.cloud/docs/captchas/turnstile-challenge-task/
- https://docs.capmonster.cloud/docs/captchas/turnstile-task/
- https://github.com/ThePhaseless/Byparr

Design ideas, not installed integrations: a separate local browser service behind
a source-scoped interface; persistent connection ownership; bounded verification
jobs and clear failures; content verification before continuing collection. A
remote solver would be a distinct opt-in provider with task/cost limits and
minimal task data, keeping website account credentials out of provider payloads.
Turnstile tokens and full challenge clearance are different result types, not an
automatic authenticated website session. Byparr explicitly gives no guarantee
of passing challenges. No project was installed, no paid account connected, and
no WYZE content or account credentials were sent to either service. Website
security-policy blocks remain distinct from challenge-solving capability.
