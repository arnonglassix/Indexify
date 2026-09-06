"""Autopilot finish hook: quality gate, ingest, MCP ready, watchdog retry."""

import json
from pathlib import Path
from types import SimpleNamespace

from backend.core.config import settings
from backend.schemas.company import CompanyUpsertRequest
from backend.services.automation_service import AutomationService
from backend.services.company_service import CompanyService
from backend.services.index_service import IndexService


def _write_product(root: Path, company_id: str, vendor: str, sku: str) -> None:
    folder = root / "companies" / company_id / vendor
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "products.jsonl", "w", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "doc_id": f"{company_id}-{sku}",
            "vendor": vendor,
            "product_name": f"{sku} lock",
            "sku": sku,
            "catalog_number": sku,
            "is_product_detail": True,
            "url": f"https://vendor.example/p/{sku}",
        }) + "\n")


def test_finish_ingests_and_marks_mcp_ready(tmp_path: Path, monkeypatch) -> None:
    out_root = tmp_path / "out"
    jobs_dir = tmp_path / "jobs"
    indexes_dir = tmp_path / "indexes"
    companies_file = tmp_path / "cos.json"
    features_dir = tmp_path / "features"
    schedules_dir = tmp_path / "schedules"
    features_dir.mkdir()
    schedules_dir.mkdir()

    monkeypatch.setattr(settings, "OUT_ROOT", out_root)
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", str(jobs_dir))
    monkeypatch.setattr(settings, "COMPANY_INDEXES_DIR", indexes_dir)

    cs = CompanyService(file_path=str(companies_file))
    cs.upsert_company(CompanyUpsertRequest(company_id="acme", company_name="Acme"))
    cs._features_file = lambda cid: str(features_dir / f"{cid}_features.json")  # type: ignore[method-assign]
    cs._schedule_file = lambda cid: str(schedules_dir / f"{cid}_schedule.json")  # type: ignore[method-assign]

    idx = IndexService(indexes_dir=str(indexes_dir))
    idx.save_indexes("acme", [{"name": "Brady", "start_urls": ["https://brady.example/"], "enabled": True}], sync_company=False)
    _write_product(out_root, "acme", "Brady", "USB-210")

    auto = AutomationService(tick_interval=999)
    auto._running_company = "acme"
    auto._running_job_id = "job_1"
    auto._running_phase = "crawling"

    ingest_calls = []

    monkeypatch.setattr("backend.services.company_service.company_service", cs)
    monkeypatch.setattr("backend.services.index_service.index_service", idx)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.is_running", lambda: False)
    monkeypatch.setattr(
        "backend.services.crawler_service.crawler_service.get_status",
        lambda: SimpleNamespace(last_exit_code=0, active_company_id="acme", running=False),
    )
    monkeypatch.setattr(auto, "_gemini_ready", lambda: False)
    monkeypatch.setattr(
        auto,
        "_ingest_company",
        lambda cid, out_root=None: ingest_calls.append(cid) or {"ok": True, "ingested": 1},
    )

    auto._finish_running_if_idle()

    assert ingest_calls == ["acme"]
    assert auto._running_company is None
    sched = cs.get_company_crawl_schedule("acme")
    assert sched.get("last_run_status") == "mcp_ready"
    assert sched.get("mcp_ready_at")
    assert sched.get("last_ingest_at")
    events = [row.get("event") for row in auto.recent_jobs("acme", 20)]
    assert "ingesting" in events
    assert "ready" in events
    brady = idx.get_indexes("acme")[0]
    assert brady["product_count"] == 1
    assert brady["catalog_coverage_pct"] == 100.0


def test_finish_skips_wipe_when_ingest_fails(tmp_path: Path, monkeypatch) -> None:
    out_root = tmp_path / "out"
    monkeypatch.setattr(settings, "OUT_ROOT", out_root)
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setattr(settings, "COMPANY_INDEXES_DIR", tmp_path / "indexes")

    cs = CompanyService(file_path=str(tmp_path / "cos.json"))
    cs.upsert_company(CompanyUpsertRequest(company_id="acme", company_name="Acme"))
    cs._features_file = lambda cid: str(tmp_path / f"{cid}_features.json")  # type: ignore[method-assign]
    cs._schedule_file = lambda cid: str(tmp_path / f"{cid}_schedule.json")  # type: ignore[method-assign]
    cs.save_company_crawl_schedule("acme", {"mcp_ready_at": 111, "last_run_status": "mcp_ready"})
    idx = IndexService(indexes_dir=str(tmp_path / "indexes"))
    idx.save_indexes("acme", [{"name": "Brady", "enabled": True, "start_urls": ["https://b.example/"]}], sync_company=False)
    _write_product(out_root, "acme", "Brady", "USB-210")

    auto = AutomationService(tick_interval=999)
    auto._running_company = "acme"
    auto._running_job_id = "job_fail"
    monkeypatch.setattr("backend.services.company_service.company_service", cs)
    monkeypatch.setattr("backend.services.index_service.index_service", idx)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.is_running", lambda: False)
    monkeypatch.setattr(
        "backend.services.crawler_service.crawler_service.get_status",
        lambda: SimpleNamespace(last_exit_code=0, active_company_id="acme", running=False),
    )
    monkeypatch.setattr(auto, "_gemini_ready", lambda: False)
    monkeypatch.setattr(auto, "_ingest_company", lambda cid, out_root=None: {"ok": False, "ingested": 0, "error": "pg down"})

    auto._finish_running_if_idle()
    sched = cs.get_company_crawl_schedule("acme")
    assert sched.get("last_run_status") == "ingest_failed"
    assert sched.get("mcp_ready_at") == 111
    assert (out_root / "companies" / "acme" / "Brady" / "products.jsonl").exists()


def test_watchdog_kills_silent_crawler(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", str(tmp_path / "jobs"))
    auto = AutomationService(tick_interval=999)
    auto._running_company = "acme"
    auto._running_job_id = "job_hang"
    killed = {"n": 0}

    monkeypatch.setattr("backend.services.crawler_service.crawler_service.is_running", lambda: True)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.running_elapsed_sec", lambda: 400.0)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.seconds_since_progress", lambda: 400.0)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.get_status", lambda: SimpleNamespace(active_company_id="acme"))
    monkeypatch.setattr(
        "backend.services.crawler_service.crawler_service.kill_hung",
        lambda: killed.__setitem__("n", killed["n"] + 1) or {"killed": True, "company_id": "acme"},
    )
    monkeypatch.setattr(auto, "_hung_seconds", lambda: 30)

    auto._maybe_watchdog()
    assert killed["n"] == 1
    assert "acme" in auto._watchdog_pending_retry


def test_adopt_running_crawl_tracks_live_job(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", str(tmp_path / "jobs"))
    auto = AutomationService(tick_interval=999)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.is_running", lambda: True)
    monkeypatch.setattr(
        "backend.services.crawler_service.crawler_service.get_status",
        lambda: SimpleNamespace(active_company_id="acme", running=True),
    )
    result = auto.adopt_running_crawl("acme", reason="live")
    assert result["adopted"] is True
    assert auto._running_company == "acme"
    assert auto._running_phase == "crawling"
    again = auto.adopt_running_crawl("acme", reason="live")
    assert again["adopted"] is False


def test_bootstrap_promotes_existing_catalog(tmp_path: Path, monkeypatch) -> None:
    out_root = tmp_path / "out"
    monkeypatch.setattr(settings, "OUT_ROOT", out_root)
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setattr(settings, "COMPANY_INDEXES_DIR", tmp_path / "indexes")
    cs = CompanyService(file_path=str(tmp_path / "cos.json"))
    cs.upsert_company(CompanyUpsertRequest(company_id="acme", company_name="Acme"))
    cs._schedule_file = lambda cid: str(tmp_path / f"{cid}_schedule.json")  # type: ignore[method-assign]
    idx = IndexService(indexes_dir=str(tmp_path / "indexes"))
    idx.save_indexes("acme", [{"name": "Brady", "start_urls": ["https://b.example/"], "enabled": True}], sync_company=False)
    _write_product(out_root, "acme", "Brady", "USB-210")

    auto = AutomationService(tick_interval=999)
    monkeypatch.setattr("backend.services.company_service.company_service", cs)
    monkeypatch.setattr("backend.services.index_service.index_service", idx)
    monkeypatch.setattr(auto, "_ingest_company", lambda cid, out_root=None: {"ok": True, "ingested": 4})

    promoted = auto.bootstrap_existing_catalogs()
    assert promoted == ["acme"]
    assert cs.get_company_crawl_schedule("acme").get("mcp_ready_at")
