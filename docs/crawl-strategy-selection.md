# Evidence-based content calibration

Content calibration now evaluates the HTTP entry-page sample and the existing
verified Zendesk article probe. It records elapsed fetch/extraction time, valid
items, attempted/known items, pagination completeness and verified content types.
No additional remote probe is introduced by this change.

`backend/services/crawl_strategy.py` ranks complete candidates first, then
requested-type support, known inventory coverage and successful-item ratio.
Speed (valid items per minute) breaks ties only if candidates share the same
benchmark and all have elapsed measurements. A landing-page fetch does not race
an entire API inventory. Unknown denominators stay null; incomplete pagination,
missing attachments and overcounts cannot become a complete result. Password
forms and challenge/error pages are ineligible as HTTP evidence.

The plan carries `strategy_evaluation`; apply/save retains it and only sets
`preferred_collection_method` for a fully verified choice. For verified HTTP
choice the crawler skips its initial Help Center API seed. Existing behavior
remains for provisional choices, including a supported API's existing fallback.
The source calibration result displays the decision, coverage uncertainty and
measured rates. Completeness is scoped to the known inventory and selected types,
never proof that no undiscovered site content exists.

Limitations: this is not the complete adaptive-agent plan. Chrome/Byparr samples
are not yet registered as comparable candidates; no generated adapters, repeat
stability benchmark, automatic hybrid strategy or post-run learning is added.
Catalog-product calibration is unchanged. Pending Chrome traversal issues remain
separate. No live site calibration, new crawl, AI call or Glassix write was run.

Validation: 23 focused strategy/content-calibration/preview tests passed,
including the runtime HTTP-preference guard; Ruff passed. TypeScript, targeted
ESLint, portal build/publication and runtime preflight passed. Backend restarted;
internal HTTP health/readiness/portal are 200. Full live smoke was run against
WYZE; desktop traversed all screens without writes but flagged an aborted
operations GET during navigation (a previously observed issue). Do not report
the broad smoke as wholly green.
