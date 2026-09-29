"""Real PGVector publication checks, only against an explicitly supplied test DSN."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import uuid

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from pgvector.psycopg import register_vector
import pytest

from backend.core.config import settings
from backend.core.database import db_manager
from backend.services.catalog_storage import active_manifest, prepare_run, publication_pending
from backend.services.embedding_service import embedding_service
from backend.services.search_service import SearchService
import backend.services.search_service as search_module


@pytest.fixture
def publication_database(tmp_path, monkeypatch):
    dsn = os.environ.get("HOLYCOW_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("HOLYCOW_TEST_DATABASE_URL is required; never use application DATABASE_URL")
    schema = "test_publication_" + uuid.uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

    @contextmanager
    def connection():
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row, options=f"-c search_path={schema},public") as conn:
            register_vector(conn)
            yield conn

    try:
        with connection() as conn:
            conn.execute("""CREATE TABLE products (
                doc_id VARCHAR(512) PRIMARY KEY, company_id VARCHAR(100), vendor VARCHAR(100),
                product_name TEXT CHECK (product_name <> 'REJECT'), sku VARCHAR(100), mpn VARCHAR(100),
                gtin VARCHAR(32), catalog_number VARCHAR(120), price NUMERIC, price_currency VARCHAR(12),
                availability VARCHAR(120), url TEXT, image_url TEXT, description TEXT, specs JSONB,
                category VARCHAR(255), pdf_urls TEXT[], embedding vector(384), embedding_model TEXT,
                raw_data JSONB, doc_type VARCHAR(16) NOT NULL DEFAULT 'product', updated_at TIMESTAMPTZ)""")
        monkeypatch.setattr(db_manager, "get_connection", connection)
        monkeypatch.setattr(db_manager, "is_connected", lambda: True)
        monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
        monkeypatch.setattr(embedding_service, "embed_text", lambda text: [1.0] + [0.0] * 383)
        yield connection
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def catalog(root, cid, sku, name="Lock"):
    folder = Path(root) / "companies" / cid / "Vendor"
    folder.mkdir(parents=True, exist_ok=True)
    row = {"doc_id": sku, "sku": sku, "catalog_number": sku, "vendor": "Vendor",
           "company_id": cid, "product_name": name, "url": f"https://vendor.example/{sku}",
           "embedding": [1.0] + [0.0] * 383, "embedding_model": embedding_service.fingerprint}
    (folder / "products.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


def test_real_transaction_rollback_and_publication_recovery(publication_database, monkeypatch):
    connection = publication_database
    root = settings.OUT_ROOT
    catalog(root, "acme", "OLD-100")
    catalog(root, "other", "OTHER-200")
    service = SearchService()
    assert service.ingest_from_out(str(root), "acme")["ok"]
    assert service.ingest_from_out(str(root), "other")["ok"]

    rejected = prepare_run(root, "acme", ["Vendor"])
    catalog(rejected, "acme", "REJECT-300", "REJECT")
    result = service.publish_catalog("acme", str(rejected))
    assert not result["ok"] and result["ingested"] == 0
    with connection() as conn:
        assert {row["sku"] for row in conn.execute("SELECT sku FROM products").fetchall()} == {"OLD-100", "OTHER-200"}
    assert not publication_pending(root)

    stage = prepare_run(root, "acme", ["Vendor"])
    catalog(stage, "acme", "NEW-400")
    original = search_module.publish_run
    monkeypatch.setattr(search_module, "publish_run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("Injected manifest failure")))
    assert service.publish_catalog("acme", str(stage))["publication_pending"]
    assert {row["sku"] for row in service.local_index.products} == {"OLD-100", "OTHER-200"}
    restarted = SearchService()
    assert {row["sku"] for row in restarted.local_index.products} == {"OLD-100", "OTHER-200"}
    monkeypatch.setattr(search_module, "publish_run", original)
    assert restarted.recover_publications()[0]["ok"]
    assert active_manifest(root, "acme")["version"] == stage.name
    assert {row["sku"] for row in restarted.local_index.products} == {"NEW-400", "OTHER-200"}
    with connection() as conn:
        assert {row["sku"] for row in conn.execute("SELECT sku FROM products").fetchall()} == {"NEW-400", "OTHER-200"}
