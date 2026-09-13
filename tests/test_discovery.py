"""Sitemap discovery: ask the site for its index instead of crawling to find it."""

import gzip

import pytest
import requests

from pipeline.crawler.discovery import discover_urls, sitemap_urls_for


class FakeResponse:
    def __init__(self, content: bytes, status_code: int = 200):
        self.content = content
        self.status_code = status_code


class FakeSession:
    """Serves a fixed map of URL -> body, and records what was asked for."""

    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, timeout=None, allow_redirects=True):
        self.requested.append(url)
        if url not in self.pages:
            return FakeResponse(b"", 404)
        body = self.pages[url]
        return FakeResponse(body if isinstance(body, bytes) else body.encode("utf-8"))


def urlset(*locs: str) -> str:
    entries = "".join(f"<url><loc>{loc}</loc></url>" for loc in locs)
    return f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>'


def index(*locs: str) -> str:
    entries = "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in locs)
    return f'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</sitemapindex>'


def test_discovers_pages_and_filters_to_the_requested_section():
    session = FakeSession({
        "https://site.test/robots.txt": "User-agent: *\nSitemap: https://site.test/sitemap.xml\n",
        "https://site.test/sitemap.xml": urlset(
            "https://site.test/help/1", "https://site.test/help/2", "https://site.test/pricing"),
    })

    found = discover_urls(session, ["https://site.test/help"], ["site.test"],
                          include_patterns=["/help"])

    assert found == ["https://site.test/help/1", "https://site.test/help/2"]


def test_follows_a_sitemap_index():
    session = FakeSession({
        "https://site.test/robots.txt": "Sitemap: https://site.test/sitemap.xml\n",
        "https://site.test/sitemap.xml": index("https://site.test/sm-a.xml", "https://site.test/sm-b.xml"),
        "https://site.test/sm-a.xml": urlset("https://site.test/a"),
        "https://site.test/sm-b.xml": urlset("https://site.test/b"),
    })

    assert discover_urls(session, ["https://site.test/"], ["site.test"]) == [
        "https://site.test/a", "https://site.test/b"]


def test_reads_a_gzipped_sitemap():
    session = FakeSession({
        "https://site.test/robots.txt": "Sitemap: https://site.test/sitemap.xml.gz\n",
        "https://site.test/sitemap.xml.gz": gzip.compress(urlset("https://site.test/a").encode("utf-8")),
    })

    assert discover_urls(session, ["https://site.test/"], ["site.test"]) == ["https://site.test/a"]


def test_falls_back_to_the_conventional_path_without_robots():
    session = FakeSession({"https://site.test/sitemap.xml": urlset("https://site.test/a")})

    assert discover_urls(session, ["https://site.test/"], ["site.test"]) == ["https://site.test/a"]


def test_a_site_with_no_sitemap_discovers_nothing_rather_than_failing():
    """The crawl must then proceed exactly as it always did, by following links."""
    session = FakeSession({})
    assert discover_urls(session, ["https://site.test/"], ["site.test"]) == []


def test_other_hosts_are_never_followed():
    session = FakeSession({
        "https://site.test/sitemap.xml": urlset(
            "https://site.test/a", "https://elsewhere.test/b", "https://cdn.site.test/c"),
    })

    found = discover_urls(session, ["https://site.test/"], ["site.test"])

    assert "https://elsewhere.test/b" not in found
    # A subdomain of an allowed host is still that host's content.
    assert found == ["https://site.test/a", "https://cdn.site.test/c"]


def test_exclusions_win_over_inclusions():
    session = FakeSession({
        "https://site.test/sitemap.xml": urlset(
            "https://site.test/help/new", "https://site.test/help/archive/old"),
    })

    found = discover_urls(session, ["https://site.test/"], ["site.test"],
                          include_patterns=["/help"], exclude_patterns=["/archive/"])

    assert found == ["https://site.test/help/new"]


def test_the_limit_is_respected():
    session = FakeSession({
        "https://site.test/sitemap.xml": urlset(*[f"https://site.test/p{i}" for i in range(50)]),
    })

    assert len(discover_urls(session, ["https://site.test/"], ["site.test"], limit=10)) == 10


def test_a_sitemap_loop_cannot_spin():
    """A sitemap index that points at itself must terminate."""
    session = FakeSession({
        "https://site.test/sitemap.xml": index("https://site.test/sitemap.xml", "https://site.test/real.xml"),
        "https://site.test/real.xml": urlset("https://site.test/a"),
    })

    assert discover_urls(session, ["https://site.test/"], ["site.test"]) == ["https://site.test/a"]


def test_a_failing_site_does_not_raise():
    class Broken(FakeSession):
        def get(self, url, timeout=None, allow_redirects=True):
            raise requests.RequestException("network down")

    assert discover_urls(Broken({}), ["https://site.test/"], ["site.test"]) == []


def test_robots_declared_sitemaps_are_used():
    session = FakeSession({
        "https://site.test/robots.txt": "User-agent: *\nDisallow: /x\nSitemap: https://site.test/custom.xml\n",
    })

    assert "https://site.test/custom.xml" in sitemap_urls_for(session, "https://site.test")


@pytest.mark.parametrize("start", ["", "not-a-url", "ftp://site.test/x"])
def test_unusable_start_urls_yield_nothing(start):
    assert discover_urls(FakeSession({}), [start], ["site.test"]) == []
