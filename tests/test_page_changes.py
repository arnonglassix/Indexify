"""Every captured page says whether the last crawl found it new, updated or unchanged."""

import json
from types import SimpleNamespace

import pytest

from pipeline.config import SiteConfig
from pipeline.crawler import crawl_site
from pipeline.crawler.page_cache import PageCache, stamp_change

from tests.test_content_crawl import LONG_BODY, article

INDEX = "https://example.com/help/index"
INSTALL = "https://example.com/help/install"


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", False)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.discover_links_via_zendesk_api", lambda *args: [])
    monkeypatch.setattr("pipeline.crawler.engine.discover_urls", lambda *args, **kwargs: [])
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda *args: True)
    pages = {
        INDEX: article("Help centre", LONG_BODY + '<a href="/help/install">Install</a>'),
        INSTALL: article("Installing", LONG_BODY),
    }
    requests = []

    def fetch(session, url, *, headers=None):
        requests.append((url, headers))
        return SimpleNamespace(status_code=200, url=url, text=pages.get(url, "<html></html>"),
                               headers={"Content-Type": "text/html"})

    monkeypatch.setattr("pipeline.crawler.engine.fetch", fetch)
    cfg = SiteConfig(name="Help", start_urls=[INDEX], allowed_hosts=["example.com"], max_pages=10,
                     max_depth=3, kind="content", scope="section", js_fallback=False)
    return cfg, pages, requests


def crawl(cfg, root, run_id):
    crawl_site(cfg, str(root), run_id)
    lines = (root / "Help" / "pages.jsonl").read_text(encoding="utf-8").splitlines()
    return {row["url"]: row for row in map(json.loads, filter(None, lines))}


def test_a_recrawl_marks_pages_new_unchanged_and_updated(tmp_path, site):
    cfg, pages, _ = site

    first = crawl(cfg, tmp_path, "first")
    assert {url: row["crawl_status"] for url, row in first.items()} == {INDEX: "new", INSTALL: "new"}

    second = crawl(cfg, tmp_path, "second")
    assert {url: row["crawl_status"] for url, row in second.items()} == {INDEX: "unchanged", INSTALL: "unchanged"}
    # "Unchanged" keeps the date the text last changed, not the date of this crawl.
    assert second[INSTALL]["changed_at"] == first[INSTALL]["changed_at"]

    pages[INSTALL] = article("Installing", LONG_BODY + "<p>Tighten the new safety screw before first use of the bracket.</p>")
    third = crawl(cfg, tmp_path, "third")
    assert third[INDEX]["crawl_status"] == "unchanged"
    assert third[INSTALL]["crawl_status"] == "updated"
    assert third[INSTALL]["changed_at"] >= first[INSTALL]["changed_at"]
    assert third[INSTALL]["content_hash"] != first[INSTALL]["content_hash"]


def test_a_page_the_server_reports_not_modified_is_kept_as_unchanged(tmp_path, site, monkeypatch):
    cfg, pages, requests = site
    crawl(cfg, tmp_path, "first")

    def fetch(session, url, *, headers=None):
        requests.append((url, headers))
        if headers:
            return SimpleNamespace(status_code=304, url=url, text="", headers={"Content-Type": "text/html", "ETag": '"v1"'})
        return SimpleNamespace(status_code=200, url=url, text=pages[url],
                               headers={"Content-Type": "text/html", "ETag": '"v1"'})

    monkeypatch.setattr("pipeline.crawler.engine.fetch", fetch)
    crawl(cfg, tmp_path, "with-etags")          # the site now sends validators
    rows = crawl(cfg, tmp_path, "revalidated")  # and answers 304 to them

    assert any(headers for _, headers in requests)
    # Before, a 304 left an empty body to read and the page was dropped as thin.
    assert set(rows) == {INDEX, INSTALL}
    assert all(row["crawl_status"] == "unchanged" and row["markdown"] for row in rows.values())


def test_a_legacy_cache_without_a_row_falls_back_to_the_html_digest():
    row = {"content_hash": "h1"}
    assert stamp_change(dict(row), None, 100, previous_digest_matches=True)["crawl_status"] == "unchanged"
    assert stamp_change(dict(row), None, 100, previous_digest_matches=False)["crawl_status"] == "updated"
    assert stamp_change(dict(row), None, 100)["crawl_status"] == "new"


def test_pdf_sections_are_remembered_between_crawls(tmp_path):
    cache = PageCache(str(tmp_path), SiteConfig(name="garmin", start_urls=[], allowed_hosts=[]))
    manual = "https://www8.garmin.com/manual.pdf"
    first = [stamp_change({"url": f"{manual}#page=5", "content_hash": "a"}, None, 100)]
    cache.remember_sections(manual, first)

    previous = cache.previous_sections(manual)
    again = stamp_change({"url": f"{manual}#page=5", "content_hash": "a"}, previous.get(f"{manual}#page=5"), 200)
    edited = stamp_change({"url": f"{manual}#page=5", "content_hash": "b"}, previous.get(f"{manual}#page=5"), 200)

    assert again["crawl_status"] == "unchanged" and again["changed_at"] == 100
    assert edited["crawl_status"] == "updated" and edited["changed_at"] == 200
