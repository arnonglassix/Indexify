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

## Quality checks (QA automation)

See `docs/quality-checks.md`. The curated Hebrew questions for ronlight and gamida are in
`backend/data/search-golden/`. They serve as the quality baseline once imported.
