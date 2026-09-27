"""Companies and workspaces router."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Header, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from ..core.security import SUPER_ADMIN_HEADER, COMPANY_ADMIN_HEADER, API_KEY_HEADER
from ..schemas.company import CompanyRecord, CompanyUpsertRequest
from ..services.company_service import company_service

router = APIRouter(tags=["Companies & Workspaces"])


class LearningCorrection(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    terms: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]] = Field(min_length=1, max_length=12)
    wants_accessory: bool = False


@router.get("/v1/admin/companies/{company_id}/learning")
def get_local_learning(company_id: str):
    from ..services.search_service import local_learning_status
    return local_learning_status(company_id)


@router.post("/v1/admin/companies/{company_id}/learning")
def correct_local_learning(company_id: str, payload: LearningCorrection):
    from ..services.search_service import correct_local_query
    return correct_local_query(company_id, payload.query, payload.terms, wants_accessory=payload.wants_accessory)


@router.post("/v1/admin/companies/{company_id}/rotate-key")
def rotate_company_key(company_id: str, request: Request, key_type: str = Query("live", pattern="^(live|admin)$")):
    try:
        result = company_service.generate_company_api_key(company_id, key_type, revoke_existing=True)
        if request.state.principal.user_id:
            result.pop('admin_keys', None)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/v1/admin/session/bootstrap")
def bootstrap_admin_session(
    request: Request,
    company_id: Optional[str] = Query(default=None),
    rotate_company: bool = Query(default=False),
):
    """Issue or reuse operator + company keys so the portal Settings can auto-fill."""
    from ..services.operator_key_service import operator_key_service

    global_keys = operator_key_service.ensure() if request.state.principal.is_operator else {}
    company_keys = None
    cid = request.state.company_id
    if cid:
        try:
            company_keys = company_service.ensure_revealed_keys(cid, rotate=rotate_company)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
    return {
        "ok": True,
        "global": global_keys,
        "company": company_keys,
    }


@router.get("/v1/admin/companies")
@router.get("/api/v1/companies")
def list_companies(request: Request):
    companies = company_service.list_companies()
    principal = request.state.principal
    if not principal.is_operator:
        companies = [item for item in companies if item.get("company_id") == principal.company_id]
    return {"ok": True, "items": companies, "companies": companies, "count": len(companies), "role": principal.role}


@router.post("/v1/admin/companies")
@router.post("/api/v1/companies")
def upsert_company(payload: CompanyUpsertRequest):
    try:
        if not payload.company_name and payload.name:
            payload.company_name = payload.name
        record = company_service.upsert_company(payload)
        return {"ok": True, "company": record}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/v1/admin/companies/{company_id}")
@router.delete("/api/v1/companies/{company_id}")
def delete_company(company_id: str):
    deleted = company_service.delete_company(company_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Company not found")
    return {"ok": True, "company_id": company_id}


@router.get("/v1/admin/company/workspace")
@router.get("/api/v1/companies/workspace")
def get_company_workspace(
    request: Request,
    company_id: str = Query(default=""),
    x_super_admin_key: Optional[str] = Header(default=None, alias="x-super-admin-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
):
    role = request.state.principal.role
    company = company_service.get_company(request.state.company_id)
    return {"ok": True, "role": role, "company": company_service.public_view(company) if company else None}


@router.get("/v1/admin/companies/{company_id}/endpoints")
def get_company_endpoints(company_id: str, request: Request):
    """Returns dedicated endpoints, Glassix bot configs, and cURL snippets for the tenant."""
    base_url = str(request.base_url).rstrip("/")
    try:
        data = company_service.get_company_endpoints(company_id=company_id, base_url=base_url)
        if request.state.principal.user_id:
            data.get('issued_keys', {}).pop('company_admin_key', None)
        return {"ok": True, **data}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/v1/admin/companies/{company_id}/generate-key")
def generate_company_key(
    company_id: str,
    request: Request,
    key_type: str = Query("live", pattern="^(live|admin)$"),
):
    """Generates a new secure API key (live or admin) for the company."""
    try:
        res = company_service.generate_company_api_key(company_id=company_id, key_type=key_type)
        if request.state.principal.user_id:
            res.pop('admin_keys', None)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/v1/admin/companies/{company_id}/features")
def get_company_features(company_id: str):
    """Returns enabled capabilities & feature flags for the company."""
    return {"ok": True, "company_id": company_id, "features": company_service.get_company_features(company_id)}


@router.post("/v1/admin/companies/{company_id}/features")
async def save_company_features(company_id: str, request: Request):
    """Saves enabled capabilities & feature flags for the company."""
    payload = await request.json()
    saved = company_service.save_company_features(company_id, payload)
    return {"ok": True, "company_id": company_id, "features": saved}


@router.get("/v1/admin/companies/{company_id}/crawl-schedule")
def get_company_crawl_schedule(company_id: str):
    """Returns the crawl schedule and time trigger settings for the company."""
    schedule = company_service.get_company_crawl_schedule(company_id)
    return {"ok": True, **schedule}


@router.post("/v1/admin/companies/{company_id}/crawl-schedule")
async def save_company_crawl_schedule(company_id: str, request: Request):
    """Saves the crawl schedule and time trigger settings for the company."""
    payload = await request.json()
    schedule = company_service.save_company_crawl_schedule(company_id, payload)
    return {"ok": True, **schedule}


@router.post("/v1/admin/companies/{company_id}/crawl-schedule/trigger")
def trigger_company_crawl(company_id: str):
    """Immediately triggers the scheduled crawler run for the company."""
    res = company_service.trigger_company_crawl(company_id)
    return res


@router.get("/v1/admin/companies/{company_id}/automation")
def get_company_automation(company_id: str):
    from ..services.automation_service import automation_service
    return automation_service.get_company_status(company_id)


@router.post("/v1/admin/companies/{company_id}/automation/cancel")
def cancel_company_automation(company_id: str):
    from ..services.automation_service import automation_service
    return automation_service.cancel(company_id)


@router.post("/v1/admin/companies/{company_id}/automation/held/publish")
def publish_held_crawl(company_id: str):
    """Publishes a crawl that was held because it came back much weaker."""
    from ..services.automation_service import automation_service
    try:
        result = automation_service.publish_held(company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=str(result.get("error") or "Publishing failed"))
    return {"ok": True, "ingested": result.get("ingested"), "changes": result.get("changes")}


@router.post("/v1/admin/companies/{company_id}/automation/held/discard")
def discard_held_crawl(company_id: str):
    """Discards a held crawl; search keeps the catalog it has."""
    from ..services.automation_service import automation_service
    try:
        return automation_service.discard_held(company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))




async def _do_ingest(request: Request, company_id: str) -> Dict[str, Any]:
    cid = str(company_id or "").strip().lower()
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    try:
        body = await request.json()
    except Exception:
        body = {}

    items = body if isinstance(body, list) else body.get("items", []) if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise HTTPException(status_code=400, detail="'items' must be a list of product/catalog objects")
    # Copying the catalog forward, writing and indexing take seconds; off the event loop.
    return await run_in_threadpool(_stage_and_ingest, cid, items)


def _stage_and_ingest(cid: str, items: List[Any]) -> Dict[str, Any]:
    import json
    from pathlib import Path
    from ..core.config import settings
    from ..services.catalog_storage import prepare_run

    # Stage the manual items in a fresh crawl version so they are promoted the
    # same way as a crawl: carry every existing vendor forward (vendors=[] copies
    # them all), append the manual items under a "manual" vendor, then publish.
    run_root = prepare_run(settings.OUT_ROOT, cid, [])
    vendor_dir = Path(run_root) / "companies" / cid / "manual"
    vendor_dir.mkdir(parents=True, exist_ok=True)
    out_file = vendor_dir / "products.jsonl"

    count = 0
    with open(out_file, "a", encoding="utf-8") as f:
        for it in items:
            if isinstance(it, dict):
                it["company_id"] = cid
                it.setdefault("vendor", "manual")
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
                count += 1

    from ..services.automation_service import automation_service
    ingest = automation_service.ingest_now(cid, out_root=str(run_root))
    return {
        "ok": True,
        "company_id": cid,
        "ingested_count": count,
        "storage_path": str(out_file),
        "indexed": int(ingest.get("ingested") or 0),
        "published": bool(ingest.get("ok")),
        "message": f"Successfully ingested {count} items into catalog index for company '{cid}'.",
    }


@router.post("/v1/catalogs/ingest")
async def ingest_company_catalog_query(
    request: Request,
    company_id: str = Query(...),
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
):
    return await _do_ingest(request, company_id)


@router.post("/v1/admin/companies/{company_id}/ingest")
async def ingest_company_catalog_path(
    request: Request,
    company_id: str,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
):
    return await _do_ingest(request, company_id)
