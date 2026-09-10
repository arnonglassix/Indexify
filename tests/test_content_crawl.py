"""Crawling a content source: pages kept as Markdown, and the scope that bounds it."""

import json

from pipeline.config import SiteConfig, build_vendor_configs
from pipeline.crawler import crawl_site

from tests.test_crawler_integration import _fake_fetch_factory


def article(title: str, body: str) -> str:
    return (f"<html><head><title>{title}</title></head><body>"
            f"<nav><a href='/'>Home</a></nav><main><h1>{title}</h1>{body}</main>"
            "<footer>Accept all cookies</footer></body></html>")


# Comfortably above the default 25-word threshold, so these fixtures exercise
# scope and storage rather than the thin-page gate, which has its own test.
LONG_BODY = ("<p>Fit the bracket flush against the frame and tighten both screws "
             "evenly until the plate no longer moves under firm hand pressure.</p>"
             "<p>Check the alignment once more before drilling, because the mounting "
             "holes cannot be repositioned after the anchors have been seated.</p>")


def _no_network(monkeypatch, pages):
    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)


def read_pages(tmp_path, vendor="Help"):
    path = tmp_path / vendor / "pages.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_content_crawl_writes_pages_and_no_products(tmp_path, monkeypatch):
    pages = {
        "https://example.com/help/index": article("Help centre", LONG_BODY + '<a href="/help/install">Install</a>'),
        "https://example.com/help/install": article("Installing", LONG_BODY),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=10, max_depth=3,
                     kind="content", scope="section")

    result = crawl_site(cfg, str(tmp_path), run_id="r1")

    captured = read_pages(tmp_path)
    assert {row["title"] for row in captured} == {"Help centre", "Installing"}
    assert result.kind == "content"
    assert result.pages_captured == 2
    assert result.products_total == 0
    # A content source never produces catalog output.
    assert not (tmp_path / "Help" / "products.jsonl").exists()
    # Navigation and footer never become part of a document.
    for row in captured:
        assert "Accept all cookies" not in row["markdown"]
        assert row["content_hash"] and row["word_count"] > 0


def test_single_scope_never_follows_links(tmp_path, monkeypatch):
    pages = {
        "https://example.com/help/index": article("Only me", LONG_BODY + '<a href="/help/other">Other</a>'),
        "https://example.com/help/other": article("Other", LONG_BODY),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=10, max_depth=0,
                     kind="content", scope="single")

    crawl_site(cfg, str(tmp_path), run_id="r2")

    assert [row["title"] for row in read_pages(tmp_path)] == ["Only me"]


def test_section_scope_stays_under_the_start_path(tmp_path, monkeypatch):
    pages = {
        "https://example.com/help/index": article(
            "Help", LONG_BODY + '<a href="/help/deep">Deep</a><a href="/pricing">Pricing</a>'),
        "https://example.com/help/deep": article("Deep", LONG_BODY),
        "https://example.com/pricing": article("Pricing", LONG_BODY),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=10, max_depth=3,
                     kind="content", scope="section")

    crawl_site(cfg, str(tmp_path), run_id="r3")

    titles = {row["title"] for row in read_pages(tmp_path)}
    assert titles == {"Help", "Deep"}, "a section crawl must not escape its own path"


def test_exclude_patterns_win_over_scope(tmp_path, monkeypatch):
    pages = {
        "https://example.com/help/index": article(
            "Help", LONG_BODY + '<a href="/help/archive/old">Old</a><a href="/help/new">New</a>'),
        "https://example.com/help/archive/old": article("Old", LONG_BODY),
        "https://example.com/help/new": article("New", LONG_BODY),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=10, max_depth=3,
                     kind="content", scope="section", exclude_url_patterns=["/archive/"])

    crawl_site(cfg, str(tmp_path), run_id="r4")

    assert {row["title"] for row in read_pages(tmp_path)} == {"Help", "New"}


def test_thin_pages_are_counted_not_stored(tmp_path, monkeypatch):
    pages = {
        "https://example.com/help/index": article("Help", LONG_BODY + '<a href="/help/stub">Stub</a>'),
        "https://example.com/help/stub": article("Stub", "<p>Back</p>"),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=10, max_depth=3,
                     kind="content", scope="section", min_words=25)

    result = crawl_site(cfg, str(tmp_path), run_id="r5")

    assert [row["title"] for row in read_pages(tmp_path)] == ["Help"]
    assert result.pages_thin == 1


def test_catalog_crawl_is_untouched_by_the_content_path(tmp_path, monkeypatch):
    """The default kind must behave exactly as before: products, no pages file."""
    pages = {
        "https://example.com/start": '<a href="/products/p1">P1</a>',
        "https://example.com/products/p1": "<html><title>P1</title><h1>P1</h1></html>",
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com/start"],
                     allowed_hosts=["example.com"], max_pages=20, max_depth=3)

    result = crawl_site(cfg, str(tmp_path), run_id="r6")

    assert result.kind == "catalog"
    assert result.pages_captured == 0
    assert (tmp_path / "Demo" / "products.jsonl").exists()
    assert not (tmp_path / "Demo" / "pages.jsonl").exists()


def test_content_defaults_come_from_the_saved_definition(tmp_path, monkeypatch):
    """A stored index record drives the crawl config, including the scope guard."""
    definition = {"name": "Docs", "start_urls": ["https://example.com/docs/a"],
                  "allowed_hosts": ["example.com"], "kind": "content", "scope": "single",
                  "max_pages": 5, "min_words": 10}
    monkeypatch.setattr("pipeline.config.load_vendor_definitions", lambda path=None: [definition])

    cfg = next(item for item in build_vendor_configs() if item.name == "Docs")

    assert cfg.kind == "content"
    assert cfg.scope == "single"
    assert cfg.min_words == 10
    # "One page" means one page: link following is switched off regardless of depth.
    assert cfg.max_depth == 0
