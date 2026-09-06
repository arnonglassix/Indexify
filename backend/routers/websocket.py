"""WebSocket router for live log streaming and telemetry."""

import asyncio
import json
import logging
from typing import Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..services.crawler_service import crawler_service

logger = logging.getLogger("gamida.backend.websocket")
router = APIRouter(tags=["WebSockets"])

active_connections: Set[WebSocket] = set()


@router.websocket("/api/v1/ws/crawler-logs")
async def ws_crawler_logs(websocket: WebSocket):
    await websocket.accept()
    active_connections.add(websocket)
    last_sent_index = 0

    try:
        # Send initial logs
        initial_logs = crawler_service.get_logs(limit=200)
        last_sent_index = len(initial_logs)
        await websocket.send_json({
            "type": "initial_logs",
            "lines": initial_logs,
            "status": crawler_service.get_status().model_dump(),
        })

        # Stream new lines
        while True:
            await asyncio.sleep(0.5)
            status = crawler_service.get_status()
            current_logs = crawler_service.get_logs(limit=5000)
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
        active_connections.remove(websocket)
    except Exception as exc:
        logger.error("WebSocket log error: %s", exc)
        if websocket in active_connections:
            active_connections.remove(websocket)
