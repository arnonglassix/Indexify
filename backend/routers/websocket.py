"""WebSocket router for live log streaming and telemetry."""

import asyncio
import logging
from typing import Any, Dict, Optional, Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core.security import authenticate, enforce_network_policy, Principal
from ..services.crawler_service import crawler_service

logger = logging.getLogger("gamida.backend.websocket")
router = APIRouter(tags=["WebSockets"])

active_connections: Set[WebSocket] = set()

_AUTH_TIMEOUT_SEC = 10.0
_LOG_ROLES = {"super_admin", "company_admin"}


async def _authenticate_ws(websocket: WebSocket) -> Optional[Principal]:
    """Require an authenticate handshake as the first message; None on failure."""
    try:
        raw = await asyncio.wait_for(websocket.receive_json(), timeout=_AUTH_TIMEOUT_SEC)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("type") != "authenticate":
        return None

    headers: Dict[str, Any] = {}
    if raw.get("super_admin_key"):
        headers["x-super-admin-key"] = str(raw["super_admin_key"])
    if raw.get("company_admin_key"):
        headers["x-company-admin-key"] = str(raw["company_admin_key"])
    if raw.get("api_key"):
        headers["x-api-key"] = str(raw["api_key"])

    try:
        principal = authenticate(headers, str(raw.get("company_id") or ""))
        enforce_network_policy(websocket, principal)
    except Exception:
        return None
    if principal.role not in _LOG_ROLES:
        return None
    websocket.state.auth_headers = headers
    return principal


@router.websocket("/api/v1/ws/crawler-logs")
async def ws_crawler_logs(websocket: WebSocket):
    await websocket.accept()

    principal = await _authenticate_ws(websocket)
    if principal is None:
        try:
            await websocket.send_json({"type": "auth_error", "detail": "Administrator credentials are required"})
        except Exception:
            pass
        await websocket.close(code=1008)
        return

    active_connections.add(websocket)
    company_id = principal.company_id or None
    last_sent_index = 0

    try:
        await websocket.send_json({"type": "authenticated", "role": principal.role})

        # Send initial logs
        initial_logs = crawler_service.get_logs(limit=5000, company_id=company_id)
        last_sent_index = len(initial_logs)
        await websocket.send_json({
            "type": "initial_logs",
            "lines": initial_logs[-200:],
            "status": crawler_service.get_status(company_id=company_id).model_dump(),
        })

        # Stream new lines
        while True:
            await asyncio.sleep(0.5)
            try:
                authenticate(websocket.state.auth_headers, company_id or "")
            except Exception:
                await websocket.close(code=1008)
                return
            status = crawler_service.get_status(company_id=company_id)
            current_logs = crawler_service.get_logs(limit=5000, company_id=company_id)
            if len(current_logs) < last_sent_index:
                last_sent_index = 0
            if len(current_logs) > last_sent_index:
                new_lines = current_logs[last_sent_index:]
                last_sent_index = len(current_logs)
                await websocket.send_json({
                    "type": "log_batch",
                    "lines": new_lines,
                    "status": status.model_dump(),
                })
            else:
                # Send heartbeat status
                await websocket.send_json({
                    "type": "heartbeat",
                    "status": status.model_dump(),
                })

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.error("WebSocket log error: %s", exc)
    finally:
        active_connections.discard(websocket)
