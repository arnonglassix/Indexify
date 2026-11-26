"""The less usual paths of the crawl engine, compared with the snapshots in tests/golden/crawl.

See tests/test_crawl_golden.py for what these are and how the snapshots are made.
"""

import json
import pytest
from pipeline.crawler.access import SourceAccessError

from pipeline.crawler.engine import crawl_site
from tests.crawl_world import Reply, World, compare, record
from tests.test_crawl_golden import LONG, article, catalog_cfg, content_cfg, crawl, product, two_pages


def test_a_fresh_run_starts_from_empty_files_and_drops_old_snapshots(tmp_path, monkeypatch):
    world = two_pages()
    cfg = catalog_cfg()
    site = tmp_path / cfg.name
    (site / "html").mkdir(parents=True)
    (site / "html" / "old.html").write_text("<html></html>", encoding="utf-8")
    (site / "products.jsonl").write_text('{"url": "https://shop.example/old", "product_name": "Old"}\n', encoding="utf-8")
    (site / "catalog_entries.jsonl").write_text('{"url": "https://shop.example/old-entry"}\n', encoding="utf-8")
    (site / "pages.jsonl").write_text('{"url": "https://shop.example/old-page"}\n', encoding="utf-8")
    compare("fresh_run", crawl(tmp_path, monkeypatch, world, cfg))


def test_resume_reads_every_kind_of_saved_row(tmp_path, monkeypatch):
    world = two_pages()
    cfg = catalog_cfg()
    site = tmp_path / cfg.name
    site.mkdir(parents=True)
    (site / "catalog_entries.jsonl").write_text('{"url": "https://shop.example/products/a"}\n', encoding="utf-8")
    (site / "products.jsonl").write_text("", encoding="utf-8")
    compare("resume_without_checkpoint", crawl(tmp_path, monkeypatch, world, cfg, resume=True))


def test_the_same_start_url_twice_is_visited_once(tmp_path, monkeypatch):
    world = two_pages()
    cfg = catalog_cfg(start_urls=["https://shop.example/start", "https://shop.example/start#again", "https://shop.example/start"])
    compare("duplicate_start", crawl(tmp_path, monkeypatch, world, cfg))


def test_downloads_a_page_can_not_be_asked_for(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
            '<a href="/help/dl?id=1">Download</a><a href="/help/zipped">Zipped</a><a href="/help/next">Next</a>'))),
        "https://help.example/help/dl?id=1": Reply("https://help.example/help/dl?id=1", "%PDF", content_type="application/pdf"),
        "https://help.example/help/zipped": Reply("https://help.example/help/zipped", "PK", content_type="application/zip"),
        "https://help.example/help/next": Reply("https://help.example/help/next", article("Next")),
    }
    world.pdf_sections = {"https://help.example/help/dl?id=1": 1}
    compare("binary_types_excluded", crawl(tmp_path, monkeypatch, world, content_cfg(crawl_content_types=["pages", "pdf"])))


def test_documents_with_media_or_without_readable_text(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
        '<a href="/help/scan.pdf">Scan</a><a href="/help/broken.pdf">Broken</a><a href="/help/media.pdf">Media</a><a href="/help/nomedia.pdf">No media</a>')))}
    media = {"kind": "image", "url": "https://help.example/help/media.pdf#image", "provider": "pdf"}
    world.document_media_rows = {"https://help.example/help/scan.pdf": [media], "https://help.example/help/media.pdf": [media]}
    world.document_media_errors = {"https://help.example/help/nomedia.pdf"}
    world.pdf_errors = {"https://help.example/help/broken.pdf"}
    world.pdf_sections = {"https://help.example/help/media.pdf": 1, "https://help.example/help/nomedia.pdf": 1}
    compare("document_media", crawl(tmp_path, monkeypatch, world, content_cfg()))


def test_presentations_that_are_unwanted_or_cannot_be_exported(tmp_path, monkeypatch):
    world = World()
    world.presentation_fails = True
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
        '<a href="/help/deck.pptx">Deck</a><a href="/help/other.ppt">Other</a>')))}
    starts = ["https://help.example/help/index", "https://help.example/help/start.pptx"]
    compare("presentation_export_fails", crawl(tmp_path, monkeypatch, world, content_cfg(start_urls=starts)))
    second = World()
    second.pages = world.pages
    compare("presentations_unwanted", crawl(tmp_path / "again", monkeypatch, second, content_cfg(crawl_content_types=["pages"], start_urls=starts)))


def test_media_addresses_that_are_started_from_or_left_out(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", article("Index"))}
    starts = ["https://help.example/help/index", "https://help.example/help/photo.png", "https://help.example/help/clip.mp4",
              "https://www.youtube.com/watch?v=abcdefghijk"]
    compare("media_started_from", crawl(tmp_path, monkeypatch, world, content_cfg(start_urls=starts, crawl_content_types=["pages", "images"])))
    second = World()
    second.pages = world.pages
    compare("media_started_from_all", crawl(tmp_path / "again", monkeypatch, second, content_cfg(start_urls=starts)))


def test_every_reach_outside_can_fail_and_the_crawl_still_ends(tmp_path, monkeypatch):
    world = World()
    world.articles_fail = True
    world.sitemap_fails = True
    world.zendesk_errors = {"https://support.example/hc/en-us/categories/1-Help"}
    world.pages = {"https://support.example/hc/en-us/categories/1-Help": Reply("https://support.example/hc/en-us/categories/1-Help", article("Category"))}
    cfg = content_cfg(name="Zen", start_urls=["https://support.example/hc/en-us/categories/1-Help"], allowed_hosts=["support.example"], scope="site")
    compare("outside_failures", crawl(tmp_path, monkeypatch, world, cfg))


def test_help_center_articles_already_kept_and_attachments_that_fail(tmp_path, monkeypatch):
    world = World()
    body = "<p>" + "Reset the device by holding the button for ten seconds. " * 4 + "</p>"
    world.articles = [{"html_url": "https://support.example/hc/en-us/articles/1-first", "title": "First", "body": body, "section": "Setup"},
                      {"html_url": "https://support.example/hc/en-us/articles/2-second", "title": "Second", "body": body + "<img src='/a.png'>", "section": "Setup"}]
    world.zendesk_errors = {"https://support.example/hc/en-us/categories/1-Help"}
    cfg = content_cfg(name="Zen", start_urls=["https://support.example/hc/en-us/categories/1-Help"], allowed_hosts=["support.example"],
                      scope="site", crawl_content_types=["pages", "pdf"])
    site = tmp_path / cfg.name
    site.mkdir(parents=True)
    (site / "pages.jsonl").write_text(json.dumps({"url": "https://support.example/hc/en-us/articles/1-first", "source": "zendesk_api"}) + "\n", encoding="utf-8")
    compare("articles_already_kept", crawl(tmp_path, monkeypatch, world, cfg, resume=True))


def test_a_browser_that_will_not_start_or_is_not_installed(tmp_path, monkeypatch):
    world = two_pages()
    world.browser_fails = True
    compare("browser_will_not_start", crawl(tmp_path, monkeypatch, world, catalog_cfg(use_playwright=True), playwright=True))
    second = two_pages()
    compare("browser_not_installed", crawl(tmp_path / "again", monkeypatch, second, catalog_cfg(use_playwright=True), playwright=False))


def test_the_browser_fails_on_the_first_try_and_requests_take_over(tmp_path, monkeypatch):
    world = two_pages()
    world.rendered = {"https://shop.example/products/a": product("Alpha rendered", "A-1")}
    compare("browser_first_fails", crawl(tmp_path, monkeypatch, world, catalog_cfg(use_playwright=True, js_fallback=True), playwright=True))


def test_a_304_that_nothing_can_stand_in_for(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", "", status=304)}
    compare("not_modified_without_cache", crawl(tmp_path, monkeypatch, world, catalog_cfg()))


def test_a_challenge_answer_with_links_and_one_without(tmp_path, monkeypatch):
    world = World()
    challenge = "<html><title>Just a moment...</title><body>cloudflare challenge-platform</body></html>"
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
            '<a href="/help/a">A</a><a href="/help/b">B</a><a href="/help/c">C</a><a href="/help/d">D</a>'))),
        "https://help.example/help/a": Reply("https://help.example/help/a", challenge, status=403),
        "https://help.example/help/b": Reply("https://help.example/help/b", challenge, status=503),
        "https://help.example/help/c": Reply("https://help.example/help/c", challenge),
        "https://help.example/help/d": Reply("https://help.example/help/d", challenge),
        "https://help.example/help/found": Reply("https://help.example/help/found", article("Found")),
    }
    world.zendesk_links = {"https://help.example/help/a": ["https://help.example/help/found"], "https://help.example/help/c": ["https://help.example/help/found2"]}
    world.zendesk_later = {"https://help.example/help/a"}
    world.zendesk_errors = {"https://help.example/help/b", "https://help.example/help/d"}
    world.pages["https://help.example/help/found2"] = Reply("https://help.example/help/found2", article("Found too"))
    # Intentional behavior change: an unresolved security challenge now fails
    # the run rather than declaring the remaining queue successfully collected.
    with pytest.raises(SourceAccessError):
        crawl(tmp_path, monkeypatch, world, content_cfg())
    pages = tmp_path / content_cfg().name / 'pages.jsonl'
    assert not pages.exists() or 'challenge-platform' not in pages.read_text()


def test_reading_without_the_browser_can_fail(tmp_path, monkeypatch):
    world = World()
    page = article("Shell", LONG).replace("</body>", "<script id='__NEXT_DATA__'></script></body>")
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", page)}

    from pipeline.crawler.readable import extract_readable
    asked = []

    def broken_once(url, html, **kwargs):
        # The probe made before deciding to render fails; the reading of the page itself does not.
        asked.append(url)
        if len(asked) == 1:
            raise ValueError("cannot read")
        return extract_readable(url, html, **kwargs)

    monkeypatch.setattr("pipeline.crawler.engine.extract_readable", broken_once)
    compare("readable_raises", crawl(tmp_path, monkeypatch, world, content_cfg(js_fallback=True), playwright=True))


def test_many_rows_are_written_in_batches(tmp_path, monkeypatch):
    world = World()
    count = 60
    links = "".join(f'<a href="/help/p{n}">P{n}</a>' for n in range(count))
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + links))}
    for n in range(count):
        world.pages[f"https://help.example/help/p{n}"] = Reply(
            f"https://help.example/help/p{n}", article(f"Page {n}", LONG + f"<p>Unique text {n} that only this page carries, in full and long enough.</p>"))
    compare("many_pages", crawl(tmp_path, monkeypatch, world, content_cfg(max_pages=100)))


def test_many_products_and_catalogs_are_written_in_batches(tmp_path, monkeypatch):
    world = World()
    count = 110
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", "".join(f'<a href="/products/{n}">P{n}</a>' for n in range(count))))}
    for n in range(count):
        world.pages[f"https://shop.example/products/{n}"] = Reply(f"https://shop.example/products/{n}", product(f"P{n}", f"P-{n}"))

    def parsed(url, html, selectors):
        tail = url.rsplit("/", 1)[-1]
        row = {"doc_id": url, "url": url, "product_name": tail, "catalog_number": "N-1"}
        if tail.isdigit() and int(tail) % 2 == 0:
            row["content_type"] = "interactive_catalog"
        return row

    monkeypatch.setattr("pipeline.crawler.engine.parse_product_page", parsed)
    compare("many_products", crawl(tmp_path, monkeypatch, world, catalog_cfg(max_pages=130)))


def test_a_catalog_crawled_twice_reuses_the_parsed_rows(tmp_path, monkeypatch):
    world = two_pages()
    cfg = catalog_cfg()
    world.install(monkeypatch)
    first = crawl_site(cfg, str(tmp_path), run_id="golden")
    first_record = record(world, first, tmp_path, cfg.name)
    world.calls, world.events = [], []
    second = crawl_site(cfg, str(tmp_path), run_id="golden")
    compare("catalog_second_crawl", {"first": first_record, "second": record(world, second, tmp_path, cfg.name)})


def test_a_stop_during_the_last_downloads_keeps_the_place(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
        '<a href="https://docs.other.example/files/one.pdf">One</a><a href="https://docs.other.example/files/two.pdf">Two</a>')))}
    world.pdf_sections = {"https://docs.other.example/files/one.pdf": 1}
    control = tmp_path / "control"
    control.mkdir()
    world.on_polite = lambda: (control / "stop.flag").write_text("", encoding="utf-8")
    compare("stop_during_downloads", crawl(tmp_path / "out", monkeypatch, world, content_cfg(crawl_content_types=["pages", "pdf"]), control_dir=str(control)))


def test_a_checkpoint_is_kept_after_a_download_page(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", '<a href="/files/a.pdf">A</a><a href="/files/b.pdf">B</a>'))}
    compare("checkpoint_after_download", crawl(tmp_path, monkeypatch, world, catalog_cfg(crawl_content_types=["pdf"]), checkpoint_every=1))


def test_an_unreadable_products_file_does_not_stop_the_report(tmp_path, monkeypatch):
    world = two_pages()
    world.install(monkeypatch)

    def broken(path):
        raise ValueError("Invalid JSONL")

    monkeypatch.setattr("pipeline.crawler.engine.load_jsonl", broken)
    result = crawl_site(catalog_cfg(), str(tmp_path), run_id="golden")
    compare("products_unreadable", record(world, result, tmp_path, "Shop"))


def test_no_products_asks_for_the_automatic_repair(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", "<html><body><p>Nothing to sell here</p></body></html>")}
    compare("no_products_heal", crawl(tmp_path, monkeypatch, world, catalog_cfg()))
