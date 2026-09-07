"""Security configuration router (Global & Company Scoped)."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Path, Query, Request

from ..core.config import settings
from ..schemas.company import SecurityUpdateRequest
from ..services.company_service import company_service

router = APIRouter(tags=["Security & Allowlist"])


@router.get("/v1/admin/security/audit")
@router.get("/v1/admin/companies/{company_id}/security/audit")
def get_security_audit(request: Request, company_id: Optional[str] = None, limit: int = Query(100, ge=1, le=500)):
    from ..core.audit import recent_records
    return {"ok": True, "items": recent_records(request.state.company_id, limit)}


@router.get("/v1/admin/security")
@router.get("/api/v1/security/global")
def get_global_security():
    return {
        "ok": True,
        "ip_allowlist_enabled": settings.IP_ALLOWLIST_ENABLED,
        "ip_allowlist": sorted(list(settings.IP_ALLOWLIST)),
        "api_key_required": settings.REQUIRE_API_KEY,
        "rate_limit_max": settings.RATE_LIMIT_MAX,
        "rate_limit_window_sec": settings.RATE_LIMIT_WINDOW_SEC,
    }


@router.post("/v1/admin/security")
@router.post("/api/v1/security/global")
def update_global_security(payload: SecurityUpdateRequest):
    if payload.ip_allowlist_enabled is not None:
        settings.IP_ALLOWLIST_ENABLED = bool(payload.ip_allowlist_enabled)
    if payload.ip_allowlist is not None:
        settings.IP_ALLOWLIST = {ip.strip() for ip in payload.ip_allowlist if ip.strip()}
    return {
        "ok": True,
        "ip_allowlist_enabled": settings.IP_ALLOWLIST_ENABLED,
        "ip_allowlist": sorted(list(settings.IP_ALLOWLIST)),
    }


@router.get("/v1/admin/companies/{company_id}/security")
@router.get("/api/v1/companies/{company_id}/security")
def get_company_security(company_id: str = Path(...)):
    company = company_service.get_company_raw(company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    return {
        "ok": True,
        "company_id": company_id,
        "api_keys": company.get("api_keys", []),
        "ip_allowlist_enabled": company.get("ip_allowlist_enabled", False),
        "ip_allowlist": company.get("ip_allowlist", []),
    }


@router.post("/v1/admin/companies/{company_id}/security")
@router.post("/api/v1/companies/{company_id}/security")
def update_company_security(company_id: str = Path(...), payload: SecurityUpdateRequest = ...):
    company = company_service.get_company_raw(company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    from ..schemas.company import CompanyUpsertRequest
    upsert_req = CompanyUpsertRequest(
        company_id=company_id,
        api_keys=payload.api_keys if payload.api_keys is not None else company.get("api_keys"),
        ip_allowlist_enabled=payload.ip_allowlist_enabled if payload.ip_allowlist_enabled is not None else company.get("ip_allowlist_enabled"),
        ip_allowlist=payload.ip_allowlist if payload.ip_allowlist is not None else company.get("ip_allowlist"),
    )
    company_service.upsert_company(upsert_req)
    updated = company_service.get_company_raw(company_id) or {}
    return {
        "ok": True,
        "company_id": company_id,
        "api_keys": updated.get("api_keys", []),
        "ip_allowlist_enabled": updated.get("ip_allowlist_enabled", False),
        "ip_allowlist": updated.get("ip_allowlist", []),
    }
