"""Uploading files into a content source or a catalog index, through the API."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.services import upload_service
from backend.services.content_documents import collect_page_rows
from backend.services.index_service import index_service

from tests.test_admin_security import ADMIN, tenants  # noqa: F401  (fixture)
from tests.test_documents import LONG, paragraph, write_docx

INDEXES = [
    {"name": "garmin manuals", "kind": "content", "min_words": 5},
    {"name": "garmin", "kind": "catalog"},
]


@pytest.fixture
def uploads(tenants, monkeypatch, tmp_path):
    client, _ = tenants
    monkeypatch.setattr(index_service, "get_indexes", lambda cid: INDEXES if cid == "alpha" else [])
    published = []
    from backend.services.automation_service import automation_service
    monkeypatch.setattr(automation_service, "ingest_now", lambda cid, out_root=None: published.append(cid) or {"ok": True, "ingested": 3})
    return client, published, tmp_path


def post_file(client, index, filename, data, headers=ADMIN):
    return client.post("/v1/admin/uploads", params={"index": index, "filename": filename},
                       content=data, headers={**headers, "Content-Type": "application/octet-stream"})


def docx_bytes(tmp_path, body):
    return Path(write_docx(tmp_path / "doc.docx", body)).read_bytes()


def test_a_word_file_in_a_content_source_becomes_searchable_pages(uploads):
    client, published, tmp_path = uploads
    data = docx_bytes(tmp_path, paragraph("טעינה", "1") + paragraph(LONG))

    response = post_file(client, "garmin manuals", "מדריך טעינה.docx", data)

    assert response.status_code == 200, response.text
    upload = response.json()["upload"]
    assert upload["status"] == "ready" and upload["rows"] == 1 and upload["format"] == "docx"
    assert upload["changes"] == {"new": 1, "updated": 0, "unchanged": 0}

    rows, errors = collect_page_rows(tmp_path / "out", "alpha", extra_files=upload_service.upload_page_files("alpha"))
    assert not errors and {row["vendor"] for row in rows} == {"garmin manuals"}
    assert all(row["url"].startswith("upload://") for row in rows)

    assert client.post("/v1/admin/uploads/publish", headers=ADMIN).json()["published"] is True
    assert published == ["alpha"]


def test_uploading_the_same_file_again_replaces_it(uploads):
    client, _, tmp_path = uploads
    data = docx_bytes(tmp_path, paragraph("טעינה", "1") + paragraph(LONG))
    first = post_file(client, "garmin manuals", "guide.docx", data).json()["upload"]
    again = post_file(client, "garmin manuals", "GUIDE.docx", data).json()["upload"]

    assert again["file_id"] == first["file_id"] and again["replaced"] is True
    assert again["changes"] == {"new": 0, "updated": 0, "unchanged": 1}
    assert len(client.get("/v1/admin/uploads", params={"index": "garmin manuals"}, headers=ADMIN).json()["items"]) == 1


def test_a_spreadsheet_for_a_catalog_waits_for_its_columns_to_be_confirmed(uploads):
    client, published, _ = uploads
    csv_data = 'מק"ט,שם מוצר,מחיר,צבע\nVM-3,שעון vivomove 3,1299.90,שחור\nFR-55,Forerunner 55,899,לבן\n'.encode("utf-8")

    response = post_file(client, "garmin", "prices.csv", csv_data)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["upload"]["status"] == "needs_mapping"
    preview = body["preview"]
    assert preview["mapping"] == {'מק"ט': "sku", "שם מוצר": "product_name", "מחיר": "price", "צבע": "specs"}
    assert preview["sample"][0] == ["VM-3", "שעון vivomove 3", "1299.90", "שחור"]
    # Nothing reaches search before the mapping is confirmed.
    assert upload_service.load_upload_products("alpha") == []

    mapping = {**preview["mapping"], "צבע": "ignore"}
    confirmed = client.post(f"/v1/admin/uploads/{body['upload']['file_id']}/mapping", json={"mapping": mapping}, headers=ADMIN)

    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["upload"]["status"] == "ready"
    products = upload_service.load_upload_products("alpha")
    assert [(row["sku"], row["price"], row["vendor"], row["company_id"]) for row in products] == [
        ("VM-3", 1299.9, "garmin", "alpha"), ("FR-55", 899.0, "garmin", "alpha")]
    assert "specs" not in products[0]


def test_a_mapping_without_a_product_name_is_refused(uploads):
    client, _, _ = uploads
    upload = post_file(client, "garmin", "prices.csv", "קוד,מחיר\nA,1\n".encode("utf-8")).json()["upload"]
    response = client.post(f"/v1/admin/uploads/{upload['file_id']}/mapping", json={"mapping": {"קוד": "sku", "מחיר": "price"}}, headers=ADMIN)
    assert response.status_code == 400 and "שם המוצר" in response.json()["detail"]


def test_files_that_do_not_fit_are_refused_with_a_reason(uploads, monkeypatch):
    client, _, _ = uploads
    assert post_file(client, "garmin", "manual.pdf", b"%PDF-1.7 ...").status_code == 400
    assert post_file(client, "garmin manuals", "old.doc", b"\xd0\xcf\x11\xe0 legacy").status_code == 415
    assert post_file(client, "garmin manuals", "notes.txt", b"plain text").status_code == 415
    assert post_file(client, "missing index", "a.csv", b"a,b\n1,2\n").status_code == 404
    monkeypatch.setattr(upload_service, "MAX_UPLOAD_BYTES", 10)
    assert post_file(client, "garmin manuals", "big.csv", b"a,b\n1,2\n3,4\n").status_code == 413


def test_a_deleted_file_leaves_search_and_another_company_cannot_touch_it(uploads):
    client, published, tmp_path = uploads
    data = docx_bytes(tmp_path, paragraph("טעינה", "1") + paragraph(LONG))
    upload = post_file(client, "garmin manuals", "guide.docx", data).json()["upload"]

    other = client.delete(f"/v1/admin/uploads/{upload['file_id']}", headers={"x-company-admin-key": "admin-beta"})
    assert other.status_code == 404

    deleted = client.delete(f"/v1/admin/uploads/{upload['file_id']}", headers=ADMIN)
    assert deleted.status_code == 200 and published == ["alpha"]
    assert upload_service.upload_page_files("alpha") == []


def test_files_of_a_deleted_index_are_not_searched(uploads, monkeypatch):
    client, _, tmp_path = uploads
    data = docx_bytes(tmp_path, paragraph("טעינה", "1") + paragraph(LONG))
    post_file(client, "garmin manuals", "guide.docx", data)
    monkeypatch.setattr(index_service, "get_indexes", lambda cid: [INDEXES[1]])
    assert upload_service.upload_page_files("alpha") == []


def test_uploads_are_listed_with_the_crawled_pages(uploads, monkeypatch):
    client, _, tmp_path = uploads
    from backend.services.crawler_service import CrawlerService
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    data = docx_bytes(tmp_path, paragraph("טעינה", "1") + paragraph(LONG))
    post_file(client, "garmin manuals", "guide.docx", data)

    listed = client.get("/api/pages/live?limit=100000&include_text=false", headers=ADMIN).json()
    assert [(row["vendor"], row["data"]["source"], row["data"]["source_file"]) for row in listed["pages"]] == [
        ("garmin manuals", "upload", "guide.docx")]
    text = client.get("/api/pages/text", params={"url": listed["pages"][0]["data"]["url"]}, headers=ADMIN).json()
    assert LONG in text["data"]["markdown"]


def test_a_publish_waits_while_the_company_is_being_crawled(uploads, monkeypatch):
    client, published, _ = uploads
    running = SimpleNamespace(is_running=lambda: True, get_output_root=lambda cid: "/runs/x")
    monkeypatch.setattr("backend.services.crawler_service.crawler_service", running)

    body = client.post("/v1/admin/uploads/publish", headers=ADMIN).json()

    assert body["deferred"] is True and published == []


def test_an_ingest_includes_uploaded_products_and_pages(uploads, monkeypatch):
    client, _, tmp_path = uploads
    import backend.services.search_service as search_module
    data = docx_bytes(tmp_path, paragraph("טעינה", "1") + paragraph(LONG))
    post_file(client, "garmin manuals", "guide.docx", data)
    upload = post_file(client, "garmin", "p.csv", "שם מוצר,מחיר\nשעון,10\n".encode("utf-8")).json()["upload"]
    client.post(f"/v1/admin/uploads/{upload['file_id']}/mapping", json={"mapping": {"שם מוצר": "product_name", "מחיר": "price"}}, headers=ADMIN)

    captured = []
    service = search_module.SearchService.__new__(search_module.SearchService)
    service.local_index = SimpleNamespace(total_products=0)
    service.ingest_products = lambda rows, **kwargs: captured.extend(rows) or len(rows)
    service.last_ingest_changes = None
    monkeypatch.setattr(search_module.db_manager, "is_connected", lambda: True)
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)

    result = service.ingest_from_out(str(out), "alpha", refresh_local=False)

    assert result["ok"], result
    assert {(row.get("doc_type") or "product", row["vendor"]) for row in captured} == {("page", "garmin manuals"), ("product", "garmin")}
