"""Unit tests for Automatic API Key Generation."""

import os
import shutil
import tempfile
import pytest
from backend.services.company_service import CompanyService
from backend.schemas.company import CompanyUpsertRequest


@pytest.fixture
def temp_company_service():
    tmp_dir = tempfile.mkdtemp()
    file_path = os.path.join(tmp_dir, "test_companies.json")
    svc = CompanyService(file_path=file_path)
    yield svc
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_auto_generate_keys_on_create(temp_company_service):
    created = temp_company_service.upsert_company(
        CompanyUpsertRequest(
            company_id="assuta_hospital",
            company_name="מרכז רפואי אסותא",
            domain_type="medical_doctors",
            vendors=["assuta"],
        )
    )

    assert created["company_id"] == "assuta_hospital"
    assert "api_keys" not in created
    assert created["api_keys_count"] >= 1
    assert created["admin_keys_count"] >= 1

    revealed = temp_company_service.ensure_revealed_keys("assuta_hospital")
    assert revealed["company_endpoint_key"].startswith("hc_live_")
    assert revealed["company_admin_key"].startswith("hc_admin_")
    assert temp_company_service.verify_company_key("assuta_hospital", revealed["company_endpoint_key"])
    assert temp_company_service.verify_company_key("assuta_hospital", "wrong") is False


def test_generate_new_api_key_method(temp_company_service):
    temp_company_service.upsert_company(
        CompanyUpsertRequest(
            company_id="garage_parts",
            company_name="מוסך מרכזי",
            domain_type="auto_parts",
        )
    )

    res = temp_company_service.generate_company_api_key("garage_parts", key_type="live")
    assert res["ok"] is True
    assert res["api_key"].startswith("hc_live_")
    assert res["api_key"] in res["api_keys"]

    admin_res = temp_company_service.generate_company_api_key("garage_parts", key_type="admin")
    assert admin_res["ok"] is True
    assert admin_res["api_key"].startswith("hc_admin_")
    assert admin_res["api_key"] in admin_res["admin_keys"]
