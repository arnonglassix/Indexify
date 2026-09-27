# Quality checks (QA automation)

A company keeps test questions, each with the answer it must find. The system asks them the
way a customer would and scores them in percent: what search found, and, when asked, what
the AI agent answers. Everything is on the existing **Search quality** screen
(`#/company/COMPANY_ID/…`, menu entry "איכות החיפוש"); there is no new screen or menu.

## Using it

- **Try a question.** Type a question and see the results; the answer the AI would give is
  optional. Click "זו התשובה הנכונה" next to the right result and it is saved as a test.
  - Pages are saved by their address and products by their catalog number, so nothing is
    typed by hand.
  - "בדוק ושפר" next to an empty customer search opens the same card with the search already
    run.
- **Suggest questions.** The AI samples pages and products that no test covers yet. For each
  one it writes a natural Hebrew customer question naming the model, plus key facts quoted
  word for word from the item.
  - A fact that is not in the item's text is dropped, so a fact never comes from the model.
  - A person reviews and adds them.
  - Without an AI model, titles are offered and labelled as such.
- **Import and export.** CSV or TSV with the columns question, expected answer and key facts
  (optional, separated by `|`). This is the same format as
  `scripts/evaluate_search.py --questions`.
  - Export opens in Excel (UTF-8 BOM).
  - Up to 200 questions per company.
- **Run.**
  - "הרץ בדיקה" checks search only, costs nothing, and also runs automatically after every
    publish.
  - "הרץ עם תשובות AI" also asks the agent, at two model calls per question. It is for company
    administrators and operators only.
  - Both run in the background with progress and can be stopped. A stopped check is not
    recorded.

## Scoring

Each question scores the mean of the parts measured, and passes at 70:

- **Search:** 100 when the expected answer ranks first, 75 at 2-3, 50 at 4-5, and 0 otherwise.
  Addresses match ignoring scheme, `www`, case and punctuation; a page's `#chunk` suffix is
  not part of it.
- **Source (with AI):** 100 when the agent's reply is built from the expected result, i.e. the
  expected address or catalog number appears in the reply.
  - A clarifying question is recorded as "asked back", not as a failure.
  - A missing model is recorded as "no AI answer".
- **Content (with AI and key facts):** the share of key facts the reply contains, after
  removing niqqud, case and punctuation. When the company's model is available, a grader
  scores 0-100 with a one-sentence Hebrew reason, and that score is used. The grader sees
  the reply and facts as data only and must return JSON.

A check reports:
- the overall score and how many questions passed;
- hit@5, top 1 and MRR;
- the AI source and content rates, and how many questions were asked back or got no AI answer;
- the change against the latest check of the same kind over the same questions.

A drop of more than 10 points is flagged on the screen and in Operations.

## Guarantees

- Checks run under `search_quality.evaluating`, so they are never recorded as customer searches
  and never teach learned query terms.
- The agent answer uses the chat simulator's grounded reply, where facts are copied from
  retrieved rows only. It is loaded with a fallback: if `backend/services/chat_simulator.py`
  is absent, checks with AI report "no AI answer", and search checks are unaffected.
- The model, provider and key are the company's own (`ai_gateway`); `backend/services/ai_text.py`
  sends nothing elsewhere and logs no provider text.
- Tenant isolation is unchanged: every route is under `/v1/admin/companies/{id}/search-quality`
  and needs the `quality` permission. Catalog editors can run search checks; AI runs and AI
  suggestions need an owner, admin or operator.
- Saved questions (`quality_cases`, which gained the `answer` and `origin` columns) and checks
  (`quality_runs`) are in `portal_operations.sqlite3`. They are included in company backups
  as before. Existing databases gain the columns on first use.
- Progress lives in memory (`quality_jobs.py`). That is enough for the single backend process;
  a restart during a check loses the check, not the saved questions.

## Validation (2026-09-27)

- `tests/test_quality_checks.py` (12 cases):
  - rank scoring and address matching;
  - AI grading for an answer, an answer from the wrong source, asking back and no model;
  - the grader deciding the score, and malformed grader output;
  - drop detection and run listing;
  - import with Hebrew, BOM and header, and the 200 limit and editing;
  - the column migration on an old file;
  - a background run with progress, single flight and cancel;
  - a trial question not counting as a search;
  - suggested facts filtered to the source text;
  - the check after publish;
  - role and tenant permissions.
- Existing `tests/test_portal_operations.py` passes unchanged.
- Portal: `tsc -b` and `eslint --max-warnings 0` pass. `e2e/operations.spec.ts` passes on
  desktop and mobile, run against a clean worktree of the commit with only these portal
  files. It covers keeping the right answer from an empty search, reviewing a suggestion, CSV
  import, a background AI run with progress, the failures filter and no horizontal scroll.
- Live (2026-09-27, after deployment): the 42 curated questions were imported, and a
  search-only check ran in the background through the new endpoints.
  - ronlight: 52.9% overall, 14/26 passed, hit@5 57.7%.
  - gamida: 18.8% overall, 3/16 passed.

  See `docs/upgrade-2026-09.md` for the failure patterns found.
- No live AI check has been run yet; it needs the user's approval, because it uses the
  company's model quota.
