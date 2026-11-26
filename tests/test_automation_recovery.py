"""Durable queue transitions and crawler ownership without real crawls."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.core.config import settings
from backend.services.automation_service import AutomationService
from backend.services.catalog_storage import atomic_json
from backend.services.crawler_process import crawler_lease
from backend.services.crawler_service import crawler_service


@pytest.fixture
def automation(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "COMPANY_JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path / "state")
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
    cs = SimpleNamespace(get_company_crawl_schedule=lambda cid: {}, get_company_features=lambda cid: {"auto_healing_enabled": False},
                         save_company_crawl_schedule=Mock(), list_companies=list)
    idx = SimpleNamespace(enabled_names=lambda cid: ["Vendor"], get_indexes=lambda cid: [],
                          mark_run=Mock(), record_run_stats=Mock())
    monkeypatch.setattr("backend.services.company_service.company_service", cs)
    monkeypatch.setattr("backend.services.index_service.index_service", idx)
    monkeypatch.setattr(crawler_service, "is_running", lambda: False)
    monkeypatch.setattr(crawler_service, "get_status", lambda: SimpleNamespace(last_exit_code=0, active_company_id="acme", stopped=False))
    auto = AutomationService()
    auto._measure_quality = lambda cid: {"needs_heal": False, "products_total": 1, "catalog_coverage_pct": 100}
    return auto, cs


def test_completed_job_is_not_recovered_as_interrupted(automation):
    auto, cs = automation
    auto._running_company = "acme"
    auto._running_job_id = "stable-id"
    auto._persist_state()
    auto._ingest_company = lambda *args, **kwargs: {"ok": True, "ingested": 1}
    auto._finish_running_if_idle()
    restarted = AutomationService()
    restarted._load_state()
    assert not restarted._interrupted
    assert json.loads(auto._state_path().read_text())["running"] is None


def test_pending_job_keeps_its_identifier_after_restart(automation, monkeypatch):
    auto, cs = automation
    auto._queue = ["acme"]
    auto._pending_jobs = {"acme": {"job_id": "queued-id", "reason": "manual"}}
    auto._persist_state()
    restarted = AutomationService()
    restarted._load_state()
    calls = []
    monkeypatch.setattr(restarted, "_start_company", lambda cid, **kwargs: calls.append((cid, kwargs)))
    restarted._start_next_if_idle()
    assert calls == [("acme", {"job_id": "queued-id", "reason": "manual"})]


def test_recovered_child_blocks_dispatch_for_every_company(automation, monkeypatch):
    auto, cs = automation
    auto._interrupted = {"acme": {"pid": 1234, "error": "restart"}}
    auto._queue = ["other"]
    monkeypatch.setattr(auto, "_pid_alive", lambda pid: pid == 1234)
    starter = Mock()
    monkeypatch.setattr(auto, "_start_company", starter)
    auto._start_next_if_idle()
    assert not starter.called
    assert auto._queue == ["other"]


def test_automatic_schedule_does_not_resume_interrupted_job(automation):
    auto, cs = automation
    auto._interrupted = {"acme": {"pid": None, "error": "restart"}}
    result = auto.enqueue("acme", reason="schedule")
    assert result["status"] == "interrupted"
    assert "acme" in auto._interrupted


def test_published_replacement_clears_older_interrupted_marker(automation):
    auto, _cs = automation
    auto._interrupted = {"acme": {"interrupted_at": 100, "error": "older run interrupted"}}
    auto._persist_state()
    atomic_json(settings.OUT_ROOT / "_active" / "acme.json",
                {"version": "replacement", "published_at": 200})

    restarted = AutomationService()
    restarted._load_state()

    assert "acme" not in restarted._interrupted
    saved = json.loads(auto._state_path().read_text())
    assert "acme" not in saved["interrupted"]


def test_live_adoption_persists_correct_output_and_pid(automation, monkeypatch, tmp_path):
    auto, cs = automation
    auto._interrupted = {"acme": {"pid": None, "error": "older run interrupted"}}
    monkeypatch.setattr(crawler_service, "is_running", lambda: True)
    monkeypatch.setattr(crawler_service, "get_output_root", lambda cid: str(tmp_path / "live"))
    monkeypatch.setattr(crawler_service, "process_id", lambda: 9876)
    result = auto.adopt_running_crawl("acme")
    saved = json.loads(auto._state_path().read_text())
    persisted = saved["running"]
    assert result["adopted"]
    assert persisted["pid"] == 9876 and persisted["output_root"] == str(tmp_path / "live")
    assert "acme" not in saved["interrupted"]


def test_heal_preserves_seed_and_tracks_new_output(automation, monkeypatch):
    auto, cs = automation
    auto._running_output_root = "previous-stage"
    start = Mock(return_value={"output_root": "healed-stage", "pid": 4321})
    monkeypatch.setattr(crawler_service, "start_crawl", start)
    assert auto._start_heal_recrawl("acme", job_id="heal-id", vendors=["Vendor"], company_svc=cs)
    assert start.call_args.kwargs["seed_root"] == "previous-stage"
    assert auto._running_output_root == "healed-stage" and auto._running_pid == 4321


@pytest.mark.parametrize("exit_code,stopped", [(None, False), (1, False), (0, True)])
def test_incomplete_or_cancelled_crawl_does_not_ingest(automation, monkeypatch, exit_code, stopped):
    auto, cs = automation
    auto._running_company = "acme"
    auto._running_job_id = "job"
    monkeypatch.setattr(crawler_service, "get_status", lambda: SimpleNamespace(last_exit_code=exit_code, stopped=stopped))
    auto._ingest_company = Mock()
    auto._finish_running_if_idle()
    assert not auto._ingest_company.called
    assert "last_ingest_at" not in cs.save_company_crawl_schedule.call_args.args[1]


def test_manual_cancel_finishes_without_scheduler_and_never_ingests(automation, monkeypatch):
    auto, cs = automation
    auto._running_company = 'acme'
    auto._running_job_id = 'manual-job'
    monkeypatch.setattr(crawler_service, 'stop_crawl', Mock())
    auto._ingest_company = Mock()
    result = auto.cancel('acme')
    assert result['status'] == 'cancelled'
    assert auto._running_company is None
    assert not auto._ingest_company.called
    assert cs.save_company_crawl_schedule.call_args.args[1]['last_run_status'] == 'cancelled'


def test_weak_catalog_is_blocked_after_clean_exit(automation):
    auto, cs = automation
    auto._running_company = "acme"
    auto._running_job_id = "job"
    auto._measure_quality = lambda cid: {"needs_heal": True, "products_total": 5, "catalog_coverage_pct": 20}
    auto._ingest_company = Mock()
    auto._finish_running_if_idle()
    assert not auto._ingest_company.called
    assert cs.save_company_crawl_schedule.call_args.args[1]["last_run_status"] == "quality_failed"


def test_cancel_pending_job_is_durable(automation):
    auto, cs = automation
    auto._queue = ["acme", "other"]
    auto._pending_jobs["acme"] = {"job_id": "cancelled"}
    assert auto.cancel("acme")["status"] == "cancelled"
    restarted = AutomationService()
    restarted._load_state()
    assert restarted._queue == ["other"]


def test_process_lease_excludes_second_crawler_and_releases(tmp_path):
    path = tmp_path / "crawler.lock"
    with crawler_lease(path):
        with pytest.raises(OSError):
            with crawler_lease(path):
                pytest.fail("Second crawler acquired occupied lease")
    with crawler_lease(path):
        pass


def test_concurrent_triggers_start_only_one_job(automation, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    auto, cs = automation
    starts = []
    monkeypatch.setattr(crawler_service, "is_running", lambda: bool(starts))

    def start(request):
        starts.append(request.company_id)
        return {"output_root": None, "pid": None}

    monkeypatch.setattr(crawler_service, "start_crawl", start)
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: auto.enqueue("acme"), range(20)))
    assert starts == ["acme"]
    assert len({result["job_id"] for result in results}) == 1
