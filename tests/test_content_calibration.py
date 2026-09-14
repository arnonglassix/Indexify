"""Smart calibration of content sources reads robots.txt, the sitemap and the start
page instead of producing a catalog recipe for a site that has no products."""

from pipeline.crawler.utils import canonicalize_url
from backend.services.content_calibration import (
    apply_content_plan,
    calibrate_content_source,
    page_delivery,
    robots_exclusions,
    section_counts,
)

SITE = "https://tv.example"

NEXT_PAGE = """<html><body><div id="root"></div>
<a href="/login">Login</a><a href="/help-center/1">Help</a>
<script id="__NEXT_DATA__" type="application/json">{"props": {}}</script></body></html>"""

SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://tv.example/</loc></url>
<url><loc>https://tv.example/tvchannels/1</loc></url>
<url><loc>https://tv.example/tvchannels/2</loc></url>
<url><loc>https://tv.example/tvchannels/3</loc></url>
<url><loc>https://tv.example/help-center/1</loc></url>
<url><loc>https://tv.example/help-center/2</loc></url>
<url><loc>https://tv.example/sign-up/1/1</loc></url>
<url><loc>https://other.example/elsewhere</loc></url>
</urlset>"""

ROBOTS = "User-agent: *\nAllow: /\nDisallow: */sign-up\nSitemap: https://tv.example/sitemap.xml\n"


class Response:
    def __init__(self, status: int, body: str = ""):
        self.status_code = status
        self.content = body.encode("utf-8")


class Session:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, timeout=20, allow_redirects=True):
        self.requested.append(url)
        return Response(200, self.pages[url]) if url in self.pages else Response(404)


def site(**overrides):
    pages = {f"{SITE}/robots.txt": ROBOTS, f"{SITE}/sitemap.xml": SITEMAP, f"{SITE}/": NEXT_PAGE, f"{SITE}/help-center": NEXT_PAGE}
    pages.update(overrides)
    return Session({url: body for url, body in pages.items() if body is not None})


def test_robots_rules_become_crawler_patterns():
    assert robots_exclusions(ROBOTS) == ["/sign-up"]
    # Rules for another crawler, "Disallow: /" and empty rules are not ours to apply.
    text = "User-agent: Googlebot\nDisallow: /private\n\nUser-agent: *\nDisallow:\nDisallow: /\nDisallow: /tmp/$\n"
    assert robots_exclusions(text) == ["/tmp/"]
    # One group can name several agents.
    assert robots_exclusions("User-agent: bingbot\nUser-agent: *\nDisallow: /cart\n") == ["/cart"]


def test_sections_are_counted_by_top_level_path():
    urls = [f"{SITE}/", f"{SITE}/a/1", f"{SITE}/a/2", f"{SITE}/b"]
    assert section_counts(urls) == [{"path": "/a", "pages": 2}, {"path": "/", "pages": 1}, {"path": "/b", "pages": 1}]


def test_a_whole_site_plan_takes_everything_but_what_is_not_content():
    plan = calibrate_content_source(f"{SITE}/", scope="site", session=site())

    assert plan["include_url_patterns"] == []
    assert plan["exclude_url_patterns"] == ["/sign-up", "/login"]
    assert plan["sitemap_pages"] == 6  # the sign-up page and the other host are out
    assert plan["sections"][0] == {"path": "/tvchannels", "pages": 3}
    assert plan["use_playwright"] is False and plan["embedded_data"] is True
    assert plan["max_pages"] == 50
    assert "/sign-up" in plan["summary"] and "כל האתר" in plan["summary"]


def test_a_section_plan_stays_inside_its_section():
    plan = calibrate_content_source(f"{SITE}/help-center", scope="section", session=site())
    assert plan["include_url_patterns"] == ["/help-center"]
    assert plan["sitemap_pages"] == 2
    assert [item["path"] for item in plan["sections"]] == ["/help-center"]


def test_an_empty_shell_without_a_payload_needs_a_browser():
    shell = "<html><body><div id='app'></div><script src='/app.js'></script></body></html>"
    assert page_delivery(shell)["needs_browser"] is True
    article = "<html><body><article>" + "word " * 200 + "</article></body></html>"
    assert page_delivery(article)["needs_browser"] is False


def test_without_a_sitemap_the_current_ceiling_is_kept():
    plan = calibrate_content_source(f"{SITE}/", session=site(**{f"{SITE}/sitemap.xml": None}), current={"max_pages": 300})
    assert plan["sitemap_pages"] == 0
    assert plan["max_pages"] == 300
    assert "לא נמצא sitemap" in plan["summary"]


def test_the_ceiling_leaves_room_beyond_the_sitemap():
    locs = "".join(f"<url><loc>{SITE}/page/{i}</loc></url>" for i in range(102))
    plan = calibrate_content_source(f"{SITE}/", session=site(**{f"{SITE}/sitemap.xml": f"<urlset>{locs}</urlset>"}))
    assert plan["sitemap_pages"] == 102
    assert plan["max_pages"] == 160


def test_applying_a_plan_changes_crawl_settings_only():
    index = {"name": "TV", "kind": "content", "start_urls": [f"{SITE}/"], "product_keywords": ["/p/"],
             "custom_selectors": {"title": "h1"}, "include_url_patterns": ["/help-center"], "max_pages": 150}
    plan = {"scope": "site", "include_url_patterns": [], "exclude_url_patterns": ["/sign-up"], "max_pages": 160,
            "use_playwright": False, "summary": "ignored"}
    updated = apply_content_plan(index, plan)
    assert updated["include_url_patterns"] == [] and updated["exclude_url_patterns"] == ["/sign-up"]
    assert updated["max_pages"] == 160 and updated["kind"] == "content"
    assert updated["product_keywords"] == ["/p/"] and updated["custom_selectors"] == {"title": "h1"}
    assert "summary" not in updated and index["max_pages"] == 150


def test_a_site_root_is_one_page_with_or_without_its_slash():
    """A whole-site crawl reached the home page as both forms and kept it twice, so
    every search result from it appeared twice."""
    assert canonicalize_url("https://tv.example") == canonicalize_url("https://tv.example/") == "https://tv.example/"
    assert canonicalize_url("https://tv.example/help-center") == "https://tv.example/help-center"
    assert canonicalize_url("https://tv.example?utm_source=x") == "https://tv.example/"
