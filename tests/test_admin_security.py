"""Management and product isolation with real authorization and isolated storage."""

import importlib
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.core.config import settings
from backend.core.security import global_rate_limiter
from backend.schemas.company import CompanyUpsertRequest
from backend.services.company_service import CompanyService
from backend.services.crawler_service import CrawlerService


@pytest.fixture
def tenants(tmp_path, monkeypatch):
    service = CompanyService(str(tmp_path / "companies.json"))
    for cid in ("alpha", "beta"):
        service.upsert_company(CompanyUpsertRequest(company_id=cid, company_name=cid,
                                                   api_keys=[f"live-{cid}"], admin_keys=[f"admin-{cid}"]))
    for module in ("backend.services.company_service", "backend.routers.companies", "backend.routers.security",
                   "backend.routers.search", "backend.routers.crawler", "backend.routers.vendors", "backend.mcp.server"):
        imported = importlib.import_module(module)
        # A module that no longer holds the name has nothing to redirect.
        if hasattr(imported, "company_service"):
            monkeypatch.setattr(imported, "company_service", service)
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path / "state")
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
    monkeypatch.setattr(settings, "SUPER_ADMIN_KEYS", {"operator-test"})
    monkeypatch.setattr(settings, "GLOBAL_API_KEYS", {"global-search-test"})
    monkeypatch.setattr(settings, "REQUIRE_API_KEY", True)
    monkeypatch.setattr(settings, "ALLOW_LOCAL_BOOTSTRAP", False)
    monkeypatch.setattr(settings, "IP_ALLOWLIST_ENABLED", False)
    monkeypatch.setattr(global_rate_limiter, "enabled", False)
    return TestClient(app), service


ADMIN = {"x-company-admin-key": "admin-alpha"}
LIVE = {"x-api-key": "live-alpha"}


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/v1/admin/session/bootstrap", None),
    ("GET", "/v1/admin/security", None),
    ("GET", "/v1/admin/companies", None),
    ("GET", "/api/run/logs", None),
    ("GET", "/v1/search", None),
    ("GET", "/catalogs/companies/alpha/vendor/products.jsonl", None),
    ("POST", "/api/stop", {}),
    ("POST", "/v1/admin/ai/heal-vendor", {"vendor_name": "vendor"}),
])
def test_anonymous_denied(tenants, method, path, body):
    client, _ = tenants
    assert client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize("path", ["security", "users", "features", "automation", "learning", "security/audit"])
def test_other_company_denied(tenants, path):
    client, _ = tenants
    assert client.get(f"/v1/admin/companies/beta/{path}", headers=ADMIN).status_code == 403


def test_live_key_cannot_administer(tenants):
    client, _ = tenants
    assert client.get("/v1/admin/companies/alpha/security", headers=LIVE).status_code == 403
    assert client.post("/v1/admin/companies/alpha/rotate-key", headers=LIVE).status_code == 403


def test_company_bootstrap_reveals_no_operator_key(tenants):
    client, _ = tenants
    response = client.get("/v1/admin/session/bootstrap", headers=ADMIN)
    assert response.status_code == 200
    assert response.json()["global"] == {}
    assert response.json()["company"]["company_id"] == "alpha"
    assert [company["company_id"] for company in client.get("/v1/admin/companies", headers=ADMIN).json()["items"]] == ["alpha"]


def test_scope_conflicts_and_global_settings_denied(tenants):
    client, _ = tenants
    assert client.get("/v1/search?company_id=beta", headers=LIVE).status_code == 403
    assert client.post("/v1/admin/companies/alpha/features", headers=ADMIN, json={"company_id": "beta"}).status_code == 403
    assert client.post("/v1/admin/security", headers=ADMIN, json={}).status_code == 403


def test_crawler_owner_checks_and_empty_snapshots(tenants, monkeypatch):
    client, _ = tenants
    crawler = CrawlerService()
    crawler._active_company_id = "beta"
    crawler._log_lines.append("private beta message")
    monkeypatch.setattr("backend.routers.crawler.crawler_service", crawler)
    assert client.get("/api/logs", headers=ADMIN).json()["lines"] == []
    assert client.get("/api/status", headers=ADMIN).json()["active_company_id"] is None
    for operation in ("stop", "pause", "resume"):
        assert client.post(f"/api/{operation}", headers=ADMIN, json={}).status_code == 403
    response = client.get("/api/logs", headers={"x-super-admin-key": "operator-test"})
    assert response.json()["lines"] == ["private beta message"]


def test_live_products_uses_authenticated_tenant(tenants, monkeypatch):
    client, _ = tenants
    for cid in ("alpha", "beta"):
        path = settings.OUT_ROOT / "companies" / cid / "vendor" / "products.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"company_id": cid, "sku": cid}) + "\n")
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    response = client.get("/api/products/live", headers=ADMIN)
    assert response.status_code == 200
    assert [row["data"]["company_id"] for row in response.json()["products"]] == ["alpha"]


def test_ai_rule_write_inherits_company(tenants, monkeypatch):
    client, _ = tenants
    saved = []
    vendor = importlib.import_module("backend.routers.ai_crawler").vendor_service
    monkeypatch.setattr(vendor, "get_company_vendors", lambda cid: [])
    monkeypatch.setattr(vendor, "save_company_vendors", lambda cid, records: saved.append((cid, records)))
    monkeypatch.setattr(vendor, "save_vendors", lambda *_: pytest.fail("global configuration write"))
    assert client.post("/v1/admin/ai/heal-vendor", headers=ADMIN, json={"vendor_name": "vendor"}).status_code == 200
    assert saved[0][0] == "alpha"


def test_local_product_list_detail_compare_are_scoped(tenants, monkeypatch):
    client, _ = tenants
    module = importlib.import_module("backend.routers.products")
    monkeypatch.setattr(module.db_manager, "is_connected", lambda: False)
    monkeypatch.setattr(module.db_manager, "connect", lambda: False)
    monkeypatch.setattr(module.search_service, "_ensure_index_loaded", lambda: None)
    monkeypatch.setattr(module.search_service, "local_index", SimpleNamespace(products=[
        {"doc_id": "a", "company_id": "alpha", "product_name": "Alpha", "vendor": "same", "sku": "shared"},
        {"doc_id": "b", "company_id": "beta", "product_name": "Beta", "vendor": "same", "sku": "shared"},
    ]))
    assert [row["doc_id"] for row in client.get("/api/v1/products/list", headers=LIVE).json()["items"]] == ["a"]
    assert client.get("/v1/product/b", headers=LIVE).status_code == 404
    assert client.get("/v1/product/shared", headers=LIVE).json()["product"]["doc_id"] == "a"
    compared = client.post("/api/v1/products/compare", headers=LIVE, json={"doc_ids": ["a", "b"]})
    assert [row["doc_id"] for row in compared.json()["products"]] == ["a"]


def test_rotation_revokes_previous_key_and_audit_omits_secrets(tenants):
    client, _ = tenants
    response = client.post("/v1/admin/companies/alpha/rotate-key?key_type=admin", headers=ADMIN)
    assert response.status_code == 200
    new_key = response.json()["api_key"]
    assert client.get("/v1/admin/companies", headers=ADMIN).status_code == 401
    assert client.get("/v1/admin/companies", headers={"x-company-admin-key": new_key}).status_code == 200
    audit = (settings.STATE_ROOT / "security_audit.jsonl").read_text()
    assert "rotate-key" in audit
    assert "admin-alpha" not in audit and new_key not in audit


def test_websocket_rejects_search_key_and_scopes_admin(tenants, monkeypatch):
    client, _ = tenants
    crawler = CrawlerService()
    crawler._active_company_id = "beta"
    crawler._log_lines.append("beta secret")
    monkeypatch.setattr("backend.routers.websocket.crawler_service", crawler)
    with client.websocket_connect("/api/v1/ws/crawler-logs") as ws:
        ws.send_json({"type": "authenticate", "api_key": "live-alpha"})
        assert ws.receive_json()["type"] == "auth_error"
    with client.websocket_connect("/api/v1/ws/crawler-logs") as ws:
        ws.send_json({"type": "authenticate", "company_admin_key": "admin-alpha"})
        assert ws.receive_json()["type"] == "authenticated"
        assert ws.receive_json()["lines"] == []


def test_mcp_obeys_company_network_policy(tenants):
    client, service = tenants
    service.upsert_company(CompanyUpsertRequest(company_id="alpha", ip_allowlist_enabled=True, ip_allowlist=["203.0.113.9"]))
    assert client.post("/mcp/alpha", headers=LIVE, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).status_code == 403


def test_product_postgres_query_applies_tenant_filter(tenants, monkeypatch):
    client, _ = tenants
    module = importlib.import_module("backend.routers.products")
    statements = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def execute(self, sql, params): statements.append((sql, params))
        def fetchone(self): return {"total": 0}
        def fetchall(self): return []
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def cursor(self): return Cursor()
    monkeypatch.setattr(module.db_manager, "is_connected", lambda: True)
    monkeypatch.setattr(module.db_manager, "get_connection", Connection)
    assert client.get("/api/v1/products/list", headers=LIVE).status_code == 200
    assert len(statements) == 2
    assert all("company_id = %s" in sql and params[0] == "alpha" for sql, params in statements)


def test_learning_correction_is_admin_only_and_persists(tenants):
    client, _ = tenants
    path = "/v1/admin/companies/alpha/learning"
    payload = {"query": "test local learning", "terms": ["padlock"], "wants_accessory": False}
    assert client.post(path, headers=LIVE, json=payload).status_code == 403
    assert client.post(path.replace("alpha", "beta"), headers=ADMIN, json=payload).status_code == 403
    response = client.post(path, headers=ADMIN, json=payload)
    assert response.status_code == 200
    assert response.json()["corrected_entries"] >= 1
    assert client.get(path, headers=ADMIN).json()["revision"] == response.json()["revision"]
    assert client.post(path, headers=ADMIN, json={**payload, "query": "  "}).status_code == 422


def test_probe_rejects_internal_network_before_ai(tenants, monkeypatch):
    import socket
    client, _ = tenants
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))])
    response = client.post("/v1/admin/ai/pre-crawl-probe", headers=ADMIN, json={"url": "http://localhost/", "vendor_name": "local"})
    assert response.status_code == 400
