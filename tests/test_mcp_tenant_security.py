"""Inbound Glassix MCP tenant isolation: company live keys cannot cross tenants."""

from dataclasses import dataclass, field
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.core.config import settings
from backend.schemas.company import CompanyUpsertRequest
from backend.services.company_service import CompanyService


@dataclass
class McpTenants:
    client: TestClient
    svc: CompanyService
    cid_a: str
    cid_b: str
    live_a: str = field(repr=False)
    live_b: str = field(repr=False)


def _tools_call_payload(*, req_id: int = 1, query: str = "lockout padlock", company_id: str = "") -> Dict[str, Any]:
    arguments: Dict[str, Any] = {"query": query, "limit": 3}
    if company_id:
        arguments["company_id"] = company_id
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "tools/call",
        "params": {
            "name": "holycow_hybrid_search",
            "arguments": arguments,
        },
    }


@pytest.fixture
def isolated_mcp(tmp_path, monkeypatch) -> McpTenants:
    svc = CompanyService(file_path=str(tmp_path / "cos.json"))
    cid_a = "tenant_a"
    cid_b = "tenant_b"
    live_a = "hc_live_test_tenant_a"
    live_b = "hc_live_test_tenant_b"

    svc.upsert_company(
        CompanyUpsertRequest(
            company_id=cid_a,
            company_name="Tenant A",
            api_keys=[live_a],
            admin_keys=["hc_admin_test_tenant_a"],
        )
    )
    svc.upsert_company(
        CompanyUpsertRequest(
            company_id=cid_b,
            company_name="Tenant B",
            api_keys=[live_b],
            admin_keys=["hc_admin_test_tenant_b"],
        )
    )

    monkeypatch.setattr("backend.mcp.server.company_service", svc)
    monkeypatch.setattr("backend.services.company_service.company_service", svc)
    monkeypatch.setattr(settings, "REQUIRE_API_KEY", True)
    monkeypatch.setattr(settings, "GLOBAL_API_KEYS", set())
    monkeypatch.setattr(settings, "SUPER_ADMIN_KEYS", set())

    return McpTenants(
        client=TestClient(app),
        svc=svc,
        cid_a=cid_a,
        cid_b=cid_b,
        live_a=live_a,
        live_b=live_b,
    )


def test_company_a_live_key_on_mcp_b_is_401(isolated_mcp: McpTenants) -> None:
    assert isolated_mcp.svc.verify_company_key(isolated_mcp.cid_a, isolated_mcp.live_a) is True
    assert isolated_mcp.svc.verify_company_key(isolated_mcp.cid_b, isolated_mcp.live_a) is False

    resp = isolated_mcp.client.post(
        f"/mcp/{isolated_mcp.cid_b}",
        json=_tools_call_payload(company_id=isolated_mcp.cid_b),
        headers={"x-api-key": isolated_mcp.live_a},
    )
    assert resp.status_code == 401


def test_mcp_a_tools_call_forces_company_id_a(isolated_mcp: McpTenants, monkeypatch) -> None:
    captured: List[Dict[str, Any]] = []

    def fake_execute(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        captured.append({"name": name, "arguments": dict(arguments or {})})
        return {"ok": True, "products": []}

    monkeypatch.setattr("backend.mcp.server.execute_mcp_tool", fake_execute)

    resp = isolated_mcp.client.post(
        f"/mcp/{isolated_mcp.cid_a}",
        json=_tools_call_payload(company_id=isolated_mcp.cid_b),
        headers={"x-api-key": isolated_mcp.live_a},
    )
    assert resp.status_code == 200
    assert captured
    assert captured[0]["name"] == "holycow_hybrid_search"
    assert captured[0]["arguments"].get("company_id") == isolated_mcp.cid_a


def test_public_view_never_includes_api_or_admin_keys(isolated_mcp: McpTenants) -> None:
    raw = isolated_mcp.svc.get_company_raw(isolated_mcp.cid_a)
    assert raw is not None
    assert "api_keys" in raw
    assert "admin_keys" in raw

    view = isolated_mcp.svc.public_view(raw)
    assert "api_keys" not in view
    assert "admin_keys" not in view

    listed = isolated_mcp.svc.get_company(isolated_mcp.cid_a)
    assert listed is not None
    assert "api_keys" not in listed
    assert "admin_keys" not in listed

    for item in isolated_mcp.svc.list_companies():
        assert "api_keys" not in item
        assert "admin_keys" not in item


def test_unscoped_mcp_live_key_scopes_tools_call_to_owner(isolated_mcp: McpTenants, monkeypatch) -> None:
    """If auth binds company from the live key, POST /mcp (no path id) still scopes to A."""
    captured: List[Dict[str, Any]] = []

    def fake_execute(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        captured.append(dict(arguments or {}))
        return {"ok": True, "products": []}

    monkeypatch.setattr("backend.mcp.server.execute_mcp_tool", fake_execute)

    from backend.mcp.server import _mcp_authorized

    resp = isolated_mcp.client.post(
        "/mcp",
        json=_tools_call_payload(company_id=isolated_mcp.cid_b),
        headers={"x-api-key": isolated_mcp.live_a},
    )

    if not _mcp_authorized(isolated_mcp.live_a, ""):
        assert resp.status_code == 401
        return

    assert resp.status_code == 200
    assert captured
    assert captured[0].get("company_id") == isolated_mcp.cid_a
