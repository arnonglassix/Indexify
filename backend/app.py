"""Unified Gamida / HolyCrawler 2.0 FastAPI Application."""

import logging
import sys
import threading
import time
import html
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .core.config import settings
from .core.database import db_manager
from .core.errors import install as install_error_handlers
from .core.security import authorize_catalog, authorize_management
from .routers import ai_crawler, backups, companies, crawler, curation, glassix_kb, health, products, search, security, uploads, users, vendors, websocket
from .mcp.server import mcp_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("holycow.backend")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("Initializing Indexify Backend & MCP Service...")
    settings.ensure_dirs()
    db_manager.wait_for_connection()
    try:
        from .services.index_service import index_service
        created = index_service.migrate_from_global()
        if created:
            logger.info("Migrated crawl indexes for %s companies", created)
    except Exception as exc:
        logger.warning("Company index migration skipped: %s", exc)
    try:
        from .services.operator_key_service import operator_key_service
        operator_key_service.ensure()
    except Exception as exc:
        logger.warning("Operator key bootstrap skipped: %s", exc)
    from .services.automation_service import automation_service
    from .services.cloud_backup_service import cloud_backup_service
    from .services import media_service
    if "pytest" not in sys.modules:
        cloud_backup_service.start()
        # The crawl/schedule worker is gated by DISABLE_AUTOMATION, but loading
        # existing catalogs into the DB is safe on any node and runs regardless.
        if not settings.DISABLE_AUTOMATION:
            automation_service.start()
            media_service.start()
        # Recovering interrupted publications and loading catalogs into an empty
        # database can take minutes, and nothing needs to wait for it: search skips a
        # company whose publication is pending. The server answers meanwhile.
        threading.Thread(target=_bootstrap_catalogs, args=(automation_service,),
                         name="catalog-bootstrap", daemon=True).start()
    yield
    cloud_backup_service.stop()
    media_service.stop()
    automation_service.stop()
    logger.info("Shutting down Indexify Backend & MCP Service...")
    db_manager.close()


def _bootstrap_catalogs(automation_service) -> None:
    try:
        promoted = automation_service.bootstrap_existing_catalogs()
        if promoted:
            logger.info("Existing catalogs ready for MCP: %s", ", ".join(promoted))
    except Exception as exc:
        logger.warning("Catalog bootstrap skipped: %s", exc)
    try:
        from .services.search_service import search_service
        search_service.refresh_stale_embeddings()
    except Exception as exc:
        logger.warning("Refreshing embeddings of another model skipped: %s", exc)
    try:
        search_service.warm_company_words()
    except Exception as exc:
        logger.warning("Preparing company word lists skipped: %s", exc)


app = FastAPI(
    title="Indexify API & Glassix MCP Server",
    description="Unified Enterprise Crawler, PGVector Search & Model Context Protocol (MCP) Server for Glassix AI",
    version="2.0.0",
    lifespan=lifespan,
)

# Every failure is answered with the same body, with a code the portal has words for.
install_error_handlers(app)

# Compresses the portal bundle and JSON payloads; SSE streams stay uncompressed.
app.add_middleware(GZipMiddleware, minimum_size=1000)

# CORS middleware for React Admin Portal
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "x-api-key", "x-super-admin-key", "x-company-admin-key", "x-company-api-key", "x-company-id", "x-portal-csrf", "x-portal-client"],
)


@app.middleware("http")
async def add_process_time_and_log(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    from .core.audit import build_record, write_record
    record = build_record(request, response.status_code)
    if record is not None:
        # Appending holds a process-wide lock, which would otherwise stall the event
        # loop -- and every other in-flight request -- on each admin call.
        await run_in_threadpool(write_record, record)
    process_time = round(time.time() - start_time, 4)
    response.headers["X-Process-Time"] = str(process_time)
    return response


# Include Routers
app.include_router(health.router)
from .routers import operations
app.include_router(operations.router, dependencies=[Depends(authorize_management)])
app.include_router(crawler.router, dependencies=[Depends(authorize_management)])
app.include_router(companies.router, dependencies=[Depends(authorize_management)])
app.include_router(backups.router, dependencies=[Depends(authorize_management)])
app.include_router(security.router, dependencies=[Depends(authorize_management)])
app.include_router(search.router, dependencies=[Depends(authorize_catalog)])
app.include_router(vendors.router, dependencies=[Depends(authorize_management)])
app.include_router(products.router, dependencies=[Depends(authorize_catalog)])
app.include_router(websocket.router)
app.include_router(mcp_router)
app.include_router(ai_crawler.router, dependencies=[Depends(authorize_management)])
app.include_router(uploads.router, dependencies=[Depends(authorize_management)])
from .routers import media
app.include_router(media.router)
from .routers import presentations
app.include_router(presentations.router)
app.include_router(presentations.admin_router)
app.include_router(curation.router, dependencies=[Depends(authorize_management)])
app.include_router(glassix_kb.router, dependencies=[Depends(authorize_management)])
app.include_router(users.router, dependencies=[Depends(authorize_management)])

class PortalStatics(StaticFiles):
    """Vite stamps a content hash into every asset filename, so those never change and
    can be cached indefinitely. index.html keeps its name, so it must revalidate or a
    browser would keep loading the previous deployment's asset URLs."""

    def file_response(self, full_path, stat_result, scope, status_code: int = 200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        if "/assets/" in scope.get("path", ""):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


# Mount static files if present (e.g., out_catalogs, dashboard, admin portal build)
dist_dir = settings.PROJECT_ROOT / "scripts" / "admin-portal" / "dist"
if dist_dir.exists():
    # The build emits relative "./assets/..." URLs, so everything is served under /portal.
    app.mount("/portal", PortalStatics(directory=str(dist_dir), html=True), name="portal")

def _catalog_file(base, catalog_path: str):
    from fastapi.responses import FileResponse

    base = base.resolve()
    target = (base / catalog_path).resolve()
    if not target.is_relative_to(base) or any(part.startswith((".", "_")) for part in target.relative_to(base).parts):
        raise HTTPException(status_code=404, detail="Catalog file not found")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Catalog file not found")
    return FileResponse(target, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@app.get("/catalogs/companies/{company_id}/{catalog_path:path}", dependencies=[Depends(authorize_catalog)])
def get_company_catalog(company_id: str, catalog_path: str):
    from .services.catalog_storage import active_company_dir

    try:
        base = active_company_dir(settings.OUT_ROOT, company_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Catalog file not found")
    return _catalog_file(base, catalog_path)


@app.get("/catalogs/{catalog_path:path}", dependencies=[Depends(authorize_management)])
def get_operator_catalog(request: Request, catalog_path: str):
    if not request.state.principal.is_operator:
        raise HTTPException(status_code=403, detail="Operator credentials are required")
    return _catalog_file(settings.OUT_ROOT, catalog_path)


from fastapi.responses import RedirectResponse, HTMLResponse
from .services.company_service import company_service

@app.get("/qa/company/{company_id}", response_class=HTMLResponse, dependencies=[Depends(authorize_management)])
def get_company_dashboard_html(company_id: str):
    dashboard_path = settings.OUT_ROOT / "companies" / company_id / "dashboard.html"
    if dashboard_path.exists():
        with open(dashboard_path, "r", encoding="utf-8") as f:
            content = f.read()
        company = company_service.get_company(company_id) or {}
        cname = html.escape(company.get("company_name", company_id))
        content = content.replace("HolyCrawler Pipeline Monitor", f"לוח בקרה ומדדי סחיבה - {cname}")
        return HTMLResponse(content=content)
    return HTMLResponse(f"<h1>לוח בקרה עבור {html.escape(company_id)} מוכן</h1>")

@app.get("/")
def root(request: Request):
    if dist_dir.exists() and "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url="/portal/")
    return {
        "service": "Indexify",
        "docs": "/docs",
        "health": "/health",
        "admin_portal": "/portal/" if dist_dir.exists() else "http://localhost:3000",
    }



if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app:app", host=settings.HOST, port=settings.PORT, reload=True)
