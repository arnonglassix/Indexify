"""What a signed-in company user may change, and on which sources.

A role gives every user a starting set of actions. An owner or admin can give a user
their own set instead, and limit the user to named sources (catalog indexes and
content sources). Owners and admins themselves always have full access.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Union

ACTIONS = ("curate", "upload", "crawl", "sources", "publish", "quality")
FULL_ACCESS_ROLES = {"owner", "admin"}
ROLE_DEFAULTS: Dict[str, tuple] = {"owner": ACTIONS, "admin": ACTIONS, "catalog_editor": ACTIONS, "viewer": ()}

# A request about every source at once: crawling or publishing the whole company.
ALL_SOURCES = "*"

CONFIG_READS = {"/api/vendors", "/api/v1/vendors", "/api/v1/company-indexes", "/api/v1/index-templates"}
SOURCE_SAVES = {"/api/vendors", "/api/v1/vendors", "/api/vendors/save", "/api/v1/vendors/save"}
# Tools that act on one named source, and tools that only look at a URL.
NAMED_SOURCE_TOOLS = {"/v1/admin/ai/pre-crawl-probe", "/v1/admin/ai/apply-recipe", "/v1/admin/ai/calibrate"}
URL_TOOLS = {"/api/v1/vendors/test-scrape", "/api/v1/content/preview-page"}
CRAWL_RUNS = {"/api/run", "/api/v1/crawler/run"}
CRAWL_CONTROLS = {"/api/stop", "/api/run/stop", "/api/v1/crawler/stop", "/api/pause", "/api/run/pause",
                  "/api/v1/crawler/pause", "/api/resume", "/api/run/resume", "/api/v1/crawler/resume"}
# Kept by the server on each source; a user changing none of the settings still sends them back.
RUN_FIELDS = {"last_run_status", "last_run_at", "last_run_stats", "product_count", "catalog_coverage_pct",
              "catalog_missing", "page_count", "word_count", "updated_at", "needs_recrawl"}


def _role(role: Any) -> str:
    return str(getattr(role, "value", role) or "")


def clean_actions(values: Optional[Iterable[str]]) -> Optional[List[str]]:
    if values is None:
        return None
    chosen = set(values)
    unknown = sorted(str(value) for value in chosen if value not in ACTIONS)
    if unknown:
        raise ValueError(f"Unknown permission: {', '.join(unknown)}")
    return [action for action in ACTIONS if action in chosen]


def clean_sources(values: Optional[Iterable[str]]) -> Optional[List[str]]:
    if values is None:
        return None
    seen, names = set(), []
    for value in values:
        name = str(value or "").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


def effective_actions(role: Any, permissions: Optional[Iterable[str]]) -> List[str]:
    role = _role(role)
    if role in FULL_ACCESS_ROLES or permissions is None:
        return list(ROLE_DEFAULTS.get(role, ()))
    chosen = set(permissions)
    return [action for action in ACTIONS if action in chosen]


def effective_sources(role: Any, sources: Optional[Iterable[str]]) -> Optional[List[str]]:
    return None if _role(role) in FULL_ACCESS_ROLES or sources is None else clean_sources(sources)


def action_for(method: str, path: str) -> Optional[str]:
    if path.startswith('/api/v1/source-browser'):
        return 'crawl'
    if path.startswith('/v1/admin/presentations/'):
        return 'curate'
    if path.startswith('/v1/admin/media/'):
        if path.endswith('/action'):
            return 'curate'
        if path.endswith(('/index', '/crawl-scope')):
            return 'sources'
        return None  # company-wide provider keys and quotas require an administrator
    if path.startswith("/v1/admin/uploads"):
        return "upload"
    if path.startswith("/v1/admin/curation"):
        return "curate"
    if (method != "GET" and path in SOURCE_SAVES) or path in NAMED_SOURCE_TOOLS or path in URL_TOOLS:
        return "sources"
    if path in CRAWL_RUNS or path in CRAWL_CONTROLS:
        return "crawl"
    if path == "/v1/catalogs/ingest":
        return "publish"
    if path.startswith("/v1/admin/companies/"):
        if path.endswith(("/crawl-schedule", "/crawl-schedule/trigger", "/automation/cancel")):
            return "crawl"
        if path.endswith(("/ingest", "/automation/held/publish", "/automation/held/discard")):
            return "publish"
        if path.endswith("/learning") or "/search-quality" in path:
            return "quality"
    return None


async def _body(request: Any) -> Dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {"vendors": body} if isinstance(body, list) else {}


def _fingerprint(row: Dict[str, Any]) -> str:
    from .index_service import index_service

    try:
        normalized = index_service.normalize_index(row)
    except Exception:
        normalized = dict(row)
    return json.dumps({key: value for key, value in normalized.items() if key not in RUN_FIELDS},
                      sort_keys=True, ensure_ascii=False, default=str)


def changed_sources(company_id: str, body: Dict[str, Any]) -> Optional[List[str]]:
    """The sources a full-list save adds, changes or deletes."""
    from .index_service import index_service

    records: Any = body.get("vendors", body.get("indexes", body))
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list):
        return None  # the router refuses a malformed save on its own

    def keyed(rows: Iterable[Any]) -> Dict[str, tuple]:
        return {str(row["name"]).strip().lower(): (str(row["name"]).strip(), _fingerprint(row))
                for row in rows if isinstance(row, dict) and str(row.get("name") or "").strip()}

    before, after = keyed(index_service.get_indexes(company_id)), keyed(records)
    changed = [name for key, (name, print_) in after.items() if key not in before or before[key][1] != print_]
    return changed + [name for key, (name, _) in before.items() if key not in after]


async def sources_touched(request: Any, action: str, company_id: str) -> Union[None, str, List[str]]:
    """None when the request is not about particular sources, ALL_SOURCES when it is
    about all of them, otherwise the names it concerns."""
    path, method = request.url.path, request.method
    if path.startswith('/api/v1/source-browser'):
        return [str(request.query_params.get('index') or '')]
    if path.startswith('/v1/admin/presentations/'):
        from .presentation_service import records
        document = path.split('/')[-2]
        return [source['index'] for source, _ in records(company_id) if source['id'] == document]
    if path.startswith('/v1/admin/media/'):
        if path.endswith(('/index', '/crawl-scope')):
            return [str(request.query_params.get('index') or '')]
        if path.endswith('/action'):
            from .media_service import get_asset
            try:
                row = get_asset(company_id, path.split('/')[-2])
                return [r['index'] for r in json.loads(row['refs'])]
            except KeyError:
                return []
    if action == "upload":
        if path == "/v1/admin/uploads":
            index = str(request.query_params.get("index") or "").strip()
            return [index] if index else ALL_SOURCES
        file_id = path.split("/")[4] if len(path.split("/")) > 4 else ""
        if not file_id or file_id == "publish":
            return None  # publishing republishes what is already there
        from . import upload_service
        try:
            return [str(upload_service.get_upload(company_id, file_id).get("index_name") or "")]
        except Exception:
            return None  # an unknown file is refused by the router itself
    if action == "curate":
        if method == "GET":
            return None
        vendor = str((await _body(request)).get("vendor") or "").strip()
        return [vendor] if vendor else ALL_SOURCES
    if action == "sources":
        if path in URL_TOOLS:
            return None
        body = await _body(request)
        if path in NAMED_SOURCE_TOOLS:
            return [str(body.get("vendor_name") or "").strip()]
        return changed_sources(company_id, body)
    if action == "crawl":
        if path in CRAWL_CONTROLS or path.endswith("/automation/cancel") or method == "GET":
            return None
        if path in CRAWL_RUNS:
            vendors = (await _body(request)).get("vendors")
            items = vendors.split(",") if isinstance(vendors, str) else vendors or []
            names = [str(item).strip() for item in items if str(item).strip()]
            return names or ALL_SOURCES
        return ALL_SOURCES  # the schedule and "crawl now" cover every enabled source
    if action == "publish":
        return ALL_SOURCES
    return None


async def request_allowed(request: Any, action: str, sources: Optional[Iterable[str]], company_id: str) -> bool:
    if sources is None:
        return True
    touched = await sources_touched(request, action, company_id)
    if touched is None:
        return True
    if touched == ALL_SOURCES:
        return False
    allowed = {str(name).strip().lower() for name in sources}
    return all(str(name or "").strip().lower() in allowed for name in touched)
