"""The crawl screen lists every captured page, marks PDFs, and fetches one page's text."""

import json

from backend.core.config import settings
from backend.services.crawler_service import CrawlerService

from tests.test_admin_security import ADMIN, tenants  # noqa: F401  (fixture)


def write_pages(company_id, vendor, rows):
    path = settings.OUT_ROOT / "companies" / company_id / vendor / "pages.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def page(url, source="dom", text="Some text"):
    return {"url": url, "title": url, "markdown": text, "word_count": 2, "source": source}


def test_every_page_is_listed_without_text_and_pdfs_are_marked(tenants, monkeypatch):
    client, _ = tenants
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    rows = [page(f"https://example.com/p{i}") for i in range(250)]
    rows.append(page("https://example.com/manual.pdf#page=3", source="pdf"))
    # Rows written before PDFs had their own source still point at a .pdf address.
    rows.append(page("https://example.com/old.PDF#page=1"))
    write_pages("alpha", "garmin", rows)

    body = client.get("/api/pages/live?limit=100000&include_text=false", headers=ADMIN).json()

    assert body["total_pages"] == 252 and len(body["pages"]) == 252
    assert body["pdf_pages"] == 2
    assert body["source_counts"] == {"dom": 250, "pdf": 2}
    assert all("markdown" not in row["data"] for row in body["pages"])
    assert [row["data"]["is_pdf"] for row in body["pages"][-2:]] == [True, True]
    assert body["pages"][0]["data"]["is_pdf"] is False


def test_the_default_still_returns_text(tenants, monkeypatch):
    client, _ = tenants
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    write_pages("alpha", "garmin", [page("https://example.com/a", text="Hello")])

    body = client.get("/api/pages/live", headers=ADMIN).json()

    assert body["pages"][0]["data"]["markdown"] == "Hello"


def test_one_pages_text_is_fetched_for_its_own_company_only(tenants, monkeypatch):
    client, _ = tenants
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    write_pages("alpha", "garmin", [page("https://example.com/manual.pdf#page=3", source="pdf", text="VO2 max")])
    write_pages("beta", "garmin", [page("https://beta.example/private", text="Beta only")])

    found = client.get("/api/pages/text", params={"url": "https://example.com/manual.pdf#page=3"}, headers=ADMIN)
    assert found.status_code == 200
    assert found.json()["data"]["markdown"] == "VO2 max" and found.json()["data"]["is_pdf"] is True

    other = client.get("/api/pages/text", params={"url": "https://beta.example/private"}, headers=ADMIN)
    assert other.status_code == 404
