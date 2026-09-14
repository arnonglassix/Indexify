"""A re-crawl leaves unchanged rows alone, replaces changed ones and removes the gone.

Before this every ingest deleted the company's rows and wrote them all again, and
the same menu text or page stored under several addresses was kept once per address.
"""

import json
from contextlib import nullcontext

import backend.services.search_service as search_module
from backend.core.config import settings
from backend.services.content_documents import collect_page_rows, drop_repeated_sections
from backend.services.embedding_service import embedding_service


def section(url, text, company="acme"):
    return {"company_id": company, "url": url, "description": text}


def test_a_section_repeated_on_several_addresses_is_kept_once_on_the_shortest():
    rows = [
        section("https://www.garmin.co.il/jet-menu/elementor-mega-item-2335/", "Menu: watches, cycling"),
        section("https://www.garmin.co.il/", "Menu: watches, cycling"),
        section("https://www.garmin.co.il/", "Welcome to Garmin Israel"),
        section("https://www.garmin.co.il/jet-menu/elementor-mega-item-5059/", "Menu:  watches,\ncycling"),
    ]

    kept, dropped = drop_repeated_sections(rows)

    assert dropped == 2
    assert kept == [rows[1], rows[2]]


def test_the_same_text_at_two_companies_is_not_a_duplicate():
    rows = [section("https://a.test/", "Shipping", "acme"), section("https://b.test/", "Shipping", "other")]
    assert drop_repeated_sections(rows) == (rows, 0)


def test_collecting_pages_drops_repeated_sections(tmp_path):
    folder = tmp_path / "companies" / "acme" / "help"
    folder.mkdir(parents=True)
    footer = "Contact us any day between nine and five for help with your order"
    pages = [
        {"url": "https://x.test/a", "title": "A", "markdown": f"# A\n\nFirst page answer text that is long enough.\n\n# Footer\n\n{footer}"},
        {"url": "https://x.test/b", "title": "B", "markdown": f"# B\n\nSecond page answer text that is long enough.\n\n# Footer\n\n{footer}"},
    ]
    (folder / "pages.jsonl").write_text("".join(json.dumps(page) + "\n" for page in pages), encoding="utf-8")

    rows, errors = collect_page_rows(tmp_path, "acme")
    raw, _ = collect_page_rows(tmp_path, "acme", dedupe=False)

    assert not errors
    assert len(raw) == 4 and len(rows) == 3
    assert [row["url"] for row in rows if "Contact us" in row["description"]] == ["https://x.test/a"]


class RecordingDatabase:
    """Just enough of a connection for ingest_products: what is stored, and what it ran."""

    def __init__(self, stored_rows, model):
        self.stored = {row["doc_id"]: json.loads(json.dumps(row)) for row in stored_rows}
        self.model = model
        self.statements = []

    def connection(self):
        database = self

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                database.statements.append((" ".join(sql.split()), params))
                self.records = []
                if "SELECT doc_id, embedding_model, raw_data" in sql:
                    self.records = [{"doc_id": doc_id, "embedding_model": database.model, "raw_data": row}
                                    for doc_id, row in database.stored.items()]

            def fetchall(self):
                return self.records

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def transaction(self):
                return nullcontext()

            def cursor(self):
                return Cursor()

        return Connection()

    def sql(self, fragment):
        return [params for sql, params in self.statements if fragment in sql]


def page(doc_id, text, page_hash):
    return {
        "doc_id": doc_id, "company_id": "acme", "vendor": "help", "doc_type": "page",
        "product_name": "Guide", "description": text, "url": doc_id.split("#")[0],
        "raw_data": {"content_hash": page_hash, "chunk": 0, "heading": ""},
        "embedding": [0.0] * settings.VECTOR_DIM, "embedding_model": embedding_service.fingerprint,
    }


def test_an_ingest_writes_only_what_changed_and_removes_what_is_gone(monkeypatch):
    unchanged = page("https://x.test/a#chunk-0", "Same text", "h-a")
    before_change = page("https://x.test/b#chunk-0", "Old price 49.90", "h-b1")
    gone = page("https://x.test/c#chunk-0", "Removed page", "h-c")
    database = RecordingDatabase([unchanged, before_change, gone], embedding_service.fingerprint)
    monkeypatch.setattr(search_module.db_manager, "get_connection", database.connection)
    monkeypatch.setattr(embedding_service, "embed_text", lambda text: (_ for _ in ()).throw(AssertionError("embedded")))
    service = search_module.SearchService.__new__(search_module.SearchService)

    changed = page("https://x.test/b#chunk-0", "New price 64.90", "h-b2")
    added = page("https://x.test/d#chunk-0", "Brand new page", "h-d")
    count = service.ingest_products([dict(unchanged), changed, added], is_pg_ready=True, replace_company="acme")

    assert count == 3
    assert service.last_ingest_changes == {"unchanged": 1, "updated": 1, "added": 1, "removed": 1}
    written = [params[0] for params in database.sql("INSERT INTO products")]
    assert written == ["https://x.test/b#chunk-0", "https://x.test/d#chunk-0"]
    [(company, keep)] = database.sql("DELETE FROM products")
    assert company == "acme" and sorted(keep) == sorted(row["doc_id"] for row in (unchanged, changed, added))


def test_a_row_stored_with_another_embedding_model_is_written_again(monkeypatch):
    row = page("https://x.test/a#chunk-0", "Same text", "h-a")
    database = RecordingDatabase([row], "some-older-model")
    monkeypatch.setattr(search_module.db_manager, "get_connection", database.connection)
    service = search_module.SearchService.__new__(search_module.SearchService)

    service.ingest_products([dict(row)], is_pg_ready=True, replace_company="acme")

    assert service.last_ingest_changes == {"unchanged": 0, "updated": 1, "added": 0, "removed": 0}
    assert [params[0] for params in database.sql("INSERT INTO products")] == ["https://x.test/a#chunk-0"]
