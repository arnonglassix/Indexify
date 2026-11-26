# Indexify migration pilot: KMS / Clearmash to WYZE

## Observed folder graph and Sendix backfill (5 November 2026, latest)

Chrome now records resolved folder/article URLs and observed navigation edges
on every visit, including revisits after a home-page shortcut. The graph retains
empty folders, equal names with distinct IDs, and multiple memberships. Export
removes redundant ancestor shortcuts while preserving actual separate parents.
The graph is scoped to company/source/first configured origin, stored under the
tenant upload backup tree, and checked for cycles, depth, expansion and size.
A partial refresh does not overwrite the last completed graph. Completing a
legacy queue without its earlier relationships remains explicitly incomplete.

The regular crawl saves structure automatically. Advanced "Update migration
folder structure" re-walks the source without changing existing articles/files.
This option was verified live through Indexify for Sendix: 8 articles assigned
to their full Sendix DB/category paths, 6 real folders + virtual source root,
including empty Settings. Queue completed; 15 unique URLs, raw 25 edges.
All 58 existing upload records remain unchanged. All 50 original files pass SHA.

The new ZIP sendix-knowledge-with-folders-2026-11-05.zip contains:
- manifest.json folders (id, source_id, url, title, parent_ids, virtual_root);
- per-article folder_ids, hierarchy_paths, source_id and mapping provenance;
- structure.json for a destination importer and a hierarchical index.html;
- unchanged article content and native originals, with coverage/missing report.

All 8 exported articles have one complete observed two-level folder path. This
verifies mapping of captured articles, not total site coverage, tags/history,
Loom video bytes or a destination-system import. No extension update is required.

## Sendix trial completed through Indexify (5 November 2026, latest)

After the user refreshed 0.5.0 and approved Sendix host access, a full automatic
run was started from Indexify's primary Live Crawl button with Sendix alone.
The observed queue completed: 8 articles + 7 navigation pages, zero pending,
29 discovered tasks including duplicates, 15 unique URLs checked. It required no
manual source navigation. Source inventory coverage remains unverified.

51 copied resource references resolve to 50 unique native files (33 JPG, 13 PNG,
4 XLSX); one file has two references. All exported originals match SHA-256 and
every copied upload ID resolves in the ZIP. Zero native transfer failures.
10 Loom embed references represent 6 distinct videos; video bytes were not
copied. No questions/answers or hierarchy paths were found by the current
extractor. These are explicit migration gaps, not a completed destination import.

Export: artifacts/kms-migration/sendix-knowledge-2026-11-05.zip (1049105 bytes),
with articles, originals and a coverage/missing report. Proof screenshot:
artifacts/kms-migration/sendix-completed-2026-11-05.png. Portal results remain
filtered to Sendix. No extension change or refresh needed after this live run.
No AI, search publication, Glassix or remote migration write was performed.

## Sendix full Chrome collection (5 November 2026, pending extension refresh)

Connector 0.5.0 adds the exact Sendix origin alongside Consist. Captures and
native transfers share strict first-configured-origin validation. Original-file
downloads allow only the source and its own exact paired backend. No cookies,
credentials or profiles are exported. Sendix is routed through the main Chrome
live-crawl button; it no longer starts the isolated server pipeline by default.

Full Chrome runs have no 200-item cap. Advanced trial limits are optional and
disabled by default. Serial delays, durable source queues, upload ACKs, the
5000-pending-task safety bound and pause-on-error remain. Completed queues start
fresh on the next explicit activation. Queue exhaustion is not independently
verified source coverage; missing files and unknown totals remain reported.

Fifteen Node tests pass, including a 250-article run, retained login/upload errors,
Sendix traversal and paired-origin file isolation. Twenty focused Python tests
pass with --no-cov (the initial focused invocation hit the global coverage gate).
Desktop/mobile mocked routing, regular-Chrome login and trial/resume pass.
TypeScript, targeted ESLint, build/publication and preflight pass. Ruff is not
installed in the available Python runtimes; no Ruff pass is claimed.
The ZIP is updated. User must refresh 0.5.0 and approve Sendix host access first;
no live Sendix capture or complete-source success is claimed yet.

## Real automatic original images verified (4 November 2026, latest)

After user refreshed connector 0.4.3, reconnected the portal and resumed through
Indexify's main crawl button. Actual native JPG files copied from article 47170
(24980 bytes) and article 48854 (6767 and 27963 bytes). All stored SHA-256 values
match original bytes. Final UI reports three originals saved. A pause during
copying left the article queued; a bounded one-item resume completed the article
ACK and reused existing uploaded bytes without duplication.

Queue is paused without error at the test cap: 13 saved articles this round,
9 navigation pages, 41 pending, 63 discovered and 22 checked. Four recorded
failures are from before the argument fix and still require recollection.
This is not full-source coverage. No source/destination adapters were added.

Regenerated `artifacts/kms-migration/consist-knowledge.zip` contains 50 saved
articles, three automatically copied original JPGs and the previously manually
imported original PDF. All four exported original checksums pass; three article
native references resolve to copied files. `complete_migration` stays false.
Automatic original PDF/video transfer remains unverified. No AI, search
publication, Glassix or destination write occurred. Proof:
`artifacts/kms-migration/chrome-originals-success-2026-11-04.png`.

## Live Chrome progress and native storage follow-up (4 November 2026)

The user resumed the work and reconnected Chrome. The portal's company status
and live crawl now show source-scoped Chrome checkpoints: discovered knowledge
and navigation items, checked items, saved articles, pending tasks, native-file
success/failure, current stage/item, last progress and a heartbeat. Unknown
source inventory stays unknown; counts do not establish complete migration.
Navigation away pauses after the current action; this is not a scheduler.
Stale heartbeats suppress the active progress indication. The monitor was
verified in real Chrome and desktop/mobile fixtures. Proof:
`artifacts/kms-migration/chrome-progress-status-2026-11-04.png`.

Native-file completion now uses a separate migration-only storage path, preserving
exact bytes without PDF/text parsing, conversion, AI or search publication. This
also retains scanned/opaque originals that have no extractable text. Copy and
export checksums, source fencing, bounded disk space and cleanup of only a new
failed UUID copy are enforced. Seventeen focused Python tests and nine Node
connector tests pass; Ruff passes. Backend restarted while both server crawl and
Chrome queue were idle; readiness returned 200.

The live resumed one-item test successfully opened 'ממשקים קבועים', advancing
to 2 saved articles / 4 navigation pages / 40 pending (46 discovered). Further
runs reached 7 articles / 8 navigation pages / 43 pending, 58 discovered and 15
checked. Four originals failed before reading bytes because Chrome rejects
undefined injection arguments. Explicit null arguments fix the reproduced error;
all nine Node tests pass. Disk/ZIP connector is 0.4.3, same permissions. The queue
is paused pending user refresh. Failed files require recollection because their
article ACK already advanced. This does not yet verify automatic attachment
transfer. The earlier manual 1505910-byte PDF remains the verified real original.
Broad portal smoke is NOT green today: desktop company-load timeout and mobile
navigation-aborted companies GET remain recorded despite zero write requests.
No AI, Glassix, search publication or remote destination import was performed.

## Current direction and completion criteria (4 November 2026)

The user clarified the FINAL direction: KMS and Clearmash are future sources;
WYZE is the destination. Current Consist/WYZE collection is a trial used to
improve collection fidelity, NOT an authorized production import into WYZE.
KMS's exact product, both future source URLs, accounts/API contracts and the
destination's import contract are not supplied. Do not invent these adapters
or describe the current Consist-specific connector as Clearmash support.

Migration scope is all accessible knowledge: article bodies and original rich
format, categories/hierarchy, tags, original Q&A, native attachment binaries,
internal references, versions and visibility rules where source export permits.
Unknown inventory is NULL, never zero or 100% inferred from an empty queue.
An original file must have retained bytes, a checksum and a parent article.
Rendered image conversions and text extraction do not count as native originals.
Authoritative source inventory and destination read-back reconciliation are
required before a migration may be called complete.

Delivery sequence:
1. Identify source/destination products, accessible inventory/export surfaces,
   supported entity types and actual permission boundaries.
2. Acquire source documents, media, Q&A and metadata into source-scoped staging;
   keep native binaries, stable identities, checksums and explicit omissions.
3. Build portable entities and rewrite internal references; preserve hierarchy,
   formatting, versions/tags/access rules only with evidence from the source.
4. Preview a dry-run with create/update/skip/error counts and unresolved links.
   Never silently broaden destination visibility or overwrite unrelated content.
5. Implement the actual WYZE import adapter once its supported import mechanism
   is established. A real destination write is a separate explicitly approved
   step; this pilot performs no remote import.
6. Read back imported records/files and reconcile content, checksums, Q&A,
   relationships, visibility and counts, retaining resumable migration IDs.

Current implementation is source staging/export plus the bounded 0.4 original
transfer trial. Rich formatting, tags, version history, access-rule mapping and
destination writes/read-back remain open. Export report lists these gaps.

## User scope

The user requests migration of all accessible pages, hierarchy, related links,
images, documents and videos to another KMS. No particular destination product
or import API is selected yet. Do not call text-only collection a full migration.

## Delivered, 3 November 2026

The source card offers **ייצוא הידע למערכת אחרת**. Its authenticated,
source-scoped GET `/api/v1/source-browser/export?index=...` reuses existing crawl
and source permissions. The ZIP contains an offline HTML index, one HTML and
Markdown file per saved article, an asset directory and a JSON manifest/report.
No runtime configuration, cookies or login sessions are exported. URL query
strings are removed from structured resource references to exclude signed access
parameters; links that depend on query strings may therefore require repair.

The verified current Consist ZIP contains the 50 previously saved articles.
All 50 are explicitly marked `legacy_text_only_capture`; images, attachment
originals and videos were NOT present in that historical crawl. The manifest's
`complete_migration` remains false and site coverage is not verified.

Connector 0.3 discovers article links, image/video/document/embed references,
and captures PNG raster copies of already loaded images when canvas access is
permitted. Same-origin linked article routes are added to the normal durable
queue. No new Chrome permissions were added. Images inaccessible through canvas
remain references with a reason. Maximum 200 resources per article; 4 megapixels
per image, 2 MB per image, 12 MB decoded per article. Export spills beyond 8 MB
to a temporary file to avoid keeping the entire ZIP in memory. Resource metadata
and image copies live inside the original generated DOCX, so existing upload
retention/backups carry them without separate private-session state.

The new collection needs a connector refresh and a new collection round; it
cannot reconstruct resources from the previous text-only captures. The manual
single-article action still uses the legacy text-only capture. Only automatic
scan steps collect resources in 0.3. No live 0.3 image pilot has passed yet.

## Required next work before full migration

* Inventory actual resource origins and all navigation surfaces, including
  pagination, lazy sections, interactive trees and unsupported page layouts.
* Stream original document and video binaries through an authenticated,
  source-scoped local transfer with resumable chunks, size/storage controls,
  checksums and precise copied/failed/reference-only counters. The current
  connector does NOT download these binaries, including third-party videos.
* Obtain necessary browser host access only for observed resource origins;
  never copy cookies or passwords into exports or broaden access speculatively.
* Preserve hierarchy and rewrite internal article and asset references to local
  export paths. Current export preserves original article addresses, not all
  folder relationships or rewritten internal links.
* Compare inventory with exported results and test import into the chosen KMS.
  Do not infer complete site coverage from an empty connector queue.

Visual interpretation/OCR/transcription are separate from copying assets and
retain the company media verification/activation gates. No live AI, search
publication or Glassix write was run in this migration round.

## Validation

Six capture/export tests pass, including image retention and checksum, legacy
warnings, escaped HTML, URL credential rejection and source-filtered output.
The portal-operations regression verifies the export denies another source and
company. Desktop/mobile mocked queue-to-export flows pass. The read-only live
portal smoke passed on both widths with zero writes. TypeScript build/publication,
targeted ESLint, Ruff, connector Node tests and HTTP health/readiness passed.
The actual export endpoint returned 50 articles, 50 legacy warnings and
`complete_migration=false` in a 145181-byte ZIP. Test images are fixtures; this
does not establish real-source image/video/document transfer.

## Native attachments: latest clarification and live result

User explicitly requires original images/documents/videos, without substituting
TXT. The generic export now also streams ready non-browser uploads into
`originals/`, checks the saved SHA-256 and retains the exact bytes/format. This
includes native media uploads already present in the selected source. PNG canvas
captures are marked `representation=rendered_png`; they are not original image
files and do not establish original-media migration. A checksum mismatch is
reported and never emitted as a verified original.

User refreshed connector 0.3. Resumed one item via the portal (queue was already
restarted by user: 1 saved/20 pending). It completed, paused at 2 saved/19 pending,
and source still had 50 captured article documents. That tested article had no
DOM images/href links, so no live image transfer was established. In a fresh
source tab at /#/object/view/52781 the Downloads section has a clickable anchor
with no href. A real UI click timed out waiting for the browser-tool download
event, while user confirmed the PDF opens/downloads. The resulting original PDF
was observed at Downloads/הוספת חשבון בgoogle sheets api.pdf, 1505910 bytes.
Copied that exact user-authorized file into the Consist source through the normal
authenticated upload API (ready; upload SHA-256 matches). Regenerated ZIP now has
50 article captures plus ONE original PDF; verified its ZIP bytes exactly equal
the downloaded PDF. This is a single real original-file transfer, not automated
attachment migration. Rich SPA download controls have no href and are still not
covered by the 0.3 resource discovery. All-site coverage remains unverified.

Tests: seven capture/migration cases pass (including raw PDF preservation and
checksum rejection), source/company export authorization case passes, four Node
connector cases pass, two mocked desktop/mobile export flows and both read-only
live portal smoke widths pass. Build/publication, ESLint and Ruff passed.
No AI, publication or Glassix write. Full document/video download automation,
complete hierarchy, interactive branches and native image preservation remain
unfinished and must not be described as delivered.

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
