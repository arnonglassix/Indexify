# Upgrade 2026-09: faster, smarter, cleaner — measured

The plan is stages 1-10 (search, speed, code health, portal). This records what was done in
stages 1 and 2, the numbers before and after, what was deliberately skipped, and what waits.
All numbers are from this development machine (Windows host, Docker Desktop), not production.

## Baseline (this machine, 2026-09-27, before stage 2)

**Portal-polled routes**, 15 calls each, server time from `X-Process-Time`:

| Route | Median ms | Max ms | Payload |
|---|---:|---:|---:|
| `/health` | 1.4 | 4.2 | 115 B |
| `/v1/admin/companies` | 5.6 | 13.4 | 6.3 KB |
| ronlight `pages/live` (all, no text) | 218.9 | 472.9 | 878 KB |
| gamida `products/live` (all) | 95.2 | 123.0 | 510 KB |
| freetv `pages/live` (all, no text) | 34.2 | 50.2 | 73 KB |
| ronlight `automation` | 7.5 | 1,234.9 (cache miss) | 10.4 KB |

While a crawl runs, the crawl screen fetches every product and page every 2.5 s. For
ronlight that is about 21 MB a minute. The number is computed as payload size times 24
polls, not captured in a browser.

**Start-up:**
- **Restart to ready:** about 47 s, from "Shutting down" to "Application startup complete",
  measured on the 11:10 restart.
- **Inside the container:**
  - importing the embedding service took 10.8 s (ONNX model load);
  - importing the search service took 8.7 s (in-memory index built at import).

**Embedding cache hit, inside the container**, 200 cached texts:

| Call | Total | Per text |
|---|---:|---:|
| `embed_batch` | 663 ms | 3.3 ms |
| `embed_text` | 1,250 ms | 6.3 ms |

**Search quality, page-title set** (60 sampled questions, run under the `evaluating` guard,
so nothing was recorded or learned):

| Company | hit@5 | top1 | MRR | median ms | hit@10 |
|---|---:|---:|---:|---:|---:|
| ronlight | 85.0 | 63.3 | 0.728 | 4,295 | 93.3 |
| freetv | 95.0 | 80.0 | 0.855 | 487 | 98.3 |
| consist_ltd | 75.0 | 53.3 | 0.606 | 199 | 95.0 |

- Every search asked for 10 results returned 10. The plan's claim that "a request for 10
  returns 3-6" did not reproduce on page questions; it is to be re-checked on products with
  the curated questions.
- ronlight's median of 4.3 s per search is the main stage-4 target.

## Measured after (host micro-benchmarks, `d061a82` vs current)

| What | Before | After |
|---|---:|---:|
| `/health` while one 1 s MCP search runs (max) | 1,943 ms | 136 ms (median 49) |
| Embedding cache: 2,000 texts, first batch | 57.9 s | 2.3 s |
| Embedding cache: 2,000 texts from cache | 9.3 s (4.7 ms/text) | 1.1 s (0.55 ms/text) |
| `embed_text` from the disk cache | 6.0 ms/text | 1.3 ms/text |

**After deployment** (the same scripts, 2026-09-27 13:10, nothing else running):

- Restart to `/health` in 13.2 s and to `/ready` in 13.9 s. The lifespan now takes 0.13 s;
  the 47 s before was measured on a restart whose host load is unknown, so the ratio is
  indicative. The mechanism is not: about 19.5 s of blocking imports (the model load and
  the index build) left the start path.
- A restart taken while the full test suite ran on the same machine needed 63 s. Start-up
  time is very sensitive to host load.

| Route (median ms) | Before | After |
|---|---:|---:|
| gamida `products/live` (all) | 95.2 | 67.8 |
| ronlight `pages/live` (all, no text) | 218.9 | 158.3 |
| freetv `pages/live` (all, no text) | 34.2 | 18.9 |
| gamida `automation` | 34.6 | 7.5 |
| freetv `automation` | 11.4 | 5.7 |

Payload sizes are unchanged. Cutting what the crawl screen downloads is portal work
(stage 7).

## Search quality on natural Hebrew questions (first live QA check)

The 42 curated questions (`backend/data/search-golden/`) were imported through the new QA
screen's endpoint and checked on search only, with no AI calls:

| Company | Score | Passed | hit@5 | top1 | MRR | median |
|---|---:|---:|---:|---:|---:|---:|
| ronlight | 52.9% | 14/26 | 57.7% | 42.3% | 0.49 | 2.3 s |
| gamida | 18.8% | 3/16 | 18.8% | 18.8% | 0.188 | 88 ms |

The page-title set scored ronlight at 85% hit@5, so real questions are much harder than
titles. Three failure patterns, confirmed by looking at the results:

1. A catalog number inside a sentence is not found. "מנעול 1630MDRED" misses, while
   "1630MDRED" alone ranks first, because the exact lookup compares the whole query.
2. Brand and model names spelled in Hebrew do not match the Latin names: "פניקס 7" is not
   fēnix 7, and "מוסברג" is not Mossberg.
3. Hebrew wording against an English catalog: "רובה ציד" does not reach "Shotgun".

These are stage 4 targets, and the curated questions are now the measure for them.

## Done (commits)

- **`b95ff0c`** — fix three behaviours `d061a82` broke without a full test run:
  - HTML was sniffed as a presentation;
  - a content-only company returned nothing when asked for products;
  - a stale 429 test.
- **`eb62274`** — a measurement no longer counts as a customer search or teaches learned
  terms. Each check records its catalog version and reranker state.
- **`f58b542`, `194f2ef`** — deleted:
  - dead code: 6 files, 9 unused portal calls, 5 dead CSS classes;
  - duplicate settings;
  - `STRICT_COMPANY_SCOPE`, which nothing read.
- **`52c7d7d`** — ruff gate (configuration and CI; the whole tree passes).
- **`e48a361`** — page preview now uses the pinned public transport (SSRF), and glassix reuses
  the crawler's parse helpers.
- **`a265d91`** — event loop kept free:
  - MCP and manual ingest run in the thread pool;
  - catalog bootstrap moved to a thread;
  - embedding cache: one connection per thread and batched;
  - the embedding model loads in the background;
  - the in-memory index is built on first use;
  - media schema applied once.
- **`19338a4`** — polled routes:
  - live catalog cached per file version;
  - a page opened at its byte offset;
  - log tail read from the end;
  - search log pruned periodically;
  - no `SELECT *`.

  Also a curation cache-mutation bug fixed.
- **`ddd2877`** — page-cache entries written without an fsync per page.

## Corrections to the plan found while doing it

- "Catalog number differs by path" (1g): not so. `ensure_catalog_number` already canonicalised
  it; the drifted copy was never called. It was a duplicate, not a behaviour bug.
- "Unneeded import in `media_service.py:597`": the import is needed (`logging` is not imported
  at module level). Left as is.
- URL checks in `zendesk.py` and `discovery.py` only parse URLs and fetch nothing themselves.
  They are not safety controls, so they were not merged into `http_safety`.
- `include_text=False` as the default for `pages/live`: the portal already sends it, and
  changing the default would only risk other API consumers. Skipped.
- The caption repeated in `content_documents` is intentional: each table piece is introduced
  by its caption. The small-table rule is also deliberate. Left for the chunking stage.

## Stage 2 status

Complete, in commits `a265d91`, `19338a4`, `ddd2877` and `b0df50a`. The full suite is green:
611 passed, 0 failed, 75.1% coverage. The backend is deployed and measured.

Deliberately not done:
- reusing the readability check between the JS-shell test and the final extraction, because
  `include_media` changes which thin pages count as readable;
- the checkpoint sort, which takes milliseconds, not a real cost;
- `readable.py`'s second parse, left for a parse-once change that can be measured on its own.

## Stage 3: one media source list, built once

`media_service.source_snapshot` is the list of every media item a company's current sources
allow. It was rebuilt on:
- every media list;
- every thumbnail (through `get_asset`);
- every search that returns media (through `search_rows`);
- every media-worker cycle.

Measured inside the container, before any change:

| Company | Snapshot | Media list | `search_rows` |
|---|---:|---:|---:|
| ronlight (5,101 items) | 2,002 ms | 4,528 ms | 2,504 ms |
| consist_ltd | 96 ms | 351 ms | 147 ms |

- **3a.** Five hand-written containment checks are now one, `tenant_sources.contained`, with
  each folder resolved once instead of once per listed file. ronlight's snapshot went from
  2,002 to 609 ms, with the same items.
- **3b.** The media part of the snapshot is kept per company until an input that decides
  visibility changes:
  - kinds and indexes;
  - curation;
  - the published version;
  - each folder's lists;
  - uploads.

  A 30 s limit covers the one thing not fingerprinted, whether a local file still exists.
  Presentation slides stay live, at 9 ms. Results for ronlight:
  - a cache hit takes 13 ms;
  - `search_rows` dropped from 2,504 to 43 ms.
- **`safe_url`.** It runs three times per listed asset. Its patterns are now compiled once
  and its results cached, because it is a pure function of the address. ronlight's media
  list dropped from 4,528 to 1,128 ms.
- **Media worker publishing.** The worker published the whole company after every processed
  asset, which is about once a second during a backlog. It now publishes at most once a
  minute while media is still waiting, and at once when the backlog is done. A person's
  exclude or retry is still published immediately, and search filters excluded media
  regardless.

## Stage 4: search, measured on the curated questions (2026-09-29)

Every step was measured with the 42 curated questions (`backend/data/search-golden/`),
search only, exactly as the QA screen grades them: rank 1 scores 100, ranks 2-3 score
75, ranks 4-5 score 50, and a question passes at 70. The runs were made in a separate
process under the measurement guard, and none was saved as a QA run. A second guard is
the page-title set: 60 fixed page titles per company, searched with limit 10.

| Step | Commit | ronlight | gamida |
|---|---|---:|---:|
| Baseline (2026-09-27) | | 52.9% (14/26) | 18.8% (3/16) |
| Rows of another embedding model embedded again | `0cc7969` | 52.9% | 31.2% (5) |
| Real top-k halves, 40 candidates scored | `a8568b0` | 56.7% (15) | 25.0% (3) |
| Accessory plurals | `6f59612` | 56.7% | 34.4% (5) |
| Catalog number inside a question | `6f59612` | 56.7% | 46.9% (7) |
| Model numbers as whole words | `6f59612` | 60.6% (16) | 50.0% (7) |
| Hebrew spellings of catalog names | `2a77cd2` | 70.2% (19) | 60.9% (9) |
| Glued-prefix pass through the index | `629a5e1` | 71.2% (19) | 60.9% (9) |
| Sibling models ranked below the one asked | `b868c45` | 72.1% (20) | 60.9% (9) |

At the end, ronlight has hit@5 76.9, top1 57.7 and MRR 0.660. gamida has hit@5 68.8,
top1 50.0 and MRR 0.556.

**Page-title sets, before and after stage 4 (limit 10):**

| Company | hit@5 | top1 | hit@10 | median |
|---|---:|---:|---:|---:|
| freetv | 93.3 -> 93.3 | 83.3 -> 85.0 | 98.3 -> 100 | 347 -> 145 ms |
| consist_ltd | 75.0 -> 93.3 | 58.3 -> 76.7 | 93.3 -> 96.7 | 239 -> 178 ms |
| ronlight | 90.0 -> 90.0 | 68.3 -> 71.7 | 95.0 -> 95.0 | 4,593 -> 888 ms |

### What each step found

- **gamida's vectors were never searched.** Its 626 rows were stored on 2026-09-03 with
  an empty model name, and search compares only vectors of the current model. The
  backend now embeds such rows again after start-up, and never with the offline hash
  fallback.
- **The vector half returned at most 40 rows, before the company filter.** It put
  `ROW_NUMBER()` beside a bare `LIMIT 60`. The halves are now real `ORDER BY ... LIMIT`
  subqueries, using pgvector 0.8's iterative scan, with ties broken by id.
- **The scoring saw only the caller's limit.** A search for 5 scored 5 fused rows. It
  now scores 40 (`RETRIEVAL_CANDIDATE_BUDGET`; 0 restores the old behaviour).
  - The wider pool exposed a label printer demoted as an "accessory", since its name
    holds "Label". Plurals now count, so a question about labels wants them.
  - It also moved ambiguous "Slide Number N" titles on consist_ltd, which the sibling
    rule then fixed.
- **Catalog numbers inside a sentence.** A word with a digit and a letter, or four
  digits, is looked up exactly, and that product leads the answer.
- **Hebrew spellings of Latin names** (`transliteration.py`):
  - *How:* both spellings reduce to one sound skeleton, and a Hebrew word matches only
    a Latin word in the company's own catalog names.
  - *Guards:* stopwords, lexicon words and their plurals, words holding ע or ח, and
    two bare consonants.
  - *Remaining error:* one wrong spelling on the 42 questions, "אזור" -> "assurer".
- **The Hebrew LIKE pass took about 3 of ronlight's 3.5 s per question.**
  - It is replaced by exact indexed words taken from a per-company word list
    (`company_vocabulary.py`), built once per published version after start-up.
  - Prefix queries (`לשעון:*`) were tried first. The planner then read every row's
    index entry instead of using the index.

### One deadline per request (2026-09-30)

**What was wrong.** Nothing bounded a search as a whole:
- no database statement had a timeout;
- a search arriving while the embedding model loaded waited for it with no limit;
- a weak Hebrew question could wait for the online model to understand it (8 s), search again, and
  then wait for a rerank (8 s, when switched on). Together that is over 16 s in one request.

**What it does now** (`backend/core/deadline.py`, `RETRIEVAL_SEARCH_DEADLINE_SECONDS`, default 15,
0 removes the limit):
- `search` runs inside one budget kept in a context variable.
- Each database statement of the hybrid search gets `statement_timeout` equal to what is left
  (never under 1 s), set for that transaction only, so a pooled connection does not keep it.
  A cancelled statement takes the existing path: the in-memory fallback, or an error when the
  caller demanded the vector.
- The model load is waited for no longer than the budget; then `TimeoutError`.
- The online understanding step needs 3 s left, its retry 2 s, the rerank 1 s. Under that the step
  is skipped and the local answer is returned; nothing was learned, so the question is asked
  again next time. The HTTP timeouts of these calls are clipped to what is left.
- Ingest and crawl have no budget, and neither do the background learners (a new thread does not
  inherit it).

**Measured.** The 42 curated questions score exactly as before (ronlight 72.1%, gamida 60.9%).
Live searches with the default, a spent (0.001 s) and no budget all answered, in 0.3-0.5 s warm.
Tests: 11 unit tests (`tests/test_request_deadline.py`) and 3 against PostgreSQL, including one
that shows `pg_sleep(10)` cancelled within 3 s and the limit not left on the pooled connection.
The full suite passes (75.2% coverage).

### The text half and the write path, measured and left alone (2026-09-30)

**Text half.** The 1-1.5 s in the earlier note was measured under load. Warm, on ronlight's
common words, the text half costs:

| Piece (best of 3) | "איך מחליפים רצועה בשעון" | "איך מגדירים התראות בשעון" |
|---|---:|---:|
| Match alone (`@@`, count) | 91 ms | 80 ms |
| Match and `ts_rank_cd`, top 60 | 177 ms | 373 ms |
| Match and `ts_rank`, top 60 | 108 ms | 167 ms |
| One id list per word, counted (index only) | 158 ms | 95 ms |

Whole warm searches take 350-800 ms. Ranking from index lookups would save 0-200 ms of that, it
would change which rows are candidates (so the 42 questions and the page-title sets would have to be
re-run to show nothing is lost), and `ts_rank` has another scale, so the 0.28 weight of the text
score would need tuning. There is no clear win, so it is left as it is.

**Write path.** The insert is not what costs; embedding is. On this laptop (4 cores at 1.6 GHz,
shared with the desktop) an uncached text takes 125-290 ms:

| Way | ronlight (median 565 chars) | gamida (median 247 chars) |
|---|---:|---:|
| One text at a time (what ingest does) | 166 ms | 124 ms |
| One batch | 142 ms (1.17x) | 151 ms (0.82x) |

ONNX thread counts of 1, 2, 4, 6 and the default gave 150-390 ms with no consistent order: the
noise is larger than any effect. So batching the embedding in `ingest_products` was not done. What
already helps is reusing the stored vector of a row whose text is unchanged (stage 1). The levers
left are a shorter embedded text or a smaller model; both change every vector and mean embedding
all companies again, so they need a quality measurement first.

**`domain_reasoner` (not wired into the vector search).** Its built-in taxonomy is Hebrew
medical, automotive and safety wording applied to every tenant. Of the 42 curated questions one
contains such a word, and it is a false hit: "גובה" (height) in a Garmin profile question would
add harness and fall-arrest terms. Wiring it into the vector search needs curated questions that
exercise it first, and its mappings belong in per-company files so a tenant that sells such goods
opts in. The MCP triage tool and the in-memory search keep using it as before.

### Still open in stage 4

- **The rerank decision.** It needs an AI call per question (42 calls) and so the user's approval.
  `RETRIEVAL_RERANK_ENABLED` stays off; the earlier freetv measurement (top1 68.4% -> 71.1%, median
  41 -> 388 ms) is the only evidence.
- **Remaining misses:**
  - ronlight: Jimmy floor head, vivomove 3 menstrual tracking, Instinct 3 Solar update
    (a PDF page against webhelp pages), quatix 7 segments, Edge 1040 first ride, Tacx
    Antares.
  - gamida: long-gun light kit, headlamp clips and rubber strap, small AAA light, wall
    key box. These are mostly Hebrew product words the lexicon does not know.

## Stage 5: a wider lint gate, no formatter (2026-09-30)

**The gate** (`pyproject.toml`) went from 11 single rules to whole families: `F` (pyflakes, so unused
imports too), `B`, `S`, `ASYNC`, `T10`, `PLE`, `DTZ`, `PIE`, `G`, and four `E7` rules. A rule added to a
family later is checked from the day it appears. `ASYNC` and the `S` request, shell, pickle and `eval`
rules had no violation at all, so they now guard what stage 2 fixed (a blocking call in the event loop).

**What the repository did not pass, and was fixed:**
- 96 unused imports removed. Before removing them, each name was searched for in every other
  file (an import of it, `module.name`, a patched dotted string). One test patched
  `backend.mcp.server.company_service`, an import that module never used; the patch had no effect and
  was deleted with the import.
- `hashlib.md5` in the feature-hash vector marked `usedforsecurity=False` (same digest).
- Three `logger.error(..., exc_info=True)` became `logger.exception(...)`; a `startswith` chain became
  a tuple in three places; an f-string with no placeholder; an ambiguous variable `l`; a lambda
  assigned to a name in one test; an unused loop variable; a bare expression in a test (it is a
  property that builds on access, so it is now asserted).
- A regular expression in `pdf_pages.py` held six invisible bidirectional characters as literal text.
  They are now `\u` escapes, so the source shows what it strips.
- Four `noqa: F401` in `pipeline/crawler/__init__.py` were unnecessary and were removed. Three real
  exceptions carry a reason above them (a wall-clock hour, a spreadsheet date, an executable launcher).

**What is left out, counted on 2026-09-30** (each line of `ignore` in `pyproject.toml` says why):
`B904` 69, `S608` 11, `E402` 11, `S110` 17, `S112` 10, `S603` 10, `B905` 8, `S104` 5, `S311` 3, `B019` 1, `B008` 1,
`S607` 1. The two worth doing next are `B904` (chain the cause in the handlers) and `B905` (say whether the
two lists must be the same length).

**`ruff format` was not adopted.** `ruff format --check` would rewrite about 13,700 lines in 196 files (the
code mixes single and double quotes, 4,611 places), and it panicked on one file
(`Annotation range is beyond the end of buffer`, ruff 0.16.9). In a tree that a second agent edits and
pCloud synchronises, that is a large merge hazard and it removes the history of every line, for no change in
behaviour. If it is wanted later: find the file that crashes it, and format in one commit while nobody else is editing.

**Verified:** `ruff check .` passes; the full suite passes; every backend package imports in a fresh
process.

## Stage 6: one shape for errors, and Hebrew words for them (2026-09-30)

**What was wrong.**
- 145 `HTTPException` sites in 19 files raise English sentences, and the Hebrew interface showed them as
  they were ("Company not found", "Your role does not permit this action").
- A request that failed validation (422) has a list as its `detail`, which the portal printed as
  `[object Object]`; the default answer also repeated every value that failed, a failed login's password included.
- An unexpected exception answered with a plain-text 500, and the portal had three places that turned a
  failed response into a message (the JSON handler, the crawler handler, the upload request).

**What it does now.**
- `backend/core/errors.py` answers every failure, including validation and the unexpected, with
  `{"detail": <as before>, "error": {"code", "message", "status"}}`. Callers that read `detail` see no change.
  37 sentences the routers raise word for word, and 3 with a fixed beginning, have a code of their own
  (41 codes in all); a sentence built at run time gets the code of its status. `Retry-After` survives; the
  values that failed validation are no longer repeated; an unexpected error says only that it was one.
- The portal has `errorCatalog.ts` (Hebrew for the 41 codes and for "the request never reached the server") and
  `errors.ts`: `apiError` builds every error from a response, in the language of the interface, and the three
  handlers use it.
  - A code with Hebrew words is shown in them. A sentence the server already wrote in Hebrew is kept.
  - A kind of failure ("the request is not valid") is followed by the reason the server gave, in brackets.
  - An operation that answered 200 and said it failed keeps its own sentence.
  - A request that never arrived (offline, the service stopped) is said in Hebrew, for every request `api.ts` makes: the file's
    `fetch` is a thin wrapper that words the failure. An abort passes through.
  - In English the server's sentence is shown as it is.

**Guarded by:** `tests/test_error_envelope.py` (12 tests) checks the shape, the headers, validation and the
unexpected error on a small application and on the real one, and that the server's codes and the portal's Hebrew are
the same set in both directions and that every sentence in `KNOWN` is still raised by some router. `e2e/errors.spec.ts`
(10 cases) checks the wording; the operations spec checks that a refusal shows in Hebrew on screen, at both sizes.
All 72 mocked browser cases and the full suite pass.

**Left as it is.** The 145 sites are not rewritten to raise codes: a sentence gets its code from the table, so a
router needs no change. A reason built at run time (`str(exc)`) stays in English behind a Hebrew kind.

## Stage 7 (part): what the live crawl screen downloads (2026-09-30)

Every route the portal polls was measured on the running system (operator key, read-only, median of
4-5 requests). Only two were heavy.

| Route | Polled | Size | Server time |
|---|---|---:|---:|
| `pages/live` without text, ronlight (11,500 pages) | every 2.5 s during a crawl | 858 KB | 518 ms |
| `products/live`, gamida (626 products) | every 2.5 s during a crawl | 498 KB | 168 ms |
| `run/state`, `run/logs` | every 2.5 s during a crawl | 0.3 KB | 20-30 ms |
| `/v1/media/companies/ronlight` (5,101 assets) | every 10 s while the screen is open | 3,250 KB | **3,428 ms** |
| company `automation` (status) | every 5 s | 10 KB | 39 ms |
| `operations`, companies list | 20-60 s | 4-6 KB | 17-67 ms |

**The two lists of the live crawl screen** were fetched on every poll while a crawl ran. They are now fetched
at most every 10 s, once more at once when the crawl ends (so the final result is on screen), and every 30 s
when idle (`listsAreDue` in `src/listRefresh.ts`). The state and the log, which drive the progress bar, still
poll every 2.5 s. While a crawl runs, per minute (payload times polls, computed, not captured in a browser;
no crawl was started to measure it):

| Company | Before | After |
|---|---:|---:|
| ronlight | 20.1 MB | 5.0 MB |
| gamida | 11.7 MB | 2.9 MB |
| freetv | 1.7 MB | 0.4 MB |

**The captured-content inventory** cost 3.4 s of server time and 3.2 MB every 10 s: 19.5 MB a minute, for as long
as the crawl screen was open, crawl or no crawl.
- Server: one listing of the previews folder instead of a `stat` for each of the 5,101 assets, and the
  answer is built directly as JSON instead of being converted to JSON-compatible values first.
  **3,428 ms became 600-950 ms** with the same body (3,250 KB).
- Portal: the inventory is fetched every 10 s only while a crawl runs or an item is still being decoded or
  converted (`pending`, `processing`, `waiting_renderer`, `quota`); otherwise every 30 s. Anything the person
  does refreshes it at once.

**Left as it is.**
- **A push connection (WebSocket) for the run state.** What is polled every 2.5 s is 0.3 KB.
- **`React.memo`.** No render cost was measured, and adding it without a profile only adds code.
- **The inventory is still sent whole** (3.2 MB when it changes). A conditional request or a paged list is the next step
  if a larger tenant needs it.

Tests: `e2e/list-refresh.spec.ts` (7 cases, the two decisions above), the thumbnail rule in
`tests/test_media_knowledge.py`, and all 86 mocked browser cases.

## Stage 10: one dialog, and the keyboard in it (2026-09-30)

**What was there.** Nine dialogs in eight files, each with its own copy of the overlay, box, header and close
button: the crawl calibration, a company user, the file upload, the page editor, the page preview, the product
JSON preview, the product editor, the access settings and the password change.
- Two closed on Escape (one through a listener on the window); none moved the focus into the dialog, kept Tab
  inside it, gave the focus back to the button that opened it, or stopped the page behind from scrolling.
- The JSON preview was not a dialog at all for a screen reader (no `role`).
- Two were named by an `aria-label` that was not the heading a sighted person reads.
- Three close buttons were an icon with no accessible name at all; the others wrote it two ways.

**What it is now.** `src/components/Dialog.tsx` is the only dialog. It takes a title, `onClose`, and
`wide`, `maxWidth`, `closeOnOutside` and `closeDisabled`, and:
- names itself by its heading (`aria-labelledby`);
- puts the focus in the dialog when it opens (a field that took it with `autoFocus` keeps it; otherwise the first
  control that is not the close button), keeps Tab and Shift+Tab inside among controls that can really take
  focus, and gives the focus back to what had it when it closes;
- closes on Escape and on a click beside it, except where `closeOnOutside` is false: a form with unsaved work (the
  product and page editors, the password change) and the upload while a file is being mapped or sent. Its close button still works;
- stops the page behind from scrolling, and restores it after the last open dialog.

All nine use it, and no hand-made `modal-overlay` is left in `src`. The dialogs' names in the specs are the same
headings (`הוספת קבצים: …`, `כיול: …`), so their tests did not change.

**Guarded by:** `files-and-curation.spec.ts` has a keyboard test (focus in the dialog at once, 28 presses of Tab and
Shift+Tab never leave it, Escape closes it and the opener has the focus again, the page scroll is locked and freed, a click
beside it closes it), at both sizes. The 86 other mocked cases and the live walk pass.

**Left as it is.** A confirmation before an edit form closes with unsaved changes (today the close button just closes,
as before). Nothing else in the portal opens a pop-up: the browser's own `confirm` is still used in a few places.

## Stage 9: `crawl_site` taken apart, with the crawl pinned first (2026-09-30)

**What it was.** One function of 877 lines in `pipeline/crawler/engine.py`, the core of every crawl: about 40
local counters and sets, three closures over them, and seventeen `continue` and three `break` (one for a site that keeps refusing us)
scattered through a `try`. No test could say which part of a crawl a change touched.

**How it was done (the user chose to pin the behaviour first).**
1. **The crawl was pinned before anything moved** (commit `466446d`). `tests/crawl_world.py` is a pretend web:
   every reach outside the engine (fetch, downloads, the sitemap, the help-center API, the browser, the clocks) is
   replaced. 46 scenarios in `tests/test_crawl_golden.py` and `tests/test_crawl_golden_edges.py` crawl it and compare
   everything the crawl did with a snapshot in `tests/golden/crawl/` (49 files, 480 KB): the files written, the result, every request in
   order, the events, the checkpoint and the report. The scenarios reach **every line of `crawl_site` (0 of 877
   missed, measured with coverage)**: a catalog walk, content sites with a sitemap, documents and media, revalidation with
   ETags, resume, pause and stop, rate limiting and one retry, Cloudflare challenges with and without the API fallback,
   help-center articles, the browser taking over, presentations, scopes, batch writes, and each place an outside call
   can fail. Two consecutive runs give identical snapshots.
2. **Then the function became a class** (`_SiteCrawl`), and `crawl_site` a five-line wrapper with the same signature.
   The snapshots matched on the first run, and again after the fetch step was split further.

**The shape now.** `run` is the whole crawl in order: prepare the output, load or reset the rows, restore a checkpoint,
seed the queue (start URLs, help-center articles, sitemap), decide on the browser, walk the queue with `_visit_next_page`,
then `_finish` (write what is left, fetch the linked documents, remove repeated menus, report). One page goes through
`_seed_from_the_first_pages`, `_visit_special_address`, `_fetch` (`_read_response`, `_failed_response`,
`_binary_response`, `_render_if_it_is_a_shell`), `_challenge_answered_by_the_api`, and `_keep`
(`_keep_content_page`, `_keep_product_page`). A step that ends the visit of a page returns; one that ends the crawl
returns `_STOP`. The longest method is 81 lines.

**Verified:** the golden scenarios, the 14 existing crawler test files, `ruff check`, and the full suite (76.3%, up from
75.2% because the scenarios reach the engine). The container imports the new engine. **No crawl of a real site was run.**

**For whoever changes the engine next.** The snapshots also pin what the parser and the readable-page extraction produce, so a
deliberate change to `parse.py`, `readable.py` or `boilerplate.py` fails them. Regenerate with
`UPDATE_GOLDEN=1 pytest tests/test_crawl_golden.py tests/test_crawl_golden_edges.py` and read the diff of `tests/golden/crawl`:
that diff is the list of what the change did to a crawl.

**Not done.** Other long functions stay as they are: `parse_product_page` (225 lines), `execute_mcp_tool` (238),
`_pgvector_hybrid_search` (255). Stage 8 (splitting `search_service.py`, 2,021 lines; `automation_service.py`, 1,243;
`api.ts`, 1,182) has not been started.

## Portal round: sign-in, one status, no repeated screens (2026-09-30)

The request was that the portal opens signed in, everything works, and nothing is shown or done in
two places. The measure is a read-only walk through the running portal (`npm run test:live`,
`scripts/admin-portal/e2e-live/`): it opens the portal, signs in through the local sign-in service,
opens the hub and two companies (ronlight, a content company; gamida, a catalog), clicks every menu
entry at desktop and phone size, and reports uncaught errors, failed requests, visible failures,
empty screens, English in the Hebrew interface, sideways scrolling, repeated menu labels or icons,
screens without exactly one main heading, and any request that is not a read.

**Before** (first run, desktop): no failed request and no console error, but 24 findings.
- 13 screens without a main heading, and the company status titled with the hub's title.
- Untranslated "Start URLs", "Related K", "Glassix API Knowledge Base".
- gamida's interrupted-crawl message in English.
- The hub menu had 5 entries and the company menu 11.

**After**: none, at both sizes, and no request that is not a GET (the one POST the Glassix screen
sends when it opens, `glassix-kb/test`, only lists categories). The hub menu has 4 entries and the
company menu 10.

| What was repeated | Now |
|---|---|
| "Company status" and "Overview" (same phase, runs, indexes, held-crawl card) | one screen, `CompanyStatus` |
| Home, "All companies status" and a tab of the company studio | Home, with each company's state and alerts; the studio opens from the card's "Settings" |
| "Crawl now" in four places, and next/last run shown twice on one screen | one `CrawlNowButton`; the schedule card only sets the schedule |
| A "PGVector" tab with its own search box, a hard-coded 127.0.0.1:8777 and English text | removed; the search screen has the same agent search |
| A "paste JSON" copy in the studio that no tab led to | removed; the indexes screen has the working one |
| Ten date formatters, three wordings for one automation state | `formatDateTime`, `automation.ts` |
| Six alias ids for screens in the router, the menu and the URLs | `LEGACY_TABS` in `screens.ts` (old links still open the new screen) |
| Headers written per screen, 13 without one | `PageHeader` everywhere |
| A "back to company status" button that repeated the first menu entry | removed for account users; operators keep "back to all companies" |
| Two `:root` blocks redefining each other | one; a script proved all 35 custom properties resolve exactly as before |

**A real defect found on the way:** with a company administrator's key, the status, search-quality and
history screens were refused (`x-company-id` was not sent). Fixed in `portalRequest`.

**Verification:** `tsc -b` and `eslint --max-warnings 0` clean; the 52 mocked browser cases pass at
both sizes (one desktop case failed once on a browser teardown timeout while the machine was loaded,
and passes alone); the live walk passes at both sizes; the Node tests pass (5).

**Left for later rounds:**
- The hard-coded hex colours in `CompanyForm`, `CompanyUsers` and `CustomerChatSimulator` (a single theme, so no visible effect).
- The 376 `he ? ... : ...` strings outside the sidebar and the entry flow, which should move to `i18n.ts` as the files are touched.
- Two API modules (`api.ts`, `portalApi.ts`) with two response handlers.
- Stages 5-10 of the plan, and the rest of stage 4.

## Quality checks (QA automation)

See `docs/quality-checks.md`. The curated Hebrew questions for ronlight and gamida are in
`backend/data/search-golden/`. They serve as the quality baseline once imported.
