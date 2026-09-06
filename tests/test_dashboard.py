from pathlib import Path

from pipeline.dashboard import load_summary_history, render_dashboard_html, write_dashboard_html
from pipeline.storage import write_json


def test_write_dashboard_html_creates_file(tmp_path):
    summary = {
        "run_id": "abc123",
        "mode": "crawl-sync",
        "vendors": ["Nightstick"],
        "duration_sec": 1.2,
        "crawl_results": [{"vendor": "Nightstick", "pages_crawled": 10, "products_total": 3, "downloads": 2, "resumed": False}],
        "sync_results": [{"vendor": "Nightstick", "created": 2, "updated": 1, "skipped": 0, "failed": 0}],
        "errors": [],
    }
    path = write_dashboard_html(str(tmp_path), summary)
    html = Path(path).read_text(encoding="utf-8")
    assert Path(path).exists()
    assert "HolyCrawler Pipeline Monitor" in html
    assert "abc123" in html
    assert "Automatic (recommended)" in html
    assert "Force ON" in html
    assert "Force OFF" in html
    assert "Progress Scale" in html
    assert "Folder Shortcuts" in html
    assert "Products (Full Data)" in html
    assert "Run And Schedule" in html
    assert "Create/Update Schedule" in html
    assert "All brands (from list)" in html
    assert "Select all" in html
    assert "Ignore robots.txt (authorized)" in html
    assert "Force Playwright (override auto-adaptation)" in html
    assert "Pause" in html
    assert "Stop" in html
    assert "products-live-frame" in html
    assert "/live/products" in html
    assert "Show Live Log" in html
    assert "Copy Log" in html


def test_load_summary_history(tmp_path):
    write_json(str(tmp_path / "run_summary_a.json"), {"run_id": "a"})
    write_json(str(tmp_path / "run_summary_b.json"), {"run_id": "b"})
    history = load_summary_history(str(tmp_path))
    run_ids = {item["run_id"] for item in history}
    assert run_ids == {"a", "b"}


def test_render_dashboard_html_marks_failed():
    html = render_dashboard_html(
        {
            "run_id": "x",
            "mode": "crawl",
            "vendors": [],
            "duration_sec": 0.1,
            "crawl_results": [],
            "sync_results": [],
            "errors": ["boom"],
        },
        [],
    )
    assert "FAILED" in html


def test_render_dashboard_html_escapes_embedded_json_script_breakout():
    injected = "</script><script>alert(1)</script>"
    html = render_dashboard_html(
        {
            "run_id": "x",
            "mode": "crawl",
            "vendors": [],
            "duration_sec": 0.1,
            "crawl_results": [],
            "sync_results": [],
            "errors": [injected],
        },
        [],
    )
    assert injected not in html
    assert "\\u003c/script\\u003e\\u003cscript\\u003ealert(1)\\u003c/script\\u003e" in html
