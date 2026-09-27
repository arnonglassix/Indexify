"""What an operator removed from, or corrected in, a company's searchable data.

A crawl rewrites its output on every run, so a page deleted from that output would
simply come back, and an edited price would be overwritten. The operator's decisions
are kept here instead, per company, and applied every time the company is ingested:
a removed page or product stays out of search however often the site is crawled, and
an edit stays in force until it is reverted.

    STATE_ROOT/curation/<company>.json
      {"page":    {<page url>:    {removed, fields, label, vendor, updated_at}},
       "product": {<product key>: {removed, fields, label, vendor, updated_at}}}
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from ..core.config import settings
from .catalog_storage import _company_id, atomic_json

KINDS = ("page", "product")
EDITABLE = {
    "page": ("title", "markdown"),
    "product": ("product_name", "sku", "catalog_number", "price", "price_currency", "availability",
                "description", "category", "brand", "url", "image_url"),
}

_lock = threading.Lock()


class CurationError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def page_key(row: Dict[str, Any]) -> str:
    return str(row.get("url") or "").strip()


def product_key(row: Dict[str, Any]) -> str:
    """The identity a stored product keeps between crawls (see search_service._pg_doc_id)."""
    return str(row.get("doc_id") or row.get("url") or row.get("sku") or "").strip()


def _entry(store: Dict[str, Dict[str, Any]], kind: str, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The decision recorded for a row. A product may have been marked from a screen that
    knew it by another of its identities (search results carry its address, the crawl
    its own id), so each identity it has is tried."""
    entries = store.get(kind, {})
    if kind == "page":
        return entries.get(page_key(row))
    for candidate in (row.get("doc_id"), row.get("url"), row.get("sku")):
        entry = entries.get(str(candidate or "").strip())
        if entry:
            return entry
    return None


def _path(company_id: str) -> Path:
    try:
        return Path(settings.STATE_ROOT) / "curation" / f"{_company_id(company_id)}.json"
    except ValueError as exc:
        raise CurationError("חברה לא תקינה") from exc


def load(company_id: str) -> Dict[str, Dict[str, Dict[str, Any]]]:
    path = _path(company_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {kind: dict(data.get(kind) or {}) for kind in KINDS}


def _clean_fields(kind: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    unknown = sorted(set(fields) - set(EDITABLE[kind]))
    if unknown:
        raise CurationError("שדות שאי אפשר לערוך: " + ", ".join(unknown))
    clean: Dict[str, Any] = {}
    for name, value in fields.items():
        if name == "price":
            if value in (None, ""):
                clean[name] = None
                continue
            try:
                clean[name] = float(str(value).replace(",", ""))
            except ValueError as exc:
                raise CurationError("המחיר חייב להיות מספר") from exc
        else:
            clean[name] = str(value if value is not None else "").strip()
    if kind == "page" and "markdown" in clean and not clean["markdown"]:
        raise CurationError("הטקסט של הדף לא יכול להיות ריק. כדי להוציא דף מהחיפוש, הסירו אותו.")
    if kind == "product" and "product_name" in clean and not clean["product_name"]:
        raise CurationError("שם המוצר לא יכול להיות ריק")
    return clean


def apply_action(company_id: str, kind: str, key: str, action: str, *, fields: Optional[Dict[str, Any]] = None,
                 label: str = "", vendor: str = "") -> Optional[Dict[str, Any]]:
    """Records one decision and returns the item's entry, or None when nothing is left
    to remember about it (restored and never edited, or reverted and never removed)."""
    if kind not in KINDS:
        raise CurationError("סוג פריט לא מוכר")
    key = str(key or "").strip()
    if not key:
        raise CurationError("חסר מזהה לפריט")
    if action not in {"remove", "restore", "edit", "revert"}:
        raise CurationError("פעולה לא מוכרת")
    clean = _clean_fields(kind, fields or {}) if action == "edit" else {}
    if action == "edit" and not clean:
        raise CurationError("לא נשלחו שדות לעריכה")
    with _lock:
        data = load(company_id)
        entry = dict(data[kind].get(key) or {"removed": False, "fields": {}})
        if action == "remove":
            entry["removed"] = True
        elif action == "restore":
            entry["removed"] = False
        elif action == "edit":
            entry["fields"] = {**(entry.get("fields") or {}), **clean}
        else:
            entry["fields"] = {}
        entry.update(label=label or entry.get("label") or "", vendor=vendor or entry.get("vendor") or "",
                     updated_at=int(time.time()))
        if not entry["removed"] and not entry.get("fields"):
            data[kind].pop(key, None)
            result = None
        else:
            data[kind][key] = entry
            result = entry
        atomic_json(_path(company_id), data)
    return result


class CurationHistory:
    """This store as configuration history sees it: every decision is a revision with
    a before and after, and a revision can be restored."""

    def snapshot(self, company_id: str) -> Dict[str, Dict[str, Any]]:
        return load(company_id)

    def record_action(self, company_id: str, kind: str, key: str, action: str, **options: Any) -> Optional[Dict[str, Any]]:
        return apply_action(company_id, kind, key, action, **options)

    def replace(self, company_id: str, data: Dict[str, Any]) -> None:
        """Puts back a whole earlier state of the store, then refreshes search."""
        clean = {kind: {str(key): dict(entry) for key, entry in (data.get(kind) or {}).items() if isinstance(entry, dict)}
                 for kind in KINDS}
        with _lock:
            atomic_json(_path(company_id), clean)
        from .company_publish import publish_company
        publish_company(company_id)


def _wire_history() -> None:
    from .configuration_history import tracked

    CurationHistory.record_action = tracked("curation")(CurationHistory.record_action)
    CurationHistory.replace = tracked("curation")(CurationHistory.replace)


_wire_history()
curation_history = CurationHistory()


def _edited(kind: str, row: Dict[str, Any], entry: Dict[str, Any]) -> Dict[str, Any]:
    fields = entry.get("fields") or {}
    if not fields:
        return row
    edited = {**row, **fields}
    if kind == "page" and "markdown" in fields:
        edited["word_count"] = len(str(fields["markdown"]).split())
        # A new hash makes the ingest write the page and embed its new text.
        edited["content_hash"] = hashlib.sha256(str(fields["markdown"]).encode("utf-8")).hexdigest()
    return edited


def curate(store: Optional[Dict[str, Dict[str, Any]]], kind: str, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The row as search should hold it: None when removed, edited when corrected."""
    if not store:
        return row
    entry = _entry(store, kind, row)
    if not entry:
        return row
    if entry.get("removed"):
        return None
    return _edited(kind, row, entry)


def page_curator(store: Optional[Dict[str, Dict[str, Any]]]) -> Optional[Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]]:
    if not store or not store.get("page"):
        return None
    return lambda page: curate(store, "page", page)


def curate_products(store: Optional[Dict[str, Dict[str, Any]]], rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [row for row in (curate(store, "product", row) for row in rows) if row is not None]


def curate_all_products(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """For a catalog spanning companies: each row judged by its own company's decisions."""
    stores: Dict[str, Optional[Dict[str, Dict[str, Any]]]] = {}
    kept = []
    for row in rows:
        cid = str(row.get("company_id") or "").strip().lower()
        if cid not in stores:
            try:
                stores[cid] = load(cid) if cid else None
            except CurationError:
                stores[cid] = None
        curated = curate(stores[cid], "product", row)
        if curated is not None:
            kept.append(curated)
    return kept


def annotate(store: Optional[Dict[str, Dict[str, Any]]], kind: str, row: Dict[str, Any]) -> Dict[str, Any]:
    """For the portal's tables: every row stays visible, edits shown, and a mark saying
    whether it was removed from search or edited."""
    if not store:
        return row
    entry = _entry(store, kind, row)
    if not entry:
        return row
    shown = dict(_edited(kind, row, entry))
    shown["curation"] = {
        "state": "removed" if entry.get("removed") else "edited",
        "edited_fields": sorted((entry.get("fields") or {}).keys()),
        "updated_at": entry.get("updated_at"),
    }
    return shown
