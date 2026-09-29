"""Pool reuse and both search paths against an isolated PostgreSQL schema."""

import os
import uuid

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import pytest

from backend.core.config import settings
from backend.core.database import DatabaseManager
from backend.schemas.search import SearchRequest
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
        monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
        assert manager.connect()
        monkeypatch.setattr("backend.services.search_service.db_manager", manager)
        monkeypatch.setattr(settings, "GEMINI_QUERY_FALLBACK", False)
        yield manager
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
