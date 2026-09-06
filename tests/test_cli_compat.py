import json
from pathlib import Path

from pipeline import cli
from pipeline.config import SiteConfig
from pipeline.crawler import CrawlResult


def test_alias_vendor_and_output_with_deprecation(caplog):
    parser = cli.build_catalog_parser()
    args = parser.parse_args(["--vendor", "Nightstick", "--output", "out"])
    normalized = cli.normalize_catalog_args(args)
    assert normalized.vendors == "Nightstick"
    assert normalized.out == "out"
    assert "deprecated" in caplog.text


def test_list_vendors_prints_stdout(monkeypatch, capsys):
    monkeypatch.setattr(cli, "build_vendor_configs", lambda: [SiteConfig(name="A", start_urls=["https://a"], allowed_hosts=["a"])])
    code = cli.main_catalog(["--list-vendors"])
    out = capsys.readouterr().out
    assert code == 0
    assert "A" in out


def test_main_catalog_writes_run_summary(tmp_path, monkeypatch):
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com"], allowed_hosts=["example.com"])
    monkeypatch.setattr(cli, "build_vendor_configs", lambda: [cfg])

    def fake_crawl_site(
        cfg,
        out_root,
        run_id,
        resume=False,
        ignore_robots=False,
        control_dir="",
        save_html_snapshots=False,
    ):
        vendor_dir = Path(out_root) / "Demo"
        vendor_dir.mkdir(parents=True, exist_ok=True)
        (vendor_dir / "products.jsonl").write_text('{"url":"https://example.com/p1"}\n', encoding="utf-8")
        return CrawlResult(
            vendor=cfg.name,
            pages_crawled=1,
            catalog_pages=0,
            downloads=0,
            products_total=1,
            products_new=1,
            resumed=False,
            stopped=False,
            checkpoint_path=str(vendor_dir / "checkpoint.json"),
            elapsed_sec=0.2,
        )

    monkeypatch.setattr(cli, "crawl_site", fake_crawl_site)
    monkeypatch.setattr(
        cli,
        "_sync_selected_vendors",
        lambda **kwargs: [{"vendor": "Demo", "category": "Demo", "items": 1, "created": 1, "updated": 0, "skipped": 0, "failed": 0}],
    )

    code = cli.main_catalog(["--mode", "crawl-sync", "--vendor", "Demo", "--out", str(tmp_path)])
    assert code == 0

    summary = json.loads((tmp_path / "run_summary.json").read_text(encoding="utf-8"))
    assert summary["mode"] == "crawl-sync"
    assert summary["vendors"] == ["Demo"]
    assert len(summary["crawl_results"]) == 1
    assert len(summary["sync_results"]) == 1
    assert (tmp_path / "dashboard.html").exists()


def test_main_catalog_no_dashboard(tmp_path, monkeypatch):
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com"], allowed_hosts=["example.com"])
    monkeypatch.setattr(cli, "build_vendor_configs", lambda: [cfg])
    monkeypatch.setattr(
        cli,
        "crawl_site",
        lambda **kwargs: CrawlResult(
            vendor="Demo",
            pages_crawled=1,
            catalog_pages=0,
            downloads=0,
            products_total=1,
            products_new=1,
            resumed=False,
            stopped=False,
            checkpoint_path="x",
            elapsed_sec=0.1,
        ),
    )
    monkeypatch.setattr(cli, "_sync_selected_vendors", lambda **kwargs: [])

    code = cli.main_catalog(["--mode", "crawl", "--vendor", "Demo", "--out", str(tmp_path), "--no-dashboard"])
    assert code == 0
    assert not (tmp_path / "dashboard.html").exists()


def test_main_catalog_sync_disabled_flag(tmp_path, monkeypatch):
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com"], allowed_hosts=["example.com"])
    monkeypatch.setattr(cli, "build_vendor_configs", lambda: [cfg])
    monkeypatch.setattr(
        cli,
        "crawl_site",
        lambda **kwargs: CrawlResult(
            vendor="Demo",
            pages_crawled=1,
            catalog_pages=0,
            downloads=0,
            products_total=1,
            products_new=1,
            resumed=False,
            stopped=False,
            checkpoint_path="x",
            elapsed_sec=0.1,
        ),
    )
    monkeypatch.setattr(cli, "_sync_selected_vendors", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("should not be called")))

    code = cli.main_catalog(
        ["--mode", "crawl-sync", "--vendor", "Demo", "--out", str(tmp_path), "--no-sync-to-glassix"]
    )
    assert code == 0
    summary = json.loads((tmp_path / "run_summary.json").read_text(encoding="utf-8"))
    assert summary["sync_to_glassix"] is False
    assert summary["sync_results"] == []


def test_main_catalog_sync_vendor_failure_sets_nonzero_exit(tmp_path, monkeypatch):
    cfg = SiteConfig(name="Demo", start_urls=["https://example.com"], allowed_hosts=["example.com"])
    monkeypatch.setattr(cli, "build_vendor_configs", lambda: [cfg])
    monkeypatch.setattr(
        cli,
        "_sync_selected_vendors",
        lambda **kwargs: [
            {
                "vendor": "Demo",
                "category": "Demo",
                "items": 0,
                "created": 0,
                "updated": 0,
                "skipped": 0,
                "failed": 1,
                "error": "Missing products file",
            }
        ],
    )

    code = cli.main_catalog(["--mode", "sync", "--vendor", "Demo", "--out", str(tmp_path)])
    assert code == 1

    summary = json.loads((tmp_path / "run_summary.json").read_text(encoding="utf-8"))
    assert len(summary["errors"]) == 1
    assert "sync failed vendor=Demo" in summary["errors"][0]


def test_parser_ignore_robots_default_and_toggle():
    parser = cli.build_catalog_parser()
    args_default = parser.parse_args([])
    assert args_default.ignore_robots is True

    args_respect = parser.parse_args(["--respect-robots"])
    assert args_respect.ignore_robots is False
