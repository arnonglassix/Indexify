"""Catalog quality gate: real catalog numbers, listing skip, and SKU dedupe.

Coverage uses the number printed in the vendor index — never Shopify IDs,
GTIN, Dirxion book codes, or generated hashes.
"""

from __future__ import annotations

import copy
import json
import os
import threading
from collections import OrderedDict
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


# Catalog files are rewritten only by a crawl or an ingest, but the portal's
# /automation endpoint reads them every few seconds, so parsing is cached against
# the file's identity (mtime + size). Bounded so a large tenant cannot grow it
# without limit. Single backend process, per the deployment notes in AGENTS.md.
_READ_CACHE_MAX = 32
_read_cache: "OrderedDict[str, Tuple[Tuple[int, int], List[Dict[str, Any]], int]]" = OrderedDict()
_read_cache_lock = threading.Lock()


def read_catalog(path: Path) -> Tuple[List[Dict[str, Any]], int]:
    """Parses a products.jsonl once, returning its dict rows and its malformed-line
    count. A malformed line is one that is non-blank and either fails to parse or
    does not hold a JSON object."""
    try:
        stat = path.stat()
    except OSError:
        return [], 0
    stamp = (stat.st_mtime_ns, stat.st_size)
    key = str(path)

    with _read_cache_lock:
        cached = _read_cache.get(key)
        if cached is not None and cached[0] == stamp:
            _read_cache.move_to_end(key)
            return cached[1], cached[2]

    rows: List[Dict[str, Any]] = []
    malformed = 0
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    malformed += 1
                    continue
                if isinstance(item, dict):
                    rows.append(item)
                else:
                    malformed += 1
    except OSError:
        return [], 0

    with _read_cache_lock:
        _read_cache[key] = (stamp, rows, malformed)
        _read_cache.move_to_end(key)
        while len(_read_cache) > _READ_CACHE_MAX:
            _read_cache.popitem(last=False)
    return rows, malformed


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return read_catalog(path)[0]


def _stamp(path: Path) -> Optional[Tuple[int, int]]:
    """Identity of a file for cache validation; None when it does not exist."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


# Rolled-up per-company quality, keyed on the identity of every file it was built
# from, so a crawl or an ingest invalidates it immediately.
_MEASURE_CACHE_MAX = 16
_measure_cache: "OrderedDict[str, Tuple[Any, Dict[str, Any]]]" = OrderedDict()
_measure_cache_lock = threading.Lock()


def vendor_products_path(out_root: str, company_id: str, vendor_name: str) -> Path:
    from .catalog_storage import active_company_dir
    cid = str(company_id or "").strip().lower()
    return active_company_dir(out_root, cid) / str(vendor_name) / "products.jsonl"


def _measure_vendor(
    out_root: str,
    company_id: str,
    vendor_name: str,
    path: Optional[Path] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Returns the vendor's stats alongside the rows they were derived from, so a
    caller rolling several vendors up does not have to re-read the same file.
    `path` lets a caller that already resolved the active catalog directory skip
    resolving it again, which costs a manifest read per lookup."""
    if path is None:
        path = vendor_products_path(out_root, company_id, vendor_name)
    rows, malformed = read_catalog(path)
    stats = measure_rows(rows)
    presentations = load_jsonl(path.with_name('presentations.jsonl')) if path.with_name('presentations.jsonl').exists() else []
    if not rows and presentations:
        stats.update(needs_heal=False, presentation_sources=len(presentations))
    stats["vendor"] = vendor_name
    stats["malformed_lines"] = malformed
    if malformed:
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
    return stats, rows


def measure_vendor(out_root: str, company_id: str, vendor_name: str) -> Dict[str, Any]:
    return _measure_vendor(out_root, company_id, vendor_name)[0]


def measure_content_source(vendor_name: str, pages_path: Path) -> Dict[str, Any]:
    """Quality of a content source: how much text was captured, not part coverage.
    Empty is the only failure mode, since a source that stored nothing is broken."""
    pages, malformed = read_catalog(pages_path)
    words = sum(int(page.get("word_count") or 0) for page in pages)
    return {
        "vendor": vendor_name,
        "kind": "content",
        "pages_total": len(pages),
        "page_words": words,
        "page_words_median": sorted(int(p.get("word_count") or 0) for p in pages)[len(pages) // 2] if pages else 0,
        "images_total": sum(len(page.get("images") or []) for page in pages),
        "tables_total": sum(int(page.get("tables") or 0) for page in pages),
        "malformed_lines": malformed,
        "needs_heal": len(pages) == 0,
        # Catalog fields are reported as zero so existing consumers keep their shape,
        # but weak_vendors is driven by needs_heal above, not by coverage.
        "products_total": 0,
        "unique_products": 0,
        "catalog_coverage_pct": 0.0,
        "catalog_missing": 0,
    }


def _published_dir(company_id: str) -> Optional[Path]:
    from ..core.config import settings
    from .catalog_storage import active_company_dir

    try:
        return active_company_dir(settings.OUT_ROOT, company_id)
    except ValueError:
        return None


def _not_crawled(name: str) -> Dict[str, Any]:
    """An enabled source with no output anywhere yet, in the shape of a measured one."""
    return {
        "vendor": name, "kind": "not_crawled", "never_crawled": True, "needs_heal": False,
        "products_total": 0, "unique_products": 0, "catalog_coverage_pct": 0.0, "catalog_missing": 0,
        "pages_total": 0, "page_words": 0,
    }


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

    # The measurement is a pure function of the vendor files, but scoring every row
    # is regex-heavy and the portal asks for it every few seconds. Fingerprint the
    # inputs first; a few stat() calls are far cheaper than re-scoring the catalog.
    product_paths = {name: root / name / "products.jsonl" for name in names}
    page_paths = {name: root / name / "pages.jsonl" for name in names}
    fingerprint = (cid, str(out_root), tuple(names), tuple(
        (_stamp(product_paths[name]), _stamp(product_paths[name].with_name("report.json")),
         _stamp(page_paths[name]), _stamp(product_paths[name].with_name('presentations.jsonl')))
        for name in names))
    with _measure_cache_lock:
        cached = _measure_cache.get(cid)
        if cached is not None and cached[0] == fingerprint:
            _measure_cache.move_to_end(cid)
            return copy.deepcopy(cached[1])

    indexes: List[Dict[str, Any]] = []
    all_rows: List[Dict[str, Any]] = []
    published: List[Optional[Path]] = []
    for name in names:
        if not (root / name).exists():
            if not published:
                published.append(_published_dir(cid))
            if published[0] is None or not (published[0] / name).exists():
                # Enabled but never crawled, here or in the published catalog: nothing
                # was lost, so it must not block publishing what other sources did
                # collect. A source that had data and came back empty still does.
                indexes.append(_not_crawled(name))
                continue
        # A source that produced pages rather than products is a content source. It
        # has no part numbers, so catalog coverage is meaningless for it: measured as
        # a catalog it would read 0% and be flagged for healing, which would also
        # block the company's ingest.
        if not product_paths[name].exists() and page_paths[name].exists():
            indexes.append(measure_content_source(name, page_paths[name]))
            continue
        stats, rows = _measure_vendor(str(out_root), cid, name, product_paths[name])
        indexes.append(stats)
        all_rows.extend(rows)

    rolled = measure_rows(all_rows)
    rolled["company_id"] = cid
    rolled["indexes"] = indexes
    weak = [item["vendor"] for item in indexes if item.get("needs_heal")]
    rolled["weak_vendors"] = weak
    catalog_indexes = [item for item in indexes if item.get("kind") not in {"content", "not_crawled"}]
    if not catalog_indexes or (not all_rows and all(item.get('presentation_sources') for item in catalog_indexes)):
        # Content-only company: there is no catalog to judge, so the catalog gate
        # must not reject it.
        rolled["needs_heal"] = bool(weak)
    else:
        rolled["needs_heal"] = bool(weak) or bool(rolled.get("needs_heal"))
    rolled["pages_total"] = sum(int(item.get("pages_total") or 0) for item in indexes)
    rolled["page_words"] = sum(int(item.get("page_words") or 0) for item in indexes)

    with _measure_cache_lock:
        _measure_cache[cid] = (fingerprint, copy.deepcopy(rolled))
        _measure_cache.move_to_end(cid)
        while len(_measure_cache) > _MEASURE_CACHE_MAX:
            _measure_cache.popitem(last=False)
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
