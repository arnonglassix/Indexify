"""Tests for Glassix AI Model Context Protocol (MCP) Server."""

import json
from fastapi.testclient import TestClient
from backend.app import app

client = TestClient(app)


def test_mcp_initialize():
    """Verify MCP protocol initialization handshake."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "Glassix-AI-Agent", "version": "1.0"},
        }
    }
    resp = client.post("/mcp", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["jsonrpc"] == "2.0"
    assert data["id"] == 1
    assert "result" in data
    assert data["result"]["serverInfo"]["name"] == "Indexify MCP Server"


def test_mcp_tools_list():
    """Verify Glassix AI receives the complete list of available product tools."""
    payload = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/list",
        "params": {}
    }
    resp = client.post("/mcp", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "result" in data
    tools = data["result"]["tools"]
    tool_names = [t["name"] for t in tools]
    assert "holycow_hybrid_search" in tool_names
    assert "holycow_get_product_details" in tool_names
    assert "holycow_recommend_alternatives" in tool_names
    assert "holycow_compare_products" in tool_names


def test_mcp_tools_call_search():
    """Verify Glassix AI can execute holycow_hybrid_search tool."""
    payload = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "holycow_hybrid_search",
            "arguments": {
                "query": "lockout padlock safety",
                "limit": 3
            }
        }
    }
    resp = client.post("/mcp", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "result" in data
    assert data["result"]["isError"] is False
    content_text = data["result"]["content"][0]["text"]
    parsed_res = json.loads(content_text)
    assert "products" in parsed_res
    assert isinstance(parsed_res["products"], list)


def test_mcp_tools_call_details():
    """Verify Glassix AI can retrieve product details by SKU or query."""
    payload = {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "holycow_get_product_details",
            "arguments": {
                "doc_id_or_sku": "1630STK"
            }
        }
    }
    resp = client.post("/mcp", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["result"]["isError"] is False


def test_mcp_guided_sku_finder():
    """Verify Glassix AI guided diagnostic part and SKU finder."""
    payload = {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {
            "name": "holycow_guided_sku_finder",
            "arguments": {
                "part_or_category": "Safety Padlock",
                "known_attributes": {"material": "nylon"},
                "latest_user_utterance": "I need non conductive red body"
            }
        }
    }
    resp = client.post("/mcp", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["result"]["isError"] is False
    content_text = data["result"]["content"][0]["text"]
    parsed_res = json.loads(content_text)
    assert "status" in parsed_res
    assert "agent_instruction" in parsed_res


def test_mcp_info_endpoint():
    """Glassix discovers an inbound MCP catalog endpoint."""
    resp = client.get("/mcp/info")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready_for_glassix"
    assert data["direction"] == "inbound_from_glassix"
    assert data["mcp_endpoint"] == "/mcp"
    assert "glassix_step1" in data["setup_instructions"]


def test_mcp_inbound_probe_for_company():
    resp = client.get("/mcp/gamida")
    assert resp.status_code == 200
    data = resp.json()
    assert data["direction"] == "inbound_from_glassix"
    assert data["company_id"] == "gamida"
    assert data["mcp_endpoint"] == "/mcp/gamida"


def test_mcp_company_scoped_endpoint():
    """Verify dedicated /mcp/{company_id} endpoint initializes with company context."""
    payload = {
        "jsonrpc": "2.0",
        "id": 99,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "Glassix-AI-Agent", "version": "1.0"},
        }
    }
    resp = client.post("/mcp/assuta_health", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["result"]["serverInfo"]["company_id"] == "assuta_health"
    assert "assuta_health" in data["result"]["serverInfo"]["name"]


def test_one_slow_mcp_search_does_not_stall_other_requests(monkeypatch):
    """A tool call runs in the thread pool; /health answers while it is still running."""
    import asyncio
    import time

    import httpx

    from backend.core.config import settings
    from backend.core.database import db_manager
    from backend.schemas.search import SearchResponse
    from backend.services import search_service as search_module

    def slow_search(request):
        time.sleep(1.0)
        return SearchResponse(query=request.q or "")

    monkeypatch.setattr(settings, "REQUIRE_API_KEY", False)
    monkeypatch.setattr(db_manager, "is_connected", lambda: True)
    monkeypatch.setattr(search_module.search_service, "search", slow_search)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as http:
            payload = {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                       "params": {"name": "holycow_hybrid_search", "arguments": {"query": "watch", "company_id": "acme"}}}
            search = asyncio.ensure_future(http.post("/mcp", json=payload))
            await asyncio.sleep(0.2)
            started = time.perf_counter()
            health = await http.get("/health")
            waited = time.perf_counter() - started
            still_searching = not search.done()
            await search
            return health.status_code, waited, still_searching

    # Its own thread and loop: an earlier test in the session may leave a loop running here.
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as pool:
        status, waited, still_searching = pool.submit(asyncio.run, run()).result(timeout=30)
    assert status == 200 and still_searching
    assert waited < 0.7
