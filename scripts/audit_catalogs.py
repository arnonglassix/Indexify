"""Measure published source quality and exact catalog lookup without publishing."""

import argparse
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def audit(root: Path, company: str, samples: int):
    from backend.services.catalog_quality import measure_company, catalog_number_of
    from backend.services.search_service import SearchService
    from backend.services.embedding_service import embedding_service
    from backend.core.config import settings

    settings.OUT_ROOT = root
    service = SearchService()
    products = [p for p in service.local_index.products if p.get("company_id") == company]
    identifiers = list(dict.fromkeys(catalog_number_of(p) for p in products if catalog_number_of(p)))[:samples]
    timings, cases = [], []
    for identifier in identifiers:
        started = time.perf_counter()
        result = service._exact_catalog_search(identifier, [], company, 3, False)
        timings.append((time.perf_counter() - started) * 1000)
        passed = bool(result and any(p.catalog_number == identifier for p in result.results))
        cases.append({"query": identifier, "passed": passed})
    ordered = sorted(timings)
    return {"company_id": company, "generated_at": int(time.time()),
            "model_version": embedding_service.fingerprint,
            "quality": measure_company(company, out_root=str(root)),
            "evaluation": {"type": "exact-catalog-number-local-only", "cases": len(cases),
                           "passed": sum(case["passed"] for case in cases),
                           "p95_ms": round(ordered[min(len(ordered)-1, int(len(ordered)*.95))], 3) if ordered else None,
                           "median_ms": round(statistics.median(timings), 3) if timings else None,
                           "details": cases}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--company", required=True)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.root.resolve(), args.company, args.samples)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"company": args.company, "evaluation": {k: v for k, v in report["evaluation"].items() if k != "details"},
                      "products": report["quality"]["products_total"], "output": str(args.output)}, ensure_ascii=False))
