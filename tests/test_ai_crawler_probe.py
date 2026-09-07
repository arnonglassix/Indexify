"""Unit tests for AI Pre-Crawl Site Probing, Calibration, and Authentication."""

import pytest
from types import SimpleNamespace
from backend.services.ai_crawler_service import ai_crawler_service, AuthConfig, SiteCalibrationRecipe
from backend.routers import ai_crawler


@pytest.fixture(autouse=True)
def offline_pages(monkeypatch):
    monkeypatch.setattr("backend.services.ai_crawler_service.public_address", lambda _: ("example.com", "93.184.216.34", 443))
    monkeypatch.setattr("backend.routers.ai_crawler.public_address", lambda _: ("example.com", "93.184.216.34", 443))
    monkeypatch.setattr("backend.services.ai_crawler_service.public_http_get", lambda *_, **__: SimpleNamespace(text="<html><title>Catalog</title></html>"))
    monkeypatch.setattr("backend.services.ai_crawler_service.gemini_service.get_api_key", lambda: "")


def test_auth_session_manager_save_and_load(tmp_path):
    mgr = ai_crawler_service.auth_manager
    mgr.sessions_dir = str(tmp_path)

    mgr.save_session_state("test_vendor", {"session_token": "abc123xyz"}, {"User-Agent": "Test"})
    loaded = mgr.load_session_state("test_vendor")

    assert loaded is not None
    assert loaded["vendor_name"] == "test_vendor"
    assert loaded["cookies"]["session_token"] == "abc123xyz"


def test_pre_crawl_probe_site_offline_fallback():
    recipe = ai_crawler_service.probe_and_calibrate_site(
        url="https://example.com/catalog",
        vendor_name="example_vendor",
        domain_hint="auto_parts",
    )
    assert recipe.vendor_name == "example_vendor"
    assert recipe.target_url == "https://example.com/catalog"
    assert len(recipe.product_link_patterns) > 0
    assert "title" in recipe.extraction_selectors


def test_ai_crawler_router_endpoints():
    payload = ai_crawler.PreCrawlProbePayload(
        url="https://example.com/doctors",
        vendor_name="doctor_index",
        domain_type="medical_doctors",
    )
    res = ai_crawler.pre_crawl_probe_site(SimpleNamespace(state=SimpleNamespace(company_id="alpha")), payload)
    assert res["ok"] is True
    assert "recipe" in res
    assert res["recipe"]["vendor_name"] == "doctor_index"
