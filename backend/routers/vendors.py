"""Vendors configuration, company indexes, and scraper test sandbox router."""

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, HttpUrl

from ..schemas.vendor import ScraperTestRequest, ScraperTestResponse
from ..services.vendor_service import vendor_service
from ..services.index_service import index_service
from ..services.company_service import company_service

router = APIRouter(tags=["Vendors & Scraper Sandbox"])


def _company_payload(company_id: str, records: list) -> dict:
    company = company_service.get_company(company_id) or {}
    return {
        "ok": True,
        "vendors": records,
        "indexes": records,
        "count": len(records),
        "scoped_by_company": True,
        "company_id": company_id,
        "company_name": company.get("name") or company.get("company_name") or company_id,
        "config_path": str(index_service.indexes_file(company_id)),
    }


@router.get("/api/vendors")
@router.get("/api/v1/vendors")
@router.get("/api/v1/company-indexes")
def list_vendors(request: Request, company_id: Optional[str] = Query(default=None)):
    company_id = request.state.company_id or None
    if company_id:
        records = vendor_service.get_company_vendors(company_id)
        return _company_payload(company_id, records)
    all_vendors = vendor_service.get_all_vendors()
    return {"ok": True, "vendors": all_vendors, "count": len(all_vendors), "templates": True}


@router.get("/api/v1/index-templates")
def list_index_templates(request: Request):
    templates = index_service.get_templates()
    if not request.state.principal.is_operator:
        from ..services.configuration_history import redact
        templates = redact(templates)
    return {"ok": True, "templates": templates, "count": len(templates)}


@router.post("/api/vendors")
@router.post("/api/v1/vendors")
@router.post("/api/vendors/save")
@router.post("/api/v1/vendors/save")
async def save_vendors(request: Request, company_id: Optional[str] = Query(default=None)):
    # Read the JSON body explicitly. A bare `payload: Any` parameter is treated by
    # FastAPI as a query parameter (causing a 422 "payload required"), so index/vendor
    # saves must parse the request body directly.
    try:
        payload = await request.json()
    except Exception:
        payload = None
    cid = request.state.company_id or company_id or None
    records = payload
    if isinstance(payload, dict):
        cid = str(payload.get("company_id") or cid or "").strip() or None
        records = payload['vendors'] if 'vendors' in payload else payload['indexes'] if 'indexes' in payload else payload
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list):
        raise HTTPException(status_code=400, detail="vendors must be a list")

    try:
        if cid:
            saved = vendor_service.save_company_vendors(cid, records)
            return _company_payload(cid, saved)
        vendor_service.save_vendors(records)
        return {"ok": True, "count": len(records)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/v1/vendors/test-scrape", response_model=ScraperTestResponse)
def test_vendor_scrape(req: ScraperTestRequest):
    return vendor_service.test_scraper(req)


class PagePreviewRequest(BaseModel):
    url: HttpUrl
    min_words: int = Field(default=25, ge=0, le=2000)


@router.post("/api/v1/content/preview-page")
def preview_content_page(req: PagePreviewRequest, request: Request):
    """Fetches one page and returns it as Markdown, without creating a source.

    This is how an operator checks whether a site is worth crawling: a content site
    may hold its text in an embedded payload rather than the served DOM, and the
    only reliable way to know is to look at what comes back.
    """
    from ..services.content_preview import fetch_page_markdown

    try:
        return {"ok": True, **fetch_page_markdown(str(req.url), min_words=req.min_words)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not read the page: {exc}")
