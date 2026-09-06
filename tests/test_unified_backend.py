"""Unit and API integration tests for HOLYCOW INDEX Unified Backend."""

from fastapi.testclient import TestClient
from backend.app import app

client = TestClient(app)


def test_health_endpoints():
    r1 = client.get("/health")
    assert r1.status_code == 200
    data1 = r1.json()
    assert data1["status"] == "healthy"
    assert data1["service"] == "holycow-backend"

    r2 = client.get("/api/ping")
    assert r2.status_code == 200

    r3 = client.get("/")
    assert r3.status_code == 200
    assert "HOLYCOW INDEX" in r3.json()["service"]


def test_crawler_status_endpoint():
    resp = client.get("/api/v1/crawler/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "running" in data
    assert "paused" in data


def test_crawler_logs_endpoint():
    resp = client.get("/api/v1/crawler/logs")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert isinstance(data["lines"], list)


def test_search_endpoints():
    resp = client.get("/api/v1/search?q=glove&limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "results" in data


def test_recommend_endpoint():
    payload = {
        "query": "lockout padlock",
        "limit": 3,
        "include_related": True,
        "related_k": 2,
    }
    resp = client.post("/api/v1/recommend", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True


def test_companies_crud_endpoint():
    # List
    r_list = client.get("/api/v1/companies")
    assert r_list.status_code == 200

    # Upsert test company
    c_payload = {
        "company_id": "test_cow_corp",
        "company_name": "Test Cow Corp",
        "vendors": ["MasterLock", "Brady"],
        "api_keys": ["test-key-123"],
    }
    r_create = client.post("/api/v1/companies", json=c_payload)
    assert r_create.status_code == 200
    assert r_create.json()["company"]["company_id"] == "test_cow_corp"

    # Workspace check
    r_ws = client.get("/api/v1/companies/workspace?company_id=test_cow_corp")
    assert r_ws.status_code == 200
    assert r_ws.json()["company"]["company_name"] == "Test Cow Corp"

    # Delete test company
    r_del = client.delete("/api/v1/companies/test_cow_corp")
    assert r_del.status_code == 200


def test_global_security_endpoint():
    resp = client.get("/api/v1/security/global")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "ip_allowlist_enabled" in data


def test_scraper_sandbox_test():
    payload = {
        "url": "https://example.com",
        "use_playwright": False,
    }
    resp = client.post("/api/v1/vendors/test-scrape", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "url" in data
    assert "status_code" in data
