"""Unit tests for company service, domain types, endpoints, and catalog ingestion."""

import pytest
from backend.services.company_service import company_service
from backend.schemas.company import CompanyUpsertRequest


def test_upsert_company_with_domain_and_endpoints(tmp_path):
    company_service.file_path = str(tmp_path / "companies.json")

    # Create a medical company
    req = CompanyUpsertRequest(
        company_id="assuta_test",
        company_name="מרכזי רפואה אסותא",
        domain_type="medical_doctors",
        description="אינדקס רופאים ומרפאות מומחים",
        vendors=["assuta", "maccabi"],
        api_keys=["key-12345"],
    )
    saved = company_service.upsert_company(req)
    assert saved["company_id"] == "assuta_test"
    assert saved["domain_type"] == "medical_doctors"
    assert saved["description"] == "אינדקס רופאים ומרפאות מומחים"

    # Get endpoints
    endpoints_data = company_service.get_company_endpoints("assuta_test", base_url="https://api.holycow.ai")
    assert endpoints_data["company_id"] == "assuta_test"
    assert endpoints_data["domain_type"] == "medical_doctors"
    assert "https://api.holycow.ai/mcp?company_id=assuta_test" in endpoints_data["endpoints"]["glassix_mcp_url"]
    assert "https://api.holycow.ai/v1/search?company_id=assuta_test" in endpoints_data["endpoints"]["search_api_url"]
    assert "https://api.holycow.ai/v1/catalogs/ingest?company_id=assuta_test" in endpoints_data["endpoints"]["catalog_ingest_url"]
    assert endpoints_data["glassix_config"]["headers"]["x-api-key"] == "key-12345"
