"""JSON-RPC 2.0 MCP server. Glassix is the client: it calls Indexify to read the catalog."""

import json
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .tools import MCP_TOOLS_DEFINITIONS, execute_mcp_tool
from ..core.config import settings
from ..core.security import authenticate, enforce_network_policy
from ..services.company_service import company_service

logger = logging.getLogger("holycow.mcp.server")
mcp_router = APIRouter(tags=["Model Context Protocol (MCP)"])

PROTOCOL_VERSION = "2024-11-05"


def _resolve_company_id(request: Request, company_id: Optional[str], x_company_id: Optional[str]) -> str:
    return str(company_id or request.query_params.get("company_id") or x_company_id or "").strip().lower()


def _is_operator_token(key: str) -> bool:
    return bool(key) and (key in settings.GLOBAL_API_KEYS or key in settings.SUPER_ADMIN_KEYS)


def _mcp_auth_scope(token: str, path_cid: str) -> tuple[bool, str]:
    """Authorize MCP and bind a company live key to its tenant.

    A company key never serves another company's catalog, even if the URL or
    tool argument claims a different company_id.
    """
    key = str(token or "").strip()
    path = str(path_cid or "").strip().lower()
    try:
        principal = authenticate({"x-api-key": key}, path, allow_anonymous=not settings.REQUIRE_API_KEY)
    except HTTPException:
        return False, ""
    return True, principal.company_id or path


def _mcp_authorized(token: str, scoped_cid: str) -> bool:
    ok, _bound = _mcp_auth_scope(token, scoped_cid)
    return ok


def _unauthorized(message: str = "Unauthorized: Glassix must send a valid company x-api-key") -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"jsonrpc": "2.0", "error": {"code": -32000, "message": message}, "id": None},
    )


def _glassix_setup_payload(request: Request, scoped_cid: str) -> Dict[str, Any]:
    path = f"/mcp/{scoped_cid}" if scoped_cid else "/mcp"
    post_url = str(request.base_url).rstrip("/") + path
    return {
        "status": "ready_for_glassix",
        "direction": "inbound_from_glassix",
        "model": "Glassix MCP client calls Indexify. Indexify serves this company catalog. We do not connect out to Glassix for chat.",
        "company_id": scoped_cid or None,
        "mcp_endpoint": path,
        "post_url": post_url,
        "transport": "HTTP JSON-RPC 2.0",
        "headers": {
            "x-api-key": "<company live key hc_live_...>",
            "x-company-id": scoped_cid or "<company_id>",
            "Content-Type": "application/json",
        },
        "tools": [item["name"] for item in MCP_TOOLS_DEFINITIONS],
        "tools_count": len(MCP_TOOLS_DEFINITIONS),
        "setup_instructions": {
            "glassix_step1": "In Glassix: AI Agent → Integrations → MCP (add MCP server)",
            "glassix_step2": f"Paste Server URL: {post_url}",
            "glassix_step3": "Add headers x-api-key (company live key) and x-company-id",
            "glassix_step4": "Glassix will call tools/list and tools/call against this catalog",
        },
    }


@mcp_router.get("/mcp/info")
def get_mcp_info(request: Request):
    return _glassix_setup_payload(request, "")


@mcp_router.get("/mcp")
@mcp_router.get("/mcp/{company_id}")
@mcp_router.get("/api/v1/mcp")
@mcp_router.get("/api/v1/mcp/{company_id}")
async def mcp_inbound_probe(
    request: Request,
    company_id: Optional[str] = None,
    x_company_id: Optional[str] = Header(default=None, alias="x-company-id"),
):
    """Glassix (or a browser) probes this URL. Chat traffic is POST JSON-RPC from Glassix."""
    scoped_cid = _resolve_company_id(request, company_id, x_company_id)
    accept = (request.headers.get("accept") or "").lower()
    if "text/event-stream" in accept:
        payload = json.dumps({"uri": str(request.url)})

        async def events():
            yield f"event: endpoint\ndata: {payload}\n\n"

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )
    return _glassix_setup_payload(request, scoped_cid)


@mcp_router.post("/mcp")
@mcp_router.post("/mcp/{company_id}")
@mcp_router.post("/api/v1/mcp")
@mcp_router.post("/api/v1/mcp/{company_id}")
async def handle_mcp_jsonrpc(
    request: Request,
    company_id: Optional[str] = None,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_api_key: Optional[str] = Header(default=None, alias="x-company-api-key"),
    x_company_id: Optional[str] = Header(default=None, alias="x-company-id"),
):
    """Inbound MCP: Glassix POSTs JSON-RPC here and receives catalog answers."""
    path_cid = _resolve_company_id(request, company_id, x_company_id)
    token = (x_api_key or x_company_api_key or "").strip()
    allowed, scoped_cid = _mcp_auth_scope(token, path_cid)
    if not allowed:
        return _unauthorized()
    principal = authenticate({"x-api-key": token}, scoped_cid, allow_anonymous=not settings.REQUIRE_API_KEY)
    enforce_network_policy(request, principal)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "error": {"code": -32700, "message": "Parse error: Invalid JSON"}, "id": None},
        )

    # A tool call embeds the question, queries PostgreSQL and may wait on Gemini. Run on
    # the event loop, one search stalled every other request, /health included.
    if isinstance(body, list):
        return JSONResponse(content=await run_in_threadpool(
            lambda: [_process_single_mcp_request(req, scoped_company_id=scoped_cid) for req in body]))
    return JSONResponse(content=await run_in_threadpool(_process_single_mcp_request, body, scoped_company_id=scoped_cid))


def _process_single_mcp_request(req: Dict[str, Any], scoped_company_id: str = "") -> Dict[str, Any]:
    if not isinstance(req, dict) or not isinstance(req.get("params") or {}, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    logger.info("MCP inbound from Glassix: method=%s, id=%s, company=%s", method, req_id, scoped_company_id or "universal")

    if method == "initialize":
        server_desc = (
            f"Catalog MCP for company '{scoped_company_id}'. Glassix reads products from Indexify."
            if scoped_company_id
            else "Catalog MCP server. Glassix AI agents query Indexify over MCP."
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}, "resources": {}, "prompts": {}},
                "serverInfo": {
                    "name": f"Indexify MCP Server{f' [{scoped_company_id}]' if scoped_company_id else ''}",
                    "version": "2.0.0",
                    "description": server_desc,
                    "company_id": scoped_company_id or None,
                    "direction": "inbound_from_glassix",
                },
            },
        }

    if method == "notifications/initialized":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS_DEFINITIONS}}

    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_args, dict):
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid tool arguments"}}
        if scoped_company_id:
            tool_args["company_id"] = scoped_company_id
        try:
            tool_result = execute_mcp_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(tool_result, indent=2, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            logger.error("Error executing MCP tool '%s': %s", tool_name, exc)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error executing tool {tool_name}: {str(exc)}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method '{method}' not found"},
    }
