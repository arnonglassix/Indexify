"""A crawl that comes back much weaker than the published catalog is held for approval."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.core.config import settings
from backend.services import crawl_drift
from backend.services.automation_service import AutomationService
from backend.services.crawler_service import crawler_service


def catalog(name, products, coverage=90.0):
    return {"vendor": name, "kind": "catalog", "unique_products": products, "catalog_coverage_pct": coverage}


def content(name, pages):
    return {"vendor": name, "kind": "content", "pages_total": pages, "page_words": pages * 300}


def test_compare_reports_sharp_drops_only():
    previous = {"indexes": [catalog("Shop", 100), catalog("Tiny", 10), content("Help", 40), catalog("Parts", 200, 95)]}
    current = {"indexes": [catalog("Shop", 60), catalog("Tiny", 1), content("Help", 12), catalog("Parts", 190, 40)]}
    findings = crawl_drift.compare(previous, current, threshold_pct=30)
    assert {(f["vendor"], f["metric"]) for f in findings} == {("Shop", "products"), ("Help", "pages"), ("Parts", "coverage")}
    assert next(f for f in findings if f["vendor"] == "Shop")["drop_pct"] == 40.0
    assert crawl_drift.compare(previous, current, threshold_pct=0) == []


def test_compare_ignores_words_and_sources_never_crawled():
    previous = {"indexes": [{**content("Help", 40), "page_words": 90000}, {"vendor": "New", "never_crawled": True}]}
    current = {"indexes": [{**content("Help", 40), "page_words": 20000}, catalog("New", 0)]}
    assert crawl_drift.compare(previous, current, threshold_pct=30) == []


def test_threshold_comes_from_the_company_features():
    assert crawl_drift.drop_threshold({}) == 30.0
    assert crawl_drift.drop_threshold({"drift_alert_pct": "45"}) == 45.0
    assert crawl_drift.drop_threshold({"drift_alert_pct": "nonsense"}) == 30.0
    assert crawl_drift.drop_threshold({"drift_alert_pct": 0}) == 0.0


@pytest.fixture
def automation(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path / "state")
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
    cs = SimpleNamespace(get_company_crawl_schedule=lambda cid: {},
                         get_company_features=lambda cid: {"auto_healing_enabled": False, "drift_alert_pct": 30},
                         save_company_crawl_schedule=Mock(), list_companies=lambda: [])
    idx = SimpleNamespace(enabled_names=lambda cid: ["Vendor"], get_indexes=lambda cid: [],
                          mark_run=Mock(), record_run_stats=Mock())
    monkeypatch.setattr("backend.services.company_service.company_service", cs)
    monkeypatch.setattr("backend.services.index_service.index_service", idx)
    monkeypatch.setattr(crawler_service, "is_running", lambda: False)
    monkeypatch.setattr(crawler_service, "get_status", lambda: SimpleNamespace(last_exit_code=0, active_company_id="acme", stopped=False))
    monkeypatch.setattr("backend.services.catalog_quality.measure_company", lambda cid, **kwargs: {"indexes": [catalog("Vendor", 100)]})
    return AutomationService(), cs


def staged_run(name):
    run = settings.OUT_ROOT / "_runs" / name
    (run / "companies" / "acme").mkdir(parents=True)
    return run


def finish_crawl(auto, run, products):
    auto._running_company, auto._running_job_id, auto._running_output_root = "acme", "job-1", str(run)
    auto._measure_quality = lambda cid: {"needs_heal": False, "products_total": products, "catalog_coverage_pct": 90,
                                         "indexes": [catalog("Vendor", products)]}
    auto._finish_running_if_idle()


def test_weaker_crawl_is_held_and_can_be_approved(automation):
    auto, cs = automation
    run = staged_run("weak")
    auto._ingest_company = Mock()
    finish_crawl(auto, run, 40)
    assert not auto._ingest_company.called
    assert cs.save_company_crawl_schedule.call_args.args[1]["last_run_status"] == "publish_held"
    hold = crawl_drift.get_hold("acme")
    assert hold["run_root"] == str(run) and hold["findings"][0]["metric"] == "products"
    assert "run_root" not in crawl_drift.public_hold("acme")
    assert any(job.get("event") == "publish_held" for job in auto.recent_jobs("acme"))

    auto.ingest_now = Mock(return_value={"ok": True, "ingested": 40})
    assert auto.publish_held("acme")["ok"]
    auto.ingest_now.assert_called_once_with("acme", out_root=str(run))
    assert crawl_drift.get_hold("acme") is None and run.is_dir()
    assert any(job.get("event") == "publish_approved" for job in auto.recent_jobs("acme"))


def test_small_drop_is_published_and_supersedes_an_older_hold(automation):
    auto, cs = automation
    older = staged_run("older")
    crawl_drift.save_hold("acme", job_id="old", run_root=str(older), findings=[], threshold_pct=30)
    auto._ingest_company = Mock(return_value={"ok": True, "ingested": 90})
    finish_crawl(auto, staged_run("fresh"), 90)
    assert auto._ingest_company.called
    assert crawl_drift.get_hold("acme") is None and not older.exists()


def test_discarding_removes_the_run_but_never_the_active_version(automation):
    auto, _ = automation
    run = staged_run("discard-me")
    crawl_drift.save_hold("acme", job_id="j", run_root=str(run), findings=[], threshold_pct=30)
    assert auto.discard_held("acme")["discarded"] == "discard-me"
    assert not run.exists() and crawl_drift.get_hold("acme") is None
    with pytest.raises(LookupError):
        auto.discard_held("acme")

    active = staged_run("active")
    (settings.OUT_ROOT / "_active").mkdir(parents=True)
    (settings.OUT_ROOT / "_active" / "acme.json").write_text(json.dumps({"version": "active"}), encoding="utf-8")
    crawl_drift.save_hold("acme", job_id="k", run_root=str(active), findings=[], threshold_pct=30)
    crawl_drift.clear_hold("acme", remove_run=True)
    assert active.is_dir()


def test_approving_a_missing_run_asks_for_a_new_crawl(automation):
    auto, _ = automation
    crawl_drift.save_hold("acme", job_id="j", run_root=str(settings.OUT_ROOT / "_runs" / "gone"), findings=[], threshold_pct=30)
    with pytest.raises(LookupError):
        auto.publish_held("acme")
    assert crawl_drift.get_hold("acme") is None
