"""The crawl engine against pretend sites, compared with what it produced before it was split up.

Each test builds a World (tests/crawl_world.py), crawls it, and compares everything the crawl
did -- the files, the result, every request in order, the events -- with a stored snapshot.
`UPDATE_GOLDEN=1 pytest tests/test_crawl_golden.py` writes the snapshots again; do that only
for a change that is meant to change what a crawl does, and read the diff of the snapshots.
"""

import json

import pytest

from pipeline.config import SiteConfig
from pipeline.crawler.engine import crawl_site
from pipeline.storage import save_checkpoint
from tests.crawl_world import Reply, World, compare, record

LONG = ("<p>Fit the bracket flush against the frame and tighten both screws evenly until the plate "
        "no longer moves under firm hand pressure, then check it once more.</p>"
        "<p>Check the alignment before drilling, because the mounting holes cannot be moved after "
        "the anchors have been seated in the wall.</p>")
MENU = "<nav><p>Home Products Support Contact Legal Notices Careers</p></nav>"
FOOTER = "<footer><p>All rights reserved. Terms of use and privacy policy apply to every page of this site.</p></footer>"


def article(title: str, body: str = LONG, extra: str = "") -> str:
    return f"<html><head><title>{title}</title></head><body>{MENU}<main><h1>{title}</h1>{body}{extra}</main>{FOOTER}</body></html>"


def product(name: str, sku: str, links: str = "") -> str:
    return (f"<html><head><title>{name}</title></head><body><h1>{name}</h1><div class='sku'>SKU: {sku}</div>"
            f"<p>{name} in stock, price 19.90</p>{links}</body></html>")


def crawl(tmp_path, monkeypatch, world, cfg, *, playwright=False, **kwargs):
    world.install(monkeypatch, playwright=playwright)
    result = crawl_site(cfg, str(tmp_path), run_id="golden", **kwargs)
    return record(world, result, tmp_path, cfg.name)


def catalog_cfg(**kwargs):
    base = dict(name="Shop", start_urls=["https://shop.example/start"], allowed_hosts=["shop.example"],
                max_pages=30, max_depth=3, js_fallback=False)
    base.update(kwargs)
    return SiteConfig(**base)


def content_cfg(**kwargs):
    base = dict(name="Help", start_urls=["https://help.example/help/index"], allowed_hosts=["help.example"],
                max_pages=40, max_depth=3, js_fallback=False, kind="content", scope="section",
                crawl_content_types=["pages", "images", "videos", "pdf", "documents", "presentations"])
    base.update(kwargs)
    return SiteConfig(**base)


def test_catalog_walk(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://shop.example/start": Reply("", product("Start", "S-0", (
            '<a href="/catalog/all">All</a><a href="/products/a">A</a><a href="/products/b">B</a>'
            '<a href="/about">About</a><a href="/files/brochure.pdf">Brochure</a>'
            '<a href="https://elsewhere.example/x">Other site</a><a href="/products/gone">Gone</a>'
            '<a href="/static/app.js">App</a>'))),
        "https://shop.example/catalog/all": Reply("", product("Catalog", "C-1", '<a href="/products/c">C</a>')),
        "https://shop.example/products/a": Reply("", product("Alpha", "A-1")),
        "https://shop.example/products/b": Reply("", product("Beta", "B-2", '<a href="/products/a">A again</a>')),
        "https://shop.example/products/c": Reply("", product("Gamma", "G-3")),
        "https://shop.example/about": Reply("", "<html><body><a href='/products/a'>A</a><p>About us</p></body></html>"),
        "https://shop.example/products/gone": Reply("", "not here", status=404),
    }
    for url, reply in list(world.pages.items()):
        if isinstance(reply, Reply):
            reply.url = url
    cfg = catalog_cfg(crawl_content_types=["pages", "pdf", "documents"])
    compare("catalog_walk", crawl(tmp_path, monkeypatch, world, cfg, save_html_snapshots=True, checkpoint_every=2))


def test_content_site_with_sitemap_documents_and_media(tmp_path, monkeypatch):
    world = World()
    body = LONG + "<img src='/img/bracket.png' alt='Bracket'>" + "<iframe src='https://www.youtube.com/embed/abcdefghijk'></iframe>"
    world.pages = {
        "https://help.example/help/index": Reply("", article("Help centre", body, (
            '<a href="/help/install">Install</a><a href="/help/thin">Thin</a><a href="/help/manual.pdf">Manual</a>'
            '<a href="/help/download?id=7">Download</a><a href="/help/deck.pptx">Deck</a><a href="/help/photo.jpg">Photo</a>'
            '<a href="https://www.youtube.com/watch?v=abcdefghijk">Video</a><a href="/help/notes.docx">Notes</a>'
            '<a href="/other/outside">Outside</a>'))),
        "https://help.example/help/install": Reply("", article("Installing")),
        "https://help.example/help/thin": Reply("", "<html><title>Thin</title><body><p>Too short.</p></body></html>"),
        "https://help.example/help/download?id=7": Reply("", "%PDF fixture", content_type="application/pdf"),
        "https://help.example/help/from-sitemap-1": Reply("", article("From the sitemap one")),
        "https://help.example/help/from-sitemap-2": Reply("", article("From the sitemap two")),
    }
    for number in range(3, 9):
        world.pages[f"https://help.example/help/page-{number}"] = Reply("", article(f"Page {number}"))
        world.sitemap.append(f"https://help.example/help/page-{number}")
    world.sitemap += ["https://help.example/help/from-sitemap-1", "https://help.example/help/from-sitemap-2",
                      "https://help.example/help/install", "https://help.example/help/index"]
    world.pdf_sections = {"https://help.example/help/manual.pdf": 2, "https://help.example/help/download?id=7": 1}
    for url, reply in list(world.pages.items()):
        reply.url = url
    compare("content_site", crawl(tmp_path, monkeypatch, world, content_cfg(min_words=25)))


def test_second_crawl_revalidates_with_the_cache(tmp_path, monkeypatch):
    world = World()
    pages = {"https://help.example/help/index": article("Help centre", LONG + '<a href="/help/install">Install</a>'),
             "https://help.example/help/install": article("Installing")}

    def answer(url):
        def reply(headers):
            if headers.get("If-None-Match") == '"v1"':
                return Reply(url, "", status=304, headers={"ETag": '"v1"'})
            return Reply(url, pages[url], headers={"ETag": '"v1"', "Last-Modified": "Wed, 01 Jan 2026 00:00:00 GMT"})
        return reply

    world.pages = {url: answer(url) for url in pages}
    cfg = content_cfg()
    world.install(monkeypatch)
    first = crawl_site(cfg, str(tmp_path), run_id="golden")
    first_record = record(world, first, tmp_path, cfg.name)
    world.calls, world.events = [], []
    second = crawl_site(cfg, str(tmp_path), run_id="golden")
    compare("second_crawl_cache", {"first": first_record, "second": record(world, second, tmp_path, cfg.name)})


def test_resume_from_a_checkpoint(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://shop.example/products/p2": Reply("", product("Second", "P-2", '<a href="/products/p3">Third</a>')),
        "https://shop.example/products/p3": Reply("", product("Third", "P-3")),
    }
    for url, reply in world.pages.items():
        reply.url = url
    cfg = catalog_cfg()
    site = tmp_path / cfg.name
    site.mkdir(parents=True)
    (site / "products.jsonl").write_text(json.dumps({"url": "https://shop.example/products/p1", "product_name": "First", "catalog_number": "P-1"}) + "\n", encoding="utf-8")
    (site / "pages.jsonl").write_text(json.dumps({"url": "https://shop.example/doc.pdf#page=2", "source": "pdf"}) + "\n", encoding="utf-8")
    save_checkpoint(str(site / "checkpoint.json"), {
        "queue": [["https://shop.example/products/p2", 1]], "seen": ["https://shop.example/start"],
        "enqueued": ["https://shop.example/products/p2", "https://shop.example/start"],
        "parsed_product_urls": [], "parsed_catalog_urls": [], "catalog_links": ["https://shop.example/catalog/x"],
        "download_links": ["https://shop.example/files/a.pdf"], "downloaded_urls": [], "pages_crawled": 5,
    })
    compare("resume", crawl(tmp_path, monkeypatch, world, cfg, resume=True))


def two_pages():
    world = World()
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", '<a href="/products/a">A</a>')),
                   "https://shop.example/products/a": Reply("https://shop.example/products/a", product("Alpha", "A-1"))}
    return world


def test_a_paused_crawl_waits_and_then_goes_on(tmp_path, monkeypatch):
    world = two_pages()
    control = tmp_path / "control"
    control.mkdir()
    (control / "pause.flag").write_text("", encoding="utf-8")

    def lift_after_two_waits(seconds):
        if sum(1 for call in world.calls if call[0] == "sleep" and call[1] == 1.0) == 2:
            (control / "pause.flag").unlink()

    world.on_sleep = lift_after_two_waits
    compare("pause_then_go_on", crawl(tmp_path / "out", monkeypatch, world, catalog_cfg(), control_dir=str(control)))


def test_a_stop_asked_for_midway_keeps_the_place(tmp_path, monkeypatch):
    world = two_pages()
    control = tmp_path / "control"
    control.mkdir()
    world.on_polite = lambda: (control / "stop.flag").write_text("", encoding="utf-8")
    compare("stop_midway", crawl(tmp_path / "out", monkeypatch, world, catalog_cfg(), control_dir=str(control)))


def test_stop_flag_before_anything(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0"))}
    control = tmp_path / "control"
    control.mkdir()
    (control / "stop.flag").write_text("", encoding="utf-8")
    (control / "pause.flag").write_text("", encoding="utf-8")
    compare("stop_at_once", crawl(tmp_path / "out", monkeypatch, world, catalog_cfg(), control_dir=str(control)))


def test_a_site_that_keeps_refusing_is_left_alone(tmp_path, monkeypatch):
    world = World()
    refuse = Reply("", "Error 1015 rate limited", status=429, headers={"Retry-After": "1"})
    world.pages = {f"https://shop.example/products/{n}": refuse for n in range(6)}
    cfg = catalog_cfg(start_urls=[f"https://shop.example/products/{n}" for n in range(6)])
    compare("rate_limited_stop", crawl(tmp_path, monkeypatch, world, cfg))


def test_a_page_told_to_slow_down_is_tried_once_more(tmp_path, monkeypatch):
    world = World()
    slow = Reply("https://shop.example/products/a", "slow down", status=429)
    world.pages = {
        "https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", '<a href="/products/a">A</a><a href="/products/b">B</a>')),
        "https://shop.example/products/a": [slow, Reply("https://shop.example/products/a", product("Alpha", "A-1"))],
        "https://shop.example/products/b": Reply("https://shop.example/products/b", "boom", status=500),
    }
    compare("retry_after_429", crawl(tmp_path, monkeypatch, world, catalog_cfg()))


def test_cloudflare_challenge_falls_back_to_the_help_center_api(tmp_path, monkeypatch):
    world = World()
    challenge = "Just a moment... Checking your browser cf-browser-verification"
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + '<a href="/help/blocked">Blocked</a><a href="/help/challenge">Challenge</a>')),
        "https://help.example/help/blocked": Reply("https://help.example/help/blocked", challenge, status=403),
        "https://help.example/help/challenge": Reply("https://help.example/help/challenge", "<html><title>Just a moment...</title><body>Enable JavaScript and cookies to continue cf-challenge</body></html>"),
        "https://help.example/help/api-1": Reply("https://help.example/help/api-1", article("Found through the API")),
    }
    world.zendesk_links = {
        "https://help.example/help/blocked": ["https://help.example/help/api-1"],
        "https://help.example/help/challenge": ["https://help.example/help/api-1"],
        "https://help.example/help/index": [],
    }
    compare("cloudflare_fallback", crawl(tmp_path, monkeypatch, world, content_cfg()))


def test_zendesk_help_center_articles_are_read_from_the_api(tmp_path, monkeypatch):
    world = World()
    world.articles = [
        {"html_url": "https://support.example/hc/en-us/articles/1-first", "title": "First", "body": "<p>" + "Reset the device by holding the button for ten seconds. " * 4 + "</p><img src='/a.png' alt='a'><a href='/hc/en-us/articles/3-third'>Third</a>", "section": "Setup"},
        {"html_url": "https://support.example/hc/en-us/articles/2-second", "title": "Second", "body": "<p>Short.</p>", "section": "Setup"},
        {"html_url": "https://support.example/hc/en-us/articles/3-third", "title": "Third", "body": "<p>" + "Charge the battery fully before the first use of the device. " * 4 + "</p>", "section": "Care"},
    ]
    world.articles_limited = True
    world.zendesk_links = {"https://support.example/hc/en-us/categories/1-Help": ["https://support.example/hc/en-us/article_attachments/9/manual.pdf"]}
    world.pdf_sections = {"https://support.example/hc/en-us/article_attachments/9/manual.pdf": 1}
    world.pages = {"https://support.example/hc/en-us/article_attachments/9/manual.pdf": Reply("", "%PDF", content_type="application/pdf")}
    cfg = content_cfg(name="Zen", start_urls=["https://support.example/hc/en-us/categories/1-Help"], allowed_hosts=["support.example"], scope="site")
    world.install(monkeypatch)
    result = crawl_site(cfg, str(tmp_path), run_id="golden")
    compare("zendesk_articles", record(world, result, tmp_path, cfg.name))


def test_the_browser_takes_over_from_a_page_that_needs_it(tmp_path, monkeypatch):
    world = World()
    shell = "<html><body><div id='root'></div>" + "<script src='/a.js'></script>" * 9 + "</body></html>"
    world.pages = {
        "https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", "".join(f'<a href="/products/{n}">P{n}</a>' for n in range(1, 9)))),
        "https://shop.example/products/1": Reply("https://shop.example/products/1", shell),
        "https://shop.example/products/2": Reply("https://shop.example/products/2", shell),
        "https://shop.example/products/3": Reply("https://shop.example/products/3", shell),
        "https://shop.example/products/4": Reply("https://shop.example/products/4", "<html><body><h1>Bare</h1></body></html>"),
        "https://shop.example/products/5": Reply("https://shop.example/products/5", "<html><body><h1>Bare too</h1></body></html>"),
        "https://shop.example/products/6": Reply("https://shop.example/products/6", "<html><body><h1>Bare three</h1></body></html>"),
    }
    world.rendered = {
        "https://shop.example/products/1": product("Rendered one", "R-1"),
        "https://shop.example/products/2": product("Rendered two", "R-2"),
        "https://shop.example/products/4": product("Rendered four", "R-4", "<p>Full description of the fourth product with many words to score well</p>"),
    }
    cfg = catalog_cfg(js_fallback=True)
    compare("browser_fallback", crawl(tmp_path, monkeypatch, world, cfg, playwright=True))


def test_a_browser_first_site(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://shop.example/files/a.pdf": Reply("", "%PDF", content_type="application/pdf")}
    world.rendered = {
        "https://shop.example/start": product("Start", "S-0", '<a href="/products/a">A</a><a href="/files/a.pdf">File</a>'),
        "https://shop.example/products/a": product("Alpha", "A-1"),
    }
    cfg = catalog_cfg(use_playwright=True, js_fallback=True)
    compare("browser_first", crawl(tmp_path, monkeypatch, world, cfg, playwright=True))


def test_a_content_site_that_looks_like_a_shell_is_read_without_a_browser(tmp_path, monkeypatch):
    world = World()
    page = article("Server rendered", LONG).replace("</body>", "<script id='__NEXT_DATA__'></script></body>")
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", page)}
    world.rendered = {}
    compare("content_shell_read", crawl(tmp_path, monkeypatch, world, content_cfg(js_fallback=True), playwright=True))


def test_a_failing_fetch_is_counted_and_the_crawl_goes_on(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", '<a href="/products/a">A</a><a href="/products/b">B</a>')),
        "https://shop.example/products/a": RuntimeError("connection reset"),
        "https://shop.example/products/b": Reply("https://shop.example/products/b", product("Beta", "B-2")),
    }
    compare("fetch_raises", crawl(tmp_path, monkeypatch, world, catalog_cfg()))


def test_robots_and_hosts_and_depth_keep_pages_out(tmp_path, monkeypatch):
    world = World()
    world.robots_blocked = {"https://shop.example/products/private"}
    world.pages = {
        "https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", (
            '<a href="/products/private">Private</a><a href="/products/deep">Deep</a><a href="/products/ok">Ok</a>'))),
        "https://shop.example/products/deep": Reply("https://shop.example/products/deep", product("Deep", "D-1", '<a href="/products/deeper">Deeper</a>')),
        "https://shop.example/products/deeper": Reply("https://shop.example/products/deeper", product("Deeper", "D-2")),
        "https://shop.example/products/ok": Reply("https://shop.example/products/ok", product("Ok", "O-1")),
    }
    compare("robots_hosts_depth", crawl(tmp_path, monkeypatch, world, catalog_cfg(max_depth=1), ignore_robots=False))


def test_a_page_budget_leaves_the_rest_queued(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", "".join(f'<a href="/products/{n}">P{n}</a>' for n in range(6)))),
                   **{f"https://shop.example/products/{n}": Reply(f"https://shop.example/products/{n}", product(f"P{n}", f"P-{n}")) for n in range(6)}}
    compare("page_budget", crawl(tmp_path, monkeypatch, world, catalog_cfg(max_pages=3)))


def test_interactive_catalogs_and_listing_pages(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://shop.example/start": Reply("https://shop.example/start", product("Start", "S-0", '<a href="/products/flip">Flip</a><a href="/products/list">List</a><a href="/products/plain">Plain</a>')),
        "https://shop.example/products/flip": Reply("https://shop.example/products/flip", product("Flip", "F-1")),
        "https://shop.example/products/list": Reply("https://shop.example/products/list", product("List", "L-1")),
        "https://shop.example/products/plain": Reply("https://shop.example/products/plain", product("Plain", "P-1")),
    }

    def parsed(url, html, selectors):
        row = {"doc_id": url, "url": url, "product_name": url.rsplit("/", 1)[-1], "sku": "X", "catalog_number": "" if url.endswith("plain") else "X-1"}
        if url.endswith("flip"):
            row["content_type"] = "interactive_catalog"
        if url.endswith("list"):
            row["is_product_detail"] = False
        return row

    monkeypatch.setattr("pipeline.crawler.engine.parse_product_page", parsed)
    compare("catalog_kinds", crawl(tmp_path, monkeypatch, world, catalog_cfg()))


def test_pdf_only_source_follows_a_landing_page_on_a_document_host(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
            '<a href="https://docs.other.example/manuals/index.html">Manuals</a>'
            '<a href="https://docs.other.example/files/guide.pdf">Guide</a>'
            '<a href="https://docs.other.example/private/secret.html">Secret</a>'))),
        "https://docs.other.example/manuals/index.html": Reply("https://docs.other.example/manuals/index.html", article("Manuals", LONG + '<a href="/files/second.pdf">Second</a>')),
    }
    world.pdf_sections = {"https://docs.other.example/files/guide.pdf": 2, "https://docs.other.example/files/second.pdf": 1}
    cfg = content_cfg(crawl_content_types=["pdf"], exclude_url_patterns=["/private/"])
    compare("pdf_only", crawl(tmp_path, monkeypatch, world, cfg))


def test_downloads_that_fail_and_types_that_are_not_wanted(tmp_path, monkeypatch):
    world = World()
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + (
            '<a href="/help/a.pdf">A</a><a href="/help/b.pdf">B</a><a href="/help/c.docx">C</a><a href="/help/d.png">D</a>'))),
        "https://help.example/help/typed": Reply("https://help.example/help/typed", "PK", content_type="application/zip"),
    }
    world.downloads_fail = {"https://help.example/help/b.pdf"}
    world.pdf_sections = {"https://help.example/help/a.pdf": 1}
    cfg = content_cfg(crawl_content_types=["pages", "pdf"])
    compare("downloads_and_types", crawl(tmp_path, monkeypatch, world, cfg))


def test_media_only_and_presentation_pages(tmp_path, monkeypatch):
    world = World()
    page = ("<html><head><title>Gallery</title></head><body><h1>Gallery</h1>"
            "<img src='/gallery/one.png' alt='One'><video src='/gallery/clip.mp4'></video></body></html>")
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", page.replace("</body>", '<a href="/help/gallery">More</a><a href="https://docs.google.com/presentation/d/abc123/edit">Slides</a><a href="/help/slides.pptx">Deck</a><a href="/help/export">Export</a></body>')),
        "https://help.example/help/gallery": Reply("https://help.example/help/gallery", page),
        "https://help.example/help/export": Reply("https://help.example/help/export", "PK", content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    }
    cfg = content_cfg(crawl_content_types=["images", "videos", "presentations"])
    compare("media_and_presentations", crawl(tmp_path, monkeypatch, world, cfg))


def test_boilerplate_is_removed_once_enough_pages_repeat_it(tmp_path, monkeypatch):
    world = World()
    world.pages = {"https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + "".join(f'<a href="/help/p{n}">P{n}</a>' for n in range(9))))}
    for n in range(9):
        world.pages[f"https://help.example/help/p{n}"] = Reply(f"https://help.example/help/p{n}", article(f"Page {n}", LONG + f"<p>Unique text of page {n} that only this page carries, in full.</p>"))
    compare("boilerplate", crawl(tmp_path, monkeypatch, world, content_cfg()))


@pytest.mark.parametrize("scope", ["single", "site", "list"])
def test_scopes(tmp_path, monkeypatch, scope):
    world = World()
    world.pages = {
        "https://help.example/help/index": Reply("https://help.example/help/index", article("Index", LONG + '<a href="/help/in">In</a><a href="/elsewhere/out">Out</a>')),
        "https://help.example/help/in": Reply("https://help.example/help/in", article("In")),
        "https://help.example/elsewhere/out": Reply("https://help.example/elsewhere/out", article("Out")),
    }
    cfg = content_cfg(scope=scope, include_url_patterns=["/help/", "/elsewhere/"] if scope == "site" else [])
    compare(f"scope_{scope}", crawl(tmp_path, monkeypatch, world, cfg))
