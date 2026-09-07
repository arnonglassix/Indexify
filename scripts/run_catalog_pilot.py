"""Bounded, read-only vendor pilot; never publishes to the company catalog."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--indexes", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--vendors", default="Nightstick,MasterLock")
    parser.add_argument("--max-pages", type=int, default=3)
    args = parser.parse_args()
    from pipeline.config import SiteConfig
    from pipeline.crawler.engine import crawl_site
    from backend.services.catalog_quality import measure_rows, load_jsonl

    names = set(args.vendors.split(","))
    data = json.loads(args.indexes.read_text(encoding="utf-8"))
    sources = data.get("indexes", []) if isinstance(data, dict) else data
    configs = []
    for source in sources:
        if source.get("name") not in names:
            continue
        values = {k: v for k, v in source.items() if k in {field.name for field in fields(SiteConfig)}}
        values.update(max_pages=min(5, max(1, args.max_pages)), max_depth=1, use_playwright=False, js_fallback=False)
        values["start_urls"] = sorted(values.get("start_urls", []), key=lambda url: not any(word in url for word in ("products", "collections")))
        values["allowed_hosts"] = sorted(set(values.get("allowed_hosts", []) + [urlparse(url).hostname for url in values["start_urls"]]))
        configs.append(SiteConfig(**values))
    args.out.mkdir(parents=True, exist_ok=True)

    def run(config):
        started = time.perf_counter()
        try:
            result = crawl_site(config, str(args.out), "bounded-pilot", ignore_robots=False)
            quality = measure_rows(load_jsonl(args.out / config.name / "products.jsonl"))
            return {**result.to_dict(), "quality": quality}
        except Exception as exc:
            return {"vendor": config.name, "error": type(exc).__name__, "elapsed_sec": round(time.perf_counter() - started, 2)}

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, configs))
    report = {"type": "bounded-live-pilot", "published": False, "max_pages_per_vendor": args.max_pages, "results": results}
    path = args.out / "pilot-summary.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
