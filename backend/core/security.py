"""Security and Authentication utilities for Gamida / HolyCrawler 2.0 Backend."""

import collections
from dataclasses import dataclass
import hmac
import ipaddress
import re
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException, Request, Security
from fastapi.security.api_key import APIKeyHeader

from .config import settings

API_KEY_HEADER = APIKeyHeader(name="x-api-key", auto_error=False)
SUPER_ADMIN_HEADER = APIKeyHeader(name="x-super-admin-key", auto_error=False)
COMPANY_ADMIN_HEADER = APIKeyHeader(name="x-company-admin-key", auto_error=False)
COMPANY_API_HEADER = APIKeyHeader(name="x-company-api-key", auto_error=False)
COMPANY_ID_HEADER = APIKeyHeader(name="x-company-id", auto_error=False)


def compact_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalize_ip(value: Any) -> Optional[str]:
    raw = compact_spaces(value)
    if not raw:
        return None
    candidate = raw.split(",")[0].strip()
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.find("]")]
    elif ":" in candidate and candidate.count(":") == 1 and "." in candidate:
        candidate = candidate.split(":", 1)[0]
    try:
        parsed = ipaddress.ip_address(candidate)
    except Exception:
        return None
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped:
        return str(parsed.ipv4_mapped)
    return str(parsed)


def is_ip_allowed(client_ip: str, allowlist: Set[str]) -> bool:
    if not allowlist:
        return True
    if not client_ip:
        return False
    try:
        ip_obj = ipaddress.ip_address(client_ip)
    except Exception:
        return False

    for item in allowlist:
        item = item.strip()
        if not item:
            continue
        try:
            if "/" in item:
                net = ipaddress.ip_network(item, strict=False)
                if ip_obj in net:
                    return True
            else:
                target_ip = ipaddress.ip_address(item)
                if ip_obj == target_ip:
                    return True
        except Exception:
            continue
    return False


def get_client_ip(request: Request, *, trust_proxy: bool = False) -> str:
    if trust_proxy:
        xff = compact_spaces(request.headers.get("x-forwarded-for", ""))
        if xff:
            ip = normalize_ip(xff.split(",")[0])
            if ip:
                return ip
    if request.client is not None:
        ip = normalize_ip(request.client.host)
        if ip:
            return ip
    return ""


class SlidingWindowRateLimiter:
    def __init__(self, *, max_requests: int, window_sec: int) -> None:
        self.max_requests = max(0, int(max_requests))
        self.window_sec = max(1, int(window_sec))
        self.enabled = self.max_requests > 0
        self._hits: Dict[str, collections.deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, identity: str) -> Tuple[bool, int]:
        if not self.enabled:
            return True, 0
        key = compact_spaces(identity) or "anonymous"
        now = time.time()
        cutoff = now - self.window_sec
        with self._lock:
            queue = self._hits.get(key)
            if queue is None:
                queue = collections.deque()
                self._hits[key] = queue

            while queue and queue[0] <= cutoff:
                queue.popleft()

            if len(queue) >= self.max_requests:
                retry_after = max(1, int((queue[0] + self.window_sec) - now))
                return False, retry_after

            queue.append(now)
            return True, 0


global_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.RATE_LIMIT_MAX,
    window_sec=settings.RATE_LIMIT_WINDOW_SEC,
)


@dataclass(frozen=True)
class Principal:
    role: str
    company_id: str = ""
    user_id: str = ""
    user_role: str = ""
    actor: str = ""
    # A company user's actions, and the sources they are limited to (None: every source).
    actions: Tuple[str, ...] = ()
    sources: Optional[Tuple[str, ...]] = None

    @property
    def is_operator(self) -> bool:
        return self.role == "super_admin"


def normalize_company_scope(value: Any) -> str:
    cid = str(value or "").strip().lower()
    if cid and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", cid):
        raise HTTPException(status_code=400, detail="Invalid company_id")
    return cid


def _matches(key: str, allowed) -> bool:
    return bool(key) and any(hmac.compare_digest(key.encode("utf-8"), str(item).encode("utf-8")) for item in allowed if item)


def authenticate(headers: Any, company_id: str = "", *, allow_anonymous: bool = False) -> Principal:
    from ..services.company_service import company_service

    cid = normalize_company_scope(company_id)
    from ..services.session_service import resolve
    session = resolve(headers)
    if session:
        user = session['user']
        if cid and cid != user.company_id:
            raise HTTPException(status_code=403, detail='Company scope does not match user session')
        role = 'company_admin' if user.role.value in {'owner', 'admin'} else user.role.value
        return Principal(role, user.company_id, user.user_id, user.role.value, f'{user.full_name} ({user.email})',
                         tuple(user.actions), None if user.sources is None else tuple(user.sources))
    super_key = str(headers.get("x-super-admin-key") or "").strip()
    admin_key = str(headers.get("x-company-admin-key") or "").strip()
    api_keys = [str(headers.get(name) or "").strip() for name in ("x-company-api-key", "x-api-key")]
    bearer = str(headers.get("authorization") or "")
    if bearer.lower().startswith("bearer "):
        api_keys.append(bearer[7:].strip())
    if _matches(super_key, settings.SUPER_ADMIN_KEYS) or any(_matches(k, settings.SUPER_ADMIN_KEYS) for k in api_keys):
        return Principal("super_admin", cid)

    for key in [admin_key, *api_keys]:
        tenant = company_service.company_id_for_key(key)
        if not tenant:
            continue
        if cid and cid != tenant:
            raise HTTPException(status_code=403, detail="Company scope does not match credentials")
        company = company_service.get_company_raw(tenant) or {}
        if not company.get("active", True):
            raise HTTPException(status_code=403, detail="Company is inactive")
        role = "company_admin" if _matches(key, company.get("admin_keys") or []) else "company_api"
        return Principal(role, tenant)

    if any(_matches(key, settings.GLOBAL_API_KEYS) for key in api_keys):
        return Principal("operator_api", cid)
    # When anonymous catalog access is permitted (REQUIRE_API_KEY off), an unrecognized
    # key must not be stricter than sending no key at all — fall back to anonymous instead
    # of 401. A key that matches a *different* company already raised a 403 scope error
    # above; management and WebSocket auth never pass allow_anonymous, so they stay strict.
    if allow_anonymous:
        return Principal("anonymous", cid)
    raise HTTPException(status_code=401, detail="Valid credentials are required")


async def request_company_scope(request: Request) -> str:
    scopes = [request.path_params.get("company_id"), request.query_params.get("company_id"), request.headers.get("x-company-id")]
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path != '/v1/admin/uploads' and 'application/json' in request.headers.get('content-type', ''):
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            body = None
        if isinstance(body, dict):
            scopes.append(body.get("company_id"))
    normalized = {normalize_company_scope(value) for value in scopes if value}
    if len(normalized) > 1:
        raise HTTPException(status_code=403, detail="Conflicting company scopes")
    return next(iter(normalized), "")


def enforce_network_policy(request: Request, principal: Principal) -> None:
    from ..services.company_service import company_service

    ip = get_client_ip(request, trust_proxy=settings.TRUST_PROXY)
    if settings.IP_ALLOWLIST_ENABLED and not is_ip_allowed(ip, settings.IP_ALLOWLIST):
        raise HTTPException(status_code=403, detail="Client address is not allowed")
    company = company_service.get_company_raw(principal.company_id) if principal.company_id else None
    if company and company.get("ip_allowlist_enabled") and not is_ip_allowed(ip, set(company.get("ip_allowlist") or [])):
        raise HTTPException(status_code=403, detail="Client address is not allowed for this company")
    allowed, retry_after = global_rate_limiter.check(f"{principal.company_id}:{ip}")
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many requests", headers={"Retry-After": str(retry_after)})


def local_bootstrap_allowed(request: Request) -> bool:
    if not getattr(settings, "ALLOW_LOCAL_BOOTSTRAP", False):
        return False
    ip = get_client_ip(request, trust_proxy=False)
    if not ip or not ipaddress.ip_address(ip).is_loopback:
        return False
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = request.headers.get("origin")
    if origin and origin not in getattr(settings, "CORS_ORIGINS", []):
        return False
    return True


async def authorize_management(request: Request) -> Principal:
    if request.url.path in {'/v1/auth/company-login', '/v1/auth/session', '/v1/auth/logout', '/v1/auth/password'}:
        enforce_network_policy(request, Principal("anonymous"))
        return Principal("anonymous")
    cid = await request_company_scope(request)
    from ..services.session_service import token_from_headers, resolve, check_csrf
    if request.url.path == "/v1/admin/session/bootstrap" and not token_from_headers(request.headers) and local_bootstrap_allowed(request):
        principal = Principal("super_admin", cid)
    else:
        principal = authenticate(request.headers, cid)
    if principal.user_id:
        check_csrf(request, lambda: resolve(request.headers))
        if '/backups' in request.url.path and principal.user_role != 'owner':
            raise HTTPException(403, 'Company backups contain recovery credentials and require an owner')
        if request.url.path == '/v1/admin/session/bootstrap':
            raise HTTPException(status_code=403, detail='User sessions cannot reveal API keys')
        if request.url.path.endswith(('/generate-key', '/rotate-key')) and request.query_params.get('key_type', 'live') == 'admin':
            raise HTTPException(403, 'Shared administrator keys require operator access')
        if request.url.path in {'/v1/admin/companies', '/api/v1/companies'} and request.method == 'POST':
            body = await request.json()
            if isinstance(body, dict) and body.get('admin_keys') is not None:
                raise HTTPException(403, 'Shared administrator keys require operator access')
    if principal.role in {'viewer', 'catalog_editor'}:
        await authorize_user_capability(request, principal, cid)
    elif principal.role not in {"super_admin", "company_admin"}:
        raise HTTPException(status_code=403, detail="Administrator credentials are required")

    path = request.url.path
    global_only = path in {
        "/v1/admin/security", "/api/v1/security/global", "/v1/admin/ai/config",
        "/v1/admin/ai/test-key", "/v1/admin/ai/test-login",
    }
    if global_only and not principal.is_operator:
        raise HTTPException(status_code=403, detail="Operator credentials are required")
    if not principal.is_operator:
        if path in {"/v1/admin/companies", "/api/v1/companies"} and request.method == "POST":
            from ..services.company_service import company_service
            if not cid or not company_service.get_company_raw(cid):
                raise HTTPException(status_code=403, detail="Only the operator can create companies")
        if request.method == "DELETE" and path.rstrip("/").endswith(f"/companies/{cid}"):
            raise HTTPException(status_code=403, detail="Only the operator can delete companies")
    request.state.principal = principal
    request.state.company_id = cid or principal.company_id
    from ..services.configuration_history import actor_context
    actor_context.set(principal.actor or ('operator' if principal.is_operator else f'company-admin:{principal.company_id}'))
    enforce_network_policy(request, principal)
    return principal


async def authorize_user_capability(request: Request, principal: Principal, company_id: str = "") -> None:
    """Default deny for user roles; raw secrets and global management stay private.
    Beyond reading, a user may do what their actions allow, on the sources they have."""
    path = request.url.path
    read_paths = {'/v1/admin/companies', '/api/v1/companies', '/v1/admin/company/workspace',
                  '/api/v1/companies/workspace', '/v1/admin/operations'}
    suffixes = ('/automation', '/features', '/learning', '/operations')
    if request.method == 'GET' and (path in read_paths or (path.startswith('/v1/admin/companies/') and path.endswith(suffixes))):
        return
    from ..services import permissions
    action = permissions.action_for(request.method, path)
    if action and action in principal.actions:
        if await permissions.request_allowed(request, action, principal.sources, company_id or principal.company_id):
            return
        raise HTTPException(status_code=403, detail='Your access does not cover this source')
    # Anyone who may change something may see the company's sources.
    if request.method == 'GET' and path in permissions.CONFIG_READS and principal.actions:
        return
    raise HTTPException(status_code=403, detail='Your role does not permit this action')


async def authorize_catalog(request: Request) -> Principal:
    if request.url.path in {"/v1/admin/ingest", "/api/v1/ingest"}:
        return await authorize_management(request)
    cid = await request_company_scope(request)
    principal = authenticate(request.headers, cid, allow_anonymous=not settings.REQUIRE_API_KEY)
    from ..services.media_service import reader_sources
    reader_sources.set(principal.sources)
    if principal.user_id:
        from ..services.session_service import resolve, check_csrf
        check_csrf(request, lambda: resolve(request.headers))
    request.state.principal = principal
    request.state.company_id = cid or principal.company_id
    enforce_network_policy(request, principal)
    return principal
