"""Search, recommendation, and catalog ingestion router."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Header, HTTPException, Query, Request

from ..core.config import settings
from ..core.security import get_client_ip, is_ip_allowed
from ..schemas.search import ProductItem, RecommendRequest, SearchRequest, SearchResponse
from ..services.company_service import company_service
from ..services.search_service import search_service

router = APIRouter(tags=["Search & Retrieval"])


@router.post("/v1/admin/ingest")
@router.post("/api/v1/ingest")
def ingest_catalogs(request: Request, payload: Optional[Dict[str, Any]] = None):
    body = payload or {}
    if body.get("out_root") and not request.state.principal.is_operator:
        raise HTTPException(status_code=403, detail="Custom catalog paths require operator credentials")
    res = search_service.ingest_from_out(body.get("out_root"), company_id=request.state.company_id or None)
    return res


@router.get("/v1/search", response_model=SearchResponse)
@router.get("/api/v1/search", response_model=SearchResponse)
def get_search(
    request: Request,
    q: str = Query(default=""),
    vendors: Optional[str] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
    company_id: Optional[str] = Query(default=None),
    x_company_id: Optional[str] = Header(default=None, alias="x-company-id"),
):
    target_company = request.state.company_id or None
    vendor_list = [v.strip() for v in vendors.split(",") if v.strip()] if vendors else None
    req = SearchRequest(q=q, vendors=vendor_list, limit=limit, company_id=target_company)
    return search_service.search(req)


@router.post("/v1/agent/search", response_model=SearchResponse)
@router.get("/v1/agent/search", response_model=SearchResponse)
@router.post("/api/v1/search/agent", response_model=SearchResponse)
def agent_search(
    request: Request,
    req: Optional[SearchRequest] = None,
    q: Optional[str] = Query(default=None),
    brand_hint: Optional[str] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
    company_id: Optional[str] = Query(default=None),
    x_company_id: Optional[str] = Header(default=None, alias="x-company-id"),
):
    if req is None:
        req = SearchRequest(q=q or "", brand_hint=brand_hint, limit=limit, company_id=company_id)
    
    target_company = request.state.company_id or None
    req.company_id = target_company
    return search_service.search(req)


@router.post("/v1/recommend", response_model=SearchResponse)
@router.post("/api/v1/recommend", response_model=SearchResponse)
def get_recommendations(
    request: Request,
    req: RecommendRequest,
    x_company_id: Optional[str] = Header(default=None, alias="x-company-id"),
):
    target_company = request.state.company_id or None
    search_req = SearchRequest(
        query=req.query,
        brand_hint=req.brand_hint,
        limit=req.limit,
        include_related=req.include_related,
        related_k=req.related_k,
        company_id=target_company,
    )
    return search_service.search(search_req)


# Company-scoped endpoints (e.g. /v1/company/{company_id}/...)
@router.get("/v1/company/{company_id}/health")
def company_health(company_id: str):
    company = company_service.get_company(company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    return {"ok": True, "company_id": company_id, "status": "healthy"}


@router.post("/v1/company/{company_id}/agent/search", response_model=SearchResponse)
@router.get("/v1/company/{company_id}/agent/search", response_model=SearchResponse)
def company_agent_search(
    company_id: str,
    req: Optional[SearchRequest] = None,
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
):
    company = company_service.get_company(company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    if req is None:
        req = SearchRequest(q=q or "", limit=limit, company_id=company_id)
    else:
        req.company_id = company_id

    return search_service.search(req)


@router.post("/v1/company/{company_id}/recommend", response_model=SearchResponse)
def company_recommend(company_id: str, req: RecommendRequest):
    company = company_service.get_company(company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    search_req = SearchRequest(
        query=req.query,
        brand_hint=req.brand_hint,
        limit=req.limit,
        include_related=req.include_related,
        related_k=req.related_k,
        company_id=company_id,
    )
    return search_service.search(search_req)
