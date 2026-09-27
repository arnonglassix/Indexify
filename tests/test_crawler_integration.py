import json
import importlib

from pipeline.config import SiteConfig
from pipeline.crawler import PlaywrightSession, crawl_site
from pipeline.storage import load_jsonl, save_checkpoint

fetch_mod = importlib.import_module("pipeline.crawler.fetch")


class FakeResponse:
    def __init__(self, url: str, text: str, status_code: int = 200, content_type: str = "text/html"):
        self.url = url
        self.text = text
        self.status_code = status_code
        self.headers = {"Content-Type": content_type}
        self.content = text.encode("utf-8")


def _fake_fetch_factory(pages):
    def _fake_fetch(_session, url):
        if url not in pages:
            return FakeResponse(url, "<html></html>")
        html = pages[url]
        return FakeResponse(url, html)

    return _fake_fetch


def test_crawl_fresh_run_rebuilds_products_file(tmp_path, monkeypatch):
    pages = {
        "https://example.com/start": '<a href="/products/p1">P1</a>',
        "https://example.com/products/p1": '<html><title>P1</title><h1>P1</h1></html>',
    }
    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)

    cfg = SiteConfig(name="Demo", start_urls=["https://example.com/start"], allowed_hosts=["example.com"], max_pages=20, max_depth=3)

    first = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="r1", resume=False)

    products_path = tmp_path / "Demo" / "products.jsonl"
    rows_after_first = [json.loads(line) for line in products_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows_after_first) == 1
    assert first.products_total == 1

    second = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="r2", resume=False)

    # Fresh runs truncate products.jsonl and rebuild it from the new crawl.
    rows_after_second = [json.loads(line) for line in products_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows_after_second) == 1
    assert second.products_new == 1


def test_crawl_resume_from_checkpoint(tmp_path, monkeypatch):
    pages = {
        "https://example.com/products/p2": '<html><title>P2</title><h1>P2</h1></html>',
    }
    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)

    cfg = SiteConfig(name="ResumeVendor", start_urls=["https://example.com/start"], allowed_hosts=["example.com"], max_pages=20, max_depth=3)
    site_dir = tmp_path / "ResumeVendor"
    site_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = site_dir / "checkpoint.json"

    save_checkpoint(
        str(checkpoint_path),
        {
            "queue": [["https://example.com/products/p2", 1]],
            "seen": [],
            "enqueued": ["https://example.com/products/p2"],
            "parsed_product_urls": [],
            "catalog_links": [],
            "download_links": [],
            "downloaded_urls": [],
            "pages_crawled": 0,
        },
    )

    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="resume", resume=True)
    assert result.resumed is True
    assert not checkpoint_path.exists()


def test_playwright_fallback(tmp_path, monkeypatch):
    pages = {
        "https://example.com/start": "<html><title>Start</title></html>",
    }
    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", False)

    cfg = SiteConfig(
        name="PWVendor",
        start_urls=["https://example.com/start"],
        allowed_hosts=["example.com"],
        max_pages=5,
        max_depth=2,
        use_playwright=True,
    )

    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="pw", resume=False)
    assert result.pages_crawled >= 1




def test_crawl_batches_product_jsonl_writes(tmp_path, monkeypatch):
    pages = {
        "https://example.com/start": '<a href="/products/p1">P1</a><a href="/products/p2">P2</a>',
        "https://example.com/products/p1": '<html><title>P1</title><h1>P1</h1></html>',
        "https://example.com/products/p2": '<html><title>P2</title><h1>P2</h1></html>',
    }
    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)

    engine_mod = importlib.import_module("pipeline.crawler.engine")
    monkeypatch.setattr(engine_mod, "PRODUCT_ROWS_FLUSH_SIZE", 50)

    calls = []
    original_write_jsonl = engine_mod.write_jsonl

    def tracked_write_jsonl(path, rows):
        calls.append(len(rows))
        return original_write_jsonl(path, rows)

    monkeypatch.setattr(engine_mod, "write_jsonl", tracked_write_jsonl)

    cfg = SiteConfig(name="BatchVendor", start_urls=["https://example.com/start"], allowed_hosts=["example.com"], max_pages=20, max_depth=3)
    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="batch", resume=False)
    assert result.products_total == 2
    assert len(calls) == 1
    assert calls[0] == 2


def test_interactive_catalog_rows_saved_separately(tmp_path, monkeypatch):
    pages = {
        "https://example.com/catalog/start": """
        <html><head><title>Catalog</title></head><body>
          <script>
            CommandLine.getInstance().set('BookTitle','Demo Catalog');
            CommandLine.getInstance().set('BookCode','demo123flx');
          </script>
        </body></html>
        """,
    }
    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)

    cfg = SiteConfig(
        name="DirxionDemo",
        start_urls=["https://example.com/catalog/start"],
        allowed_hosts=["example.com"],
        max_pages=5,
        max_depth=2,
    )
    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="dirxion-sep", resume=False)
    assert result.products_total == 0

    products_path = tmp_path / "DirxionDemo" / "products.jsonl"
    assert not products_path.exists() or not products_path.read_text(encoding="utf-8").strip()

    catalog_entries_path = tmp_path / "DirxionDemo" / "catalog_entries.jsonl"
    rows = [json.loads(line) for line in catalog_entries_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 1
    assert rows[0]["content_type"] == "interactive_catalog"


def test_playwright_session_uses_partial_dom_on_networkidle_timeout(monkeypatch):
    class FakeTimeoutError(Exception):
        pass

    class FakePage:
        def __init__(self):
            self.goto_calls = []

        def goto(self, url, wait_until, timeout):
            self.goto_calls.append((url, wait_until, timeout))
            if wait_until == "networkidle":
                raise FakeTimeoutError("timeout")

        def wait_for_timeout(self, _ms):
            return None

        def content(self):
            return "<html><body><h1>Rendered via JS</h1></body></html>"

    monkeypatch.setattr(fetch_mod, "PLAYWRIGHT_TIMEOUT_ERROR", FakeTimeoutError)
    session = PlaywrightSession()
    session._page = FakePage()

    html = session.fetch_html("https://example.com/slow")
    assert "Rendered via JS" in html
    assert session._page.goto_calls[0][1] == "networkidle"


def test_js_enrichment_extracts_catalog_number(tmp_path, monkeypatch):
    pages = {
        "https://example.com/start": '<a href="/products/p1">P1</a>',
        "https://example.com/products/p1": "<html><title>P1</title><h1>P1</h1><div>Loading...</div></html>",
    }
    rendered_pages = {
        "https://example.com/products/p1": """
        <html><head>
          <script type="application/ld+json">
          {"@type":"Product","name":"P1","sku":"CAT-9001"}
          </script>
        </head><body><h1>P1</h1></body></html>
        """,
    }

    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch_factory(pages))
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", True)

    class FakePlaywrightSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return None

        def fetch_html(self, url):
            return rendered_pages.get(url, "<html></html>")

    monkeypatch.setattr("pipeline.crawler.engine.PlaywrightSession", FakePlaywrightSession)

    cfg = SiteConfig(name="DemoJS", start_urls=["https://example.com/start"], allowed_hosts=["example.com"], max_pages=20, max_depth=3)
    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="js1", resume=False)
    assert result.products_total == 1

    products_path = tmp_path / "DemoJS" / "products.jsonl"
    rows = [json.loads(line) for line in products_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows[0]["catalog_number"] == "CAT-9001"


def test_download_file_oserror_does_not_crash(tmp_path, monkeypatch):
    response = FakeResponse(
        url="https://example.com/files/CON.pdf",
        text="pdf-bytes",
        status_code=200,
        content_type="application/pdf",
    )
    monkeypatch.setattr(fetch_mod, "fetch", lambda _session, _url: response)

    def _raise_invalid_argument(*_args, **_kwargs):
        raise OSError(22, "Invalid argument")

    monkeypatch.setattr("builtins.open", _raise_invalid_argument)
    saved = fetch_mod.download_file(session=None, url=response.url, out_dir=str(tmp_path))
    assert saved is None


def test_zendesk_cloudflare_fallback_discovers_pdf_links(tmp_path, monkeypatch):
    challenge_html = "<html><title>Just a moment...</title><body>Cloudflare challenge-platform cf-ray</body></html>"
    pages = {
        "https://support.roborock.com/hc/en-us/categories/360001116932": FakeResponse(
            "https://support.roborock.com/hc/en-us/categories/360001116932",
            challenge_html,
            status_code=403,
            content_type="text/html",
        ),
        "https://support.roborock.com/hc/article_attachments/123456": FakeResponse(
            "https://support.roborock.com/hc/article_attachments/123456",
            "pdf-bytes",
            status_code=200,
            content_type="application/pdf",
        ),
    }

    def _fake_fetch(_session, url):
        return pages.get(url, FakeResponse(url, "<html></html>"))

    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)
    monkeypatch.setattr(
        "pipeline.crawler.engine.discover_links_via_zendesk_api",
        lambda _session, _url, _hosts: ["https://support.roborock.com/hc/article_attachments/123456"],
    )

    cfg = SiteConfig(
        name="Roborock",
        start_urls=["https://support.roborock.com/hc/en-us/categories/360001116932"],
        allowed_hosts=["support.roborock.com"],
        max_pages=5,
        max_depth=2,
    )
    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="z1", resume=False)
    assert result.downloads == 1


def test_zendesk_content_articles_are_collected_from_public_api(tmp_path, monkeypatch):
    category = "https://support.example.com/hc/he/categories/123-JIMMY"
    article_url = "https://support.example.com/hc/he/articles/456"
    article = {
        "html_url": article_url,
        "title": "מדריך למוצר",
        "section_name": "JIMMY H11 Pro",
        "body": "<p>" + "הוראות שימוש ותחזוקה למוצר. " * 12 + "</p>",
    }
    monkeypatch.setattr("pipeline.crawler.engine.list_help_center_articles",
                        lambda _session, _url, _hosts, _limit: ([article], False))
    monkeypatch.setattr("pipeline.crawler.engine.discover_urls", lambda *args, **kwargs: [])
    monkeypatch.setattr("pipeline.crawler.engine.fetch",
                        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("HTML fetch is unnecessary")))
    cfg = SiteConfig(name="JIMMY", start_urls=[category], allowed_hosts=["support.example.com"],
                     kind="content", scope="section", include_url_patterns=["/categories/123-JIMMY"],
                     max_pages=10, min_words=25, crawl_content_types=["pages"])

    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="zendesk-content")

    assert result.pages_crawled == 1
    assert result.pages_captured == 1
    rows = list(load_jsonl(tmp_path / "JIMMY" / "pages.jsonl"))
    assert len(rows) == 1
    assert rows[0]["url"] == article_url
    assert rows[0]["source"] == "zendesk_api"
    assert rows[0]["title"] == "JIMMY | H11 Pro | מדריך למוצר"
    assert "JIMMY | H11 Pro | מדריך למוצר" in rows[0]["markdown"]
    assert "הוראות שימוש" in rows[0]["markdown"]
    from backend.services.content_documents import rows_for_page
    search_rows = rows_for_page(rows[0], company_id="ronlight", vendor="JIMMY")
    assert search_rows
    assert all(row["product_name"] == rows[0]["title"] for row in search_rows)


def test_zendesk_article_api_keeps_selected_attachments(tmp_path, monkeypatch):
    category = "https://support.example.com/hc/he/categories/123-JIMMY"
    attachment = "https://support.example.com/hc/article_attachments/789/manual.pdf"
    monkeypatch.setattr("pipeline.crawler.engine.list_help_center_articles", lambda *args: ([{
        "html_url": "https://support.example.com/hc/he/articles/456",
        "title": "מדריך",
        "body": "<p>" + "הוראות שימוש מפורטות. " * 12 + "</p>",
    }], False))
    monkeypatch.setattr("pipeline.crawler.engine.discover_links_via_zendesk_api",
                        lambda *args: [attachment])
    monkeypatch.setattr("pipeline.crawler.engine.discover_urls", lambda *args, **kwargs: [])
    monkeypatch.setattr("pipeline.crawler.engine.download_file", lambda *args: None)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    cfg = SiteConfig(name="JIMMY", start_urls=[category], allowed_hosts=["support.example.com"],
                     kind="content", include_url_patterns=["/categories/123-JIMMY"],
                     crawl_content_types=["pages", "pdf"], max_pages=10)

    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="zendesk-attachments")

    assert result.pages_captured == 1
    assert result.downloads == 1


def test_zendesk_fallback_with_playwright_uses_requests_for_article_attachments(tmp_path, monkeypatch):
    challenge_html = "<html><title>Just a moment...</title><body>Cloudflare challenge-platform cf-ray</body></html>"
    attachment_url = "https://support.roborock.com/hc/article_attachments/123456"
    pages = {
        attachment_url: FakeResponse(
            attachment_url,
            "pdf-bytes",
            status_code=200,
            content_type="application/pdf",
        ),
    }
    playwright_calls = []

    class FakePlaywrightSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return None

        def fetch_html(self, url):
            playwright_calls.append(url)
            if "article_attachments" in url:
                raise AssertionError("article attachment URLs should be fetched via requests, not Playwright")
            return challenge_html

    def _fake_fetch(_session, url):
        return pages.get(url, FakeResponse(url, "<html></html>"))

    monkeypatch.setattr("pipeline.crawler.engine.fetch", _fake_fetch)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda self, session, url: True)
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", True)
    monkeypatch.setattr("pipeline.crawler.engine.PlaywrightSession", FakePlaywrightSession)
    monkeypatch.setattr(
        "pipeline.crawler.engine.discover_links_via_zendesk_api",
        lambda _session, _url, _hosts: [attachment_url],
    )

    cfg = SiteConfig(
        name="RoborockPW",
        start_urls=["https://support.roborock.com/hc/en-us/categories/360001116932"],
        allowed_hosts=["support.roborock.com"],
        max_pages=5,
        max_depth=2,
        use_playwright=True,
    )
    result = crawl_site(cfg=cfg, out_root=str(tmp_path), run_id="z2", resume=False)
    assert result.downloads == 1
    assert all("/article_attachments/" not in url for url in playwright_calls)
