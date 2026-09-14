"""The crawl progress bar counts against pages done plus pages queued, not the ceiling."""

from pipeline.config import SiteConfig
from pipeline.crawler import crawl_site
from pipeline.crawler.engine import _estimated_total

from tests.test_content_crawl import LONG_BODY, _no_network, article


def last_bar(stderr: str) -> str:
    bars = [part for part in stderr.replace("\n", "\r").split("\r") if "Crawling Help" in part]
    assert bars, stderr
    return bars[-1]


def test_estimate_follows_the_queue_and_stops_at_the_ceiling():
    assert _estimated_total(done=3, queued=7, ceiling=1200) == 10
    assert _estimated_total(done=900, queued=700, ceiling=1200) == 1200
    assert _estimated_total(done=0, queued=0, ceiling=1200) == 1


def test_a_small_site_finishes_at_100_percent_not_a_fraction_of_the_ceiling(tmp_path, monkeypatch, capsys):
    pages = {
        "https://example.com/help/index": article("Help centre", LONG_BODY + '<a href="/help/install">Install</a>'),
        "https://example.com/help/install": article("Installing", LONG_BODY),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=1200, max_depth=3,
                     kind="content", scope="section")

    crawl_site(cfg, str(tmp_path), run_id="r1")

    bar = last_bar(capsys.readouterr().err)
    assert "100%" in bar and "2/2" in bar


def test_a_crawl_cut_by_the_ceiling_counts_against_the_ceiling(tmp_path, monkeypatch, capsys):
    pages = {
        "https://example.com/help/index": article("Help centre", LONG_BODY + '<a href="/help/install">Install</a>'),
        "https://example.com/help/install": article("Installing", LONG_BODY),
    }
    _no_network(monkeypatch, pages)
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/index"],
                     allowed_hosts=["example.com"], max_pages=1, max_depth=3,
                     kind="content", scope="section")

    crawl_site(cfg, str(tmp_path), run_id="r1")

    bar = last_bar(capsys.readouterr().err)
    assert "100%" in bar and "1/1" in bar
