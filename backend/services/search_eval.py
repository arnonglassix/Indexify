"""How well a company's search finds its own content, measured after every publish.

The evaluation set is built from the company's crawled pages: every page title is a
question whose right answer is that page. It costs nothing to maintain and grows with
the content. A title is wording the page contains, so the numbers overstate how well
free-form questions do; what they are good for is noticing that a crawl or a change
made search clearly worse than it was.
"""

from __future__ import annotations

import json
import random
import statistics
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..core.config import settings
from .search_quality import evaluating

Case = Tuple[str, str]

# Questions per check; enough to notice a real drop without slowing a publish down.
SAMPLE = 60
# A fall in hit@5 larger than this from the previous check is reported.
DROP_ALERT_POINTS = 10.0


def cases_from_content(company_id: str, out_root: str) -> List[Case]:
    from .content_documents import collect_page_rows

    rows, _ = collect_page_rows(out_root, company_id)
    seen, cases = set(), []
    for row in rows:
        url = str(row.get("url") or "")
        title = str(row.get("product_name") or "").strip()
        # A very short title is a label, not a question anyone would ask.
        if not url or url in seen or len(title) < 12:
            continue
        seen.add(url)
        cases.append((title, url))
    return cases


def evaluate(cases: Sequence[Case], company_id: str, limit: int) -> dict:
    from ..schemas.search import SearchRequest
    from .search_service import search_service

    ranks: List[Optional[int]] = []
    elapsed: List[float] = []
    returned: List[int] = []
    # A measurement is not a customer search: it must not be logged as one, nor
    # teach the company's learned query terms the answers it is about to grade.
    token = evaluating.set(True)
    try:
        for question, expected in cases:
            started = time.perf_counter()
            response = search_service.search(SearchRequest(query=question, company_id=company_id, limit=limit))
            elapsed.append(time.perf_counter() - started)
            returned.append(len(response.results))
            rank = None
            for position, item in enumerate(response.results, 1):
                if item.url == expected:
                    rank = position
                    break
            ranks.append(rank)
    finally:
        evaluating.reset(token)
    total = len(ranks) or 1
    return {
        "questions": len(ranks),
        f"hit@{limit}": 100.0 * sum(1 for rank in ranks if rank) / total,
        "top1": 100.0 * sum(1 for rank in ranks if rank == 1) / total,
        "mrr": sum(1.0 / rank for rank in ranks if rank) / total,
        "median_ms": statistics.median(elapsed) * 1000 if elapsed else 0.0,
        # How many results a search asked for `limit` actually got back. A shortfall
        # means filtering ran out of candidates, not that the catalog had no answers.
        "returned_median": statistics.median(returned) if returned else 0,
        "returned_full": 100.0 * sum(1 for count in returned if count >= limit) / total,
        "misses": [question for (question, _), rank in zip(cases, ranks) if not rank],
    }


def catalog_version(company_id: str) -> Optional[str]:
    """The published crawl a measurement ran against, so a change in the numbers can
    be traced to a new crawl rather than to a change in search."""
    from .catalog_storage import active_manifest

    try:
        return active_manifest(settings.OUT_ROOT, company_id).get("version") or None
    except (OSError, ValueError):
        return None


def _history_path(company_id: str) -> Path:
    from .catalog_storage import _company_id

    return Path(settings.STATE_ROOT) / "search_eval" / f"{_company_id(company_id)}.jsonl"


def history(company_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Checks for a company, newest first."""
    path = _history_path(company_id)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return list(reversed(rows))[:limit]


def check_after_publish(company_id: str, *, limit: int = 5) -> Optional[Dict[str, Any]]:
    """Measures the published content and records the result; None when there is too
    little content to measure. `dropped` says whether hit@limit fell by more than
    DROP_ALERT_POINTS since the previous check."""
    run_saved_checks(company_id)
    cases = cases_from_content(company_id, str(settings.OUT_ROOT))
    if len(cases) < 5:
        return None
    # The same questions each time for the same content, so two checks compare.
    sample = cases if len(cases) <= SAMPLE else random.Random(company_id).sample(cases, SAMPLE)
    result = evaluate(sample, company_id, limit)
    previous = next(iter(history(company_id, 1)), None)
    record: Dict[str, Any] = {
        "at": int(time.time()),
        "questions": result["questions"],
        "limit": limit,
        "hit": round(result[f"hit@{limit}"], 1),
        "top1": round(result["top1"], 1),
        "mrr": round(result["mrr"], 3),
        "median_ms": round(result["median_ms"]),
        "misses": result["misses"][:10],
        "catalog_version": catalog_version(company_id),
        "rerank": bool(settings.RERANK_ENABLED),
    }
    if previous:
        record["previous_hit"] = previous.get("hit")
        record["dropped"] = float(previous.get("hit") or 0) - record["hit"] > DROP_ALERT_POINTS
    path = _history_path(company_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def run_saved_checks(company_id: str) -> Optional[Dict[str, Any]]:
    """The company's own test questions, asked again after a publish. Search only, so a
    publish never spends AI quota; a drop is flagged on the report it records."""
    import logging

    from . import search_quality

    try:
        if not search_quality.cases(company_id):
            return None
        return search_quality.evaluate(company_id, trigger="publish")
    except Exception as exc:  # a failed check must never fail the publish that ran it
        logging.getLogger(__name__).warning("Saved quality checks failed for %s: %s", company_id, type(exc).__name__)
        return None
