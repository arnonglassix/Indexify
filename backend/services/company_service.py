"""Company management service with persistent file + Mongo fallback."""

import json
import logging
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


from ..core.config import settings
from ..schemas.company import CompanyUpsertRequest
from .configuration_history import tracked

logger = logging.getLogger("gamida.backend.company_service")

DATA_TYPES: Tuple[str, ...] = ("catalog", "content")


def normalize_data_types(value: Any) -> List[str]:
    """Which kinds of data a company keeps: its product catalog, content pages, or both.

    Unset or empty means both, so companies created before the choice existed keep
    everything they had, and no company can be left with nothing to search.
    """
    items = value if isinstance(value, (list, tuple, set)) else [value]
    wanted = {str(item or "").strip().lower() for item in items}
    return [kind for kind in DATA_TYPES if kind in wanted] or list(DATA_TYPES)


def doc_types_for(data_types: Any) -> List[str]:
    """The search doc_type values that belong to a company's data types."""
    return ["product" if kind == "catalog" else "page" for kind in normalize_data_types(data_types)]


class CompanyService:
    def __init__(self, file_path: str = "") -> None:
        self.file_path = file_path or str(settings.COMPANIES_FILE)
        self._lock = threading.Lock()
        self._companies: Dict[str, Dict[str, Any]] = {}
        self.load()

    def _normalize_id(self, company_id: str) -> str:
        return str(company_id or "").strip().lower()

    def load(self) -> None:
        with self._lock:
            self._companies.clear()
            if os.path.exists(self.file_path):
                try:
                    with open(self.file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if isinstance(data, list):
                            for item in data:
                                cid = self._normalize_id(item.get("company_id"))
                                if cid:
                                    self._companies[cid] = item
                        elif isinstance(data, dict):
                            for k, v in data.items():
                                cid = self._normalize_id(k)
                                if cid and isinstance(v, dict):
                                    v["company_id"] = cid
                                    self._companies[cid] = v
                except Exception as exc:
                    logger.error("Failed to load companies file: %s", exc)

    def save(self) -> None:
        with self._lock:
            os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
            from pathlib import Path
            from .catalog_storage import atomic_json
            atomic_json(Path(self.file_path), list(self._companies.values()))

    def list_companies(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self.public_view(item) for item in self._companies.values()]

    def get_company_raw(self, company_id: str) -> Optional[Dict[str, Any]]:
        cid = self._normalize_id(company_id)
        with self._lock:
            row = self._companies.get(cid)
            return dict(row) if row else None

    def get_company(self, company_id: str) -> Optional[Dict[str, Any]]:
        raw = self.get_company_raw(company_id)
        return self.public_view(raw) if raw else None

    def verify_company_key(self, company_id: str, token: str) -> bool:
        key = str(token or "").strip()
        if not key:
            return False
        raw = self.get_company_raw(company_id)
        if not raw:
            return False
        allowed = [str(item).strip() for item in (raw.get("api_keys") or []) + (raw.get("admin_keys") or []) if str(item).strip()]
        return key in allowed

    def company_id_for_key(self, token: str) -> str:
        """Resolve a live/admin key to its tenant. Empty if the token is not a company key."""
        key = str(token or "").strip()
        if not key:
            return ""
        with self._lock:
            for cid, company in self._companies.items():
                allowed = [
                    str(item).strip()
                    for item in (company.get("api_keys") or []) + (company.get("admin_keys") or [])
                    if str(item).strip()
                ]
                if key in allowed:
                    return str(cid)
        return ""

    def public_view(self, company: Dict[str, Any]) -> Dict[str, Any]:
        row = dict(company or {})
        cid = self._normalize_id(row.get("company_id") or "")
        name = str(row.get("company_name") or row.get("name") or cid)
        row["name"] = name
        row["company_name"] = name
        row["active"] = bool(row.get("active", True))
        row["admin_keys_count"] = len(row.get("admin_keys") or [])
        row["api_keys_count"] = len(row.get("api_keys") or [])
        row["ip_allowlist_count"] = len(row.get("ip_allowlist") or [])
        row["updated_at_epoch"] = int(row.get("updated_at") or 0)
        row["data_types"] = normalize_data_types(row.get("data_types"))
        row.pop("api_keys", None)
        row.pop("admin_keys", None)
        return row

    def set_company_vendors(self, company_id: str, vendors: List[str]) -> None:
        cid = self._normalize_id(company_id)
        names = [str(item).strip() for item in (vendors or []) if str(item).strip()]
        with self._lock:
            company = self._companies.get(cid)
            if not company:
                return
            company["vendors"] = names
            company["updated_at"] = int(time.time())
        self.save()

    @tracked('company')
    def upsert_company(self, payload: CompanyUpsertRequest) -> Dict[str, Any]:
        cid = self._normalize_id(payload.company_id or "")
        if not cid:
            raise ValueError("company_id is required")

        with self._lock:
            existing = self._companies.get(cid, {})
            now = int(time.time())

            # Auto-generate secure API keys if not supplied
            api_keys = payload.api_keys if payload.api_keys is not None else existing.get("api_keys", [])
            admin_keys = payload.admin_keys if payload.admin_keys is not None else existing.get("admin_keys", [])
            if not api_keys:
                api_keys = [f"hc_live_{secrets.token_urlsafe(18)}"]
            if not admin_keys:
                admin_keys = [f"hc_admin_{secrets.token_urlsafe(18)}"]

            incoming_name = str(payload.company_name or getattr(payload, "name", None) or existing.get("company_name") or existing.get("name") or cid).strip()
            record = {
                "company_id": cid,
                "company_name": incoming_name,
                "name": incoming_name,
                "domain_type": str(payload.domain_type or existing.get("domain_type") or "general").strip(),
                "description": str(payload.description if payload.description is not None else existing.get("description") or "").strip(),
                "contact_email": str(payload.contact_email if payload.contact_email is not None else existing.get("contact_email") or "").strip(),
                "vendors": payload.vendors if payload.vendors is not None else existing.get("vendors", []),
                "admin_keys": admin_keys,
                "api_keys": api_keys,
                "ip_allowlist_enabled": payload.ip_allowlist_enabled if payload.ip_allowlist_enabled is not None else existing.get("ip_allowlist_enabled", False),
                "ip_allowlist": payload.ip_allowlist if payload.ip_allowlist is not None else existing.get("ip_allowlist", []),
                "metadata": payload.metadata if payload.metadata is not None else existing.get("metadata", {}),
                "data_types": normalize_data_types(payload.data_types if payload.data_types is not None else existing.get("data_types")),
                "created_at": existing.get("created_at") or now,
                "updated_at": now,
                "active": existing.get('active', True),
            }
            self._companies[cid] = record

        self.save()
        if existing and record["data_types"] != normalize_data_types(existing.get("data_types")):
            self._resync_crawler_indexes(cid)
        return self.public_view(record)

    def company_data_types(self, company_id: str) -> List[str]:
        return normalize_data_types((self.get_company_raw(company_id) or {}).get("data_types"))

    def _resync_crawler_indexes(self, cid: str) -> None:
        # The crawler reads a mirror of the indexes that holds only the kinds the
        # company uses. Rebuild it so a change of data types applies to the next crawl.
        from .index_service import index_service
        try:
            rows = index_service.get_indexes(cid)
            if rows:
                index_service.save_indexes(cid, rows, sync_company=False)
        except Exception as exc:
            logger.warning("Could not rebuild crawler indexes for %s: %s", cid, exc)

    def generate_company_api_key(self, company_id: str, key_type: str = "live", *, revoke_existing: bool = False) -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        with self._lock:
            company = self._companies.get(cid)
            if not company:
                raise ValueError(f"Company '{company_id}' not found")
            prefix = "hc_admin_" if key_type == "admin" else "hc_live_"
            new_key = f"{prefix}{secrets.token_urlsafe(18)}"

            if key_type == "admin":
                keys_list = [] if revoke_existing else list(company.get("admin_keys") or [])
                keys_list.append(new_key)
                company["admin_keys"] = keys_list
            else:
                keys_list = [] if revoke_existing else list(company.get("api_keys") or [])
                keys_list.append(new_key)
                company["api_keys"] = keys_list

            company["updated_at"] = int(time.time())
            self._companies[cid] = company

        self.save()
        return {
            "ok": True,
            "company_id": cid,
            "key_type": key_type,
            "revoked_previous": revoke_existing,
            "api_key": new_key,
            "api_keys": company.get("api_keys", []),
            "admin_keys": company.get("admin_keys", []),
        }

    def ensure_revealed_keys(self, company_id: str, *, rotate: bool = False) -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        with self._lock:
            company = self._companies.get(cid)
            if not company:
                raise ValueError(f"Company '{company_id}' not found")
            live = [str(item).strip() for item in (company.get("api_keys") or []) if str(item).strip()]
            admin = [str(item).strip() for item in (company.get("admin_keys") or []) if str(item).strip()]
            changed = False
            if rotate or not live:
                live = [f"hc_live_{secrets.token_urlsafe(18)}"]
                company["api_keys"] = live
                changed = True
            if rotate or not admin:
                admin = [f"hc_admin_{secrets.token_urlsafe(18)}"]
                company["admin_keys"] = admin
                changed = True
            if changed:
                company["updated_at"] = int(time.time())
                self._companies[cid] = company
        if changed:
            self.save()
        return {
            "ok": True,
            "company_id": cid,
            "company_endpoint_key": live[0],
            "company_admin_key": admin[0],
            "rotated": bool(rotate),
        }


    def get_company_endpoints(self, company_id: str, base_url: str = "") -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        company = self.get_company_raw(cid)
        if not company:
            raise ValueError(f"Company {company_id} not found")

        host = base_url.rstrip("/") if base_url else "http://localhost:8777"
        live_keys = [str(item).strip() for item in (company.get("api_keys") or []) if str(item).strip()]
        admin_keys = [str(item).strip() for item in (company.get("admin_keys") or []) if str(item).strip()]
        api_key = live_keys[0] if live_keys else "YOUR_API_KEY"
        mcp_url = f"{host}/mcp/{cid}"

        return {
            "company_id": cid,
            "company_name": company.get("company_name", cid),
            "domain_type": company.get("domain_type", "general"),
            "endpoints": {
                "glassix_mcp_url": mcp_url,
                "search_api_url": f"{host}/v1/search?company_id={cid}",
                "catalog_ingest_url": f"{host}/v1/catalogs/ingest?company_id={cid}",
                "agent_search_url": f"{host}/v1/company/{cid}/agent/search",
                "admin_workspace_url": f"{host}/admin?company_id={cid}",
            },
            "glassix_config": {
                "direction": "inbound_from_glassix",
                "server_url": mcp_url,
                "transport": "HTTP JSON-RPC 2.0 (Glassix calls HOLYCOW)",
                "headers": {
                    "x-api-key": api_key,
                    "x-company-id": cid,
                    "Content-Type": "application/json",
                },
                "tool_name": "holycow_guided_finder",
            },
            "issued_keys": {
                "company_endpoint_key": api_key if live_keys else "",
                "company_admin_key": admin_keys[0] if admin_keys else "",
            },
            "curl_search_example": f"curl -X POST \"{host}/v1/search?company_id={cid}\" -H \"x-api-key: {api_key}\" -H \"Content-Type: application/json\" -d '{{\"query\": \"החיפוש שלך\", \"limit\": 5}}'",
            "curl_ingest_example": f"curl -X POST \"{host}/v1/catalogs/ingest?company_id={cid}\" -H \"x-api-key: {api_key}\" -H \"Content-Type: application/json\" -d '{{\"items\": [{{\"title\": \"פריט 1\", \"sku\": \"SKU-100\", \"price\": 199}}]}}'",
        }

    # ==========================================
    # Feature Flags & Capabilities per Company
    # ==========================================

    def _features_file(self, cid: str) -> str:
        d = os.path.join(str(settings.STATE_ROOT), "companies_features")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, f"{cid}_features.json")

    def get_company_features(self, company_id: str) -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        f_path = self._features_file(cid)
        defaults = {
            "crawling_enabled": True,
            "smart_ai_enabled": True,
            "vector_search_enabled": True,
            "glassix_mcp_enabled": True,
            "auth_crawling_enabled": True,
            "auto_healing_enabled": True,
            # A crawl that collects this many percent less than search has is held
            # for approval instead of published; 0 turns the check off.
            "drift_alert_pct": 30,
        }
        if os.path.exists(f_path):
            try:
                with open(f_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    defaults.update(data)
            except Exception as exc:
                logger.error("Failed loading features for %s: %s", cid, exc)
        return defaults

    @tracked('features')
    def save_company_features(self, company_id: str, features: Dict[str, Any]) -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        current = self.get_company_features(cid)
        current.update(features)
        f_path = self._features_file(cid)
        from pathlib import Path
        from .catalog_storage import atomic_json
        atomic_json(Path(f_path), current)
        return current

    # ==========================================
    # Crawl Scheduler & Time Triggers per Company
    # ==========================================

    def _schedule_file(self, cid: str) -> str:
        d = os.path.join(str(settings.STATE_ROOT), "company_schedules")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, f"{cid}_schedule.json")

    def _calculate_next_run(self, trigger_type: str, time_of_day: str, interval_hours: int) -> int:
        now = int(time.time())
        if trigger_type == "interval":
            return now + max(1, interval_hours) * 3600
        # Daily calculation
        try:
            parts = [int(p) for p in (time_of_day or "02:00").split(":")]
            target_hour = parts[0] if len(parts) > 0 else 2
            target_min = parts[1] if len(parts) > 1 else 0
            # Target timestamp today
            import datetime
            # A wall-clock hour of the server's own day, so the time has no zone.
            now_dt = datetime.datetime.now()  # noqa: DTZ005
            target_dt = now_dt.replace(hour=target_hour, minute=target_min, second=0, microsecond=0)
            if target_dt <= now_dt:
                target_dt += datetime.timedelta(days=1)
            return int(target_dt.timestamp())
        except Exception:
            return now + 86400

    def get_company_crawl_schedule(self, company_id: str) -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        s_path = self._schedule_file(cid)
        defaults = {
            "company_id": cid,
            "schedule_enabled": False,
            "trigger_type": "daily",
            "time_of_day": "02:00",
            "interval_hours": 24,
            "days_of_week": ["sun", "mon", "tue", "wed", "thu"],
            "cron_expression": "0 2 * * *",
            "mode": "crawl-sync",
            "max_pages": 1200,
            "max_depth": 4,
            "force_playwright": False,
            "sync_to_glassix": True,
            "last_run_at": None,
            "last_run_status": "idle",
            "next_run_at": None,
            "mcp_ready_at": None,
            "last_ingest_at": None,
            "updated_at": None,
        }
        if os.path.exists(s_path):
            try:
                with open(s_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    defaults.update(data)
            except Exception as exc:
                logger.error("Failed loading schedule for %s: %s", cid, exc)
        return defaults

    @tracked('schedule')
    def save_company_crawl_schedule(self, company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        cid = self._normalize_id(company_id)
        try:
            from .automation_service import automation_service
            automation_service.invalidate_status()
        except Exception:
            pass
        current = self.get_company_crawl_schedule(cid)
        current.update(payload)
        current["company_id"] = cid
        current["updated_at"] = int(time.time())

        if "next_run_at" not in payload:
            if current.get("schedule_enabled"):
                current["next_run_at"] = self._calculate_next_run(
                    current.get("trigger_type", "daily"),
                    current.get("time_of_day", "02:00"),
                    current.get("interval_hours", 24),
                )
            else:
                current["next_run_at"] = None

        s_path = self._schedule_file(cid)
        from pathlib import Path
        from .catalog_storage import atomic_json
        atomic_json(Path(s_path), current)
        return current

    def trigger_company_crawl(self, company_id: str) -> Dict[str, Any]:
        from .automation_service import automation_service
        return automation_service.enqueue(company_id, reason="manual", company_svc=self)


    def delete_company(self, company_id: str) -> bool:
        cid = self._normalize_id(company_id)
        with self._lock:
            if cid in self._companies:
                del self._companies[cid]
                deleted = True
            else:
                deleted = False
        if deleted:
            self.save()
        return deleted

    def resolve_role(
        self,
        *,
        company_id: str,
        super_admin_key: str = "",
        company_admin_key: str = "",
        api_key: str = "",
    ) -> Tuple[str, Optional[Dict[str, Any]]]:
        cid = self._normalize_id(company_id)
        raw = self.get_company_raw(cid) if cid else None
        company = self.public_view(raw) if raw else None

        # Check super admin
        if super_admin_key and super_admin_key in settings.SUPER_ADMIN_KEYS:
            return "super_admin", company

        if raw:
            c_admin_keys = set(raw.get("admin_keys") or [])
            if company_admin_key and company_admin_key in c_admin_keys:
                return "company_admin", company

            c_api_keys = set(raw.get("api_keys") or [])
            if api_key and api_key in c_api_keys:
                return "company_api", company

        return "viewer", company


company_service = CompanyService()
