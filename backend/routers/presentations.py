from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from ..core.security import authorize_catalog, authorize_management
from .media import scope
from ..services import presentation_service as service

router = APIRouter(tags=['Presentations'], dependencies=[Depends(authorize_catalog)])
admin_router = APIRouter(tags=['Presentations'], dependencies=[Depends(authorize_management)])


@admin_router.post('/v1/admin/presentations/{document}/retry')
def retry(request: Request, document: str):
    cid, principal = scope(request)
    try:
        service.retry(cid, document, principal.sources)
    except KeyError:
        raise HTTPException(404, 'המצגת אינה זמינה')
    return {'ok': True}


@router.get('/v1/presentations/companies/{company_id}/{document}/slides/{slide_id}')
def slide(request: Request, company_id: str, document: str, slide_id: str):
    cid, principal = scope(request)
    try:
        path = service.slide_preview(cid, document, slide_id, principal.sources)
    except KeyError:
        raise HTTPException(404, 'השקופית אינה זמינה או עדיין ממתינה להמרה')
    return FileResponse(path, media_type='image/png', headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
