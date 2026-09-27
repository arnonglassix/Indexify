"""Screens poll the company's data every few seconds; unchanged files are not re-read."""

import json
from types import SimpleNamespace

from backend.core.config import settings
from backend.routers import crawler as crawler_router
from backend.services.index_service import index_service


def test_the_page_list_is_parsed_again_only_when_its_file_changes(tmp_path, monkeypatch):
    path = tmp_path / "help" / "pages.jsonl"
    path.parent.mkdir()
    path.write_text(json.dumps({"url": "https://x.test/a", "markdown": "long text"}) + "\n", encoding="utf-8")
    parsed = []
    original = crawler_router._page_rows
    monkeypatch.setattr(crawler_router, "_page_rows", lambda file: parsed.append(file) or original(file))
    crawler_router._SUMMARY_CACHE.clear()

    first = crawler_router._page_summaries(path)
    second = crawler_router._page_summaries(path)

    assert parsed == [path] and second is first
    assert first == [{"url": "https://x.test/a"}]

    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"url": "https://x.test/b", "markdown": "more"}) + "\n")
    assert [row["url"] for row in crawler_router._page_summaries(path)] == ["https://x.test/a", "https://x.test/b"]
    assert len(parsed) == 2


def test_catalog_quality_is_measured_again_only_when_a_catalog_file_changes(tmp_path, monkeypatch):
    from backend.services.automation_service import automation_service

    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path)
    monkeypatch.setattr(automation_service, "_running_company", None, raising=False)
    monkeypatch.setattr(index_service, "enabled_names", lambda cid: ["shop"])
    calls = []
    monkeypatch.setattr("backend.services.catalog_quality.measure_company",
                        lambda cid, out_root, vendor_names: calls.append(cid) or {"products_total": len(calls)})
    automation_service.__dict__.pop("_quality_cache", None)
    catalog = tmp_path / "companies" / "acme" / "shop" / "products.jsonl"
    catalog.parent.mkdir(parents=True)
    catalog.write_text('{"url": "a"}\n', encoding="utf-8")

    first = automation_service._measure_quality("acme")
    first["products_total"] = 99  # a caller changing its copy must not change the cache
    second = automation_service._measure_quality("acme")

    assert calls == ["acme"] and second == {"products_total": 1}

    catalog.write_text('{"url": "a"}\n{"url": "b"}\n', encoding="utf-8")
    assert automation_service._measure_quality("acme") == {"products_total": 2}
    automation_service.__dict__.pop("_quality_cache", None)


def test_an_idle_companys_status_is_reused_until_something_changes(tmp_path, monkeypatch):
    from backend.services.automation_service import automation_service

    idle = SimpleNamespace(running=False, active_company_id=None)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.get_status", lambda *a, **k: idle)
    monkeypatch.setattr(automation_service, "queue_snapshot",
                        lambda: {"running_company_id": None, "pending": [], "running_phase": None, "pending_count": 0})
    monkeypatch.setattr(automation_service, "_jobs_file", lambda cid: tmp_path / f"{cid}.jsonl")
    built = []
    monkeypatch.setattr(automation_service, "_compute_company_status",
                        lambda cid: built.append(cid) or {"company_id": cid, "builds": len(built)})
    automation_service.__dict__.pop("_status_cache", None)

    first = automation_service.get_company_status("acme")
    first["builds"] = 99  # a caller changing its copy must not change the cache
    assert automation_service.get_company_status("acme") == {"company_id": "acme", "builds": 1}
    assert built == ["acme"]

    # A job event (a crawl step, an ingest, an upload being published) shows at once.
    automation_service.append_job("acme", {"event": "ready"})
    assert automation_service.get_company_status("acme")["builds"] == 2

    # So does anything older than the time limit.
    monkeypatch.setattr(automation_service, "STATUS_TTL_SEC", 0.0)
    assert automation_service.get_company_status("acme")["builds"] == 3
    automation_service.__dict__.pop("_status_cache", None)


def test_a_company_being_crawled_is_shown_live_but_shared_between_screens(tmp_path, monkeypatch):
    """Several screens poll a crawling company together. They share one computation for
    less than any polling interval; a job event or a moment later, it is rebuilt."""
    from backend.services.automation_service import automation_service

    crawling = SimpleNamespace(running=True, active_company_id="acme")
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.get_status", lambda *a, **k: crawling)
    monkeypatch.setattr(automation_service, "queue_snapshot",
                        lambda: {"running_company_id": None, "pending": [], "running_phase": None, "pending_count": 0})
    monkeypatch.setattr(automation_service, "_jobs_file", lambda cid: tmp_path / f"{cid}.jsonl")
    built = []
    monkeypatch.setattr(automation_service, "_compute_company_status", lambda cid: built.append(cid) or {"builds": len(built)})
    automation_service.__dict__.pop("_status_cache", None)

    automation_service.get_company_status("acme")
    automation_service.get_company_status("acme")
    assert built == ["acme"]
    assert automation_service.BUSY_STATUS_TTL_SEC < 2.5  # the crawl screen's fastest poll

    automation_service.append_job("acme", {"event": "page"})
    automation_service.get_company_status("acme")
    monkeypatch.setattr(automation_service, "BUSY_STATUS_TTL_SEC", 0.0)
    automation_service.get_company_status("acme")
    assert built == ["acme", "acme", "acme"]
    automation_service.__dict__.pop("_status_cache", None)


def test_recent_jobs_are_read_from_the_end_of_a_long_log(tmp_path, monkeypatch):
    import json

    from backend.services import automation_service as module

    log = tmp_path / "acme.jsonl"
    log.write_text("".join(json.dumps({"event": "step", "n": n}) + "\n" for n in range(20000)), encoding="utf-8")
    monkeypatch.setattr(module.automation_service, "_jobs_file", lambda cid: str(log))
    monkeypatch.setattr(module, "_TAIL_CHUNK", 256)  # many chunk boundaries, some mid-line

    jobs = module.automation_service.recent_jobs("acme", 5)

    assert [job["n"] for job in jobs] == [19999, 19998, 19997, 19996, 19995]
    assert module._tail_lines(str(log), 0) == [] and len(module._tail_lines(str(log), 30000)) == 20000


def test_re_saving_an_unchanged_queue_keeps_the_cached_status(tmp_path, monkeypatch):
    """The scheduler tick reloads and re-saves the queue state every few seconds; that
    alone used to discard every cached status, so each poll rebuilt it from disk."""
    from backend.services.automation_service import automation_service

    state_file = tmp_path / "automation_state.json"
    monkeypatch.setattr(automation_service, "_state_path", lambda: state_file)
    automation_service.__dict__.pop("_persisted_state", None)
    try:
        automation_service._persist_state()
        version = automation_service.__dict__.get("_status_version", 0)

        automation_service._persist_state()
        assert automation_service.__dict__.get("_status_version", 0) == version

        monkeypatch.setattr(automation_service, "_queue", ["acme"])
        automation_service._persist_state()
        assert automation_service.__dict__.get("_status_version", 0) == version + 1

        # A state file removed from outside is written again even when nothing changed.
        state_file.unlink()
        automation_service._persist_state()
        assert state_file.exists()
    finally:
        automation_service.__dict__.pop("_persisted_state", None)
