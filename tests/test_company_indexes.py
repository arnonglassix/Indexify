"""Company-scoped indexes, search isolation, and automation FIFO queue."""

import json
from pathlib import Path

from backend.schemas.company import CompanyUpsertRequest
from backend.services.automation_service import AutomationService
from backend.services.company_service import CompanyService
from backend.services.index_service import IndexService
from backend.services.search_service import InMemoryCatalogIndex


def test_company_indexes_do_not_overwrite_another_company(tmp_path: Path):
    svc = IndexService(indexes_dir=str(tmp_path / "indexes"))
    svc.save_indexes("alpha", [{"name": "Brady", "start_urls": ["https://a.example/"], "enabled": True}], sync_company=False)
    svc.save_indexes("beta", [{"name": "Brady", "start_urls": ["https://b.example/"], "enabled": True}], sync_company=False)

    alpha = svc.get_indexes("alpha")
    beta = svc.get_indexes("beta")
    assert alpha[0]["start_urls"] == ["https://a.example/"]
    assert beta[0]["start_urls"] == ["https://b.example/"]
    assert (tmp_path / "indexes" / "alpha.json").exists()
    assert (tmp_path / "indexes" / "beta.json").exists()


def test_search_isolation_same_vendor_different_companies(tmp_path: Path):
    def write_catalog(company_id: str, sku: str, name: str) -> None:
        folder = tmp_path / "companies" / company_id / "Brady"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "products.jsonl", "w", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "doc_id": f"{company_id}-{sku}",
                "vendor": "Brady",
                "product_name": name,
                "sku": sku,
                "description": name,
            }) + "\n")

    write_catalog("acme", "SKU-A", "Acme Brady Lock")
    write_catalog("globex", "SKU-G", "Globex Brady Lock")

    idx = InMemoryCatalogIndex()
    assert idx.build_from_root(str(tmp_path)) == 2

    acme_hits, _ = idx.search("Brady Lock", company_id="acme", limit=10)
    globex_hits, _ = idx.search("Brady Lock", company_id="globex", limit=10)
    assert len(acme_hits) == 1
    assert acme_hits[0][0]["sku"] == "SKU-A"
    assert len(globex_hits) == 1
    assert globex_hits[0][0]["sku"] == "SKU-G"

    leaked, _ = idx.search("Globex", company_id="acme", limit=10)
    assert leaked == []
    other, _ = idx.search("Acme", company_id="globex", limit=10)
    assert other == []


def test_recipe_change_marks_needs_recrawl(tmp_path: Path):
    svc = IndexService(indexes_dir=str(tmp_path / "indexes"))
    svc.save_indexes("acme", [{"name": "Brady", "start_urls": ["https://a.example/"], "enabled": True}], sync_company=False)
    assert svc.get_indexes("acme")[0].get("needs_recrawl") is False

    svc.save_indexes("acme", [{"name": "Brady", "start_urls": ["https://b.example/new"], "enabled": True}], sync_company=False)
    row = svc.get_indexes("acme")[0]
    assert row["start_urls"] == ["https://b.example/new"]
    assert row.get("needs_recrawl") is True
    assert svc.names_needing_recrawl("acme") == ["Brady"]

    svc.record_run_stats("acme", {"Brady": {"status": "success", "product_count": 3, "catalog_coverage_pct": 80}}, default_status="success")
    assert svc.get_indexes("acme")[0].get("needs_recrawl") is False


def test_live_products_do_not_leak_other_company_catalogs(tmp_path: Path, monkeypatch):
    from starlette.requests import Request

    from backend.core.config import settings
    from backend.routers.crawler import get_live_products

    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path)
    leak = tmp_path / "LeakedVendor"
    leak.mkdir(parents=True)
    (leak / "products.jsonl").write_text(json.dumps({
        "doc_id": "leak-1",
        "product_name": "Secret Globex Item",
        "sku": "LEAK-99",
    }) + "\n", encoding="utf-8")
    scoped = tmp_path / "companies" / "acme" / "Brady"
    scoped.mkdir(parents=True)
    (scoped / "products.jsonl").write_text(json.dumps({
        "doc_id": "acme-1",
        "product_name": "Acme Lock",
        "sku": "SKU-A",
    }) + "\n", encoding="utf-8")

    request = Request({"type": "http", "state": {"company_id": "acme"}})
    res = get_live_products(request, company_id="acme", vendor=None, limit=50)
    names = [str(row.get("data", {}).get("product_name") or "") for row in res["products"]]
    assert "Acme Lock" in names
    assert "Secret Globex Item" not in names


def test_automation_fifo_queue(monkeypatch, tmp_path: Path):
    companies_file = tmp_path / "companies.json"
    cs = CompanyService(file_path=str(companies_file))
    cs.upsert_company(CompanyUpsertRequest(company_id="one", company_name="One"))
    cs.upsert_company(CompanyUpsertRequest(company_id="two", company_name="Two"))

    auto = AutomationService(tick_interval=999)
    monkeypatch.setattr("backend.services.crawler_service.crawler_service.is_running", lambda: True)

    first = auto.enqueue("one", reason="test", company_svc=cs)
    second = auto.enqueue("two", reason="test", company_svc=cs)
    assert first["status"] == "queued"
    assert second["status"] == "queued"
    snap = auto.queue_snapshot()
    assert snap["pending"] == ["one", "two"]
    assert snap["pending_count"] == 2
