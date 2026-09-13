"""Measure search quality, so a change to retrieval can be judged instead of guessed.

Builds an evaluation set from the tenant's own crawled content: every page title is
a question whose correct answer is that page. That costs nothing to maintain and
grows with the catalog, which is what makes it worth running before and after any
change to embeddings, chunking, ranking or the reranker.

    python scripts/evaluate_search.py --company freetv
    python scripts/evaluate_search.py --company freetv --compare-rerank

Read the numbers with their limits in mind. A title is wording that appears in the
page, so retrieval finds it easily and the set understates anything that helps with
free-form phrasing. Use --questions to point at a file of real user questions
(one "question<TAB>expected-url" per line) when you have them; that is the set that
actually reflects your users.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path
from typing import List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

Case = Tuple[str, str]


def cases_from_content(company_id: str, out_root: str) -> List[Case]:
    from backend.services.content_documents import collect_page_rows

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


def cases_from_file(path: str) -> List[Case]:
    cases: List[Case] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        question, _, expected = line.partition("\t")
        if question.strip() and expected.strip():
            cases.append((question.strip(), expected.strip()))
    return cases


def evaluate(cases: Sequence[Case], company_id: str, limit: int) -> dict:
    from backend.schemas.search import SearchRequest
    from backend.services.search_service import search_service

    ranks: List[int | None] = []
    elapsed: List[float] = []
    for question, expected in cases:
        started = time.perf_counter()
        response = search_service.search(
            SearchRequest(query=question, company_id=company_id, limit=limit))
        elapsed.append(time.perf_counter() - started)
        rank = None
        for position, item in enumerate(response.results, 1):
            if item.url == expected:
                rank = position
                break
        ranks.append(rank)
    total = len(ranks) or 1
    return {
        "questions": len(ranks),
        f"hit@{limit}": 100.0 * sum(1 for r in ranks if r) / total,
        "top1": 100.0 * sum(1 for r in ranks if r == 1) / total,
        "mrr": sum(1.0 / r for r in ranks if r) / total,
        "median_ms": statistics.median(elapsed) * 1000 if elapsed else 0.0,
        "misses": [question for (question, _), rank in zip(cases, ranks) if not rank],
    }


def report(label: str, result: dict, limit: int) -> None:
    print(f"{label:<22} hit@{limit}={result[f'hit@{limit}']:5.1f}%  "
          f"top1={result['top1']:5.1f}%  MRR={result['mrr']:.3f}  "
          f"median={result['median_ms']:6.0f} ms")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--out-root", default="")
    parser.add_argument("--questions", default="", help="TSV of question<TAB>expected-url")
    parser.add_argument("--compare-rerank", action="store_true",
                        help="Run twice, with reranking off and on")
    parser.add_argument("--show-misses", action="store_true")
    args = parser.parse_args()

    from backend.core.config import settings

    out_root = args.out_root or str(settings.OUT_ROOT)
    cases = cases_from_file(args.questions) if args.questions else \
        cases_from_content(args.company, out_root)
    if not cases:
        print("No evaluation cases. Crawl some content first, or pass --questions.")
        return 1
    source = args.questions or "page titles from crawled content"
    print(f"{len(cases)} questions ({source})\n")

    if args.compare_rerank:
        original = settings.RERANK_ENABLED
        try:
            settings.RERANK_ENABLED = False
            baseline = evaluate(cases, args.company, args.limit)
            report("retrieval only", baseline, args.limit)
            settings.RERANK_ENABLED = True
            reranked = evaluate(cases, args.company, args.limit)
            report("with reranking", reranked, args.limit)
        finally:
            settings.RERANK_ENABLED = original
        delta_top1 = reranked["top1"] - baseline["top1"]
        delta_ms = reranked["median_ms"] - baseline["median_ms"]
        print(f"\ndelta: top1 {delta_top1:+.1f} points, MRR "
              f"{reranked['mrr'] - baseline['mrr']:+.3f}, latency {delta_ms:+.0f} ms")
        # One question out of a few dozen moves top1 by several points, so a small
        # delta on a small set is a direction, not a result.
        per_question = 100.0 / len(cases)
        print(f"one question is worth {per_question:.1f} points on this set")
        result = reranked
    else:
        result = evaluate(cases, args.company, args.limit)
        report("search", result, args.limit)

    if args.show_misses and result["misses"]:
        print(f"\nnot found in the top {args.limit}:")
        for question in result["misses"]:
            print(f"  - {question}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
