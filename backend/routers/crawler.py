"""Crawler control router (supporting legacy endpoints + modern /api/v1/crawler)."""

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse

from ..core.config import settings
from ..schemas.crawler import CrawlerControlRequest, CrawlerLogResponse, CrawlerRunRequest, CrawlerStatusResponse
from ..services.crawler_service import crawler_service
from ..services.company_service import company_service

router = APIRouter(tags=["Crawler Control"])


@router.post("/api/run")
@router.post("/api/v1/crawler/run")
def run_crawler(request: Request, req: CrawlerRunRequest):
    req.company_id = request.state.company_id or None
    if not request.state.principal.is_operator and req.extra_args:
        raise HTTPException(status_code=403, detail="Extra crawler arguments require operator credentials")
    try:
        if req.company_id:
            from ..services.automation_service import automation_service
            res = automation_service.start_live(req)
        else:
            res = crawler_service.start_crawl(req)
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/stop")
@router.post("/api/run/stop")
@router.post("/api/v1/crawler/stop")
def stop_crawler(request: Request, req: Optional[CrawlerControlRequest] = None):
    try:
        res = crawler_service.stop_crawl(company_id=request.state.company_id or None)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"ok": True, **res}


@router.post("/api/pause")
@router.post("/api/run/pause")
@router.post("/api/v1/crawler/pause")
def pause_crawler(request: Request, req: Optional[CrawlerControlRequest] = None):
    try:
        res = crawler_service.pause_crawl(company_id=request.state.company_id or None)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"ok": True, **res}


@router.post("/api/resume")
@router.post("/api/run/resume")
@router.post("/api/v1/crawler/resume")
def resume_crawler(request: Request, req: Optional[CrawlerControlRequest] = None):
    try:
        res = crawler_service.resume_crawl(company_id=request.state.company_id or None)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"ok": True, **res}


@router.get("/api/run/state")
@router.get("/api/status", response_model=CrawlerStatusResponse)
@router.get("/api/v1/crawler/status", response_model=CrawlerStatusResponse)
def get_crawler_status(
    request: Request,
    tail_lines: int = Query(default=100, ge=0, le=1000),
    company_id: Optional[str] = Query(default=None),
):
    status = crawler_service.get_status(tail_lines=tail_lines, company_id=request.state.company_id or None)
    return {
        "ok": True,
        "running": status.running,
        "paused": status.paused,
        "stopped": status.stopped,
        "active_company_id": status.active_company_id,
        "started_at": status.started_at,
        "started_at_epoch": status.started_at,
        "elapsed_sec": status.elapsed_sec,
        "exit_code": status.last_exit_code,
        "last_exit_code": status.last_exit_code,
        "last_command": status.last_command,
        "log_path": status.log_path,
        "log_tail": status.log_tail,
        "pause_requested": status.paused,
        "stop_requested": status.stopped,
    }


@router.get("/api/run/logs")
@router.get("/api/logs")
@router.get("/api/v1/crawler/logs")
def get_crawler_logs(
    request: Request,
    tail: int = Query(default=220, ge=1, le=5000),
    limit: int = Query(default=500, ge=1, le=5000),
    company_id: Optional[str] = Query(default=None),
):
    num_lines = tail if tail else limit
    lines = crawler_service.get_logs(limit=num_lines, company_id=request.state.company_id or None)
    return {
        "ok": True,
        "lines": lines,
        "line_count": len(lines),
        "text": "\n".join(lines),
    }


@router.get("/api/products/live")
def get_live_products(
    request: Request,
    company_id: Optional[str] = Query(default=None),
    vendor: Optional[str] = Query(default=None),
    limit: int = Query(default=300, ge=1, le=100000),
):
    """Retrieve recently extracted products for the company workspace or global."""
    from ..services.catalog_storage import active_company_dir, catalog_files

    company_id = request.state.company_id or None
    curation = _curation(company_id)
    products: List[Dict[str, Any]] = []
    vendors_found: List[str] = []

    if company_id:
        run_root = crawler_service.get_output_root(company_id)
        run_dir = Path(run_root) / "companies" / company_id if run_root else None
        # Publishing turns the run's folder into the active catalog, so the run path
        # stops existing the moment a crawl finishes. Read the published copy then,
        # instead of reporting that nothing was captured.
        base = run_dir if run_dir is not None and run_dir.exists() else active_company_dir(settings.OUT_ROOT, company_id)
        search_dirs = [base]
    else:
        search_dirs = [settings.OUT_ROOT]

    for base_dir in search_dirs:
        if not base_dir.exists():
            continue
        # One level down: an index's folder also holds thousands of cached pages, and a
        # recursive search walked all of them on every poll of the crawl screen.
        p_files = list(base_dir.glob("*/products.jsonl")) if company_id else catalog_files(settings.OUT_ROOT)
        # Sort files so roborock or the requested vendor comes first if relevant
        if vendor:
            p_files.sort(key=lambda p: 0 if p.parent.name.lower() == vendor.lower() else 1)

        for p_file in p_files:
            v_name = p_file.parent.name
            if v_name.startswith("_"):
                continue
            if v_name not in vendors_found:
                vendors_found.append(v_name)
            if vendor and v_name.lower() != vendor.lower():
                continue
            from ..services.catalog_quality import read_catalog

            # Parsed once per version of the file and shared between requests; rows are
            # not modified here (annotate_curation copies the ones it marks).
            rows, _ = read_catalog(p_file)
            products.extend({"vendor": v_name, "data": annotate_curation(curation, "product", row)} for row in rows)
        if products:
            break

    status = crawler_service.get_status(tail_lines=0, company_id=company_id)
    return {
        "ok": True,
        "products": products[:limit],
        "total_products": len(products),
        "selected_vendors": vendors_found,
        "running": status.running,
    }


@router.get("/api/logs/raw", response_class=PlainTextResponse)
def get_raw_crawler_logs(request: Request):
    status = crawler_service.get_status(tail_lines=0, company_id=request.state.company_id or None)
    if status.log_path and os.path.exists(status.log_path):
        with open(status.log_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    return "\n".join(crawler_service.get_logs(limit=1000, company_id=request.state.company_id or None))


def _curation(company_id: Optional[str]):
    """The company's removals and edits, so the tables show rows as search holds them."""
    from ..services.curation_service import CurationError, load

    if not company_id:
        return None
    try:
        return load(company_id)
    except CurationError:
        return None


def annotate_curation(curation, kind: str, row: Dict[str, Any]) -> Dict[str, Any]:
    from ..services.curation_service import annotate

    return annotate(curation, kind, row) if isinstance(row, dict) else row


def _page_files(request: Request) -> List[Tuple[str, Path]]:
    """(source name, pages.jsonl) for the caller: the running crawl's pages, else the
    published ones, plus the files uploaded into its content sources."""
    from ..services.catalog_storage import active_company_dir

    company_id = request.state.company_id or None
    if company_id:
        run_root = crawler_service.get_output_root(company_id)
        run_dir = Path(run_root) / "companies" / company_id if run_root else None
        status = crawler_service.get_status(tail_lines=0, company_id=company_id)
        abandoned = not status.running and (status.stopped or status.last_exit_code not in (None, 0))
        # Publishing turns the run's folder into the active catalog, so the run path
        # stops existing the moment a crawl finishes. Read the published copy then,
        # instead of reporting that nothing was captured.
        # Keep interrupted drafts on disk for recovery, but display last-good pages.
        base = run_dir if not abandoned and run_dir is not None and run_dir.exists() else active_company_dir(settings.OUT_ROOT, company_id)
    else:
        base = settings.OUT_ROOT
    # A company's sources sit one level down; searching deeper walks the page caches.
    pattern = "*/pages.jsonl" if company_id else "**/pages.jsonl"
    files = [(path.parent.name, path) for path in sorted(base.glob(pattern))
             if not path.parent.name.startswith("_")] if base.exists() else []
    if company_id:
        from ..services.upload_service import UploadError, upload_page_files
        try:
            files.extend(upload_page_files(company_id))
        except UploadError:
            pass
    return files


def _page_rows(page_file: Path):
    try:
        with open(page_file, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


_SUMMARY_CACHE: Dict[str, Tuple[int, int, List[Dict[str, Any]]]] = {}
_SUMMARY_LOCK = threading.Lock()


def _page_summaries(page_file: Path) -> List[Dict[str, Any]]:
    """A pages file's rows without their Markdown, parsed once per version of the file.

    The crawl screen asks for the list every few seconds. Parsing megabytes of page
    text each time took about a second, and held up every other request meanwhile.
    The rows are shared between requests and must not be modified by callers."""
    try:
        stat = page_file.stat()
    except OSError:
        return []
    key = str(page_file)
    with _SUMMARY_LOCK:
        cached = _SUMMARY_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    rows = [{name: value for name, value in row.items() if name != "markdown"} for row in _page_rows(page_file)]
    with _SUMMARY_LOCK:
        if len(_SUMMARY_CACHE) > 256:
            _SUMMARY_CACHE.clear()
        _SUMMARY_CACHE[key] = (stat.st_mtime_ns, stat.st_size, rows)
    return rows


def _is_pdf_page(row: Dict[str, Any]) -> bool:
    url = str(row.get("url") or "").split("#", 1)[0].split("?", 1)[0]
    return row.get("source") == "pdf" or url.lower().endswith(".pdf")


@router.get("/api/pages/live")
def get_live_pages(
    request: Request,
    company_id: Optional[str] = Query(default=None),
    vendor: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=100000),
    include_text: bool = Query(default=True),
):
    """Pages captured by a content source, for the crawl screen.

    The catalog equivalent reads every file in full before slicing; this stops once
    it has what was asked for, because a content crawl can hold far more text per
    row than a product does. ``include_text=false`` leaves the Markdown out, so the
    screen can list every page and fetch one page's text when it is opened.
    """
    company_id = request.state.company_id or None
    curation = _curation(company_id)
    pages: List[Dict[str, Any]] = []
    sources_found: List[str] = []
    source_counts: Dict[str, int] = {}
    total = 0
    pdf_pages = 0

    for source_name, page_file in _page_files(request):
        if source_name not in sources_found:
            sources_found.append(source_name)
        if vendor and source_name.lower() != vendor.lower():
            continue
        for row in (_page_rows(page_file) if include_text else _page_summaries(page_file)):
            row = annotate_curation(curation, "page", row)
            total += 1
            is_pdf = _is_pdf_page(row)
            pdf_pages += is_pdf
            kind = "pdf" if is_pdf else str(row.get("source") or "")
            source_counts[kind] = source_counts.get(kind, 0) + 1
            if len(pages) < limit:
                data = row if include_text else {key: value for key, value in row.items() if key != "markdown"}
                pages.append({"vendor": source_name, "data": {**data, "is_pdf": is_pdf}})

    status = crawler_service.get_status(tail_lines=0, company_id=company_id)
    return {
        "ok": True,
        "pages": pages,
        "total_pages": total,
        "pdf_pages": pdf_pages,
        "source_counts": source_counts,
        "selected_vendors": sources_found,
        "running": status.running,
    }


@router.get("/api/pages/text")
def get_page_text(request: Request, url: str = Query(..., min_length=1), vendor: Optional[str] = Query(default=None)):
    """One captured page with its Markdown, for the page preview."""
    for source_name, page_file in _page_files(request):
        if vendor and source_name.lower() != vendor.lower():
            continue
        row = _page_by_url(page_file, url)
        if row is not None:
            shown = annotate_curation(_curation(request.state.company_id or None), "page", row)
            return {"ok": True, "vendor": source_name, "data": {**shown, "is_pdf": _is_pdf_page(row)}}
    raise HTTPException(status_code=404, detail="Page not found")


_OFFSET_CACHE: Dict[str, Tuple[int, int, Dict[str, int]]] = {}


def _page_by_url(page_file: Path, url: str) -> Optional[Dict[str, Any]]:
    """One page's row, read at its byte offset. Opening a page used to parse every page
    of every file, Markdown included, to find it; the offsets are indexed once per
    version of the file."""
    try:
        stat = page_file.stat()
    except OSError:
        return None
    key = str(page_file)
    with _SUMMARY_LOCK:
        cached = _OFFSET_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        offsets = cached[2]
    else:
        offsets = {}
        try:
            with open(page_file, "rb") as handle:
                position = handle.tell()
                for raw in iter(handle.readline, b""):
                    try:
                        found = json.loads(raw.decode("utf-8", errors="replace"))
                    except ValueError:
                        found = None
                    if isinstance(found, dict) and found.get("url"):
                        offsets.setdefault(str(found["url"]), position)
                    position = handle.tell()
        except OSError:
            return None
        with _SUMMARY_LOCK:
            if len(_OFFSET_CACHE) > 256:
                _OFFSET_CACHE.clear()
            _OFFSET_CACHE[key] = (stat.st_mtime_ns, stat.st_size, offsets)
    if url not in offsets:
        return None
    try:
        with open(page_file, "rb") as handle:
            handle.seek(offsets[url])
            row = json.loads(handle.readline().decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    return row if isinstance(row, dict) and row.get("url") == url else None
