"""Polite crawling: a per-site pace, a per-minute ceiling, and backing off when a site
says so -- after www.garmin.co.il banned the server with Cloudflare error 1015."""

import json
from types import SimpleNamespace

import pytest

import pipeline.config as config_module
from backend.services.content_calibration import apply_content_plan, calibrate_content_source
from backend.services.index_service import IndexService
from pipeline.config import SiteConfig, normalize_vendor_definitions
from pipeline.crawler.engine import crawl_site
from pipeline.crawler.politeness import PoliteThrottle, detect_protection, is_rate_limited, retry_after_seconds


class Clock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 3))
        self.now += seconds


def test_the_per_minute_ceiling_waits_for_the_window():
    clock = Clock()
    throttle = PoliteThrottle(SimpleNamespace(max_requests_per_minute=2), clock=clock.time, sleep=clock.sleep)
    assert [throttle.before_request() for _ in range(3)] == [0.0, 0.0, 60.0]
    assert clock.slept == [60.0]


def test_being_told_to_slow_down_backs_off_and_stops_after_repeated_refusals():
    clock = Clock()
    throttle = PoliteThrottle(SimpleNamespace(request_delay_sec=4), clock=clock.time, sleep=clock.sleep)
    throttle.before_request()
    assert throttle.after_response(429, "", {"Retry-After": "30"}) is False
    assert throttle.before_request() == 30.0
    assert throttle.after_response(429) is False and throttle.penalty == 60.0
    assert throttle.after_response(200) is False and throttle.blocks == 0 and throttle.penalty == 30.0
    assert [throttle.after_response(429) for _ in range(3)] == [False, False, True]


def test_rate_limits_and_cloudflare_are_recognised():
    assert is_rate_limited(429)
    assert is_rate_limited(403, "<title>Error 1015</title> You are being rate limited")
    assert not is_rate_limited(404, "not found")
    assert retry_after_seconds({"retry-after": "9999"}) == 120.0
    assert detect_protection(SimpleNamespace(status_code=200, headers={"Server": "cloudflare", "CF-RAY": "a3ae-TLV"}, text="")) == "cloudflare"
    assert detect_protection(SimpleNamespace(status_code=429, headers={}, text="")) == "rate_limited"
    assert detect_protection(SimpleNamespace(status_code=200, headers={"Server": "nginx"}, text="ok")) == ""


@pytest.fixture
def crawler(monkeypatch):
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", False)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.discover_links_via_zendesk_api", lambda *args: [])
    monkeypatch.setattr("pipeline.crawler.engine._auto_heal_vendor_if_needed", lambda *args: None)
    monkeypatch.setattr("pipeline.crawler.politeness.time.sleep", lambda seconds: None)
    monkeypatch.setattr("pipeline.crawler.engine.parse_product_page",
                        lambda url, html, selectors: {"doc_id": url, "url": url, "product_name": "Watch", "sku": "G-1",
                                                      "catalog_number": "G-1", "is_product_detail": True})

    def site(**extra):
        return SiteConfig(name="Garmin", start_urls=[f"https://example.com/products/{i}" for i in range(6)],
                          allowed_hosts=["example.com"], js_fallback=False, **extra)
    return site


def test_a_crawl_that_keeps_being_refused_stops_and_keeps_its_place(tmp_path, monkeypatch, crawler):
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda *args: True)
    calls = []

    def fetch(session, url, *, headers=None):
        calls.append(url)
        return SimpleNamespace(status_code=429, url=url, headers={"Content-Type": "text/html", "Retry-After": "1"}, text="Error 1015")

    monkeypatch.setattr("pipeline.crawler.engine.fetch", fetch)
    result = crawl_site(crawler(), str(tmp_path / "companies/acme"), "run")
    assert result.finish_reason == "rate_limited"
    assert len(calls) == 3  # not all six pages, and no retry storm
    assert (tmp_path / "companies/acme/Garmin/checkpoint.json").exists()


def test_polite_mode_obeys_robots_even_when_the_run_ignores_it(tmp_path, monkeypatch, crawler):
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda *args: False)
    monkeypatch.setattr("pipeline.crawler.engine.fetch", lambda *a, **k: pytest.fail("robots.txt disallowed this page"))
    result = crawl_site(crawler(respect_robots=True), str(tmp_path / "out"), "run", ignore_robots=True)
    assert result.pages_crawled == 0 and result.finish_reason == "queue_exhausted"


def test_polite_settings_reach_the_crawler_config(monkeypatch):
    records = normalize_vendor_definitions([
        {"name": "Garmin", "start_urls": ["https://www.garmin.co.il/"], "polite_mode": True, "request_delay_sec": 4,
         "max_requests_per_minute": 10, "respect_robots": True},
        {"name": "Plain", "start_urls": ["https://example.com/"]},
    ])
    assert records[0]["max_requests_per_minute"] == 10 and "polite_mode" not in records[1]
    monkeypatch.setattr(config_module, "load_vendor_definitions", lambda path=None: records)
    garmin, plain = config_module.build_vendor_configs()
    assert garmin.delay_range_sec == (4.0, 6.0) and garmin.respect_robots and garmin.max_requests_per_minute == 10
    assert plain.delay_range_sec == (0.6, 1.6) and not plain.polite_mode


def test_the_index_keeps_polite_mode_and_hands_it_to_the_crawler(tmp_path):
    svc = IndexService(indexes_dir=str(tmp_path / "indexes"))
    svc.save_indexes("acme", [
        {"name": "garmin", "start_urls": ["https://www.garmin.co.il/"], "polite_mode": True, "request_delay_sec": "4",
         "max_requests_per_minute": 9999, "respect_robots": True},
        {"name": "plain", "start_urls": ["https://example.com/"]},
    ], sync_company=False)
    garmin = svc.get_indexes("acme")[0]
    assert garmin["request_delay_sec"] == 4.0 and garmin["max_requests_per_minute"] == 600
    mirror = json.loads(svc.indexes_file("acme").read_text(encoding="utf-8"))["vendors"]
    assert mirror[0]["polite_mode"] is True and "polite_mode" not in mirror[1]


class Response:
    def __init__(self, status, body="", headers=None):
        self.status_code = status
        self.content = body.encode("utf-8")
        self.headers = headers or {}


def calibration_session(start_headers):
    site = "https://shop.example"
    pages = {
        f"{site}/sitemap.xml": Response(200, f"<urlset><url><loc>{site}/a</loc></url></urlset>"),
        f"{site}/": Response(200, "<html><body>" + "word " * 200 + "</body></html>", start_headers),
    }

    class Session:
        def get(self, url, timeout=20, allow_redirects=True):
            return pages.get(url, Response(404))

    return site, Session()


def test_calibration_starts_a_cloudflare_site_in_polite_mode():
    site, session = calibration_session({"Server": "cloudflare", "CF-RAY": "a3aefddcff4fe8f3-TLV"})
    plan = calibrate_content_source(f"{site}/", session=session)
    assert plan["protection"] == "cloudflare"
    assert (plan["polite_mode"], plan["request_delay_sec"], plan["max_requests_per_minute"], plan["respect_robots"]) == (True, 4.0, 10, True)
    assert "Cloudflare" in plan["summary"]
    assert apply_content_plan({"name": "garmin", "kind": "content"}, plan)["max_requests_per_minute"] == 10

    site, session = calibration_session({"Server": "nginx"})
    plain = calibrate_content_source(f"{site}/", session=session)
    assert plain["protection"] == "" and "polite_mode" not in plain


def test_a_site_that_is_blocking_us_only_slows_the_crawl_down():
    """What calibration reads from a blocked site is its block page: no sitemap and a
    near-empty page. Acting on that switched Garmin to a browser and forgot its size."""
    site = "https://shop.example"

    class Blocked:
        def get(self, url, timeout=20, allow_redirects=True):
            return Response(429, "<title>Error 1015</title> You are being rate limited", {"Server": "cloudflare"})

    current = {"name": "garmin", "kind": "content", "scope": "site", "include_url_patterns": [],
               "exclude_url_patterns": ["/cart"], "max_pages": 1130, "use_playwright": False}
    plan = calibrate_content_source(f"{site}/", scope="site", current=current, session=Blocked())
    assert plan["protection"] == "rate_limited" and plan["polite_mode"] is True
    assert (plan["max_pages"], plan["use_playwright"], plan["exclude_url_patterns"]) == (1130, False, ["/cart"])
    assert "חוסם" in plan["summary"] and "sitemap" not in plan["summary"]
    applied = apply_content_plan(current, plan)
    assert applied["use_playwright"] is False and applied["max_pages"] == 1130 and applied["request_delay_sec"] == 4.0
