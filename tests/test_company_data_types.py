"""A company keeps a product catalog, content pages, or both -- and crawling and search
respect that choice."""

from pathlib import Path

import pytest

import backend.services.index_service as index_module
import backend.services.search_service as search_module
from backend.schemas.company import CompanyUpsertRequest
from backend.schemas.search import SearchRequest
from backend.services.company_service import company_service, doc_types_for, normalize_data_types
from backend.services.index_service import IndexService

CATALOG = {"name": "Brady", "start_urls": ["https://shop.example/"], "enabled": True}
CONTENT = {"name": "Help", "start_urls": ["https://help.example/"], "enabled": True, "kind": "content"}


@pytest.fixture
def companies(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(company_service, "file_path", str(tmp_path / "companies.json"))
    monkeypatch.setattr(company_service, "_companies", {})
    monkeypatch.setattr(index_module.index_service, "indexes_dir", tmp_path / "indexes")
    return company_service


def create(companies, cid: str, data_types=None):
    return companies.upsert_company(CompanyUpsertRequest(company_id=cid, company_name=cid, data_types=data_types))


def mirror_names(svc: IndexService, cid: str):
    import json
    payload = json.loads(svc.indexes_file(cid).read_text(encoding="utf-8"))
    return [row["name"] for row in payload["vendors"]]


def test_data_types_normalize_to_a_non_empty_known_set():
    assert normalize_data_types(None) == ["catalog", "content"]
    assert normalize_data_types([]) == ["catalog", "content"]
    assert normalize_data_types(["unknown"]) == ["catalog", "content"]
    assert normalize_data_types("content") == ["content"]
    assert normalize_data_types(["CONTENT", "catalog"]) == ["catalog", "content"]
    assert doc_types_for(["content"]) == ["page"]
    assert doc_types_for(None) == ["product", "page"]


def test_company_keeps_its_data_types_until_they_are_changed(companies):
    assert create(companies, "dt_both")["data_types"] == ["catalog", "content"]
    assert create(companies, "dt_pages", ["content"])["data_types"] == ["content"]
    # Saving without the field -- as older clients do -- does not reset the choice.
    assert create(companies, "dt_pages")["data_types"] == ["content"]
    assert companies.company_data_types("dt_pages") == ["content"]
    # A record written before the field existed keeps both kinds.
    companies._companies["dt_legacy"] = {"company_id": "dt_legacy", "company_name": "legacy"}
    assert companies.get_company("dt_legacy")["data_types"] == ["catalog", "content"]
    assert companies.company_data_types("missing_company") == ["catalog", "content"]


def test_a_new_index_of_an_unused_kind_is_refused(companies):
    create(companies, "dt_pages", ["content"])
    svc = index_module.index_service
    svc.save_indexes("dt_pages", [CONTENT], sync_company=False)
    with pytest.raises(ValueError, match="catalog indexes"):
        svc.upsert_index("dt_pages", CATALOG)
    assert [row["name"] for row in svc.get_indexes("dt_pages")] == ["Help"]


def test_switching_a_kind_off_keeps_its_indexes_but_stops_crawling_them(companies):
    create(companies, "dt_mixed")
    svc = index_module.index_service
    svc.save_indexes("dt_mixed", [CATALOG, CONTENT], sync_company=False)
    assert mirror_names(svc, "dt_mixed") == ["Brady", "Help"]

    create(companies, "dt_mixed", ["content"])
    assert [row["name"] for row in svc.get_indexes("dt_mixed")] == ["Brady", "Help"]
    assert mirror_names(svc, "dt_mixed") == ["Help"]
    # Run bookkeeping on the kept catalog index still saves.
    svc.mark_run("dt_mixed", status="idle")

    create(companies, "dt_mixed", ["catalog", "content"])
    assert mirror_names(svc, "dt_mixed") == ["Brady", "Help"]


class Dispatched(Exception):
    pass


@pytest.mark.parametrize("data_types, requested, expected, exact_lookup", [
    (["content"], None, "page", False),
    (["content"], "product", "page", False),
    (["catalog"], None, "product", True),
    (["catalog", "content"], None, "", True),
    (["catalog", "content"], "page", "page", False),
])
def test_search_answers_only_from_the_kinds_a_company_keeps(companies, monkeypatch, data_types, requested, expected, exact_lookup):
    create(companies, "dt_search", data_types)
    exact_calls = []

    def exact(*args, **kwargs):
        exact_calls.append(args)
        return None

    def hybrid(*args, doc_type="", **kwargs):
        raise Dispatched(doc_type)

    monkeypatch.setattr(search_module, "publication_pending", lambda *args, **kwargs: False)
    monkeypatch.setattr(search_module.db_manager, "is_connected", lambda: True)
    monkeypatch.setattr(search_module.search_service, "_exact_catalog_search", exact)
    monkeypatch.setattr(search_module.search_service, "_pgvector_hybrid_search", hybrid)

    with pytest.raises(Dispatched) as caught:
        search_module.search_service.search(SearchRequest(q="subscription price", company_id="dt_search", doc_type=requested))
    assert str(caught.value) == expected
    assert bool(exact_calls) == exact_lookup
