# Portal loading optimization — 2026-09-08

Production build comparison (Vite output, decimal kB):

| Initial JavaScript | Before | After | Reduction |
| --- | ---: | ---: | ---: |
| Uncompressed | 378.04 | 253.75 | 32.9% |
| gzip estimate | 109.77 | 77.70 | 29.2% |

Eight workspace/administration screens now load on demand. The shell and welcome screen remain immediately available, with a localized loading indicator during screen downloads. Screen state is reset when switching company as well as tab.

Overview, catalog status, and crawler runtime automatic polling pauses while the document is hidden and refreshes on return. Each polling loop schedules the next request after completion, avoiding accumulation within that loop when responses are slow. Manual refresh and initial runtime loading remain independent.

These are bundle measurements, not a claim of equivalent wall-clock improvement. Browser workflow tests use isolated API fixtures; real backend/database response times and production network latency have not been benchmarked. gzip sizes reflect the build estimate, not a change to server compression configuration.

Validation: production build/typecheck and ESLint passed. All six Playwright checks passed across desktop RTL and mobile RTL using one worker and a 120-second per-test limit. The suite covers login, index editing, crawl/publication, search, failure/retry/cancellation, on-demand screen downloads, and hidden-tab polling. Two existing selectors were updated to match current button labels and scope.
The runner remained open during cleanup after reporting all six checks as passed and was interrupted; a clean runner exit was not verified.

## Navigation responsiveness follow-up

- Removed the 300 ms animation applied to every screen transition.
- Prefetch only the intended screen on sidebar pointer entry, focus, or pointer-down; workspace opening starts loading the destination code alongside its API request. Other screens remain split into separate bundles.
- Product tables render at most 50 rows per page. All supplied rows remain reachable through numbered ranges and next/previous controls. This reduces an initial 300-row render to 50 rows (83% fewer rows); it is not a measured 83% speed improvement. Field extraction is memoized for the visible page.
- Overview metrics use a compact responsive grid: eight columns on wide screens, four on smaller desktop/tablet screens, two on phones, without horizontal scrolling.
- Latest build initial JS: 255.63 kB, gzip estimate 78.30 kB. No claim of measured production wall-clock navigation latency.
Validation for this follow-up: production build and ESLint passed. Four browser checks reported passed (desktop/mobile workflow and prefetch/pagination/KPI-width checks). UI-controlled inspection timed out; layout evidence for this change is from the browser checks. Runner cleanup was interrupted after all four checks reported passed.

## Transport and server-side follow-up — 2026-09-10

The earlier passes reduced bundle size and render work. This pass addresses how the
build is delivered and what the server repeats per request. The frontend split,
prefetch and visibility-gated polling described above were left in place.

Delivery:

- `GZipMiddleware` added to the backend. The build was previously served
  uncompressed: initial JS 268,143 B and CSS 24,892 B on the wire, against gzip
  sizes of 81,099 B and 5,948 B — 205,988 B per uncompressed cold load. Starlette
  0.52 excludes `text/event-stream` by default, so the MCP SSE probe is unaffected.
- Hashed assets under `/portal/assets/` are served `public, max-age=31536000,
  immutable`; `index.html` is served `no-cache` so a new deployment is picked up.
  Previously neither carried `Cache-Control`, so every asset was revalidated on
  each load.
- The duplicate `/assets` mount was removed. The build emits relative `./assets/`
  URLs, so only `/portal/assets/` was ever requested.
- Fonts are self-hosted. `src/index.css` began with an `@import` from
  `fonts.googleapis.com`, which is render-blocking and serial: the browser had to
  fetch the stylesheet, parse the import, fetch a second stylesheet, then the font
  files. On an installation without outbound internet the page had no text until
  that request timed out. Both families are variable, so one file per subset covers
  every weight: five files, 83,696 B, content-hashed by Vite and therefore covered
  by the immutable header. Plus Jakarta Sans was dropped; it sat behind Assistant in
  the stack and was never selected. Cyrillic, Greek and Vietnamese subsets of
  JetBrains Mono were dropped.

Server-side repeated work:

- `catalog_quality` read and parsed each vendor `products.jsonl` three times per
  call — once for statistics, once to count malformed lines, once to roll vendors
  up. It is now one pass, and both the parsed rows and the rolled-up per-company
  result are cached against file identity (`st_mtime_ns`, size). This endpoint is
  polled every 5 s by catalog status and every 20 s by the overview. Measured on
  the `gamida` catalog, median of 15 runs: 93.8 ms before, 10.2 ms when the files
  are unchanged. Output was compared field by field against the previous
  implementation on real catalogs, on a file with malformed and non-object lines,
  and on a missing file, and was identical in each case.
- `portal_store.connection()` opened a SQLite connection, set `journal_mode=WAL`
  and replayed the full schema script on every call. Session lookup goes through
  it, so this ran on every authenticated request. Connections are now per thread
  and the schema is applied once per database file.
- `check_csrf` received an eagerly resolved session, but consults it only for
  unsafe methods. It now accepts a callable, so a read no longer performs a second
  session lookup — previously a further SQLite query and two tenant-file reads per
  request.
- `user_service` held a `_cache` field that was written but never read, so the
  tenant user file was parsed two to four times per request. It is now validated
  against file identity and re-stamped after each save. A missing file is never
  cached, so creating one later is seen immediately.
- The audit append held a process-wide lock and ran inline in an async middleware,
  blocking the event loop — and therefore every concurrent request — on each admin
  call, including every poll. The record is now written through
  `run_in_threadpool`. Ordering and durability are unchanged: the write still
  completes before the response is returned, so reads that follow a write still
  observe it.
- `recent_records` scanned the whole audit log to return the last 100 entries. It
  now reads back from the end, widening the window until enough matching records
  are found. Widening is driven by matches rather than lines, because a company
  filter can be sparse; an earlier line-count version returned nothing for a
  company whose records were older than the first window. Against the 328 KB log
  in `state/`, output matches the previous full scan for every company and limit
  tested, at 18.2 ms versus 4.7 ms.

Not changed, after checking:

- The 50 s timeout on the loopback session helper is deliberate. The helper allows
  45 s for `docker compose exec` (`scripts/docker-local-session.cjs`), and a cold
  container can legitimately take that long. `bootstrapSession` had no timeout at
  all and could hang indefinitely; it is now bounded at 15 s and falls through to
  the helper.
- The crawler dashboard requests 300 products while showing 50. Those rows feed
  client-side search, a vendor filter, pagination and a visible count, so reducing
  the request would remove behaviour rather than payload.

Validation: full backend suite 255 passed, 3 skipped, coverage 68.7% against a 60%
gate; ESLint, `tsc -b` and the production build pass. Regression tests were added
for malformed-line counting, cache invalidation after a catalog is rewritten,
isolation of the cached measurement from callers that mutate it, tenant users
reloading after an external write, and a tenant file created after a first read.
A stale assertion in `test_unified_backend.py` still expecting the pre-Indexify
service name was corrected. These are server-side and transfer measurements on this
machine; production wall-clock latency was not benchmarked.

## Client-side repeated work and cleanup — 2026-09-10

- Reads through `portalRequest` are shared: one network request per endpoint while
  one is in flight, and the result is reused for 3 s. The window is deliberately
  shorter than the fastest polling loop (5 s) so polled screens keep showing live
  data; it absorbs bursts rather than serving a screen from history. Requests
  carrying an abort signal are never shared, because the component that aborts
  would otherwise cancel a request another component is waiting on. Credentials
  form part of the cache identity, and the cache is dropped on sign-in, sign-out,
  session expiry and company switch, so one tenant's response cannot reach another.
  Writes invalidate reads.
- The screen container is keyed by company instead of company and tab. Switching
  tenant still discards the previous one's screen; switching tab already swaps
  components, and keying on it forced a remount even between tabs that render the
  same screen — indexes is reachable under several tab ids.
- `loadVendors` in the crawler dashboard depended on the vendor-selection flag, so
  choosing a vendor changed its identity, then `refreshAll`'s, and re-ran the
  effect — four network requests per selection. The flag is now read through a ref.
- `handleResponse` parsed the body before checking the status, so an HTML error
  page from a proxy surfaced as a JSON syntax error instead of the real failure.
- Filtering in the operations and welcome lists is memoized; it previously ran on
  every keystroke and on every poll-driven render.
- React is emitted as its own chunk. Application code changes on each deployment
  while the framework does not, so with the immutable asset headers a redeploy now
  re-downloads 21.6 kB rather than 81.6 kB. Initial JS is 76.4 kB plus a 191.8 kB
  framework chunk (21.6 kB and 60.1 kB gzipped).
- Removed 1,294 lines of unreferenced components (`SmartAiCrawler`,
  `VendorSources`, `CompanyDashboard`). Rollup already excluded them from the
  bundle; they only slowed typechecking.
- `workers: 1` in the Playwright config. Every worker shares one preview server, so
  parallelism did not shorten the run — it made on-demand screen chunks arrive late
  enough to trip visibility timeouts, failing a different test on each run. Before
  this change the committed baseline failed three tests in one parallel run and the
  current tree failed one; serially both pass. Same wall clock, deterministic.

Considered and not done: wrapping the product table in `React.memo`. The polled
response produces a fresh array on every tick, so the memo would miss every time
and only add a comparison. Collapsing the duplicated `items`/`companies` keys in
the companies response was also left alone; gzip now removes almost all of that
cost, and both keys have consumers.

Validation: ESLint, `tsc -b`, production build, and 24 of 24 browser checks across
desktop RTL and mobile RTL.
