"""Vendors configuration, company indexes, and scraper test sandbox router."""

from typing import Optional
from pipeline.source_auth import public_source

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, HttpUrl

from ..schemas.vendor import ScraperTestRequest, ScraperTestResponse
from ..services.vendor_service import vendor_service
from ..services.index_service import index_service
from ..services.company_service import company_service

router = APIRouter(tags=["Vendors & Scraper Sandbox"])


def _browser_spec(request, name):
    from pipeline.config import SiteConfig
    from pipeline.crawler.local_browser import specification
    cid = request.state.company_id
    if not cid or not company_service.get_company_features(cid).get('auth_crawling_enabled', True):
        raise HTTPException(403, detail='Source browser access is unavailable')
    row = next((item for item in index_service.get_indexes(cid) if item['name'] == name), None)
    if row is None:
        raise HTTPException(404, detail='Source browser source not found')
    cfg = SiteConfig(name=row['name'], start_urls=row['start_urls'], auth_config=row.get('auth_config'),
                     access_header=row.get('access_header'), min_words=row.get('min_words', 25))
    return specification(cid, cfg), row


@router.get('/api/v1/source-browser/status')
def source_browser_status(request: Request, index: str = Query()):
    from pipeline.crawler.local_browser import status
    spec, row = _browser_spec(request, index)
    return {**status(spec), 'enabled': bool(row.get('local_browser_enabled'))}


class BrowserResourcePayload(BaseModel):
    url: str = Field(max_length=4096)
    kind: str = Field(pattern='^(image|video|document|link|embed)$')
    label: str = Field(default='', max_length=1000)
    data: str = Field(default='', max_length=2800000)
    reason: str = Field(default='', max_length=100)
    upload_id: str = Field(default='', pattern='^([a-f0-9]{32})?$')


class BrowserQuestionAnswer(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=20000)
    provenance: str = Field(pattern='^(visible_details|source_faq_schema)$')


class BrowserCapturePayload(BaseModel):
    url: str = Field(max_length=2048)
    title: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=100, max_length=1000000)
    resources: list[BrowserResourcePayload] | None = Field(default=None, max_length=600)
    hierarchy: list[str] = Field(default_factory=list, max_length=30)
    questions_answers: list[BrowserQuestionAnswer] = Field(default_factory=list, max_length=200)


class KnowledgeNode(BaseModel):
    url: str = Field(max_length=2048)
    title: str = Field(max_length=500)
    kind: str = Field(pattern='^(folder|article)$')


class KnowledgeEdge(BaseModel):
    parent: str = Field(max_length=2048)
    child: str = Field(max_length=2048)


class KnowledgeStructure(BaseModel):
    root_url: str = Field(max_length=2048)
    completed: bool = False
    nodes: list[KnowledgeNode] = Field(max_length=5000)
    edges: list[KnowledgeEdge] = Field(max_length=20000)


@router.post('/api/v1/source-browser/structure')
def save_knowledge_structure(request: Request, payload: KnowledgeStructure, index: str = Query()):
    from ..services.knowledge_structure import save
    spec, _ = _browser_spec(request, index)
    try:
        return save(spec['company'], index, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from None


@router.get('/api/v1/source-browser/export')
def export_source_knowledge(request: Request, index: str = Query()):
    from fastapi.responses import StreamingResponse
    from ..services.knowledge_migration import export_source
    spec, _ = _browser_spec(request, index)
    return StreamingResponse(export_source(spec['company'], index), media_type='application/zip',
                             headers={'Content-Disposition': 'attachment; filename="indexify-kms-export.zip"',
                                      'Cache-Control': 'no-store'})


@router.post('/api/v1/source-browser/capture')
def capture_source_article(request: Request, payload: BrowserCapturePayload, index: str = Query()):
    from ..services.browser_capture import save
    spec, _ = _browser_spec(request, index)
    try:
        return {'ok': True, 'upload': save(spec['company'], index, payload), 'partial': True}
    except ValueError:
        raise HTTPException(400, detail='Source browser source not found') from None


class OriginalTransferPayload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    size: int = Field(gt=0, le=250000000)
    source_url: str = Field(max_length=2048)


@router.post('/api/v1/source-browser/files')
def begin_original_transfer(request: Request, payload: OriginalTransferPayload, index: str = Query()):
    from ..services.migration_transfer import begin
    spec, _ = _browser_spec(request, index)
    try:
        return begin(spec['company'], index, payload.filename, payload.size, payload.source_url)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from None


@router.put('/api/v1/source-browser/files/{transfer}')
async def append_original_transfer(request: Request, transfer: str, index: str = Query(), offset: int = Query(ge=0)):
    from ..services.migration_transfer import append, CHUNK_LIMIT
    from starlette.concurrency import run_in_threadpool
    spec, _ = _browser_spec(request, index)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > CHUNK_LIMIT:
            raise HTTPException(413, detail='הקובץ נשלח במקטע גדול מדי')
        data.extend(chunk)
    try:
        return await run_in_threadpool(append, spec['company'], index, transfer, offset, bytes(data))
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from None


@router.post('/api/v1/source-browser/files/{transfer}/finish')
def finish_original_transfer(request: Request, transfer: str, index: str = Query()):
    from ..services.migration_transfer import finish
    spec, _ = _browser_spec(request, index)
    try:
        return {'upload': finish(spec['company'], index, transfer)}
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from None


@router.delete('/api/v1/source-browser/files/{transfer}')
def cancel_original_transfer(request: Request, transfer: str, index: str = Query()):
    from ..services.migration_transfer import cancel
    spec, _ = _browser_spec(request, index)
    try:
        return cancel(spec['company'], index, transfer)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from None


@router.post('/api/v1/source-browser/{action}')
def source_browser_command(request: Request, action: str, index: str = Query()):
    from pipeline.crawler.local_browser import enqueue, status
    from pipeline.source_auth import SourceLoginError
    if action not in {'open', 'verify', 'close', 'enable'}:
        raise HTTPException(404, detail='Source browser command not found')
    spec, row = _browser_spec(request, index)
    current = status(spec)
    if action in {'open', 'verify'} and current.get('retry_after', 0):
        raise HTTPException(429, detail='Source browser is cooling down',
                            headers={'Retry-After': str(current['retry_after'])})
    try:
        if action == 'enable':
            current = status(spec)
            if not current['available'] and not current['byparr_available']:
                raise SourceLoginError('Service unavailable')
            job = ''
        else:
            job = enqueue(spec, action)
    except SourceLoginError:
        raise HTTPException(503, detail='Local source browser is unavailable') from None
    if action in {'open', 'enable'} and not row.get('local_browser_enabled'):
        records = index_service.get_indexes(spec['company'])
        for item in records:
            if item['name'] == index:
                item['local_browser_enabled'] = True
        index_service.save_indexes(spec['company'], records)
    return {'ok': True, 'job_id': job, 'state': 'queued'}


def _company_payload(company_id: str, records: list) -> dict:
    company = company_service.get_company(company_id) or {}
    return {
        "ok": True,
        "vendors": [public_source(row) for row in records],
        "indexes": [public_source(row) for row in records],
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
    return {"ok": True, "vendors": [public_source(row) for row in all_vendors], "count": len(all_vendors), "templates": True}


@router.get("/api/v1/index-templates")
def list_index_templates(request: Request):
    templates = [public_source(row) for row in index_service.get_templates()]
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
