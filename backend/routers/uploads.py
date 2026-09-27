"""Upload PDF, Word, Excel and CSV files into a catalog index or a content source.

A file is sent as the raw request body, one request per file, so no multipart parser
is needed and the portal can report each file's upload progress on its own.
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ..services import upload_service
from ..services.upload_service import UploadError

router = APIRouter(tags=["Uploads"])


class MappingPayload(BaseModel):
    mapping: Dict[str, str]
    company_id: Optional[str] = None


def _company(request: Request) -> str:
    company_id = request.state.company_id or ""
    if not company_id:
        raise HTTPException(status_code=400, detail="Open a company to upload files")
    return company_id


def _refused(exc: UploadError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


def _publish(company_id: str) -> Dict[str, Any]:
    from ..services.company_publish import publish_company

    return publish_company(company_id)


@router.post("/v1/admin/uploads")
async def upload_file(request: Request, index: str = Query(..., min_length=1), filename: str = Query(..., min_length=1), product_id: str = Query(default='', max_length=512)):
    company_id = _company(request)
    from pathlib import Path
    from pipeline.crawler.media import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
    extension = Path(filename).suffix.lower()
    if extension in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
        from ..services import media_provider, media_service
        import tempfile
        limit = media_provider.IMAGE_LIMIT if extension in IMAGE_EXTENSIONS else media_provider.VIDEO_LIMIT
        declared = request.headers.get('content-length') or ''
        if declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, 'הקובץ חורג ממגבלת המדיה')
        try:
            media_service.require_space(company_id, int(declared) if declared.isdigit() else limit)
        except media_provider.MediaError as exc:
            raise HTTPException(507, str(exc))
        with tempfile.TemporaryDirectory(dir=media_service._temporary_root(company_id)) as tmp:
            path = Path(tmp) / ('upload' + extension)
            size = 0
            with path.open('wb') as handle:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, 'הקובץ חורג ממגבלת המדיה')
                    await run_in_threadpool(handle.write, chunk)
            try:
                meta = await run_in_threadpool(upload_service.upload_history.save_media_upload, company_id, index, filename, path, product_id)
                await run_in_threadpool(media_service.sync_sources, company_id)
                return {'ok': True, 'upload': meta}
            except UploadError as exc:
                raise _refused(exc)
    declared = request.headers.get("content-length") or ""
    if declared.isdigit() and int(declared) > upload_service.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="הקובץ גדול מ-50MB")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > upload_service.MAX_UPLOAD_BYTES:
            raise HTTPException(413, 'הקובץ גדול מ־50MB')
        chunks.append(chunk)
    data = b''.join(chunks)
    try:
        # Through the history adapter, so the change is recorded with who made it; the
        # actor is copied into the worker thread with the rest of the request context.
        meta = await run_in_threadpool(upload_service.upload_history.save_upload, company_id, index, filename, data, product_id)
        body: Dict[str, Any] = {"ok": True, "upload": meta}
        if meta.get("status") == "needs_mapping":
            body["preview"] = await run_in_threadpool(upload_service.preview, company_id, meta["file_id"])
    except UploadError as exc:
        raise _refused(exc)
    return body


@router.get("/v1/admin/uploads")
def list_uploads(request: Request, index: Optional[str] = Query(default=None)):
    company_id = _company(request)
    try:
        return {"ok": True, "items": upload_service.list_uploads(company_id, index), "fields": upload_service.field_options()}
    except UploadError as exc:
        raise _refused(exc)


@router.get("/v1/admin/uploads/{file_id}/preview")
def upload_preview(request: Request, file_id: str):
    company_id = _company(request)
    try:
        return {"ok": True, "upload": upload_service.get_upload(company_id, file_id),
                "preview": upload_service.preview(company_id, file_id)}
    except UploadError as exc:
        raise _refused(exc)


@router.post("/v1/admin/uploads/{file_id}/mapping")
def upload_mapping(request: Request, file_id: str, payload: MappingPayload):
    company_id = _company(request)
    try:
        return {"ok": True, "upload": upload_service.upload_history.apply_mapping(company_id, file_id, payload.mapping)}
    except UploadError as exc:
        raise _refused(exc)


@router.post("/v1/admin/uploads/publish")
def publish_uploads(request: Request):
    return _publish(_company(request))


@router.delete("/v1/admin/uploads/{file_id}")
def delete_upload(request: Request, file_id: str):
    company_id = _company(request)
    try:
        meta = upload_service.upload_history.delete_upload(company_id, file_id)
    except UploadError as exc:
        raise _refused(exc)
    return {"ok": True, "deleted": meta, **{key: value for key, value in _publish(company_id).items() if key != "ok"}}
