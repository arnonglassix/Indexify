# JIMMY Zendesk collection and Glassix RAG — 2026-09-27

## Diagnosis

Ronlight's enabled `JIMMY` knowledge source points to a public Hebrew Zendesk category. Its HTML returned a Cloudflare HTTP 403 challenge to the container, while the public Zendesk article API returned the category's 133 articles. The existing API fallback looked only for attachments. The latest two crawls therefore visited one category page and captured zero content pages. Their empty staged results were correctly rejected and the previous active catalog was retained.

## Delivery

- The content crawler now reads article bodies through Zendesk's public, category or section scoped Help Center API. The source host and API pagination remain bounded. HTML crawling remains the fallback if the article API supplies nothing. Catalog sources retain their existing attachment fallback.
- Each article title combines source, product/model section and article subject. The same title is stored in page Markdown and search rows; Glassix uses the page title as each snippet's title. Example: `JIMMY | H11 Pro | ניקוי המסנן`. No model is invented when a section name is unavailable.
- A fresh API collection does not open an unnecessary Playwright browser when no HTML pages remain in the queue.
- A new live crawl clears a stale interrupted marker for that company. On startup, a later successful publication also supersedes an older interrupted marker.
- JIMMY's saved maximum was raised from 50 to 200 pages, above the current category size. Ronlight's existing Glassix connection was kept, with `include_pages` and `auto_push` enabled; its JIMMY category mapping was already present and the connection test passed.

## Live verification

- The live JIMMY crawl inspected 133 articles and retained 105 text pages, with 28 below the source's 25-word threshold (including short/video-only material). It recorded zero fetch failures and completed with `queue_exhausted`. Media and Gemini processing remain disabled for this source; a video-only article is not represented as decoded video knowledge.
- The staged version `bc7e0c6212df4e2e86852d1d38ee388d` published successfully. Local PostgreSQL held 105 JIMMY page rows. All 105 page URLs had corresponding Glassix sync IDs after the automatic push.
- After a backend-only restart, both Compose services were healthy, the authenticated JIMMY live-pages API returned all 105 pages with contextual titles, the company schedule was `mcp_ready`, the portal returned HTTP 200, and the stale interrupted marker was gone.
- Glassix's push reported 105 newly created snippets, 1,213 unchanged skips, seven too-short snippets, and 104 failures associated with missing category `garmin_manuals` from older material. The JIMMY category existed and all 105 JIMMY page fingerprints were present in sync state. Do not describe the whole-company Glassix push as error-free.
- A read-only Glassix `Get Content` check on one new JIMMY snippet returned HTTP 200: its remote title included `JIMMY | JV9 Pro Aqua | ...`, its full text included that model, and it was available to the AI bot. The 105 sync IDs plus this read-back establish delivery without sending fixture content.
- Targeted crawler, Zendesk, PDF, live-page and automation tests passed. A broader crawler/unit run also exposed an existing batch-write test expectation mismatch and the repository's 60% global coverage gate when only those files were selected; neither involved the new Zendesk cases.

## Remaining limits

The source is configured as a knowledge source, not a product extraction index. Its 28 short or video-only articles are not RAG text under the present content choices and threshold. Existing `garmin_manuals` Glassix mapping errors remain separate from JIMMY. Preserve the last-good publication and do not claim video understanding without a successful media connection test.

## Autonomous calibration follow-up

The **כייל ושמור** action now probes the same public Zendesk article route as the crawler for a recognized Help Center category, section or article. It checks actual readable bodies using the source's text threshold and selected content types, including the crawler's media-aware text extraction. Only a verified route overrides an HTML challenge's browser recommendation and raises the page ceiling; API failures, video-only results and disabled page collection do not claim a solution. The calibration recipe records the route, article count, readable count and whether pagination was complete. The existing source screen reports that evidence after saving. Source category/section scope stays bounded by the Zendesk endpoint, and the crawler continues to fall back to HTML when the API supplies nothing. This is an automatic supported-route check, not a claim that Gemini can invent a new crawler adapter for every site.

A read-only calibration probe against the live Ronlight JIMMY source returned 133 public articles, 105 readable pages, complete pagination, a 200-page ceiling and no browser requirement. It changed no source settings or Glassix content. Seventeen targeted calibration/Zendesk tests passed; portal build and lint passed, and the separate local portal runtime was published. The backend was restarted from the host-mounted code. A full authenticated end-to-end calibration/save and subsequent crawl was not run for this follow-up.

## One-page calibration preview and Glassix opt-in

The same **כייל ושמור** flow now performs a bounded, read-only extraction of one representative page and keeps the calibration dialog open to show its URL, title and extracted text or product fields. For a Zendesk source, the verified API probe identifies a readable article, and the preview fetches that article through the same public API. For a catalog landing page, the preview may follow one product link to extract one product page. A blocked, thin or productless page is reported as such instead of showing invented results. The preview makes no catalog, search, Glassix or backup write; saving calibration still updates the source settings and may schedule the normal later crawl.

Glassix automatic publication now defaults **off** for configurations without a saved `auto_push` choice. The existing `push_after_publish` gate requires both an enabled connection and `auto_push=true`. Ronlight already has both explicitly true, so its existing choice was preserved. The separate **דחוף עכשיו** action remains a deliberate manual push. A read-only live JIMMY calibration plus preview returned a captured article titled `JIMMY | JV9 Pro Aqua | הרכבת מעמד לשואב מקרצף JV9 Pro Aqua` with 83 words; no source setting or Glassix content was changed by that check. The final focused calibration/Zendesk/preview run passed 24 cases; 15 Glassix cases and two desktop/mobile browser cases passed separately. Portal build and lint passed, the local runtime was published, and backend health plus portal HTTP 200 were checked after restart. The live save button itself was not pressed during verification.
