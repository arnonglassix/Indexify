"""A page or product the operator removed or corrected stays that way through re-crawls."""

import json
from types import SimpleNamespace

import pytest

from backend.core.config import settings
from backend.services import curation_service
from backend.services.content_documents import collect_page_rows
from backend.services.curation_service import CurationError

from tests.test_admin_security import ADMIN, tenants  # noqa: F401  (fixture)

BODY = "Tighten both screws evenly until the plate no longer moves under firm hand pressure"


def write_pages(company_id, vendor, pages):
    path = settings.OUT_ROOT / "companies" / company_id / vendor / "pages.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(page, ensure_ascii=False) + "\n" for page in pages), encoding="utf-8")


def write_products(company_id, vendor, rows):
    path = settings.OUT_ROOT / "companies" / company_id / vendor / "products.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def page(url, title, markdown=BODY):
    return {"url": url, "title": title, "markdown": markdown, "word_count": 14, "content_hash": "h-" + url, "source": "dom"}


@pytest.fixture
def curated(tenants, monkeypatch):
    client, _ = tenants
    published = []
    from backend.services.automation_service import automation_service
    from backend.services.crawler_service import CrawlerService
    monkeypatch.setattr(automation_service, "ingest_now", lambda cid, out_root=None: published.append(cid) or {"ok": True, "ingested": 1})
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    return client, published


def curate(client, **payload):
    return client.post("/v1/admin/curation", json=payload, headers=ADMIN)


def test_a_removed_page_leaves_search_but_stays_listed_until_restored(curated):
    client, published = curated
    write_pages("alpha", "help", [page("https://x.test/keep", "Keep"), page("https://x.test/drop", "Drop")])

    response = curate(client, kind="page", key="https://x.test/drop", action="remove", label="Drop", vendor="help")

    assert response.status_code == 200, response.text
    assert published == ["alpha"]
    store = curation_service.load("alpha")
    rows, _ = collect_page_rows(settings.OUT_ROOT, "alpha", curate=curation_service.page_curator(store))
    assert {row["url"] for row in rows} == {"https://x.test/keep"}

    listed = client.get("/api/pages/live", headers=ADMIN).json()["pages"]
    marks = {row["data"]["url"]: (row["data"].get("curation") or {}).get("state") for row in listed}
    assert marks == {"https://x.test/keep": None, "https://x.test/drop": "removed"}

    assert curate(client, kind="page", key="https://x.test/drop", action="restore").json()["entry"] is None
    assert curation_service.load("alpha")["page"] == {}


def test_an_edited_page_is_searched_as_edited_and_can_be_reverted(curated):
    client, _ = curated
    write_pages("alpha", "help", [page("https://x.test/a", "Old title")])

    response = curate(client, kind="page", key="https://x.test/a", action="edit",
                      fields={"title": "Installing the bracket", "markdown": "# Install\n\nUse the long screws."})

    assert response.status_code == 200, response.text
    rows, _ = collect_page_rows(settings.OUT_ROOT, "alpha", curate=curation_service.page_curator(curation_service.load("alpha")))
    assert rows[0]["product_name"] == "Installing the bracket"
    assert "Use the long screws." in rows[0]["description"]
    # A new text hash, so the ingest writes the page and embeds its new text.
    assert rows[0]["raw_data"]["content_hash"] != "h-https://x.test/a"

    text = client.get("/api/pages/text", params={"url": "https://x.test/a"}, headers=ADMIN).json()["data"]
    assert text["title"] == "Installing the bracket" and text["curation"] == {
        "state": "edited", "edited_fields": ["markdown", "title"], "updated_at": text["curation"]["updated_at"]}

    curate(client, kind="page", key="https://x.test/a", action="revert")
    assert client.get("/api/pages/text", params={"url": "https://x.test/a"}, headers=ADMIN).json()["data"]["title"] == "Old title"


def test_product_corrections_apply_to_the_listing_and_the_ingest(curated, monkeypatch, tmp_path):
    client, _ = curated
    write_products("alpha", "shop", [
        {"url": "https://x.test/p1", "product_name": "Lock", "price": 100, "sku": "L-1"},
        {"url": "https://x.test/p2", "product_name": "Old hinge", "price": 50, "sku": "H-1"},
    ])
    curate(client, kind="product", key="https://x.test/p1", action="edit", fields={"price": "89.90", "availability": "במלאי"})
    curate(client, kind="product", key="https://x.test/p2", action="remove")

    listed = {row["data"]["url"]: row["data"] for row in client.get("/api/products/live", headers=ADMIN).json()["products"]}
    assert listed["https://x.test/p1"]["price"] == 89.9 and listed["https://x.test/p1"]["curation"]["state"] == "edited"
    assert listed["https://x.test/p2"]["curation"]["state"] == "removed"

    import backend.services.search_service as search_module
    captured = []
    service = search_module.SearchService.__new__(search_module.SearchService)
    service.local_index = SimpleNamespace(total_products=0)
    service.ingest_products = lambda rows, **kwargs: captured.extend(rows) or len(rows)
    service.last_ingest_changes = None
    monkeypatch.setattr(search_module.db_manager, "is_connected", lambda: True)

    result = service.ingest_from_out(str(settings.OUT_ROOT), "alpha", refresh_local=False)

    assert result["ok"], result
    assert [(row["url"], row["price"], row.get("availability")) for row in captured] == [("https://x.test/p1", 89.9, "במלאי")]


@pytest.mark.parametrize("payload, message", [
    ({"kind": "page", "key": "https://x.test/a", "action": "edit", "fields": {"markdown": "  "}}, "ריק"),
    ({"kind": "page", "key": "https://x.test/a", "action": "edit", "fields": {"price": "1"}}, "שדות"),
    ({"kind": "product", "key": "p", "action": "edit", "fields": {"price": "abc"}}, "מספר"),
    ({"kind": "product", "key": "", "action": "remove"}, "מזהה"),
])
def test_invalid_corrections_are_refused_with_a_reason(curated, payload, message):
    client, published = curated
    response = curate(client, **payload)
    assert response.status_code == 400 and message in response.json()["detail"]
    assert published == []


def test_another_company_sees_none_of_it(curated):
    client, _ = curated
    curate(client, kind="page", key="https://x.test/drop", action="remove")
    other = client.get("/v1/admin/curation", headers={"x-company-admin-key": "admin-beta"}).json()
    assert other["page"] == {} and other["product"] == {}


def test_a_catalog_spanning_companies_uses_each_companys_own_decisions(curated):
    client, _ = curated
    curate(client, kind="product", key="https://x.test/p1", action="remove")
    rows = [{"company_id": "alpha", "url": "https://x.test/p1"}, {"company_id": "beta", "url": "https://x.test/p1"}]
    assert curation_service.curate_all_products(rows) == [rows[1]]


def test_an_unknown_action_is_refused_by_the_service():
    with pytest.raises(CurationError):
        curation_service.apply_action("alpha", "page", "https://x.test/a", "explode")



def test_marking_a_removed_row_never_writes_onto_the_callers_row():
    """Listed rows can come from a cache shared between requests; a mark written onto
    one would stay after the row was restored."""
    from backend.services.curation_service import annotate

    row = {"url": "https://x.test/p1", "product_name": "Lamp"}
    shown = annotate({"product": {"https://x.test/p1": {"removed": True}}}, "product", row)
    assert shown["curation"]["state"] == "removed"
    assert "curation" not in row
