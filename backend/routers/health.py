"""Health check and ping endpoints for HOLYCOW INDEX."""

import time
from fastapi import APIRouter
from ..core.database import db_manager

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
