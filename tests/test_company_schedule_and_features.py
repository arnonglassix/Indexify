"""Unit tests for company feature flags and crawl scheduling triggers."""

import os
import shutil
import tempfile
import pytest
from backend.services.company_service import CompanyService
from backend.schemas.company import CompanyUpsertRequest


import uuid

@pytest.fixture
def temp_company_service():
    tmp_dir = tempfile.mkdtemp()
    file_path = os.path.join(tmp_dir, "test_companies.json")
    svc = CompanyService(file_path=file_path)
    yield svc
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_company_features_lifecycle(temp_company_service):
    cid = f"test_feat_{uuid.uuid4().hex[:8]}"
    temp_company_service.upsert_company(
        CompanyUpsertRequest(
            company_id=cid,
            company_name="Gamida Trade",
        )
    )


    # Initial default features
    features = temp_company_service.get_company_features(cid)
    assert features["crawling_enabled"] is True
    assert features["smart_ai_enabled"] is True
    assert features["vector_search_enabled"] is True

    # Update features
    saved = temp_company_service.save_company_features(
        cid,
        {"crawling_enabled": True, "auth_crawling_enabled": False, "auto_healing_enabled": True},
    )
    assert saved["auth_crawling_enabled"] is False

    reloaded = temp_company_service.get_company_features(cid)
    assert reloaded["auth_crawling_enabled"] is False
    assert reloaded["auto_healing_enabled"] is True


def test_company_crawl_schedule_and_trigger(temp_company_service):
    cid = f"test_sched_{uuid.uuid4().hex[:8]}"
    temp_company_service.upsert_company(
        CompanyUpsertRequest(
            company_id=cid,
            company_name="Test Sched Co",
        )
    )


    # Initial schedule
    sched = temp_company_service.get_company_crawl_schedule(cid)
    assert sched["company_id"] == cid
    assert sched["schedule_enabled"] is False


    # Save daily schedule at 02:00
    updated = temp_company_service.save_company_crawl_schedule(
        cid,
        {
            "schedule_enabled": True,
            "trigger_type": "daily",
            "time_of_day": "02:00",
            "mode": "crawl-sync",
            "max_pages": 500,
        },
    )
    assert updated["schedule_enabled"] is True
    assert updated["next_run_at"] is not None
    assert updated["max_pages"] == 500

    # Trigger crawl
    trig_res = temp_company_service.trigger_company_crawl(cid)
    assert trig_res["ok"] is True
    assert trig_res["company_id"] == cid
    assert trig_res["job_id"].startswith(f"crawl_{cid}_")


    # Verify last run status is updated
    after_trig = temp_company_service.get_company_crawl_schedule(cid)
    assert after_trig["last_run_status"] in {"triggered_running", "queued"}
    assert after_trig["last_run_at"] is not None
