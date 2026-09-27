"""Incremental extraction revalidates source pages instead of copying stale products."""

import json
from types import SimpleNamespace

import pytest

from backend.services.catalog_storage import prepare_run
from pipeline.config import SiteConfig
from pipeline.crawler.engine import crawl_site
from pipeline.crawler.page_cache import PageCache
from pipeline.storage import save_checkpoint


@pytest.fixture
def crawler(monkeypatch):
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", False)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.discover_links_via_zendesk_api", lambda *args: [])
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda *args: True)
    monkeypatch.setattr("pipeline.crawler.engine._auto_heal_vendor_if_needed", lambda *args: None)
    cfg = SiteConfig(name="Vendor", start_urls=["https://example.com/products/a"], allowed_hosts=["example.com"], js_fallback=False)
    parsed = []

    def parse(url, html, selectors):
        parsed.append(html)
        return {"doc_id": url, "url": url, "product_name": "Safety Lock", "sku": "AB-123", "catalog_number": "AB-123", "is_product_detail": True}

    monkeypatch.setattr("pipeline.crawler.engine.parse_product_page", parse)
    return cfg, parsed


def test_conditional_304_reuses_parse_in_new_stage_without_stale_rows(tmp_path, monkeypatch, crawler):
    cfg, parsed = crawler
    seen_headers = []

    def fetch(session, url, *, headers=None):
        seen_headers.append(headers)
        return SimpleNamespace(status_code=304 if headers else 200, url=url,
                               headers={"Content-Type": "text/html", "ETag": '"one"'},
                               text="" if headers else "<html><h1>Safety Lock</h1></html>")

    monkeypatch.setattr("pipeline.crawler.engine.fetch", fetch)
    root = tmp_path / "out"
    first = crawl_site(cfg, str(root / "companies/acme"), "first")
    products = root / "companies/acme/Vendor/products.jsonl"
    with products.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"url": "https://example.com/stale", "sku": "STALE-999"}) + "\n")
    stage = prepare_run(root, "acme", ["Vendor"])
    assert not (stage / "companies/acme/Vendor/products.jsonl").exists()
    second = crawl_site(cfg, str(stage / "companies/acme"), "second")
    assert first.pages_changed == 1
    assert second.http_not_modified == second.pages_reused == 1
    assert second.products_total == 1 and len(parsed) == 1
    assert seen_headers == [None, {"If-None-Match": '"one"'}]


def test_content_or_recipe_change_reparses_but_unchanged_html_reuses(tmp_path, monkeypatch, crawler):
    cfg, parsed = crawler
    document = {"html": "<html><h1>Safety Lock</h1></html>"}
    monkeypatch.setattr("pipeline.crawler.engine.fetch", lambda session, url: SimpleNamespace(
        status_code=200, url=url, text=document["html"], headers={"Content-Type": "text/html"}))
    crawl_site(cfg, str(tmp_path), "first")
    reused = crawl_site(cfg, str(tmp_path), "same")
    assert reused.pages_reused == 1 and len(parsed) == 1
    document["html"] = "<html><h1>Updated Safety Lock</h1></html>"
    changed = crawl_site(cfg, str(tmp_path), "changed")
    assert changed.pages_changed == 1 and len(parsed) == 2
    cfg.custom_selectors = {"product_name": "h1"}
    changed_recipe = crawl_site(cfg, str(tmp_path), "recipe")
    assert changed_recipe.pages_changed == 1 and len(parsed) == 3


def test_rendered_pages_do_not_reuse_http_validators():
    assert PageCache.conditional_headers({"rendered": True, "etag": "old"}) == {}


def test_atomic_checkpoint_failure_retains_previous_queue(tmp_path, monkeypatch):
    checkpoint = tmp_path / "checkpoint.json"
    save_checkpoint(str(checkpoint), {"queue": ["previous"]})
    monkeypatch.setattr("pipeline.storage.os.replace", lambda *args: (_ for _ in ()).throw(OSError("disk failure")))
    with pytest.raises(OSError):
        save_checkpoint(str(checkpoint), {"queue": ["new"]})
    assert json.loads(checkpoint.read_text())["queue"] == ["previous"]


def test_a_page_cache_entry_cut_short_reads_as_missing(tmp_path):
    from types import SimpleNamespace

    from pipeline.crawler.page_cache import PageCache

    cache = PageCache(str(tmp_path), SimpleNamespace(start_urls=["https://x.test"]))
    cache.save("https://x.test/a", "<html>a</html>", {"url": "https://x.test/a"}, [], {}, rendered=False)
    assert cache.get("https://x.test/a")["row"] == {"url": "https://x.test/a"}
    path = cache.path("https://x.test/a")
    path.write_text(path.read_text(encoding="utf-8")[:20], encoding="utf-8")
    assert cache.get("https://x.test/a") == {}
