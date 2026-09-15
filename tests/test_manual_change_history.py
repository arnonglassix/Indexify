"""Manual removals, edits and uploads are on record in the change history."""

import pytest

from backend.services import curation_service

from tests.test_documents import LONG, paragraph, write_docx
from tests.test_portal_operations import login, portal  # noqa: F401  (fixture)


@pytest.fixture
def published(monkeypatch):
    calls = []
    from backend.services.automation_service import automation_service
    monkeypatch.setattr(automation_service, "ingest_now", lambda cid, out_root=None: calls.append(cid) or {"ok": True, "ingested": 1})
    return calls


def history(portal, csrf):
    return portal.client.get("/v1/admin/companies/alpha/history", headers=csrf).json()["items"]


def test_a_removal_is_recorded_with_who_made_it_and_can_be_undone(portal, published):
    csrf = login(portal)
    response = portal.client.post("/v1/admin/curation", headers=csrf,
                                  json={"kind": "page", "key": "https://x.test/a", "action": "remove", "label": "A"})
    assert response.status_code == 200, response.text

    record = next(row for row in history(portal, csrf) if row["domain"] == "curation")
    assert record["state"] == "complete" and "admin@fixture.invalid" in record["actor"]
    path = f"/v1/admin/companies/alpha/history/{record['id']}"
    detail = portal.client.get(path, headers=csrf).json()
    assert detail["before"] == {"page": {}, "product": {}}
    assert detail["after"]["page"]["https://x.test/a"]["removed"] is True

    restored = portal.client.post(path + "/restore", headers=csrf,
                                  json={"target": "before", "expected_hash": detail["current_hash"]})
    assert restored.status_code == 200, restored.text
    assert curation_service.load("alpha") == {"page": {}, "product": {}}
    # The removal and the restore each brought search up to date.
    assert published == ["alpha", "alpha"]
    assert restored.json()["items"][0]["restored_from"] == record["id"]


def test_an_upload_is_on_record_but_is_not_restored_from_history(portal, published, tmp_path):
    csrf = login(portal)
    portal.indexes.save_indexes("alpha", [{"name": "docs", "kind": "content", "min_words": 5,
                                           "start_urls": ["https://x.test/docs/"]}])
    data = (tmp_path / "guide.docx")
    write_docx(data, paragraph("טעינה", "1") + paragraph(LONG))

    response = portal.client.post("/v1/admin/uploads", params={"index": "docs", "filename": "guide.docx"},
                                  content=data.read_bytes(), headers={**csrf, "Content-Type": "application/octet-stream"})
    assert response.status_code == 200, response.text

    record = next(row for row in history(portal, csrf) if row["domain"] == "uploads")
    # The author is recorded even though the conversion runs on a worker thread.
    assert "admin@fixture.invalid" in record["actor"]
    path = f"/v1/admin/companies/alpha/history/{record['id']}"
    detail = portal.client.get(path, headers=csrf).json()
    assert detail["before"] == []
    assert [(item["filename"], item["index_name"], item["status"]) for item in detail["after"]] == [("guide.docx", "docs", "ready")]

    refused = portal.client.post(path + "/restore", headers=csrf,
                                 json={"target": "before", "expected_hash": detail["current_hash"]})
    assert refused.status_code == 400


def test_a_product_marked_from_search_results_matches_its_crawled_row():
    """Search results know a product by its address; the crawl knows it by its own id."""
    store = {"page": {}, "product": {"https://x.test/p1": {"removed": True, "fields": {}}}}
    crawled = {"doc_id": "upload://f/list.xlsx#item-L-1", "url": "https://x.test/p1", "product_name": "Lock"}
    assert curation_service.curate(store, "product", crawled) is None
