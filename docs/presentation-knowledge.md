# Presentations as Indexify knowledge

Presentation support extends both product indexes and knowledge sources. Native slide text and explicitly labeled speaker notes are document chunks (`doc_type=page`); interpreted slides and embedded videos are `doc_type=media`. They inherit the originating index's company, source scope and data kind. Neither slides nor their knowledge become products or modify specifications. Existing `holycow_*` names are unchanged.

## Import and viewing

Upload PPTX, PPSX, PPT or ODP through **הוסף קבצים** on either index type. An optional product identifier associates the presentation's media with an existing product. Crawling recognizes presentation links and public `docs.google.com/presentation/d/…` URLs. Google import requests a public PPTX export without account credentials; blocked, private, invalid and export-disabled sources retain a failure reason. Indexify never guesses Google slide IDs: it links to the source deck and provides an authenticated local slide view.

PPTX/PPSX and ODP text, tables, notes and external hyperlinks are read before rendering. Hidden slides and their notes are excluded. Original slide order/numbers and available structural IDs remain in citations. Legacy PPT first needs normalization by the offline renderer. Limits are 50,000,000 source bytes, 500 total slides including hidden slides, and 300,000,000 expanded archive bytes. Exceeding the slide limit rejects the source rather than silently truncating it.

Presentations appear alongside PDF/documents, pages and media in **סחיבה חיה → תוכן שנאסף בסחיבה**. The **מצגות** filter narrows the shared table. Opening a presentation shows preparation status, visible slides, original text, separate speaker notes, protected previews and retry. Presentation collection is controlled per source through **מה לכלול בסחיבה**, also available in the index/source editor. Slide previews use the existing company authentication and source permissions; no anonymous or cross-company access is provided. Delete the uploaded file or exclude the crawled source to remove its knowledge. Individual interpreted media can be excluded through the existing media controls.

## Durable preparation and Gemini

The existing media worker prepares presentation text and requests rendering through a durable file queue. Text can publish before rendering, under the existing company publication lock and PostgreSQL transaction. A restart resumes pending conversions. Live source checks prevent a deleted source from reappearing after late processing. A failed refresh preserves the last successful slide render and knowledge; updated native text may publish independently.

Each whole visible slide is rendered as an image, then enters the existing media queue, quota and company-scoped content cache. Unchanged rendered bytes reuse prior interpretation. Embedded MP4/WebM/MOV and public video links enter the video pipeline with slide attribution and timestamps. Animations and transitions are not executed. Native text stays separate from Gemini interpretation and its uncertainty fields.

The selected model remains **gemini-3.8-flash**, with no fallback model. Visual processing requires a successful company Gemini connection test and the index's media toggle. Existing indexes remain disabled. Each attempted visual slide uses one image from the existing default quota of 200 images/day; video attempts use the 60-minute/day allowance.

## Offline conversion deployment

The `presentation-converter` Docker Compose service is opt-in under the `presentations` profile. It runs LibreOffice/UNO as an unprivileged user, with no network, a read-only root filesystem, dropped capabilities, no privilege escalation, bounded memory/CPU/processes and a temporary profile. UNO explicitly sets `MacroExecutionMode=NEVER_EXECUTE` and `UpdateDocMode=NO_UPDATE`; PDF export excludes hidden slides and notes. Each conversion has a 180-second process-group timeout. The service receives bounded source files only, without application credentials.

Use `scripts/install-presentations.ps1` after making at least 3GB available on the workspace drive. The script checks free space before building and starting the sidecar. Normal startup does not install this optional component. Existing database, state, catalog and model volumes are preserved. The shared `presentation_jobs` volume contains temporary queue files; its directory is initialized by the backend before the sidecar starts.

## Backups and recovery

Data backups include tenant uploads and `state/presentations/COMPANY_ID`, including immutable source versions, knowledge state, retained preview PDFs and generated preview images. Queue/conversion scratch files under `PRESENTATION_JOBS_ROOT` or `state/media_tmp` are excluded. Database exports continue to include knowledge chunks and embeddings. Restored state rebinds retained source/render paths under the restored tenant directory. Use the existing verified empty-staging restore procedure; it does not overwrite live data or restore the live PostgreSQL database.

Glassix adds slide numbers, speaker-note labels and sanitized public hyperlinks as literal text after Markdown cleanup, under the existing index category. Protected local sources are marked as requiring Indexify access. Removed presentation snippets follow the existing retirement behavior on the next configured synchronization. All tests use an isolated Glassix substitute, with no live publication.

## Delivery status

Native extraction, background integration, protected citations, portal controls and regression tests are implemented. Full LibreOffice image-build/conversion verification and the real Gemini presentation pilot remain pending: this machine currently has less than the required 3GB free. Earlier Gemini video connection attempts returned HTTP 503, so visual decoding remains disabled for customer indexes. Synthetic renderer/provider fixtures verify integration only; they do not establish real conversion or Gemini quality. Complete one-deck conversion, visual extraction and retrieval verification before expanding rollout.

Validation on 2026-09-16: 125 backend regressions passed in an isolated Linux container. Follow-up runs passed 81 extraction/crawler/upload/quality/authorization checks, 50 media/presentation/search checks, 35 presentation/backup checks after atomic-copy changes, and the final 47 presentation/media checks after strengthening stale-reference filtering. These runs overlap. The 36 desktop/mobile browser scenarios passed across the full run and targeted rerun: two initial browser-close timeouts were resolved in an eight-case rerun with a 60-second runner timeout. The portal production build, lint, Compose validation, Python compilation and local-session helper test passed. The installer correctly stopped before building because less than 3GB was available. No live Glassix content was published.

The local backend was restarted after the final changes. Health/readiness, PostgreSQL, portal serving, authenticated access to all six companies, presentation inventory fields and anonymous denial on the slide-view route passed. All six companies still select `gemini-3.8-flash` with verification pending; no customer presentation or pilot data was seeded. The normal launcher passed its authenticated company-access checks, with existing persistent volumes preserved.
