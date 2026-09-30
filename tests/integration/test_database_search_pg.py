"""Pool reuse and both search paths against an isolated PostgreSQL schema."""

import os
import time
import uuid

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import pytest

from backend.core.config import settings
from backend.core.database import DatabaseManager
from backend.schemas.search import SearchRequest
from backend.services import company_vocabulary
from backend.services.embedding_service import embedding_service
from backend.services.search_service import SearchService


@pytest.fixture
def search_database(tmp_path, monkeypatch):
    dsn = os.environ.get("HOLYCOW_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("HOLYCOW_TEST_DATABASE_URL required")
    schema = "test_search_" + uuid.uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    manager = DatabaseManager()
    try:
        monkeypatch.setattr(settings, "POSTGRES_URI", make_conninfo(dsn, options=f"-c search_path={schema},public"))
        # A first connection from the host through Docker's port forward can take more
        # than the 2 s the server allows itself inside the Compose network.
        monkeypatch.setattr(settings, "DB_POOL_TIMEOUT", 15.0)
        monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
        assert manager.connect()
        monkeypatch.setattr("backend.services.search_service.db_manager", manager)
        monkeypatch.setattr(settings, "GEMINI_QUERY_FALLBACK", False)
        company_vocabulary.forget()   # word lists are kept per company id, across schemas
        yield manager
        company_vocabulary.forget()
    finally:
        manager.close()
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_connection_reuse_and_catalog_search(search_database):
    manager = search_database
    with manager.get_connection() as conn:
        first_pid = conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
    with manager.get_connection() as conn:
        assert conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"] == first_pid
    service = SearchService()
    rows = [{"doc_id": "one", "company_id": "alpha", "vendor": "Vendor", "sku": "LOCK-100",
             "catalog_number": "LOCK-100", "product_name": "Industrial safety padlock", "description": "Red steel lock",
             "url": "https://vendor.example/lock"},
            {"doc_id": "two", "company_id": "beta", "vendor": "Vendor", "sku": "OTHER-200",
             "catalog_number": "OTHER-200", "product_name": "Safety glasses", "url": "https://vendor.example/glasses"}]
    assert service.ingest_products(rows, is_pg_ready=True) == 2
    exact = service.search(SearchRequest(query="LOCK-100", company_id="alpha"))
    assert exact.results[0].catalog_number == "LOCK-100"
    assert exact.results[0].score == 100
    natural = service.search(SearchRequest(query="industrial padlock", company_id="alpha"))
    assert natural.results[0].catalog_number == "LOCK-100"
    assert not service.search(SearchRequest(query="OTHER-200", company_id="alpha")).results
    with manager.get_connection() as conn:
        assert {row["embedding_model"] for row in conn.execute("SELECT embedding_model FROM products").fetchall()} == {embedding_service.fingerprint}


def test_incompatible_vectors_do_not_enter_semantic_results(search_database):
    service = SearchService()
    with search_database.get_connection() as conn:
        conn.execute("INSERT INTO products(doc_id,company_id,vendor,product_name,embedding,embedding_model) VALUES (%s,%s,%s,%s,%s,%s)",
                     ("legacy", "alpha", "Vendor", "unrelated old product", embedding_service.embed_text("padlock"), "old-model"))
    assert not service.search(SearchRequest(query="padlock", company_id="alpha")).results


def test_rows_of_another_model_are_embedded_again_and_found(search_database):
    service = SearchService()
    with search_database.get_connection() as conn:
        conn.execute("INSERT INTO products(doc_id,company_id,vendor,product_name,description,embedding,embedding_model) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     ("stored-before", "alpha", "Vendor", "Industrial safety padlock", "Red steel lock",
                      embedding_service.embed_text("unrelated words"), ""))
    before = service.search(SearchRequest(query="industrial padlock", company_id="alpha"))
    assert not any("PGVector" in reason for item in before.results for reason in item.matched_fields or [])

    assert service.refresh_stale_embeddings() == 1
    assert service.refresh_stale_embeddings() == 0      # nothing left to do the second time
    with search_database.get_connection() as conn:
        assert conn.execute("SELECT embedding_model FROM products").fetchone()["embedding_model"] == embedding_service.fingerprint
    found = service.search(SearchRequest(query="industrial padlock", company_id="alpha"))
    assert found.results and found.results[0].product_name == "Industrial safety padlock"
    assert any("PGVector" in reason for reason in found.results[0].matched_fields or [])


def _padlocks(extra):
    rows = [{"doc_id": f"lock-{n}", "company_id": "alpha", "vendor": "Vendor", "sku": f"PL-{n}0{n}",
             "catalog_number": f"PL-{n}0{n}", "product_name": f"Laminated steel padlock {n}",
             "description": "A padlock. Lock, padlock, security lock for gates.", "url": f"https://vendor.example/lock-{n}"}
            for n in range(1, 13)]
    return rows + extra


def test_a_catalog_number_inside_a_question_comes_first(search_database):
    service = SearchService()
    service.ingest_products(_padlocks([
        {"doc_id": "named", "company_id": "alpha", "vendor": "Vendor", "sku": "1630MDRED", "catalog_number": "1630MDRED",
         "product_name": "Model No. 1630MDRED", "url": "https://vendor.example/1630MDRED"}]), is_pg_ready=True)
    found = service.search(SearchRequest(query="מנעול 1630MDRED", company_id="alpha", limit=5))
    assert found.results[0].catalog_number == "1630MDRED"
    assert len(found.results) == 5          # the rest of the answer is still there


def test_the_model_number_decides_between_siblings(search_database):
    service = SearchService()
    # The siblings say it in the question's words; only the name tells 7 from 6 and 8.
    rows = [{"doc_id": f"quatix-{n}", "company_id": "alpha", "vendor": "Vendor", "doc_type": "page",
             "product_name": f"quatix {n} manual - sensors",
             "description": "Pairing wireless sensors with the watch: pairing sensors step by step.",
             "url": f"https://vendor.example/quatix-{n}"} for n in (6, 8, 70, 970)]
    rows.append({"doc_id": "quatix-7", "company_id": "alpha", "vendor": "Vendor", "doc_type": "page",
                 "product_name": "quatix 7 manual - sensors", "description": "Connecting an ANT+ accessory.",
                 "url": "https://vendor.example/quatix-7"})
    service.ingest_products(rows, is_pg_ready=True)
    found = service.search(SearchRequest(query="pairing sensors quatix 7", company_id="alpha", limit=3))
    assert found.results[0].url == "https://vendor.example/quatix-7"


def test_a_name_spelled_in_hebrew_finds_the_latin_name(search_database):
    service = SearchService()
    brands = ["Remington 870", "Benelli M4", "Beretta 1301", "Winchester SXP", "Mossberg 500"]
    rows = [{"doc_id": f"light-{n}", "company_id": "alpha", "vendor": "Vendor", "sku": f"SFL-{n}", "catalog_number": f"SFL-{n}",
             "product_name": f"SFL-{n}: Shotgun Forend Light for {brand}",
             "description": "Weapon light that replaces the shotgun forend.", "url": f"https://vendor.example/sfl-{n}"}
            for n, brand in enumerate(brands, 1)]
    service.ingest_products(rows, is_pg_ready=True)
    found = service.search(SearchRequest(query="פנס לרובה מוסברג", company_id="alpha", limit=5))
    assert found.results[0].product_name.endswith("Mossberg 500")


def test_a_hebrew_word_with_a_prefix_glued_on_is_found(search_database):
    service = SearchService()
    rows = [{"doc_id": f"page-{n}", "company_id": "alpha", "vendor": "Vendor", "doc_type": "page",
             "product_name": f"עמוד {n}", "description": "מידע כללי על השירות והחשבון.", "url": f"https://vendor.example/{n}"}
            for n in range(1, 30)]
    rows.append({"doc_id": "streamer", "company_id": "alpha", "vendor": "Vendor", "doc_type": "page",
                 "product_name": "חיבור", "description": "כך מחברים את השלט לסטרימר בפעם הראשונה.",
                 "url": "https://vendor.example/streamer"})
    service.ingest_products(rows, is_pg_ready=True)
    found = service.search(SearchRequest(query="סטרימר", company_id="alpha", limit=3))
    assert found.results and found.results[0].url == "https://vendor.example/streamer"


def test_the_database_cancels_a_statement_that_runs_past_the_budget(search_database):
    from psycopg.errors import QueryCanceled
    from backend.core.deadline import deadline_scope
    from backend.services.search_service import _limit_statements

    with search_database.get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        with deadline_scope(1.0):
            _limit_statements(cur)
        start = time.monotonic()
        with pytest.raises(QueryCanceled):
            cur.execute("SELECT pg_sleep(10)")
    assert time.monotonic() - start < 3.0
    # The limit belongs to that transaction: the pooled connection is not left with it.
    with search_database.get_connection() as conn:
        assert conn.execute("SHOW statement_timeout").fetchone()["statement_timeout"] == "0"


def test_a_search_inside_a_budget_still_answers(search_database):
    from backend.core.deadline import deadline_scope

    service = SearchService()
    service.ingest_products([{"doc_id": "one", "company_id": "alpha", "vendor": "Vendor", "doc_type": "page",
                              "product_name": "Pairing sensors", "description": "Pairing wireless sensors with the watch.",
                              "url": "https://vendor.example/pairing"}], is_pg_ready=True)
    with deadline_scope(10.0):
        found = service.search(SearchRequest(query="pairing sensors", company_id="alpha", limit=3))
    assert found.results and found.results[0].url == "https://vendor.example/pairing"


def test_the_online_model_is_not_asked_when_little_time_is_left(search_database, monkeypatch):
    from backend.services import search_service as module

    asked = []
    monkeypatch.setattr(settings, "GEMINI_QUERY_FALLBACK", True)
    monkeypatch.setattr(module, "_gemini_understand", lambda query: asked.append(query))
    service = SearchService()
    question = "שאלה שאין לה תשובה בשום מקום"

    monkeypatch.setattr(settings, "SEARCH_DEADLINE_SECONDS", module.ONLINE_STEP_SECONDS / 2)
    service.search(SearchRequest(query=question, company_id="alpha", limit=3))
    assert asked == []

    # The same question with time to spare is asked, so the skip above was the budget's doing.
    monkeypatch.setattr(settings, "SEARCH_DEADLINE_SECONDS", 30.0)
    service.search(SearchRequest(query=question, company_id="alpha", limit=3))
    assert asked == [question]
