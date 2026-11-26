# Crawl upgrade 2026-11, stage A: Cloudflare-protected sources

The plan's order, chosen by the user on 2026-11-02:
1. Stage A (Cloudflare).
2. Measurement and correctness fixes.
3. Platform adapters.
4. Automatic calibration and self-repair.
5. Discovery, concurrency, extraction, incremental crawling, UX, and live validation.

Every live crawl of a real site needs the user's approval.

## Rule

A protected site is never "solved". The crawler does not:
- complete challenges;
- reuse a `cf_clearance` cookie that a person earned in their own browser;
- import browser profiles;
- fake a browser fingerprint;
- hide behind proxies.

It names the block, keeps the last published catalog, and offers a route the site's owner grants.

## What was built

**Classification** (`pipeline/crawler/access.py`). `classify_block(status, html, headers)` returns one of six kinds, with the Ray ID taken from the `cf-ray` header or from the page:

| Kind | What it is |
|---|---|
| `rate_limited` | 429 / 1015 |
| `challenge` | Just a moment / Performing security verification / Turnstile, including the Sendix page |
| `waf_rule` | 1020 |
| `browser_signature` | 1010 |
| `ip_or_country` | 1005–1009, 1012 |
| `forbidden` | a plain 403 from Cloudflare |

The rules that keep ordinary pages from being called blocks:
- A numbered Cloudflare error counts only when the HTTP status is 400 or above. A 200 page about Cloudflare errors is an article.
- `OWNER_ONLY_BLOCKS` (challenge, 1020, 1010, IP/country) stop the crawl with `SourceAccessError(kind, ray_id)`.
- A plain 403 stops the crawl only when nothing has been collected yet. A single forbidden page inside an open site is just a page we may not read.
- Rate limits keep the existing backoff and stop in `politeness.py`.

**Feedback.** The `source_auth` `blocked` event now carries `block` and `ray_id`:
- emitted by `source_login._feedback` and by the engine's `_report_block`, which also logs `crawl_access_blocked`;
- kept by `crawler_service`, which accepts only known kinds and a 16-hex Ray ID;
- worded per kind by the portal (`crawlProgress.latestAuthentication`), with the Ray ID shown so the administrator can find the event in Cloudflare → Security → Events.

**Owner-granted access header.** A source can have `access_header {name, value}`. The default name is `X-Indexify-Access`, and the portal generates a 48-hex random value.

How the secret is stored:
- `pipeline/source_auth.normalize_access_header` validates it. The name must be `X-…`; the value must be 16–256 visible ASCII characters with no spaces.
- It binds the value to the exact origin of the first start URL (IDNA host).
- A blank value keeps the saved one only for the same header name and origin.
- `public_source` returns `value_set` and never the value.
- Configuration history redacts `access_header`.
- `index_service` keeps it on the source, in the crawler's `vendors` mirror (the mirror omission that once dropped credentials is covered), and in the recrawl signature.

How it is sent:
- `backend/core/http_safety.public_http_request` adds headers only on a hop whose `scheme://host:port` equals the bound origin. A redirect to another origin does not carry the header.
- The crawl's `requests.Session` carries it as `origin_headers`, and the browser guard reads `context._origin_headers`. Every page, browser subrequest and sitemap read is therefore covered.
- Sitemap reads (`discovery._get`) now go through the network guard for the crawl's plain session. Before this, they bypassed the SSRF guard. Calibration's `SafeSession` keeps its own guarded `get`.

**Portal.** The source editor has a "גישה מאושרת על ידי בעל האתר" panel (`SourceAccessHeader.tsx`) with:
- the secret field;
- "צור ערך חדש" (create a new value);
- copy-ready Hebrew/English instructions for the Cloudflare administrator: a WAF custom rule on host + header with action Skip, a note that the free Bot Fight Mode cannot be skipped by a rule, and a reminder to keep the value private.

The saved value is never shown again; to send new instructions, create a new value.

## What the WYZE/Sendix user has to do

The user has only an account, not a site administrator. To unblock Sendix:
1. Enable the panel on the WYZE source and save.
2. Copy the instructions and send them, through the WYZE/Sendix contact, to whoever manages their Cloudflare.
3. After they confirm, run a crawl. This needs the user's approval for a live run.

Without that rule, the crawl stops with `challenge` and the Ray ID. No crawl, login, AI call, publish or Glassix action was run in this stage.

## Not done (later stages)

- **Web Bot Auth** (RFC 9421 signed requests / Cloudflare verified bots) needs a public key directory on a domain Indexify serves. This local install has none, so it is postponed.
- **"Check access" in calibration** and **automatic resume after a rate-limit quiet window** belong to stage 6 (automatic calibration and self-repair).
- **Product feeds as an alternative route** belong to stage 5 (platform adapters).

## Validation (2026-11-02)

This machine has no host Python. Tests ran in a disposable `holycow-backend:local` container with the checkout mounted read-only.
- The golden snapshots were recorded on Windows. On Linux they were compared with path separators normalized, by a scratch pytest plugin that does not change the snapshots. All 46 are unchanged.
- `tests/test_crawl_access.py`: 19 cases covering every block kind, the Sendix page, the article false-positive, Ray ID, the secret's validation, keep and hide behaviour, origin-only sending, and no header after a redirect away.
- Passed alongside it: source-auth, http-safety, polite, calibration, preview, AI-probe, integration and error-envelope tests.
- Portal: `tsc -b` and eslint clean, `vite build` passed. With `PLAYWRIGHT_CHANNEL=chrome` (no Playwright browsers are installed here), these cases passed on desktop and mobile RTL:
  - the new access-header case;
  - the extended sign-in feedback case (1020 + Ray ID);
  - the credentials case.
- Full backend suite (without `tests/integration`): 753 passed. `ruff check backend pipeline` passed.
- Deploy: checked that no crawl was running, restarted the backend (`/health` and `/ready` 200), then built and published the portal (HTTP 200).
- `INDEXIFY_LIVE_COMPANIES=wyze` live smoke: mobile passed. Desktop failed once on one aborted read request during navigation, then passed on rerun. Zero write requests.
- Nothing was committed: the checkout also holds earlier sessions' uncommitted WYZE/sign-in work.
