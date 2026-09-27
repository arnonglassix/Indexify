# Crawl UX delivery — 2026-09-16

The user wants Indexify's existing visual style and one coherent source-to-results workflow. This work removes the separate media button from company index/source cards and integrates media and presentations alongside PDF and document results.

## Implemented behavior

1. Select indexes or knowledge sources in the crawl screen.
2. Expand **מה לכלול בסחיבה** and save per-source choices for content pages, PDF, Word/Excel/CSV, images, videos and presentations. The same choices appear in the source editor. Unsaved choices prevent starting a crawl and successful saves give confirmation. Advanced Gemini connection, visual processing and quota settings remain contextual and collapsed.
3. Start the crawl using the existing controls. Product extraction continues for catalog indexes. Choices apply to future crawls and do not remove manual uploads.
4. Review unified collected results with source/type filters, processing state and contextual details. Presentations show ordered slide text, separate speaker notes and protected previews; media shows extracted knowledge, original text, uncertainty, source/hyperlink/watch references and timestamps. References are narrowed to the source or slide currently displayed. Existing PDF grouping, page curation and retry/exclusion behavior remain available.

`crawl_content_types` is persisted through the index service, vendor mirror and `SiteConfig`. The crawler enforces selection for page text, discovered media and downloads; choosing new types invalidates partial page caches. Existing configurations default to all collection types, independently of the disabled-by-default visual-processing toggle. Existing tenant, data-kind, source and CSRF permissions protect the new save endpoint.

Company index and knowledge-source tables use fixed column proportions, wrapped text and compact actions without horizontal scrolling. Narrow cards omit decorative action icons while retaining their text. Status values such as `triggered_running` display as **בסחיבה**. Existing cards, colors, typography, buttons and RTL styling are retained.

## Verification and limits

32 backend selection and portal-authorization tests passed. The final 14 relevant Hebrew desktop/mobile browser cases passed, including all columns/actions fitting inside their card, file upload/mapping, presentation notes/previews, PDF grouping/curation, media settings/citations/exclusion and mocked Glassix settings. The production build, lint and diff checks passed. Six company inventories were authenticated and retained `gemini-3.8-flash` with connection verification false.

These results do not activate visual processing or establish a successful live Gemini video/LibreOffice pilot. See `media-knowledge.md` and `presentation-knowledge.md` for those remaining provider/runtime prerequisites. No fixture content was sent to a live Glassix account. A later recurring missing portal entry point is tracked separately in `portal-static-recovery.md`; do not equate the earlier temporary HTTP 200 with permanent resolution.

## Live crawl source selection — 2026-09-27

The **סחיבה חיה** screen now opens with no catalog index or knowledge source selected. The crawler start button stays disabled until the operator chooses at least one source. A manual choice remains selected during a screen refresh; **בחר הכל**, **נקה** and **רק זה** still work. Switching companies resets the choice to empty. The portal build and lint passed, the independent local runtime was published, and desktop/mobile RTL browser cases passed for empty defaults, the disabled start button, manual selection, refresh and the bulk controls.

Follow-up PDF-only fixes and automatic external-manual discovery are documented in `pdf-crawl-recovery.md`. Documents are listed for catalog indexes too, source-name filters match storage aliases case-insensitively, interrupted drafts do not hide published documents, and collected-result summaries distinguish file links, completed/failed downloads and incomplete access. The user requires these behaviors inside the system rather than manual source-specific URL maintenance.
