"""The crawl screen lists every captured page, marks PDFs, and fetches one page's text."""

import json
import pytest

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


@pytest.mark.parametrize('running,stopped,exit_code,expected', [
    (False, True, -15, 'published.pdf'), (False, False, 1, 'published.pdf'),
    (True, False, None, 'draft.pdf'), (False, False, 0, 'draft.pdf'),
])
def test_failed_or_stopped_draft_does_not_hide_published_pdf(tenants, monkeypatch, running, stopped, exit_code, expected):
    from backend.schemas.crawler import CrawlerStatusResponse
    client, _ = tenants
    service = CrawlerService()
    run_root = settings.OUT_ROOT / '_runs' / 'fixture'
    draft = run_root / 'companies/alpha/garmin/pages.jsonl'
    draft.parent.mkdir(parents=True)
    draft.write_text(json.dumps(page('https://example.com/draft.pdf#page=1', source='pdf')) + '\n', encoding='utf-8')
    write_pages('alpha', 'garmin', [page('https://example.com/published.pdf#page=2', source='pdf')])
    monkeypatch.setattr(service, 'get_output_root', lambda cid: str(run_root))
    monkeypatch.setattr(service, 'get_status', lambda **kw: CrawlerStatusResponse(running=running, stopped=stopped, last_exit_code=exit_code))
    monkeypatch.setattr('backend.routers.crawler.crawler_service', service)
    body = client.get('/api/pages/live', headers=ADMIN).json()
    assert len(body['pages']) == 1 and expected in body['pages'][0]['data']['url']
    assert draft.exists(), 'Interrupted draft remains available for recovery'


def test_an_opened_page_follows_the_file_when_it_changes(tenants, monkeypatch):
    client, _ = tenants
    monkeypatch.setattr("backend.routers.crawler.crawler_service", CrawlerService())
    long_text = "word " * 5000
    write_pages("alpha", "garmin", [page("https://example.com/a", text=long_text),
                                    page("https://example.com/b", text="Before")])
    first = client.get("/api/pages/text", params={"url": "https://example.com/b"}, headers=ADMIN).json()
    assert first["data"]["markdown"] == "Before"

    write_pages("alpha", "garmin", [page("https://example.com/b", text="After, and longer")])
    again = client.get("/api/pages/text", params={"url": "https://example.com/b"}, headers=ADMIN).json()
    assert again["data"]["markdown"] == "After, and longer"
    missing = client.get("/api/pages/text", params={"url": "https://example.com/a"}, headers=ADMIN)
    assert missing.status_code == 404


def test_the_crawl_log_tail_reads_from_the_end():
    from collections import deque

    from backend.services.crawler_service import _tail

    lines = deque((f"line {n}" for n in range(5000)), maxlen=5000)
    assert _tail(lines, 3) == ["line 4997", "line 4998", "line 4999"]
    assert _tail(lines, 0) == [] and len(_tail(lines, 9000)) == 5000
