"""Media management and authenticated source viewing; never public file hosting."""
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ..core.security import authorize_catalog, authorize_management
from ..services import media_service as service

router = APIRouter(tags=['Media knowledge'])


def scope(request):
    cid = request.state.company_id
    principal = request.state.principal
    if not cid or principal.role == 'anonymous':
        raise HTTPException(401, 'יש להיכנס לחברה כדי לצפות במדיה')
    return cid, principal


def lookup(request, mid):
    cid, principal = scope(request)
    try:
        return cid, service.get_asset(cid, mid, principal.sources)
    except KeyError:
        raise HTTPException(404, 'המדיה אינה זמינה')
    except PermissionError:
        raise HTTPException(403, 'אין הרשאה למקור זה')


@router.get('/v1/media/companies/{company_id}', dependencies=[Depends(authorize_catalog)])
def inventory(request: Request, company_id: str, index: str = ''):
    cid, principal = scope(request)
    from ..services.presentation_service import inventory as presentations
    from ..services.index_service import index_service
    from ..services.company_service import company_service
    from pipeline.crawler.collection import normalize
    from pipeline.crawler.utils import safe_filename
    kinds = company_service.company_data_types(cid)
    sources = [{'name': r['name'], 'storage_name': safe_filename(r['name']), 'kind': r['kind'], 'media_enabled': r.get('media_enabled', False),
                'crawl_content_types': normalize(r.get('crawl_content_types'))} for r in index_service.get_indexes(cid)
               if r['kind'] in kinds and (principal.sources is None or r['name'].lower() in {s.lower() for s in principal.sources})
               and (not index or r['name'].lower() == index.lower())]
    from ..services.crawler_service import crawler_service
    from ..services.catalog_storage import active_company_dir
    from ..core.config import settings
    import json
    status = crawler_service.get_status(tail_lines=0, company_id=cid)
    run_root = crawler_service.get_output_root(cid)
    run_dir = Path(run_root) / 'companies' / cid if run_root else None
    for source in sources:
        path = (run_dir if run_dir and run_dir.exists() else active_company_dir(settings.OUT_ROOT, cid)) / source['storage_name'] / 'report.json'
        try:
            if run_dir and status.started_at and path.stat().st_mtime < status.started_at:
                continue  # A copied report describes an earlier crawl, not this run.
            report = json.loads(path.read_text(encoding='utf-8'))
            source['crawl_summary'] = {k: report.get(k) for k in ('pages_crawled', 'downloads', 'downloads_completed', 'downloads_failed', 'fetch_failures', 'finish_reason')}
            if not status.running and status.stopped:
                source['crawl_summary']['finish_reason'] = 'stopped'
        except (OSError, ValueError):
            pass
    # Built from plain values, and several megabytes for a large tenant: answered directly, since
    # converting a dictionary that size to JSON-compatible types first took longer than the query.
    from ..services.knowledge_inventory import inventory as saved_inventory
    return JSONResponse({'items': service.list_assets(cid, index, principal.sources), 'usage': service.usage(cid),
                         **saved_inventory(cid, [source['name'] for source in sources]),
                         'sources': sources,
                         'presentations': presentations(cid, index, principal.sources),
                         'config': service.public_config(cid)})


@router.get('/v1/media/companies/{company_id}/originals/{file_id}/file', dependencies=[Depends(authorize_catalog)])
def original_file(request: Request, company_id: str, file_id: str):
    from ..services import knowledge_inventory, upload_service
    from ..services.index_service import index_service
    cid, principal = scope(request)
    if company_id != cid:
        raise HTTPException(404, 'הקובץ אינו זמין')
    names = [row['name'] for row in index_service.get_indexes(cid)
             if principal.sources is None or row['name'].lower() in {s.lower() for s in principal.sources}]
    try:
        path, filename = knowledge_inventory.original(cid, file_id, names)
    except upload_service.UploadError as exc:
        raise HTTPException(exc.status, str(exc))
    return FileResponse(path, filename=filename, headers={'Cache-Control': 'private, no-store',
                        'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; sandbox"})


@router.get('/v1/media/companies/{company_id}/{mid}/{variant}', dependencies=[Depends(authorize_catalog)])
def file(request: Request, company_id: str, mid: str, variant: str):
    cid, row = lookup(request, mid)
    import json
    asset = json.loads(row['descriptor'])
    preview = service.root(cid) / 'previews' / f'{mid}.jpg'
    if variant == 'file' and asset['provider'] == 'presentation_video':
        import tempfile
        from starlette.background import BackgroundTask
        from ..services.media_provider import prepare_local, MediaError
        import shutil
        temporary = tempfile.mkdtemp(dir=service._temporary_root(cid))
        path = Path(temporary) / ('video' + Path(asset['part']).suffix.lower())
        try:
            service.require_space(cid, 250_000_000)
            prepare_local(asset, path)
        except (OSError, ValueError, MediaError):
            shutil.rmtree(temporary)
            raise HTTPException(404, 'הסרטון אינו זמין')
        return FileResponse(path, headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'},
                            background=BackgroundTask(shutil.rmtree, temporary))
    if variant == 'thumbnail' or (variant == 'file' and asset['provider'] in {'pdf', 'docx', 'presentation'}):
        path = preview
    elif variant == 'file' and asset.get('upload_id') and asset.get('local_path'):
        from ..services.upload_service import uploads_root
        path = Path(asset['local_path']).resolve()
        if not path.is_relative_to(uploads_root(cid).resolve()):
            raise HTTPException(404, 'קובץ לא נמצא')
    else:
        raise HTTPException(404, 'המקור זמין רק באתר המקורי')
    if not path.is_file():
        raise HTTPException(404, 'הקובץ אינו זמין')
    return FileResponse(path, headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
                                      'Content-Security-Policy': "default-src 'none'; media-src 'self'; img-src 'self'"})


class Config(BaseModel):
    model: str | None = None
    daily_images: int | None = Field(default=None, ge=1, le=10000)
    daily_video_minutes: int | None = Field(default=None, ge=1, le=1440)
    api_key: str | None = Field(default=None, max_length=1024)


@router.put('/v1/admin/media/config', dependencies=[Depends(authorize_management)])
def configure(request: Request, body: Config):
    cid, principal = scope(request)
    try:
        return service.save_config(cid, body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post('/v1/admin/media/test', dependencies=[Depends(authorize_management)])
def test(request: Request):
    cid, principal = scope(request)
    try:
        return service.verify(cid)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class Action(BaseModel):
    operation: str


@router.post('/v1/admin/media/{mid}/action', dependencies=[Depends(authorize_management)])
def action(request: Request, mid: str, body: Action):
    cid, row = lookup(request, mid)
    try:
        service.action(cid, mid, body.operation)
        service.publish_dirty(cid, force=True)
        return {'ok': True}
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class Enable(BaseModel):
    enabled: bool


class CrawlScope(BaseModel):
    content_types: list[str] = Field(max_length=6)


@router.put('/v1/admin/media/crawl-scope', dependencies=[Depends(authorize_management)])
def crawl_scope(request: Request, body: CrawlScope, index: str):
    from ..services.index_service import index_service
    from pipeline.crawler.collection import normalize
    cid, _ = scope(request)
    rows = index_service.get_indexes(cid)
    selected = next((r for r in rows if r['name'].lower() == index.lower()), None)
    if selected is None:
        raise HTTPException(404, 'אינדקס לא נמצא')
    try:
        selected['crawl_content_types'] = normalize(body.content_types)
        index_service.save_indexes(cid, rows)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {'ok': True}


@router.put('/v1/admin/media/index', dependencies=[Depends(authorize_management)])
def enable(request: Request, body: Enable, index: str):
    from ..services.index_service import index_service
    cid, principal = scope(request)
    rows = index_service.get_indexes(cid)
    selected = next((r for r in rows if r['name'].lower() == index.lower()), None)
    if selected is None:
        raise HTTPException(404, 'אינדקס לא נמצא')
    selected['media_enabled'] = body.enabled
    try:
        index_service.save_indexes(cid, rows)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    service.sync_sources(cid)
    service.publish_dirty(cid, force=True)
    return {'ok': True}
