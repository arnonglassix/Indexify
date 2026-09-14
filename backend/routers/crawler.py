"""Crawler control router (supporting legacy endpoints + modern /api/v1/crawler)."""

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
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
    limit: int = Query(default=300, ge=1, le=2000),
):
    """Retrieve recently extracted products for the company workspace or global."""
    from ..services.catalog_storage import active_company_dir, catalog_files

    company_id = request.state.company_id or None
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
        p_files = list(base_dir.glob("**/products.jsonl")) if company_id else catalog_files(settings.OUT_ROOT)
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
            try:
                with open(p_file, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = json.loads(line)
                            products.append({"vendor": v_name, "data": row})
                        except Exception:
                            continue
            except Exception:
                continue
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


@router.get("/api/pages/live")
def get_live_pages(
    request: Request,
    company_id: Optional[str] = Query(default=None),
    vendor: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
):
    """Pages captured by a content source, for the crawl screen.

    The catalog equivalent reads every file in full before slicing; this stops once
    it has what was asked for, because a content crawl can hold far more text per
    row than a product does.
    """
    from ..services.catalog_storage import active_company_dir

    company_id = request.state.company_id or None
    pages: List[Dict[str, Any]] = []
    sources_found: List[str] = []
    total = 0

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
        for page_file in sorted(base_dir.glob("**/pages.jsonl")):
            source_name = page_file.parent.name
            if source_name.startswith("_"):
                continue
            if source_name not in sources_found:
                sources_found.append(source_name)
            if vendor and source_name.lower() != vendor.lower():
                continue
            try:
                with open(page_file, "r", encoding="utf-8", errors="replace") as handle:
                    for line in handle:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = json.loads(line)
                        except ValueError:
                            continue
                        total += 1
                        if len(pages) < limit:
                            pages.append({"vendor": source_name, "data": row})
            except OSError:
                continue

    status = crawler_service.get_status(tail_lines=0, company_id=company_id)
    return {
        "ok": True,
        "pages": pages,
        "total_pages": total,
        "selected_vendors": sources_found,
        "running": status.running,
    }
