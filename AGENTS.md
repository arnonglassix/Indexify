# Project memory

## Migration folder hierarchy fixed and backfilled live (2026-11-05, latest)

User asked to close missing folder hierarchy. Added source-scoped observed graph
to Chrome queue and authenticated POST source-browser/structure. Every visited
navigation link records its parent even if the article was captured previously
through a home-page shortcut. Folder/source IDs are stable URL hashes; exports
retain source object IDs, parent_ids, article folder_ids, hierarchy_paths and
mapping provenance. Transitive home-page shortcut parents are removed during
export; separate memberships and equal folder names stay distinct. Empty folders
are retained. Structure JSON lives in the tenant uploads tree (included by the
existing catalog backup), hashed by source name + configured first origin.
Completed graph survives interrupted refreshes. Exact origin/source/tenant,
CSRF and crawl permission guards remain. Cycles, depth/path expansion and size
are bounded. Legacy queues resume with incomplete-structure reporting.

Added Advanced structure-only update: it walks existing source DOM but does not
upload/copy articles or binaries again. Used this from real Indexify Chrome tab
1601202799 / browser 3 after confirming previous full run had completed at 09:50.
New structure-only run completed at 10:31: 15 unique URLs (8 articles, 7 navigation
pages), 29 tasks including duplicates, queue 0, raw graph 15 nodes / 25 edges.
All 8 stored articles now have exactly one two-level path starting Sendix DB,
under Templates / Campaigns / Contacts / Reports. Six real folders plus virtual
export root, including empty Settings. Existing 58 uploads (8 article captures +
50 native files) have identical IDs, checksums, timestamps, filenames and sizes.
All exported native SHA-256 checks passed; all folder/parent references resolve.

Artifact: artifacts/kms-migration/sendix-knowledge-with-folders-2026-11-05.zip,
1051254 bytes, SHA256 47e2b4a90c8c59408c471139c09122757554804265cb40fa180e0a3209bd2ac4.
Contains hierarchical index.html, manifest folders/memberships and structure.json,
8 articles, 50 originals, coverage report. Source-wide completeness and remote
destination import still unverified; Loom references remain references.

7 runner tests + 11 scan/original tests passed; 15 focused backend capture/export/
structure/real API scope cases passed, then 9 structure/export checks after final
budget/report edits. 8 desktop/mobile routing, graph-only, trial-resume fixtures
passed; TypeScript, targeted ESLint and builds passed. Portal published. Backend
restarted only idle, after actual Chrome completion. No extension changes or
permission/refresh requirement; installed 0.5.0 remains sufficient. CUA detached
from the runner near the end, so followed backend persisted ACKs and confirmed
completion from fresh review tab 1601202913. Do not refresh active runners.
No AI, publication, Glassix or remote migration writes occurred.

Final verification after deployment: health/ready/portal all 200, runtime preflight
passed. Fresh review tab 1601202913 shows 8 articles mapped, 6 folders + export
root, 25 observed links and zero pending. Proof screenshot saved at
artifacts/kms-migration/sendix-hierarchy-completed-2026-11-05.png; review tab kept
as deliverable. Latest portal label distinguishes real folders from virtual root.

## Sendix automatic collection finished live (2026-11-05, latest)

User confirmed connector 0.5.0 refresh and Sendix access permission. Reloaded idle
Chrome portal tab 1601202479 (browser 3), selected ONLY Sendix on Live Crawl and
clicked the primary Indexify crawl button. The automatic run finished without
manual source navigation, error or trial cap: 8 articles, 7 navigation pages,
29 discovered tasks (including duplicate links), 15 unique checked URLs, queue 0.
Consist's previous queue remains paused; it was not resumed. Portal results are
filtered to Sendix so the new content is visible separately from older Consist.

UI reports 51 copied attachment references / zero transfer failures. These map
to 50 unique native uploads: 33 JPG, 13 PNG, 4 XLSX. One original is referenced
twice; this is reuse, not a lost export. All 51 copied references resolve to the
50 exported file IDs. All native SHA-256 checks pass. No native video copied:
10 Loom embed references point to 6 distinct videos, retained as references.
Source total remains unknown; queue exhaustion is not proof of complete source
coverage or migration. No FAQ pairs/hierarchy paths were captured in these items.

Generated artifacts/kms-migration/sendix-knowledge-2026-11-05.zip (1049105 bytes),
8 readable articles + 50 originals + coverage/missing report. ZIP SHA-256:
a59bbd4f1d64300e3bc719df8e0605c575c1dbf9210b4214f86e4e6ab1c78073.
Proof: artifacts/kms-migration/sendix-completed-2026-11-05.png. Actual UI displays
finished and no pending tasks. No source/connector code changed this turn, so no
further extension refresh is needed. No backend restart, AI, search publication,
Glassix or remote destination import occurred. Full-source completeness, native
Loom transfer, formatting/tags/history/access migration remain open limitations.

## Full Sendix Chrome support (2026-11-05, pending user extension refresh)

User explicitly selected Sendix for automatic full collection. Regular Chrome
Sendix root is signed in and shows the same gallery/list read controls as Consist.
Connector 0.5.0 now supports exactly both tenants. Shared backend article scope
requires the selected source's first configured exact origin; originals permit
only that origin and its paired backend. No cookie/profile/password export.
Sendix joins primary live-crawl Chrome routing; legacy server actions remain
Advanced. Full Chrome runs default to queue exhaustion, no 20/200 run cap;
optional trial cap is unchecked. Serial delays, ACK-before-advance, per-source
queues, global worker lock, 5000 pending bound and pause-on-error remain.
Completed queues restart fresh on a subsequent explicit start. Source-editor
scope help now distinguishes server limits from full Chrome collection.

15 Node tests and 20 focused Python tests (--no-cov) passed. Four corrected
desktop/mobile routing cases and four regular-login/trial-resume cases passed;
initial routing fixtures used an incorrect checkbox exact name, now fixed.
TypeScript, targeted ESLint, build/publication and portal preflight passed.
Ruff unavailable in both available Python runtimes, not claimed. ZIP updated.
Backend server lease confirmed idle before restart. Chrome portal source screen
was Sendix with no runner; subsequent CUA click timed out despite reacquisition,
so no new live Sendix crawl was initiated. User must refresh the installed
connector to 0.5.0, approve new Sendix host access if asked, then refresh portal
while idle. Continue live verification from Indexify after that action.
Do not claim full Sendix coverage, original-file success or migration completed.
No AI, search publication, Glassix or remote migration write.

## Sendix sign-in opens regular Chrome (2026-11-05, latest)

User reported source sign-in window fails while normal Chrome works, and explicitly
identified Sendix. Its stored source/login URL is correctly https://sendix.wyze1.info/#/.
The old button queued an isolated Playwright crawler profile. Sendix's primary
button/modal now opens the normal installed Chrome via the loopback host helper,
without proxy/automation/profile-directory/user-data-dir arguments or cookie import.
The helper endpoint is fixed /source-login/sendix, accepts no arbitrary URL, and
retains exact Host/Origin/custom-header checks. Existing crawler open/verify/close
commands and cooldowns remain separate under Advanced; regular browser access
does not mark automatic crawler authentication verified. Consist connector unchanged.

Three Node host-helper/startup tests and four desktop/mobile normal/legacy source
UI cases passed; TypeScript, targeted ESLint, build/publication/preflight passed.
Reloaded only the uniquely verified project node helper (full script path and
project health checked); backend and browser workers/data were not replaced.
Health reports source_login_chrome=true. A real helper POST returned opened=true;
Chrome inventory confirmed the new Sendix tab in profile ארנון. Read-only live DOM
confirmed the Sendix knowledge-center home, no password form, no configuration
failure and no security challenge. This verifies regular browser access only,
not the isolated crawler's sign-in or Sendix crawling. No crawl, AI, publication
or Glassix action initiated for this fix. No extension refresh is needed.
The published real portal button was then clicked in tab 1601202479. It opened
Sendix tab 1601202543 in the same regular Chrome profile. Its knowledge home
was verified again, without a password form or configuration failure. Screenshot:
artifacts/source-login/sendix-regular-chrome-live-2026-11-05.png.

## Live captured-content inventory upgrade (2026-11-04, in progress)

User requested FULL Consist trial and visibility of all saved content. Source
capture and attachment pipeline is actively being checked, not a remote import.
Added services/knowledge_inventory.py to media inventory: source-filtered native
migration files and readable article titles (modern JSON + bounded legacy DOCX
metadata, entities/DTD refused). Native file endpoint enforces company/source
scope and exact own-upload path, attachment response, no AI/index registration.
Portal CrawlKnowledge now includes original image/document/video rows, image/
video preview, native download, original article links and captured title mapping.
Browser captures retain stable upload IDs for curation, but display as website
articles. Counts explain recrawls update existing URLs. Chrome activity now uses
the active content polling interval. No extension/permission update needed.

Focused backend capture/transfer/inventory/media tests passed, including real API
auth/cross-company native downloads; three inventory tests passed after legacy
title support. TypeScript, targeted ESLint/Ruff, build/publication and preflight
passed. Two new desktop/mobile mocked title/native-content cases passed. Backend
restarted only with server idle and Chrome queue visibly paused; readiness 200.
Actual Chrome view shows all 50 readable article titles + native files. Actual
JPG preview opened through the authenticated local endpoint. Proof:
artifacts/kms-migration/original-preview-live-2026-11-04.png.

Browser 4 disconnected; user reconnected as browser 5. Main portal tab1601201962
became Debugger unattached despite claim; a new agent-created reviewTab on browser
5 works and continues the same localStorage queue after original runner paused.
Latest live continuation is ACTIVE at 31 articles / 12 navigation pages / 24
pending, 68 discovered, with 26 native files saved. Four failures are historical
pre-0.4.3 and require recollection. Do not restart backend or refresh the active
runner. Full run has not completed; follow through until finished/paused, then
update this memory. No AI, search publication, Glassix or remote import write.

## Connector 0.4.3 native transfer verified live (2026-11-04, latest)

User confirmed refresh to 0.4.3. Refreshed portal through its reconnect dialog,
selected Consist and continued using Indexify's primary crawl button. Three-item
run passed, then continued bounded run. Three actual original JPG files were
copied automatically: 24980 bytes from article 47170, 6767 and 27963 bytes from
article 48854. Stored SHA-256 checks and exported bytes all match. Three linked
native resource references resolve in exported articles. This is real native
image collection, not a fixture/canvas conversion. PDF/video automation remains
unverified. Earlier manually imported original PDF (1505910 bytes) retained.

Current Chrome queue PAUSED at one-item test cap, no error: 13 articles / 9
navigation pages / 41 pending, 63 discovered and 22 checked. Four native failures
are historical pre-0.4.3 failures, still need targeted recollection. A stop request
during file copying preserved the current article in the queue; resuming one
item finished its article ACK and reused already stored bytes without duplicates.
Native disk count is three, matching the final UI count.

Regenerated artifacts/kms-migration/consist-knowledge.zip: 50 historical/latest
article captures + 4 original files (3 automated JPG + 1 earlier manual PDF), all
ZIP original SHA-256 checks pass. complete_migration remains false, source total
unknown and destination import not configured. Proof screenshot:
artifacts/kms-migration/chrome-originals-success-2026-11-04.png. No connector code
or permissions changed this turn, no further refresh needed. No AI, publication,
Glassix or remote migration write. Full source and attachment coverage unfinished.

## Migration pilot and Chrome progress (2026-11-04, latest)

Read docs/knowledge-migration.md. Final direction is future KMS/Clearmash to
WYZE; current Consist collection is a fidelity trial, not a remote import.
Chrome progress monitor is published and live verified: discovered/checked/
saved/pending, current phase/item, file progress, heartbeat and unknown inventory.
Round counters differ from the 50 historical captured articles. Navigation away
pauses after the current action; no background scheduler.

User reconnected Chrome (browser 4, portal tab 1601201962). Portal-driven bounded
live runs reached 7 articles / 8 navigation pages / 43 pending, 58 discovered,
15 checked. Queue is PAUSED by agent after four failed native transfers.
Native failures were Chrome executeScript argument validation: optional arguments
were undefined. Fixed to explicit null, reproduced the failure in the Node fixture
first, and all nine Node tests then passed. Disk/ZIP connector is now 0.4.3,
same permissions. User must refresh the installed connector to load the fix;
no automatic original-file transfer success claimed. Four failed files need
recollection later; current queue ACK already advanced. Proof:
artifacts/kms-migration/chrome-pilot-paused-2026-11-04.png.

Original transport now stores migration-only exact bytes without text parsing/AI,
so scanned PDFs remain valid originals. Seventeen focused Python tests and Ruff
passed including opaque-file retention, cleanup, retry and source fencing.
Backend restarted only while idle; readiness 200. Portal broad smoke is NOT green
today (desktop company-load timeout, mobile navigation-aborted companies GET).
No search publication, AI, Glassix or remote migration write. Yesterday's pause
was resumed. Await connector refresh before continuing the attachment test.

## Unified crawl button and contextual assistance (2026-11-03)

User requests one activation button and removal of redundant controls. The live
crawl screen detects selected Consist sources and routes its primary 'הפעל סחיבה'
button to the existing Chrome queue via an acknowledged React request token.
It does NOT POST server run/start for these selections. Mixed Chrome/server
selections require separate runs; no implicit multi-source crawl. Embedded
SourceBrowserControl hides its duplicate start button. In Chrome mode it hides
legacy Byparr/open/verify/close controls, server status/PID and server-only options;
old server logs are collapsed and explicitly separate. Single-article capture and
per-run cap are under Advanced. Source editor's whole-company crawl button is
removed for content sources. General whole-company CrawlNow prechecks vendor
definitions and refuses to queue a server run when Consist exists, with guidance
to use live crawl. This is deliberate protection, not a completed mixed runner.

Chrome login/security/extension errors open shared Dialog with actionable sign-in
or portal-reconnect steps and 'השלמתי, המשך בסחיבה'. Queue is retained; actual
browser permissions, installation or challenges remain user actions. Browser
credentials are not copied. No extension code/permissions changed this round,
so only portal refresh is needed. No new live website crawl was initiated.
TypeScript/ESLint/build and fixture results recorded below when complete.
Ten desktop/mobile fixtures passed: primary-button Chrome routing without server
start, sign-in assistance/resume, single-article capture, queue limit/resume and
failed-upload ACK retention. TypeScript and targeted ESLint passed; build was
published and runtime preflight plus health/readiness/portal are 200. Busy state
is released on source-control unmount so switching sources cannot lock Start.
Read-only live mobile smoke passed. Desktop first flagged expected operations
cleanup during a hub/company transition that shared the same phase label; added
request-start URL tracking to the existing narrow operations/ERR_ABORTED filter.
Desktop rerun passed all menus with zero writes. This changes test classification
only, not product networking/security. No live capture was started during this
UX round. Portal needs refresh; the installed extension needs no update.

## User's live-crawl failure diagnosed (2026-11-03)

User asked to inspect their attempted crawl. Chrome tab 1601201060 at WYZE/crawl
shows server run 53f75b5e1ee9 (staging 94971b06d03e4b6f810413e0a6a7c3d5):
Sendix connected-source read failed, Consist plain server crawl hit a Cloudflare
challenge. Exit 1, zero captured pages; backend confirms no active process.
Two previous Consist documents remain. This is a routing/UX gap: main live-crawl
screen used server pipeline rather than installed Chrome connector.
Added Consist URL detection to vendor definitions in CrawlerDashboard, embeds
existing SourceBrowserControl for selected Chrome sources, disables normal server
Start for those selections and labels old server logs as separate. Mixed-source
server and Chrome execution must be selected separately; no new live attempt
was initiated during diagnosis. Build/tests/publication status below when done.

## Local portal access and live smoke fixed (2026-11-03, latest)

Fixed the deep-link race in App.tsx: initial workspace open waits for access
restoration and reruns when recovered operator credentials change; hash navigation
is ignored during restoration. Company-list fetch has a 15-second deadline and
timeout is treated as retryable server-not-ready rather than denied access.
Permissions/Host/Origin/CSRF checks are unchanged.

Live smoke ignores only operations GET/ERR_ABORTED whose starting screen differs
from the current screen (intentional polling cleanup). Same-screen aborts, other
endpoints, HTTP and console errors still fail. Readiness wait covers documented
native/helper/companies cold budgets (15+50+15 s), instead of expiring at 45 s.
New regression verifies no workspace opens before delayed recovery credentials.
14 focused desktop/mobile fresh/stale/deep/denied/missing-helper cases passed;
both host-helper security/startup tests passed. TypeScript, targeted ESLint,
build/publication and preflight passed. Full real live smoke passed BOTH desktop
and mobile against wyze (all menus, zero write requests). Health/ready/portal 200.
These supersede earlier broad-smoke failures. No customer crawl/AI/Glassix action.
Full Chrome/Byparr adaptive comparison remains a separate open gap.

## Content strategy criteria (2026-11-03)

Read docs/crawl-strategy-selection.md before modifying strategy selection.
Added evidence-first ranker and hooked existing HTTP/Zendesk calibration probes
to measured elapsed time/valid-item rate, known-inventory coverage and requested
type completeness. Unknown coverage is null; speed only compares same benchmark.
Only fully verified choices set preferred_collection_method; provisional plans
retain existing runtime behavior. Vendor config retains evaluation/preference,
and HTTP preference skips initial Help Center API seeding. Source calibration
note shows reasons/coverage/rates. This is NOT full Chrome/Byparr/hybrid adaptive
calibration, catalog calibration or post-run learning. No live crawl/AI/Glassix.
23 focused Python tests passed, including runtime HTTP preference. Ruff,
TypeScript, targeted ESLint, portal build/publication/preflight passed. Backend
restarted, HTTP health/readiness/portal internally 200. Full live WYZE smoke ran:
desktop traversed every screen with no writes but flagged a navigation-aborted
operations GET, matching a prior broad-smoke issue. Broad smoke is not green.
Mobile broad smoke also timed out in initial local access restoration (45 s),
another previously observed issue. No customer source was fetched in these checks.

## Removed obsolete source-login demo (2026-11-03)

User explicitly requested removing 'תצוגת הדגמה בלבד'. Removed its details block,
deleted BrowserLoginDemo.tsx, kept the source type inside SourceBrowserControl,
and removed the obsolete simulation-only browser spec. The real connector,
source controls, crawl queue and records were retained. TypeScript/build and
targeted ESLint passed; portal publication and runtime preflight passed.
All six focused desktop/mobile connection, resume and failed-upload cases passed.
Source search finds no remaining BrowserLoginDemo/demo label references in src.

During the carry-over live system check, a one-item resume attempt paused with
'טעינת פריט הידע לא הושלמה בזמן' before the attempted pause-button click. It did
NOT stop successfully via the pause control or item cap. UI retains 2 saved,
3 navigation pages and 27 queued. Do not claim all live checks green. Browser
control then timed out/reset and reacquisition reported 'Debugger unattached',
so final Chrome refresh of the published demo removal was not verified.

## Automatic parent traversal verified live (2026-11-03, latest)

After another user-confirmed refresh, Chrome extension browser reconnected as
browser 4 (profile ארנון; prior browser 3 unavailable). Reclaimed portal tab
1601201131, refreshed via hub to avoid the existing deep-link workspace/auth
race, opened WYZE then knowledge sources, selected Consist. Ran two bounded
automatic tasks. Fresh-parent-document strategy succeeded without manual source
navigation: folder count advanced 1 -> 3, pending tasks 19 -> 27 as children
were discovered; saved count stays two (these two tasks were navigation pages).
UI is paused at the two-item test cap with no error. Two source documents are
ready (150 and 158 words), not published. Three scan tests pass. The current
parent-transition strategy is now live verified; the previous paragraphs about
that strategy awaiting validation are historical. Full tree coverage, attachment
collection and unattended scheduling remain unverified/unsupported respectively.

## Automatic Chrome live follow-up (2026-11-03)

User refreshed extension and authorized continuation. After also reloading the
portal to replace the orphaned content script, automatic root discovery found
21 tasks and automatically saved article 73337. UI then paused on returning to
the parent tree. In-place tabs.update + reload did not fix the site's transition.
Manually navigating owned scan tab 1601201141 to its known root, then resuming
one item, automatically captured article 70344 and ACKed it. UI now shows two
saved articles, one navigation page and 19 tasks pending. Backend confirms two
ready source documents (one replaces the earlier manual 70344 capture).

Changed scan.js to create a fresh parent document when moving to another parent
URL, preserving browser authentication. Tracks tabs created by the live worker
in a Set and closes only those owned tabs as it replaces them. No personal tabs
are closed. Three scan tests pass, but new transition strategy is NOT yet live
verified. Asked user for another extension refresh; wait for their response
before continuing. Do not claim autonomous multi-page success yet: second save
needed manual recovery of the parent navigation. Source queue remains paused.

## Automatic Chrome traversal 0.2 (2026-11-03, pending live continuation)

User requested automatic collection. Added extension scan.js and portal
chromeCrawl.ts: serial traversal of observed Consist gallery/list-item anchors,
URL deduplication, expand-all when present, source-scoped localStorage queue,
cross-tab Web Lock, pause/resume and upload ACK before advancing. Dedicated tab;
4-second delays, 20-item default / 200 per-run maximum, 5000-task bound. Portal
must stay open; reopening requires Resume. Text only, no attachments/scheduler.
Manifest now 0.2.0; no additional permissions. Portal build published and ZIP
updated. Four desktop/mobile queue/failed-upload cases passed; three Node scan
tests passed, plus TypeScript/ESLint/syntax checks. No backend change this turn.

User refreshed extension once. Live 3-item test created root tab 1601201138 but
paused with zero saves because Consist retains a progressbar after its tree is
ready. Removed progressbar readiness gate; regression test verifies readable
tree is accepted despite this element. User said they will refresh the extension
later, so do not resume live testing until then. Queue remains paused (root
pending); no live automatic traversal success is claimed. Agent portal tab
1601201131 has the saved state under company wyze / Consist. Browser 3 is bound.
Known limit: traversal depends on visible Consist gallery/list-item classes;
unrecognized layouts/empty items need review. Do not claim coverage of all data.

## Chrome connector installed and real capture verified (2026-11-03)

User confirmed manual extension installation. From Chrome portal tab 1601201131,
selected 'מרכז הידע של Consist' and clicked 'אסוף מאמר מהחלון המחובר'. Real extension
and authenticated backend returned success. Upload storage confirms one ready
document/one extracted row, 162 words, from the currently open Consist article
/#/object/view/70344 ('ניהול תהליכי וואטסאפ והוספת מספרים'). Source URL and title
are inside extracted Markdown; row title still uses generated browser filename.
This is actual portal-driven visible-text capture, not a fixture. No publish or
Glassix write. Menus/icon labels remain in captured text, collapsed sections are
not guaranteed collected, and autonomous traversal is still unimplemented.

## Indexify Chrome connector foundation (2026-11-03)

User requires operation from Indexify and ultimately autonomous collection.
Added scripts/chrome-source-connector (MV3, permission only consist.wyze1.info;
portal bridge only 127.0.0.1:8777/portal). It captures visible text from exactly
one open Consist article on explicit portal click; no cookie/storage/password
access. It is NOT installed and NOT an autonomous crawler. DOM sections must
be expanded by the user; no navigation, schedules or resume yet.
Portal SourceBrowserControl has a Consist-only collect button. Authenticated
source-browser/capture verifies the selected tenant/source and origin, creates a
plain DOCX containing title/source URL/text and stores it through upload_history.
Existing documents/results/publication flow applies; nothing auto-publishes.
Three Python tests (real document parser, origin/source isolation) and two mocked
desktop/mobile UI tests passed, as did TypeScript, targeted ESLint/Ruff and build.
Portal published. New source 'מרכז הידע של Consist' created in wyze without
altering Sendix credentials. ZIP prepared at IndexifyRuntime/Indexify-Source-Connector.zip.
Real extension-to-backend collection remains untested pending one-time Chrome
extension installation. Do not claim the user's fully automatic goal is met.

## Authenticated Chrome content sample (2026-11-03)

Chrome extension browser 3 now works. User authorized a small crawl from the
authenticated consist.wyze1.info tab (different tenant from saved Sendix source).
Opened article /#/object/view/37149 and expanded its collapsible sections using
visible controls. Readable article content was verified. A 183-word verbatim
excerpt was saved through ReadablePage to pages.jsonl and sample.md under
IndexifyRuntime/local-catalogs/_runs/586744ea25b24aae83aa6d0432697524/companies/wyze/consist_browser_sample.
The row explicitly has partial=true and agent_browser_visible_dom provenance.
This is a staged excerpt proof, not full-article ingestion or an installed browser
crawl bridge. No cookies/passwords exported, index publication or Glassix write.
The browser clipboard bridge did not reach Windows clipboard; the failed read
was rejected before saving. Continue through the authenticated tab, not Sendix.

## WYZE attempt cleanup and fresh probe (2026-11-03)

User explicitly requested deleting previous attempts and trying again now.
Confirmed no active crawl and expired cooldown. Removed only five staging run
company/wyze directories (resolved under out_catalogs/_runs), 21 WYZE job-history
events and four crawl logs whose crawl_start vendors all matched this source.
Cleared the source's two browser-result records. Credentials, scoped sessions,
other companies and active catalogs were retained; cooldown protection retained.
One automatic Byparr page fetch then failed after 52.2 seconds: blocked/challenge,
no HTML, authentication unconfirmed. New cooldown is 1800 seconds. No further
retry, publication, AI or Glassix action was performed. Portal browser status
now reflects this new attempt rather than the previous blocked record.

## Byparr reliability follow-up (2026-11-03)

Read the final section of docs/local-source-browser.md. Source status now exposes
safe stages/reasons, cooldown and separately confirmed account authentication.
Both Sendix origins share cooldown; Retry-After is honored. Host commands and
Byparr both respect pauses; close is allowed. Timed-out automatic jobs are
cancelled, ACKed, age-bounded and temporary IPC files expire. Context reuse is
bounded to 24 hours. Duplicate suppression is not a transactional distributed
limiter; keep a single worker. 31 focused Python and four desktop/mobile UI tests
passed, along with TypeScript/ESLint/Ruff and actual Byparr intercepted fixtures.
Research found open upstream PRs #444 (Nov 1) and #441 (Oct 25), not a proven WYZE
fix. Preserve the pinned image. No new live WYZE probe was run. Real login and
article extraction remain unverified; do not claim all six requested stages are
finished or that IP blocking is impossible.
Portal and workers were deployed; HTTP health/readiness/portal are 200 and both
browser workers available. The local sign-in helper was restarted successfully.
Full live smoke remains non-green (desktop restore timeout; mobile operations
GETs aborted during navigation, despite all screens rendering and no writes).
Separate fresh Chrome sign-in/company-loading diagnostic succeeded. See doc.

## Request-pressure protection (2026-11-03, latest)

The user explicitly requested protecting the IP/other identifiers from repeated
attempts. Stop live probing unless needed within this new constraint. Latest
diagnostics showed backend verification TimeoutError with zero locally refused
requests; another attempt returned awaiting_user. No authenticated success.
Byparr now has persistent per-origin cooldowns shared across company/source IDs:
15 minutes, doubling on repeated failures up to 6 hours. Failed, blocked and
unverified attempts pause; successful verified content clears the failure count.
Cooldown survives container restart. The crawl bridge does not automatically
fall through to another browser during cooldown or after an unknown timeout.
The current Sendix origin was placed in a 15-minute cooldown and Byparr restarted.
Five targeted tests and Ruff passed. No further live website probe was run.
Files: pipeline/crawler/browser_backoff.py and tests/test_browser_backoff.py.
This reduces request pressure; it cannot guarantee the remote site won't block IPs.

## Sendix automatic browser/bootstrap update (2026-11-03)

Read docs/local-source-browser.md, final section. Sendix uses the exact paired
backend sendix.backend.wyze1.info. The old source-origin-only guard refused its
session/bootstrap API and caused a configuration failure. A bounded platform
adapter now allows its source-frame v4 API/data requests, keeps owner headers
private, and retains only this pair in scoped session state. Official reCAPTCHA
frames can render without source account headers. No arbitrary domain wildcard.
Live probes now render the knowledge-center shell and GetSessionDetails returns
200, but three content APIs still return 403; account/content access is unverified.

Further live diagnosis confirmed cf-mitigated=challenge on the paired backend.
Byparr now tries one automatic auxiliary verification of the exact approved
GetSessionDetails endpoint, with temporary backend challenge-path scope and no
account/owner-header forwarding. The scope is removed and the page closed after
the attempt. The actual Byparr fixture passed this full flow; focused network/IPC
tests and Ruff passed. Job/IPC bounds are 90/105 seconds. After deployment, the
real saved-credential one-page attempt still returned blocked/challenge, no HTML,
after 51.3 s. Automatic mode is installed and working as a mechanism; real WYZE
clearance/account login is still unsuccessful. Do not claim the block is fixed.

Byparr waits for rendered content instead of network idle, can reuse a previously
verified source-local state, and retains tenant/source/fingerprint/24-hour guards.
Its actual fixture/crawler test passed, including polling and verified-state
transfer. Thirteen host/network/IPC tests, Ruff and PowerShell parsing passed.
Source-browser resource limit is now 512 PIDs (still 2 GB), with proxy admission
bounded to 32 clients. Host stale-worker and transient Windows file-lock recovery
were added without deleting profiles. Both browser workers were reloaded.

The user has now filled credentials: enabled form login, username and password
presence were confirmed in both configuration mirrors without logging values.
The subsequent real automatic one-page probe returned awaiting_user, no accepted
HTML, after 35.9 s. No full crawl, publish, AI call or Glassix write ran. Earlier
notes saying login is disabled describe the state before this latest user save.

Desktop startup fixes are in docs/docker-startup.md (2026-11-03): shared stable
Node resolution, successful Compose stderr no longer aborts PowerShell 5.1, and
explicit visible Chrome launch. Both launcher modes and three existing Node tests
passed; a Chrome window titled Indexify was observed. UI inspection itself was
stopped by the tool's URL-confidence check, and reboot remains untested.

## Browser service live access follow-up (2026-11-03)

The user approved one live WYZE page without publication. Health/readiness/portal
and both browser services were ready. This exposed and fixed root-backend to
UID-1000 Byparr command ownership: only automatic command files are chowned to
1000:1000 before atomic publication, keeping 0600; no broad permission change.
Three targeted bridge tests and an actual cross-UID IPC check passed. The same
single-page retry returned awaiting_user, no accepted HTML. The real dedicated
host Chrome fallback opened and awaits manual sign-in/article verification.
WYZE's saved credential-login setting is currently disabled. Do not claim account
login, article collection or Cloudflare clearance succeeded. No bulk crawl,
publication, AI call or Glassix write ran. Details: docs/local-source-browser.md.
## Automatic local Byparr/source browsers (2026-11-02)

Read `docs/local-source-browser.md` before changing this feature. Actual Byparr is
installed as Compose profile `browser` / service `source-browser`, pinned by image
digest. Source-local persistence and automatic crawl integration are implemented,
and enabled for WYZE's existing Sendix source. SourceBrowserControl is the real UI;
the earlier demo is explicitly folded away. Byparr first tries automatic access;
only unresolved challenges request the dedicated saved Chrome window. Manual
prompts are deduplicated per company/source/prompt. No paid solver was connected.

Native TLS uses an authenticated DNS-pinned loopback forward proxy, keeping public
address and credential-origin guards. There is no published Byparr/debug API.
Private UUID filesystem queues bridge Docker to the host Chrome worker. Scoped
website sessions are included in tenant backups; transient jobs/other tenants and
portal login sessions are excluded. Startup is wired into the existing launcher
and logon helper; a real reboot remains untested. Never delete profiles/volumes.

Actual Byparr fixture + crawler IPC, persistence/restart/isolation, native HTTPS,
proxy security tests, host Chrome, permission and backup tests passed. Existing
97-case crawl/auth/network/backup regression passed. Desktop/mobile UI behavior
passed with a desktop rerun after Chrome teardown delays. No real WYZE clearance
or live crawl is claimed; no AI, publication or Glassix write ran. Preserve the
other uncommitted WAF/access-header work in this checkout.

## Browser login demo (2026-11-02)

User requested an interactive code simulation of manual browser sign-in. The
source feedback now offers **הדמיית התחברות בדפדפן**, using the shared Dialog,
with success and persistent-block branches. It is explicitly simulated and sends
no credentials, creates no real session/cookies, and starts no crawl. The actual
desktop-browser session bridge is not implemented. User also requested ideas from
CapMonster Cloud/Byparr; official docs were reviewed and design notes appended to
`docs/source-authentication.md`. Neither service was installed/connected or used
against WYZE. Preserve other sessions' WAF/access-header work in this checkout.

## Crawl upgrade plan, stage A: Cloudflare (2026-11-02)

Read `docs/crawl-upgrade-2026-11.md` before changing blocked-source handling or
access headers.

**The plan.** The user approved a crawl upgrade in this order:
1. Stage A, Cloudflare (done).
2. Measurement and correctness fixes.
3. Platform adapters (Shopify, WooCommerce, WordPress, help centers).
4. Automatic calibration and self-repair.
5. Discovery and pagination, concurrency, extraction, incremental crawling, UX, and live validation.

Live crawls of real sites need explicit approval.

**What stage A does.**
- `access.classify_block` names the block (challenge, 1020, 1010, IP/country, 403, rate limit) with its Ray ID.
- Owner-only blocks stop the crawl. The `source_auth` `blocked` event and the portal show the kind and the Ray ID.
- Each source can carry a secret `access_header` (default `X-Indexify-Access`).
  - It is bound to the exact origin of the first start URL and sent only there by `http_safety`. It is not sent after a redirect away.
  - It is kept in the crawler's vendors mirror. The portal shows only `value_set`, and configuration history redacts it.
  - The editor panel generates the value and gives copy-ready Cloudflare WAF Skip rule instructions.
- Sitemap reads now go through the network guard.

**The rule.** Never solve challenges, reuse `cf_clearance`, import a browser profile, or fake a fingerprint.

**Where Sendix (WYZE) stands.** It is unblocked only after its Cloudflare administrator adds the rule. The user has no direct contact and will forward the instructions. No live crawl, login, AI call or Glassix action ran.

**Postponed.** Web Bot Auth (it needs a public key directory) and "check access"/auto-resume (stage 6).

**Validation.**
- 753 backend tests and ruff passed.
- 46 golden scenarios unchanged.
- Desktop/mobile Chrome browser cases passed.
- Backend restarted healthy, portal published, WYZE live smoke passed with zero writes.

**This machine has no host Python.**
- Run pytest in a disposable `holycow-backend:local` container with `backend`, `pipeline`, `tests` and `scripts` mounted read-only.
- The goldens were recorded on Windows. On Linux they need a path-separator-normalizing plugin, which lives in the scratchpad and was not committed.
- Node is `C:/Users/arnonl/CodeApp/.tools/node.exe` and there is no npm. Run tools by their `node_modules` paths. For the e2e preview server, put an `npm.cmd` shim on PATH, and set `PLAYWRIGHT_CHANNEL=chrome`.

## WYZE Cloudflare/runtime-auth correction (2026-11-02)

The user's next run collected the Cloudflare verification placeholder (1 page,
46 words), not knowledge. The dual company config saved credentials in `indexes`
but omitted them from the crawler's `vendors` mirror. Fixed the mirror; re-saved
WYZE's private config and verified only boolean presence through the real
build_vendor_configs path. Credential regression now covers that entire path.
See `docs/source-authentication.md`. Persistent modern/classic verification now
stops with `blocked`, never a collected article or verified login; a bounded wait
allows the site's automatic verification to finish naturally. No network guard
was relaxed. One golden edge case intentionally now expects an access error
instead of successful exhaustion; other snapshots remain unchanged. The user
has only account credentials, no site administrator contact. Do not claim the
remote Cloudflare restriction was removed without a verified live result.
A login-only live probe failed without a credential-submission event. A read-only
guarded browser fetch confirmed `Just a moment...`, Cloudflare markers and zero
password fields/login buttons. Remote access therefore remains blocked. No new
crawl, collection, AI call, publication or Glassix action ran. Credentials were
preserved. The historical empty-ingest message is now translated in the portal.
Final source/error tests, lint, build and deployed health/readiness passed; the
final WYZE live portal walk passed desktop/mobile (2 cases, zero write requests).

## Source-login progress follow-up (2026-11-02)

Read `docs/source-authentication.md` before changing source credentials, browser
sessions or feedback. The user's manually started WYZE attempt stayed alive with
an empty log and zero pages; it was cancelled without deleting source settings or
credentials. No verified WYZE sign-in or replacement live crawl is claimed.
The CLI now enables structured INFO logs, startup creates an immediate log, and
fixed-field authentication events distinguish connecting/submitting/success/
saved-session reuse/failure. The source screen and live crawl show feedback and
queue-based percentages; login waits never invent a percentage. Authentication
feedback survives log tail truncation and is company scoped. Authenticated sources
skip public sitemap probing before login, whose guarded requests share a network
deadline; DNS pinning/TLS/public-address and credential-origin guards remain.
Cancellation finalizes even with scheduling disabled and cannot publish partial
output. 77 auth/network/golden tests, 23 automation tests and desktop/mobile
feedback cases passed, with lint and production build. Do not start another live
crawl, publish, AI call or Glassix write without explicit user authorization.
The backend and portal are deployed and healthy. External Chrome confirms source
status **בוטל** and unverified sign-in. `INDEXIFY_LIVE_COMPANIES=wyze npm run
test:live` passed on desktop/mobile with zero write requests; this environment
override leaves the suite's original default companies intact.

## Source website login / WYZE (2026-11-02)

Read `docs/source-authentication.md` before changing source credentials, browser login or session reuse. The existing source editor now has a sign-in checkbox and username/password fields. Vendor/template/health responses return `password_set` instead of saved passwords; masked round trips preserve a secret only for the same source/account/origin. Incomplete prepared sources display `credentials_required` and cannot crawl before credentials are supplied. Company feature/tenant checks remain enforced.

The crawler logs into its own Playwright context, retains SPA local storage during navigation, and saves tenant/source-scoped cookies plus same-origin localStorage under `STATE_ROOT/auth_sessions/companies/COMPANY_ID/HASH_browser.json`. Reuse is bounded to 24 hours and tied to the credential/config fingerprint; expired website sessions trigger reauthentication. sessionStorage is in-memory only. The public-network and exact credential-origin restrictions remain in force. No OTP/CAPTCHA bypass or personal-browser-profile import exists. `#/...` routes remain distinct and force browser rendering. Auth failures preserve the last published catalog.

The user requested and authorized creation of company `wyze` (**WYZE**), content-only, with source **מרכז הידע של Sendix** at `https://sendix.wyze1.info/#/`, browser on, host restricted, site scope capped at 200 pages/depth 4, and blank username/password. The source is waiting for credentials; no live authenticated login, crawl, AI call or Glassix publication has been run. User input belongs in the application's source form, never the chat, code or logs. The old `test` company and its approved trial publication remain intact.

Validation: 46 golden crawl scenarios before/after, eight new auth/session/browser-fixture checks, related backend regressions, desktop/mobile mocked credential forms, portal build/typecheck/lint/preflight and Ruff passed. Backend restarted after checking no crawl was active; the actual WYZE company/source form was verified in the running portal. See the document for the distinction between read-only WYZE page inspection and a still-pending authenticated live crawl.

User browser preference (2026-11-02): open Indexify directly in the normal external Chrome browser, not in the chat browser. WYZE source fields were verified there. The reported Node startup popup was not reproducible afterward; the launcher and sign-in starter now explicitly prefer the standalone Node absolute path, and startup passed from Windows PowerShell with no Node directory on PATH. See docs/docker-startup.md. Fresh deep links can show no open company after bootstrap; Home → WYZE → sources worked, and that separate route issue was not fixed.

## Docker desktop setup (2026-10-29)

This is the migrated checkout at `C:/Users/arnonl/CodeApp/Indexify`, not the September host. Read the "New-machine installation" section in `docs/docker-startup.md`. Docker Desktop 4.97.0, WSL 3.0.3 and standalone Node.js 22.23.4 are installed. After the Windows reboot the Docker engine answered 29.9.2. The backend image was built, both Compose services are healthy, HTTP health/readiness and portal 200 passed, and the normal launcher verified authenticated company access. The actual desktop shortcut was then launched and completed successfully, including its browser-opening step.

Desktop **Indexify Docker.lnk** uses `start_holycow_docker.ps1 -NoBuild` and `scripts/indexify.ico`; recreate it with `scripts/install-indexify-shortcut.ps1`. The launcher resolves per-user Docker and `%LOCALAPPDATA%/Indexify/tools/node`. Private `.env` mount overrides reuse `IndexifyRuntime/local-state`, `local-catalogs` and `local-backups`, with automation and auto-heal disabled. The migrated runtime has one company (`test`) and 833 catalog files; its native PostgreSQL companies/products tables were empty. A logical dump is preserved under local-backups. `IndexifyRuntime/` and native `Start-Indexify.cmd` are ignored by Git and Docker because they hold private runtime data. This is not recovery of the former host's production database. The unrelated HOLYCOW HUB shortcut is untouched.

Five Node startup/session/publication tests, PowerShell parsing, shortcut inspection, portal build/publication/preflight and Compose validation passed. Read-only Chrome checks at desktop and mobile widths passed with automatic sign-in, one heading, zero overflow, zero JavaScript errors and zero write requests. The original `npm run test:live` expects ronlight and gamida, absent here; use a read-only smoke check against the actual migrated company instead of creating customer fixtures. No crawl, AI check, publication to customer services or Glassix write was requested or performed.

Company-status follow-up: the saved run has 412 pages (1,858 unique search sections, zero parsing errors, quality gate passes), but no active manifest/legacy company catalog exists. This explains "No valid products or pages to ingest"; the files are staging data. See docs/docker-startup.md. The user approved local trial publication: 1,858 page sections with real multilingual fastembed vectors were committed and activated; 411 distinct URLs remain after deduplication of 412 saved pages. The API reports mcp_ready and no active error; Chrome confirmed the actual Company status screen has no active error banner and displays 1,858. No new crawl, generative AI call or Glassix action ran. These are trial data; delete only when the user asks later. Historical failure events remain preserved.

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

## Consist live verification and new-tab race (2026-11-03)

User explicitly requested a real Consist crawl through Indexify. Refreshed the
portal to the deployed unified flow, selected only Consist and started via its
primary button. A three-step bounded run advanced from 3 to 6 navigation pages
and expanded the queue from 27 to 46; saved articles remained 2. A subsequent
bounded continuation stopped with `Failed to construct 'URL': Invalid URL`.
No new article was saved; this is NOT proof of complete or stable collection.
The existing documents and queue remain preserved. No publication/AI/Glassix ran.

Extension scan.js now treats absent/invalid URLs as not permitted rather than
throwing a raw parser error, and waits for a permitted pendingUrl during the
initial Chrome tab commit. No origin or route access is broadened. Four Node
regression cases pass, including an initially URL-less tab. User must refresh
the installed connector to load this change before the live continuation can
validate it. This fixes the observed URL race, not yet the separate generic
20-second readiness timeout. Extension refresh requested; awaiting user action.

### Consist connector refresh verified live (2026-11-03)

User confirmed connector refresh. Reloaded portal content-script connection,
selected Consist only and resumed via the main Indexify crawl button. The URL
race did not recur across this sample: saved count increased from 2 to 5 and
navigation pages from 6 to 8; queue was 45. Three new documents appeared in the
collected results. Opened a new result in the read-only text dialog: title
`עץ החלטות- ממשק SysAid`, source URL /#/object/view/42031, 51 words including
visible article introduction/navigation. This verifies real capture/upload,
not complete extraction of interactive decision-tree branches. Requested stop
through the portal after the sample; durable queue retained. No AI, publication
or Glassix action. Plain text only; files/media and complete interactive trees
remain unverified. Awaiting final stopped state before turn completion.
Final portal state confirmed paused: 5 saved articles, 8 navigation pages, 45 queued. New document word counts: 51, 320, 224. Proof screenshot: artifacts/consist-live-check/result-2026-11-03.png. No active Chrome crawl left running.

## Consist discovered-tree crawl completed (2026-11-03)

User requested full collection. Resumed only Consist through the Indexify primary
crawl button, with per-run cap 200 and existing serial delays; no cooldown bypass
or identity/cookie export. Durable queue drained naturally: final UI says completed,
50 articles saved, 12 navigation pages, 0 queued. Collected-results list refreshed
to exactly 50 documents (an initial 48 was polling lag). This run added 45 saved
articles to the prior five. No active crawl remains and no errors were displayed.
Screenshot: artifacts/consist-live-check/completed-2026-11-03.png.

Scope: all items discovered by the current Consist DOM tree connector, text only.
Not evidence of complete site-wide coverage beyond that discovery, nor collection
of attachments/images/videos or all interactive decision-tree branches. These
remain limitations of the current connector. Content is staged for review; no
new search publication, generative AI call or Glassix write was performed. No code
was changed during this full run. The portal remains open at WYZE live crawl.

## KMS migration work (2026-11-03)
Read docs/knowledge-migration.md before resuming. User requires ALL pages and original images/documents/videos, no TXT substitution. Delivered source-scoped export + resource-reference prototype 0.3, not full migration. Actual ZIP artifacts/kms-migration/consist-knowledge.zip has 50 legacy article captures and one real original PDF (1505910 bytes), byte-identical verified. Seven tests and source/company authorization, Node tests, mocked desktop/mobile export and read-only live smoke passed. Extension refreshed; one-item test paused at 2 saved/19 queued in user's restarted round. No live image/video transfer proved. SPA attachment anchor without href escapes discovery; browser download-event wait timed out, but user downloaded PDF and it was preserved via normal upload. No AI/publish/Glassix. Full automatic native attachment migration remains unfinished. No new active crawl remains. No commit made; preserve unrelated checkout edits.


## PAUSED BY USER — 2026-11-03, original attachment automation 0.4

User explicitly asked for a break and continuation tomorrow. Do not start more
crawl/transfer work until resumed. No new crawl or file transfer was initiated
in this turn; only a source probe tab at /#/object/view/52781 was opened/read.
No new background command is left running. Existing live portal remains the
published 0.3-era migration export; backend was NOT restarted during 0.4 work.

WIP files saved (UNPUBLISHED, NOT live verified):
* backend/services/migration_transfer.py: tenant/source-bound chunk spool under
  excluded media_tmp, 512 KiB chunks, 250 MB video/50 MB other limit, 1h TTL,
  duplicate-chunk ACK, checksum and finish ACK, raw native upload adapter.
* backend/routers/vendors.py: POST /source-browser/files, PUT /files/{id},
  POST /files/{id}/finish; existing source/role/CSRF middleware applies.
* scripts/chrome-source-connector/originals.js: original inventory of main img,
  main video and observed `[data-cy="downloadsContainer"] a`; MAIN-world
  bounded capture of Blob/window.open output only during a selected download
  action; normal CORS fetch allowed only main Consist and observed paired
  consist.backend.wyze1.info. Extension-owned Blob cache/chunk/release. No new
  permissions, no cookie/session export, no API discovery/CAPTCHA handling.
* worker.js/portal.js wire original/chunk/release; scan.js returns original
  descriptors and stops generating new canvas PNG conversions. Manifest 0.4.0.
* frontend chromeOriginals.ts + chromeSource.ts + chromeCrawl.ts + api.ts and
  SourceBrowserControl.tsx: chunk copy before article upload ACK, file percent,
  copied/failed counters, upload_id references. Files with failures stay honest
  in resource report; queue continues unless user stops. NOT yet live proved.
* knowledge_migration.py resolves source-bound upload_id to original export
  paths; local HTML images/video/doc links refer to copied original bytes.
* tests/test_migration_transfer.py: 5 cases (PDF/image/video variants, scope,
  paths, offset, duplicate ACK and TTL). 12 combined Python capture/transfer/
  migration cases passed; TypeScript and targeted ESLint passed once; Ruff
  passed. No new mocked browser tests for originals yet. These are fixtures,
  not evidence of actual PDF/video automation.

NEXT before deploy/live test:
1. Fix Python regex invalid escape in begin (use raw string); validate source
   path/query precisely. Route chunk cap should check size BEFORE bytearray
   extend. Consider per-chunk retry/lost ACK handling and abort of failed
   transfer spools (active cap=4, TTL=1h). Readonly queue currently paused.
2. Finish format sniffing/error reporting, source reference/asset dedup and
   test page hook restoration, original Blob bytes/chunks and blocked origins.
   No-ref original controls are observed inside data-cy downloadsContainer.
3. Add mocked desktop/mobile originals transfer case and source/company/CSRF
   route tests, run lint/type/build and actual original preservation tests.
4. Update UI version/text (still says 0.3 and references-only!), publish only
   after checks. Refresh connector 0.4 once with user; then bounded live PDF
   test via Indexify. No claim of complete original migration until proved.
5. Continue coverage/original media/hierarchy work. Full site coverage and
   streamed/third-party video remain limitations; no broad host permissions.

Last VERIFIED deliverable remains artifacts/kms-migration/consist-knowledge.zip:
50 article captures plus one 1505910-byte original PDF, exact bytes verified.
The PDF was manually downloaded by user/normal Chrome and imported through
existing upload API, not by 0.4. New transport not deployed. No AI, publication
or Glassix write. Preserve other uncommitted checkout changes; no commit made.

## Migration 0.4 resumed — 2026-11-04 (work in progress)

User resumed and clarified final direction: KMS + Clearmash -> WYZE; current
Consist source is only a collection pilot. See TOP of docs/knowledge-migration.md
for scope/sequence. No actual destination import is authorized by this trial.
No concrete future source URLs/API contracts are supplied. Do not claim generic
Clearmash/KMS/WYZE import adapters exist.

0.4 backend and portal are now deployed. Transfer has 512KiB chunks, source/
company checks, TTL/storage reservation/active-job caps, original-byte SHA-256,
parent article metadata, duplicate ACK handling and cancel cleanup; API retries
one lost network ACK and cancels incomplete transfers. Original file identity
includes source URL + digest to avoid overwriting equal filenames. Export links
native files back to articles and preserves raw bytes. Portable report now lists
article/image/video/document/Q&A counts, hierarchy, and explicit unsupported/
unknown formatting/tags/versions/access/destination verification. Native Q&A is
captured only from recognized visible details or FAQ schema; no generative AI.

14 current Python capture/transfer/export cases and the source/company/CSRF
route case passed; nine Node scan/original cases pass (includes native PDF Blob,
video chunk-boundary fixture, blocked origin and expired sign-in). Ten mocked
desktop/mobile flows passed including raw binary transfer, lost ACK and visible
failed-resource count. First UI rerun on alternate preview port failed because
fixture origin was hardcoded; fixture now reads configured test origin, still
blocks every other origin. Default preview port was busy, used scratch config
artifacts/kms-migration/playwright.transfer.config.ts on 4327. No other process
was killed. TypeScript, targeted ESLint, Ruff and build/publication/preflight pass.

First live-smoke attempt overlapped backend restart and found host sign-in
helper stopped after reboot. Started existing scripts/start-local-signin.ps1
(exit 0); retry currently running read-only (session 79696). HTTP health/ready/
portal 200. No server crawl active before restart.

Chrome browser ID is now 3 (same profile/extension instance, unified CUA update);
portal user tab 1601201962 claimed as migrationPortal4 via migrationBrowser4.
First 20-step Consist resume stopped before new content because session expired
and source redirected to #/login. Fixed scanner to classify this as sign-in
required without allowing login as a read route. Extension is 0.4.1, ZIP updated.
User explicitly confirmed login and extension refresh to 0.4.1. Portal reloaded;
Consist selected and 20-step resume started at 2 saved/1 navigation/19 queued.
Await actual result before claiming live native attachment transfer. A prior
error is still shown immediately at start until state ACK clears it.

No AI, remote WYZE import, search publication or Glassix write. Native original
transfer remains fixture verified until this live pilot is observed. Existing
50 article captures and one manually acquired raw PDF remain preserved. Current
handoff source login tab is 1601201965 (now user says signed in). Do not reset
queues or erase data; no commit made. Many unrelated checkout edits remain.
