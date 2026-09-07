"""Health check and ping endpoints for HOLYCOW INDEX."""

import time
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from ..core.database import db_manager
from ..core.security import authorize_management

router = APIRouter(tags=["Health"])


@router.get("/health")
@router.get("/api/ping")
@router.get("/api/v1/health")
def get_health():
    pg_ok = db_manager.is_connected() or db_manager.connect()
    return {
        "status": "healthy",
        "service": "holycow-backend",
        "version": "2.0.0",
        "pgvector_connected": pg_ok,
        "timestamp": int(time.time()),
    }


@router.get("/ready")
def get_readiness():
    from ..services.embedding_service import embedding_service
    try:
        with db_manager.get_connection() as conn:
            conn.execute("SELECT 1")
        available = True
    except Exception:
        available = False
    return JSONResponse(status_code=200 if available else 503, content={
        "ready": available, "pgvector_connected": available,
        "embedding_model": embedding_service.fingerprint,
    })


@router.get("/v1/admin/metrics")
def get_metrics(principal=Depends(authorize_management)):
    from ..services.telemetry import snapshot
    if not principal.is_operator:
        raise HTTPException(status_code=403, detail="Operator credentials required")
    return {**snapshot(), "pool": db_manager._pool.get_stats() if db_manager._pool else {}}
