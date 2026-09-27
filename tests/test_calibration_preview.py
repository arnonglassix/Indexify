"""The calibration dialog shows an actual one-page extraction without publishing it."""

from types import SimpleNamespace

from backend.services import calibration_preview
from backend.services.glassix_kb import DEFAULTS, GlassixKnowledgeBase


class Response:
    def __init__(self, status, text=""):
        self.status_code = status
        self.text = text


class Session:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, timeout=20, allow_redirects=True):
        self.requested.append(url)
        return self.pages.get(url, Response(404))


def test_zendesk_sample_shows_model_title_and_readable_text(monkeypatch):
    start = "https://help.example/hc/he/categories/123-JIMMY"
    sample = "https://help.example/hc/he/articles/456-filter"
    monkeypatch.setattr(calibration_preview, "SafeSession", lambda: Session({}))
    monkeypatch.setattr(calibration_preview, "list_help_center_articles", lambda *_args: ([{
        "html_url": sample, "title": "ניקוי המסנן", "section_name": "JIMMY H11 Pro",
        "body": "<p>" + "יש לנקות את המסנן בעדינות. " * 18 + "</p>",
    }], False))
    recipe = SimpleNamespace(content_plan={"verified_discovery": {"method": "zendesk_help_center_api", "sample_url": sample}})
    result = calibration_preview.preview_calibrated_page(start, recipe, {"name": "JIMMY", "min_words": 25})
    assert result["status"] == "captured"
    assert result["url"] == sample
    assert result["title"] == "JIMMY | H11 Pro | ניקוי המסנן"
    assert result["word_count"] >= 25
    assert "לנקות את המסנן" in result["excerpt"]
    assert result["fields"]["source"] == "zendesk_api"


def test_catalog_sample_follows_one_product_link_and_extracts_fields(monkeypatch):
    start = "https://shop.example/catalog"
    product = "https://shop.example/products/widget-1"
    session = Session({
        start: Response(200, '<html><a href="/products/widget-1">Widget</a></html>'),
        product: Response(200, '''<html><title>Widget 1</title><h1>Widget 1</h1>
          <script type="application/ld+json">{"@type":"Product","name":"Widget 1",
          "sku":"W-100","description":"A useful widget for testing.","brand":{"name":"Acme"}}</script>
          <p>SKU: W-100</p><p>A useful widget for testing.</p></html>'''),
    })
    monkeypatch.setattr(calibration_preview, "SafeSession", lambda: session)
    recipe = SimpleNamespace(content_plan=None, vendor_name="Widgets", product_link_patterns=["/products/"],
                             extraction_selectors={}, stealth_settings={})
    result = calibration_preview.preview_calibrated_page(start, recipe)
    assert result["status"] == "captured"
    assert result["url"] == product
    assert result["fields"]["product_name"] == "Widget 1"
    assert result["fields"]["sku"] == "W-100"
    assert session.requested == [start, product]


def test_blocked_page_is_reported_without_fake_content(monkeypatch):
    start = "https://help.example/help"
    monkeypatch.setattr(calibration_preview, "SafeSession", lambda: Session({start: Response(403, "Blocked")}))
    recipe = SimpleNamespace(content_plan={"scope": "single", "sitemap_pages": 0, "verified_discovery": None})
    result = calibration_preview.preview_calibrated_page(start, recipe, {"crawl_content_types": ["pages"]})
    assert result["status"] == "blocked"
    assert result["reason"] == "http_403"
    assert result["excerpt"] == ""


def test_glassix_auto_publish_requires_saved_checkbox(monkeypatch):
    assert DEFAULTS["auto_push"] is False
    service = GlassixKnowledgeBase()
    started = []
    config = {**DEFAULTS, "enabled": True, "workspace": "example", "api_key": "fixture-key",
              "api_secret": "fixture-secret", "user_name": "fixture-user"}
    monkeypatch.setattr(service, "get_config", lambda _cid: config)
    monkeypatch.setattr(service, "start_push", lambda cid: started.append(cid))
    service.push_after_publish("fixture-company")
    assert started == []
    config["auto_push"] = True
    service.push_after_publish("fixture-company")
    assert started == ["fixture-company"]
