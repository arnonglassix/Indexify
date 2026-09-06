"""Catalog quality gate: real catalog numbers, listing skip, and SKU dedupe.

Coverage uses the number printed in the vendor index — never Shopify IDs,
GTIN, Dirxion book codes, or generated hashes.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pipeline.crawler.parse import _is_plausible_catalog_number

COVERAGE_THRESHOLD_PCT = 60.0


def catalog_number_of(row: Dict[str, Any]) -> str:
    for key in ("catalog_number", "sku", "mpn"):
        value = str(row.get(key) or "").strip()
        if _is_plausible_catalog_number(value):
            return value
    return ""


def is_listing_page(row: Dict[str, Any]) -> bool:
    if not isinstance(row, dict):
        return False
    flag = row.get("is_product_detail")
    if flag is False or str(flag).strip().lower() in {"false", "0", "no"}:
        return True
    return False


def is_ingestible_product(row: Dict[str, Any]) -> bool:
    if not isinstance(row, dict):
        return False
    if is_listing_page(row):
        return False
    name = str(row.get("product_name") or row.get("title") or "").strip()
    url = str(row.get("url") or "").strip()
    if not name and not url:
        return False
    return True


def product_keep_score(row: Dict[str, Any]) -> Tuple[int, int, int]:
    cat = 1 if catalog_number_of(row) else 0
    image = 1 if str(row.get("image_url") or "").strip() or (row.get("image_urls") or []) else 0
    desc = len(str(row.get("product_description") or row.get("description") or ""))
    return (cat, image, desc)


def measure_rows(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    rows = list(rows)
    ingestible = [row for row in rows if is_ingestible_product(row)]
    with_catalog = [row for row in ingestible if catalog_number_of(row)]
    total = len(ingestible)
    covered = len(with_catalog)
    missing = total - covered
    coverage = 0.0 if total <= 0 else (covered / total) * 100.0
    unique = dedupe_products(ingestible)
    return {
        "rows_total": len(rows),
        "products_total": total,
        "listings_skipped": max(0, sum(1 for row in rows if is_listing_page(row))),
        "invalid_rows": sum(1 for row in rows if not is_ingestible_product(row) and not is_listing_page(row)),
        "duplicates": total - len(unique),
        "unique_products": len(unique),
        "images_missing": sum(1 for row in unique if not row.get("image_url") and not row.get("image_urls")),
        "descriptions_missing": sum(1 for row in unique if not str(row.get("product_description") or row.get("description") or "").strip()),
        "catalog_covered": covered,
        "catalog_missing": missing,
        "catalog_coverage_pct": round(coverage, 2),
        "needs_heal": total <= 0 or coverage < COVERAGE_THRESHOLD_PCT,
    }


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                if isinstance(item, dict):
                    rows.append(item)
    except OSError:
        return []
    return rows


def vendor_products_path(out_root: str, company_id: str, vendor_name: str) -> Path:
    from .catalog_storage import active_company_dir
    cid = str(company_id or "").strip().lower()
    return active_company_dir(out_root, cid) / str(vendor_name) / "products.jsonl"


def measure_vendor(out_root: str, company_id: str, vendor_name: str) -> Dict[str, Any]:
    path = vendor_products_path(out_root, company_id, vendor_name)
    rows = load_jsonl(path)
    stats = measure_rows(rows)
    stats["vendor"] = vendor_name
    stats["malformed_lines"] = 0
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.strip():
                    try:
                        value = json.loads(line)
                        if not isinstance(value, dict):
                            stats["malformed_lines"] += 1
                    except ValueError:
                        stats["malformed_lines"] += 1
    if stats["malformed_lines"]:
        stats["needs_heal"] = True
    report_path = path.with_name("report.json")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        for key in ("pages_crawled", "elapsed_sec", "stop_reason", "resumed", "stopped"):
            if key in report:
                stats[key] = report[key]
        elapsed = float(report.get("elapsed_sec") or 0)
        stats["products_per_minute"] = round(stats["unique_products"] * 60 / elapsed, 2) if elapsed > 0 else None
    except (OSError, ValueError, TypeError):
        pass
    return stats


def measure_company(
    company_id: str,
    *,
    out_root: str,
    vendor_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    cid = str(company_id or "").strip().lower()
    from .catalog_storage import active_company_dir
    root = active_company_dir(out_root, cid)
    names = list(vendor_names or [])
    if not names and root.exists():
        names = [p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")]

    indexes: List[Dict[str, Any]] = []
    all_rows: List[Dict[str, Any]] = []
    for name in names:
        stats = measure_vendor(str(out_root), cid, name)
        indexes.append(stats)
        all_rows.extend(load_jsonl(vendor_products_path(str(out_root), cid, name)))

    rolled = measure_rows(all_rows)
    rolled["company_id"] = cid
    rolled["indexes"] = indexes
    weak = [item["vendor"] for item in indexes if item.get("needs_heal")]
    rolled["weak_vendors"] = weak
    rolled["needs_heal"] = bool(weak) or bool(rolled.get("needs_heal"))
    return rolled


def dedupe_products(rows: List[Dict[str, Any]], *, company_id: str = "") -> List[Dict[str, Any]]:
    """Keep one row per real catalog number (company-scoped); URL/doc_id when no מק״ט."""
    cid = str(company_id or "").strip().lower()
    best: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for row in rows:
        if not is_ingestible_product(row):
            continue
        item = dict(row)
        if cid:
            item["company_id"] = cid
        scope = cid or str(item.get("company_id") or "").strip().lower()
        cat = catalog_number_of(item)
        if cat:
            key = f"cat:{scope}:{cat.lower()}"
        else:
            ident = str(item.get("doc_id") or item.get("url") or "").strip().lower()
            if not ident:
                continue
            key = f"url:{scope}:{ident}"
        previous = best.get(key)
        if previous is None:
            best[key] = item
            order.append(key)
            continue
        if product_keep_score(item) > product_keep_score(previous):
            best[key] = item
    return [best[key] for key in order]


def filter_ingestible(rows: List[Dict[str, Any]], *, company_id: str = "") -> List[Dict[str, Any]]:
    return dedupe_products(rows, company_id=company_id)
