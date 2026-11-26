"""Per-company crawl indexes. Isolated from the global vendors.json template catalog."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from ..core.config import settings
from .configuration_history import tracked
from pipeline.source_auth import public_source

logger = logging.getLogger("holycow.index_service")


def _normalize_id(value: str) -> str:
    return str(value or "").strip().lower()


def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.replace("\n", ",").split(",") if part.strip()]
    return []


def _bounded(kind, value: Any, low, high):
    try:
        number = kind(value or 0)
    except (TypeError, ValueError):
        number = kind(0)
    return max(low, min(high, number))


def _recipe_signature(row: Dict[str, Any]) -> str:
    from pipeline.crawler.collection import normalize
    payload = {
        'crawl_content_types': normalize(row.get('crawl_content_types')),
        'auth_config': row.get('auth_config'),
        'access_header': row.get('access_header'),
        'local_browser_enabled': bool(row.get('local_browser_enabled')),
        "start_urls": row.get("start_urls") or [],
        "custom_selectors": row.get("custom_selectors") or {},
        "product_keywords": row.get("product_keywords") or [],
        "use_playwright": bool(row.get("use_playwright")),
        "recipe": row.get("recipe"),
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)


class IndexService:
    def __init__(self, indexes_dir: str = "") -> None:
        self.indexes_dir = Path(indexes_dir or str(settings.COMPANY_INDEXES_DIR))
        self._lock = threading.Lock()
        self._migrated = False

    def indexes_file(self, company_id: str) -> Path:
        cid = _normalize_id(company_id)
        self.indexes_dir.mkdir(parents=True, exist_ok=True)
        return self.indexes_dir / f"{cid}.json"

    def _blank_index(self, name: str) -> Dict[str, Any]:
        return {
            "name": str(name or "").strip(),
            "start_urls": [],
            "allowed_hosts": [],
            "use_playwright": False,
            "max_pages": 1200,
            "max_depth": 4,
            "enabled": True,
            "media_enabled": False,
            "recipe": None,
            "custom_selectors": {},
            "product_keywords": [],
            "last_run_at": None,
            "last_run_status": "idle",
            "product_count": 0,
            "catalog_coverage_pct": 0.0,
            "catalog_missing": 0,
            "needs_recrawl": False,
            "kind": "catalog",
            "scope": "section",
            "include_url_patterns": [],
            "exclude_url_patterns": [],
            "min_words": 25,
            "page_count": 0,
            "word_count": 0,
            "polite_mode": False,
            "request_delay_sec": 0.0,
            "max_requests_per_minute": 0,
            "respect_robots": False,
        }

    def normalize_index(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        item = self._blank_index(str(raw.get("name") or ""))
        item["start_urls"] = _as_list(raw.get("start_urls"))
        item["allowed_hosts"] = _as_list(raw.get("allowed_hosts"))
        if not item["allowed_hosts"]:
            hosts: List[str] = []
            for url in item["start_urls"]:
                host = urlparse(url).hostname or ""
                if host and host not in hosts:
                    hosts.append(host)
            item["allowed_hosts"] = hosts
        # A content source keeps pages as Markdown instead of extracting products.
        # Everything else about the record -- scheduling, run stats, backup inclusion,
        # configuration history -- is deliberately shared with catalog indexes.
        item["kind"] = "content" if str(raw.get("kind") or "").strip().lower() == "content" else "catalog"
        scope = str(raw.get("scope") or "").strip().lower()
        item["scope"] = scope if scope in {"single", "list", "section", "site"} else "section"
        item["include_url_patterns"] = _as_list(raw.get("include_url_patterns"))
        item["exclude_url_patterns"] = _as_list(raw.get("exclude_url_patterns"))
        item["min_words"] = max(0, int(raw.get("min_words") or 25))
        item["use_playwright"] = bool(raw.get("use_playwright", False))
        item['local_browser_enabled'] = bool(raw.get('local_browser_enabled', False))
        # A catalog crawl is narrowed by product keywords; a content crawl is not, so
        # it starts with a much lower ceiling than the catalog default.
        default_pages = 200 if item["kind"] == "content" else 1200
        item["max_pages"] = int(raw.get("max_pages") or default_pages)
        item["max_depth"] = int(raw.get("max_depth") or 4)
        item["enabled"] = bool(raw.get("enabled", True)) if "enabled" in raw else True
        item['media_enabled'] = bool(raw.get('media_enabled', False))
        from pipeline.crawler.collection import normalize
        item['crawl_content_types'] = normalize(raw.get('crawl_content_types'))
        item["recipe"] = raw.get("recipe")
        item["custom_selectors"] = raw.get("custom_selectors") if isinstance(raw.get("custom_selectors"), dict) else {}
        item["product_keywords"] = _as_list(raw.get("product_keywords"))
        item["last_run_at"] = raw.get("last_run_at")
        item["last_run_status"] = str(raw.get("last_run_status") or "idle")
        item["product_count"] = int(raw.get("product_count") or 0)
        try:
            item["catalog_coverage_pct"] = float(raw.get("catalog_coverage_pct") or 0)
        except (TypeError, ValueError):
            item["catalog_coverage_pct"] = 0.0
        try:
            item["catalog_missing"] = int(raw.get("catalog_missing") or 0)
        except (TypeError, ValueError):
            item["catalog_missing"] = 0
        item["needs_recrawl"] = bool(raw.get("needs_recrawl", False))
        item["page_count"] = max(0, int(raw.get("page_count") or 0))
        item["word_count"] = max(0, int(raw.get("word_count") or 0))
        # Polite mode: how fast this site may be crawled (see pipeline/crawler/politeness.py).
        item["polite_mode"] = bool(raw.get("polite_mode", False))
        item["request_delay_sec"] = _bounded(float, raw.get("request_delay_sec"), 0.0, 120.0)
        item["max_requests_per_minute"] = _bounded(int, raw.get("max_requests_per_minute"), 0, 600)
        item["respect_robots"] = bool(raw.get("respect_robots", False))
        for extra in ("domain_type", "auth_config", "access_header"):
            if raw.get(extra) is not None:
                item[extra] = raw[extra]
        # What the operator said a crawl missed, and what calibration did about it.
        # Kept on the index so history, backups and every later calibration see it.
        notes = raw.get("calibration_notes")
        if isinstance(notes, list):
            kept = [dict(note) for note in notes if isinstance(note, dict) and str(note.get("text") or "").strip()]
            if kept:
                item["calibration_notes"] = kept[-50:]
        return item

    def get_indexes(self, company_id: str) -> List[Dict[str, Any]]:
        cid = _normalize_id(company_id)
        if not cid:
            return []
        path = self.indexes_file(cid)
        with self._lock:
            if not path.exists():
                return []
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    payload = json.load(handle)
            except Exception as exc:
                logger.error("Failed reading indexes for %s: %s", cid, exc)
                return []
        rows = payload.get("indexes") if isinstance(payload, dict) else payload
        if rows is None and isinstance(payload, dict):
            rows = payload.get("vendors") or []
        if not isinstance(rows, list):
            return []
        return [self.normalize_index(row) for row in rows if isinstance(row, dict) and row.get("name")]

    def _enabled_kinds(self, company_id: str) -> List[str]:
        from .company_service import company_service
        return company_service.company_data_types(company_id)

    @tracked('indexes')
    def save_indexes(self, company_id: str, records: List[Dict[str, Any]], *, sync_company: bool = True) -> List[Dict[str, Any]]:
        cid = _normalize_id(company_id)
        if not cid:
            raise ValueError("company_id is required")
        try:
            from .automation_service import automation_service
            automation_service.invalidate_status()
        except Exception:
            pass
        previous = {row["name"].lower(): row for row in self.get_indexes(cid)}
        explicit_recrawl = {
            str(row.get("name") or "").strip().lower(): bool(row.get("needs_recrawl"))
            for row in records
            if isinstance(row, dict) and "needs_recrawl" in row and str(row.get("name") or "").strip()
        }
        from pipeline.source_auth import auth_enabled, normalize_access_header, normalize_auth
        prepared = []
        for raw in records:
            if not isinstance(raw, dict):
                continue
            raw = dict(raw)
            if 'local_browser_enabled' not in raw:
                raw['local_browser_enabled'] = bool(previous.get(str(raw.get('name') or '').strip().lower(), {}).get('local_browser_enabled'))
            # A blank value keeps the saved one, as a blank password does.
            old_access = previous.get(str(raw.get('name') or '').strip().lower(), {}).get('access_header')
            raw['access_header'] = normalize_access_header(raw.get('access_header'), _as_list(raw.get('start_urls')), old_access)
            if auth_enabled(raw.get('auth_config')):
                old_auth = previous.get(str(raw.get('name') or '').strip().lower(), {}).get('auth_config')
                raw['auth_config'] = normalize_auth(raw['auth_config'], _as_list(raw.get('start_urls')), old_auth, allow_incomplete=True)
                raw['use_playwright'] = True
                from .company_service import company_service
                if not company_service.get_company_features(cid).get('auth_crawling_enabled', True):
                    raise ValueError('התחברות למקורות אינה פעילה בחברה זו')
            prepared.append(raw)
        normalized = [self.normalize_index(row) for row in prepared]
        if any(row.get('media_enabled') and not previous.get(row['name'].lower(), {}).get('media_enabled') for row in normalized):
            from .media_service import config as media_config
            if not media_config(cid).get('verified'):
                raise ValueError('יש לבדוק את חיבור המדיה לפני ההפעלה')
        enabled_kinds = self._enabled_kinds(cid)
        for row in normalized:
            # Refuse only what is being added. An index of a kind the company has since
            # switched off is kept, so switching the kind back on restores it as it was.
            if row["name"] and row["name"].lower() not in previous and row["kind"] not in enabled_kinds:
                label = "content sources" if row["kind"] == "content" else "catalog indexes"
                raise ValueError(f"This company does not use {label}. Enable that data type in the company settings first.")
        seen = set()
        unique: List[Dict[str, Any]] = []
        for row in normalized:
            key = row["name"].lower()
            if not key or key in seen:
                continue
            seen.add(key)
            unique.append(row)

        for row in unique:
            old = previous.get(row["name"].lower())
            key = row["name"].lower()
            if old and _recipe_signature(old) != _recipe_signature(row):
                row["needs_recrawl"] = True
            elif key in explicit_recrawl:
                row["needs_recrawl"] = explicit_recrawl[key]
            else:
                row["needs_recrawl"] = bool((old or {}).get("needs_recrawl"))

        crawler_vendors = []
        for row in unique:
            if not row.get("enabled", True) or row.get("kind", "catalog") not in enabled_kinds:
                continue
            vendor_row = {
                "name": row["name"],
                "start_urls": row.get("start_urls") or [],
                "allowed_hosts": row.get("allowed_hosts") or [],
                "use_playwright": bool(row.get("use_playwright")),
                'local_browser_enabled': bool(row.get('local_browser_enabled')),
                "max_pages": int(row.get("max_pages") or 1200),
                "max_depth": int(row.get("max_depth") or 4),
                "custom_selectors": row.get("custom_selectors") or {},
                "product_keywords": row.get("product_keywords") or [],
                "crawl_content_types": row.get('crawl_content_types'),
            }
            if row.get('auth_config'):
                vendor_row['auth_config'] = row['auth_config']
            if row.get('access_header'):
                vendor_row['access_header'] = row['access_header']
            if row.get("polite_mode") or row.get("respect_robots") or row.get("request_delay_sec") or row.get("max_requests_per_minute"):
                vendor_row.update({key: row.get(key) for key in ("polite_mode", "request_delay_sec", "max_requests_per_minute", "respect_robots")})
            # This mirror is what the crawler process actually reads. Omitting the
            # content settings here made a content source crawl silently as a
            # catalog: no pages kept, no sitemap discovery, and every page rendered
            # in a browser it did not need.
            if row.get("kind") == "content":
                vendor_row.update({
                    "kind": "content",
                    "scope": row.get("scope") or "section",
                    "include_url_patterns": row.get("include_url_patterns") or [],
                    "exclude_url_patterns": row.get("exclude_url_patterns") or [],
                    "min_words": int(row.get("min_words") or 25),
                })
            crawler_vendors.append(vendor_row)

        path = self.indexes_file(cid)
        payload = {
            "company_id": cid,
            "indexes": unique,
            "vendors": crawler_vendors,
            "updated_at": int(time.time()),
        }
        with self._lock:
            os.makedirs(path.parent, exist_ok=True)
            from .catalog_storage import atomic_json
            atomic_json(path, payload)

        if sync_company:
            try:
                from .company_service import company_service
                company_service.set_company_vendors(cid, [row["name"] for row in unique])
            except Exception as exc:
                logger.warning("Could not sync company vendor names for %s: %s", cid, exc)
        return unique

    def upsert_index(self, company_id: str, record: Dict[str, Any]) -> List[Dict[str, Any]]:
        current = self.get_indexes(company_id)
        incoming = self.normalize_index(record)
        if not incoming["name"]:
            raise ValueError("index name is required")
        replaced = False
        next_rows: List[Dict[str, Any]] = []
        for row in current:
            if row["name"].lower() == incoming["name"].lower():
                merged = {**row, **incoming}
                next_rows.append(self.normalize_index(merged))
                replaced = True
            else:
                next_rows.append(row)
        if not replaced:
            next_rows.append(incoming)
        return self.save_indexes(company_id, next_rows)

    def get_templates(self) -> List[Dict[str, Any]]:
        from pipeline.config import load_vendor_definitions
        try:
            rows = load_vendor_definitions(str(settings.VENDORS_FILE))
        except Exception as exc:
            logger.warning("Failed loading index templates: %s", exc)
            return []
        return [self.normalize_index(row) for row in rows if isinstance(row, dict)]

    def migrate_from_global(self, companies: Optional[List[Dict[str, Any]]] = None) -> int:
        """Copy matching global vendor templates into each company indexes file if missing."""
        if companies is None:
            from .company_service import company_service
            companies = company_service.list_companies()
        templates = {row["name"].lower(): row for row in self.get_templates()}
        created = 0
        for company in companies or []:
            cid = _normalize_id(company.get("company_id") or "")
            if not cid:
                continue
            path = self.indexes_file(cid)
            if path.exists():
                continue
            names = company.get("vendors") or []
            indexes: List[Dict[str, Any]] = []
            for name in names:
                key = str(name or "").strip().lower()
                if not key:
                    continue
                src = templates.get(key)
                indexes.append(self.normalize_index(src if src else {"name": name}))
            self.save_indexes(cid, indexes, sync_company=False)
            created += 1
        self._migrated = True
        return created

    def enabled_names(self, company_id: str) -> List[str]:
        return [row["name"] for row in self.get_indexes(company_id) if row.get("enabled", True)]

    def names_needing_recrawl(self, company_id: str) -> List[str]:
        return [
            row["name"]
            for row in self.get_indexes(company_id)
            if row.get("enabled", True) and row.get("needs_recrawl")
        ]

    def health(self, company_id: str) -> Dict[str, Any]:
        rows = self.get_indexes(company_id)
        healthy = [row for row in rows if str(row.get("last_run_status") or "idle") in {"idle", "success", "completed_success", "triggered_running", "mcp_ready", "healed"}]
        failed = [row for row in rows if "fail" in str(row.get("last_run_status") or "").lower()]
        enabled = [row for row in rows if row.get("enabled", True)]
        coverages = [float(row.get("catalog_coverage_pct") or 0) for row in enabled]
        avg_coverage = round(sum(coverages) / len(coverages), 2) if coverages else 0.0
        return {
            "total": len(rows),
            "enabled": len(enabled),
            "healthy": len(healthy),
            "failed": len(failed),
            "catalog_coverage_pct": avg_coverage,
            "indexes": [public_source(row) for row in rows],
        }

    def mark_run(self, company_id: str, *, status: str, names: Optional[List[str]] = None) -> None:
        now = int(time.time())
        rows = self.get_indexes(company_id)
        wanted = {str(n).lower() for n in (names or [])}
        for row in rows:
            if wanted and row["name"].lower() not in wanted:
                continue
            row["last_run_at"] = now
            row["last_run_status"] = status
        if rows:
            self.save_indexes(company_id, rows, sync_company=False)

    def record_run_stats(
        self,
        company_id: str,
        stats_by_name: Dict[str, Dict[str, Any]],
        *,
        default_status: str,
    ) -> None:
        now = int(time.time())
        rows = self.get_indexes(company_id)
        wanted = {str(name).lower(): payload for name, payload in (stats_by_name or {}).items()}
        for row in rows:
            extra = wanted.get(row["name"].lower())
            if extra is None:
                continue
            row["last_run_at"] = now
            row["last_run_status"] = str(extra.get("status") or default_status)
            if extra.get("product_count") is not None:
                row["product_count"] = int(extra.get("product_count") or 0)
            if extra.get("catalog_coverage_pct") is not None:
                row["catalog_coverage_pct"] = float(extra.get("catalog_coverage_pct") or 0)
            if extra.get("catalog_missing") is not None:
                row["catalog_missing"] = int(extra.get("catalog_missing") or 0)
            if extra.get("page_count") is not None:
                row["page_count"] = int(extra.get("page_count") or 0)
            if extra.get("word_count") is not None:
                row["word_count"] = int(extra.get("word_count") or 0)
            row["needs_recrawl"] = False
        if rows:
            self.save_indexes(company_id, rows, sync_company=False)

    def apply_heal_diagnosis(self, company_id: str, vendor_name: str, diagnosis: Dict[str, Any]) -> List[Dict[str, Any]]:
        diag = diagnosis or {}
        rows = self.get_indexes(company_id)
        target = str(vendor_name or "").strip().lower()
        for row in rows:
            if row["name"].lower() != target:
                continue
            urls = diag.get("recommended_start_urls")
            if isinstance(urls, list) and urls:
                row["start_urls"] = [str(item).strip() for item in urls if str(item).strip()]
            if diag.get("use_playwright") is not None:
                row["use_playwright"] = bool(diag.get("use_playwright"))
            keywords = diag.get("product_keywords")
            if isinstance(keywords, list) and keywords:
                row["product_keywords"] = [str(item).strip() for item in keywords if str(item).strip()]
            selectors = diag.get("custom_selectors")
            if isinstance(selectors, dict) and selectors:
                row["custom_selectors"] = selectors
            row["last_run_status"] = "healed"
        return self.save_indexes(company_id, rows, sync_company=False)


index_service = IndexService()
