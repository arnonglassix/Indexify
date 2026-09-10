"""PostgreSQL + PGVector Database Manager for HOLYCOW INDEX."""

import logging
import time
import threading
from contextlib import contextmanager
from typing import Any, Dict, List, Optional
import psycopg
from psycopg.rows import dict_row
from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

from .config import settings

logger = logging.getLogger("holycow.database")


SCHEMA_SQL = f"""
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS companies (
    company_id VARCHAR(100) PRIMARY KEY,
    company_name VARCHAR(255) NOT NULL,
    vendors TEXT[] DEFAULT '{{}}',
    admin_keys TEXT[] DEFAULT '{{}}',
    api_keys TEXT[] DEFAULT '{{}}',
    ip_allowlist_enabled BOOLEAN DEFAULT FALSE,
    ip_allowlist TEXT[] DEFAULT '{{}}',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS products (
    id BIGSERIAL PRIMARY KEY,
    doc_id VARCHAR(512) UNIQUE NOT NULL,
    company_id VARCHAR(100) DEFAULT '',
    vendor VARCHAR(100) NOT NULL,
    sku VARCHAR(100),
    mpn VARCHAR(100),
    gtin VARCHAR(32),
    catalog_number VARCHAR(120),
    product_name TEXT NOT NULL,
    category VARCHAR(255),
    price NUMERIC,
    price_currency VARCHAR(12),
    availability VARCHAR(120),
    url TEXT,
    image_url TEXT,
    description TEXT,
    specs JSONB DEFAULT '{{}}'::jsonb,
    standards TEXT[] DEFAULT '{{}}',
    pdf_urls TEXT[] DEFAULT '{{}}',
    embedding vector({settings.VECTOR_DIM}),
    embedding_model TEXT NOT NULL DEFAULT '',
    tsv_content tsvector GENERATED ALWAYS AS (
        to_tsvector('english', 
            coalesce(product_name, '') || ' ' || 
            coalesce(description, '') || ' ' || 
            coalesce(sku, '') || ' ' ||
            coalesce(catalog_number, '') || ' ' ||
            coalesce(vendor, '')
        )
    ) STORED,
    raw_payload JSONB DEFAULT '{{}}'::jsonb,
    raw_data JSONB DEFAULT '{{}}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_products_embedding_hnsw 
ON products USING hnsw (embedding vector_cosine_ops)
WITH (m = {settings.HNSW_M}, ef_construction = {settings.HNSW_EF});

CREATE INDEX IF NOT EXISTS idx_products_tsv 
ON products USING gin (tsv_content);

CREATE INDEX IF NOT EXISTS idx_products_vendor ON products (vendor);
CREATE INDEX IF NOT EXISTS idx_products_sku ON products (sku);
CREATE INDEX IF NOT EXISTS idx_products_catalog_number ON products (catalog_number);
CREATE INDEX IF NOT EXISTS idx_products_company ON products (company_id);
"""

COLUMN_MIGRATIONS_SQL = """
ALTER TABLE products ADD COLUMN IF NOT EXISTS catalog_number VARCHAR(120);
ALTER TABLE products ADD COLUMN IF NOT EXISTS company_id VARCHAR(100) DEFAULT '';
ALTER TABLE products ADD COLUMN IF NOT EXISTS gtin VARCHAR(32);
ALTER TABLE products ADD COLUMN IF NOT EXISTS price NUMERIC;
ALTER TABLE products ADD COLUMN IF NOT EXISTS price_currency VARCHAR(12);
ALTER TABLE products ADD COLUMN IF NOT EXISTS availability VARCHAR(120);
ALTER TABLE products ADD COLUMN IF NOT EXISTS raw_data JSONB DEFAULT '{}'::jsonb;
ALTER TABLE products ADD COLUMN IF NOT EXISTS embedding_model TEXT NOT NULL DEFAULT '';
ALTER TABLE products ALTER COLUMN doc_id TYPE VARCHAR(512);
-- Content pages live beside products so one search, and one MCP tool, answers over
-- both. Existing rows default to 'product', so no backfill is needed.
ALTER TABLE products ADD COLUMN IF NOT EXISTS doc_type VARCHAR(16) NOT NULL DEFAULT 'product';
CREATE INDEX IF NOT EXISTS idx_products_catalog_number ON products (catalog_number);
CREATE INDEX IF NOT EXISTS idx_products_company ON products (company_id);
CREATE INDEX IF NOT EXISTS idx_products_doc_type ON products (company_id, doc_type);
"""


class DatabaseManager:
    def __init__(self) -> None:
        self._connected = False
        self._pool = None
        self._pool_uri = None
        self._lock = threading.RLock()
        self._retry_at = 0.0

    def connect(self) -> bool:
        if time.monotonic() < self._retry_at:
            return False
        try:
            with psycopg.connect(settings.POSTGRES_URI, autocommit=True, connect_timeout=5) as conn:
                with conn.cursor() as cur:
                    cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                register_vector(conn)
                with conn.cursor() as cur:
                    cur.execute("SELECT version();")
                    ver = cur.fetchone()
                    logger.info("Connected to PostgreSQL: %s", ver)
                    cur.execute(SCHEMA_SQL)
                    cur.execute(COLUMN_MIGRATIONS_SQL)
                    logger.info("HOLYCOW INDEX PGVector schema and HNSW indexes verified.")
            self._connected = True
            return True
        except Exception as exc:
            logger.info("PostgreSQL connection not reachable (%s). Using in-memory & file fallback.", exc)
            self._connected = False
            self._retry_at = time.monotonic() + 5.0
            return False

    def wait_for_connection(self, attempts: int = 0, delay: float = 0.0) -> bool:
        """Retry until PGVector is up (Docker Compose health lag, cold start)."""
        attempts = attempts or settings.DB_CONNECT_ATTEMPTS
        delay = delay or settings.DB_CONNECT_DELAY
        for attempt in range(1, max(1, attempts) + 1):
            if self.connect():
                return True
            if attempt < attempts:
                logger.info("Waiting for PostgreSQL (%s/%s)...", attempt, attempts)
                time.sleep(delay)
        return False

    def is_connected(self) -> bool:
        return self._connected

    @contextmanager
    def get_connection(self):
        with self._lock:
            if self._pool is None or self._pool_uri != settings.POSTGRES_URI:
                if self._pool is not None:
                    self._pool.close()
                self._pool = ConnectionPool(
                    settings.POSTGRES_URI, min_size=0, max_size=settings.DB_POOL_SIZE,
                    timeout=settings.DB_POOL_TIMEOUT, max_waiting=32, open=True,
                    kwargs={"autocommit": True, "row_factory": dict_row, "connect_timeout": 3},
                    configure=register_vector, check=ConnectionPool.check_connection,
                )
                self._pool_uri = settings.POSTGRES_URI
            pool = self._pool
        try:
            with pool.connection() as conn:
                yield conn
        except psycopg.OperationalError:
            self._connected = False
            self._retry_at = time.monotonic() + 5.0
            raise

    def close(self) -> None:
        self._connected = False
        with self._lock:
            if self._pool is not None:
                self._pool.close()
                self._pool = None


db_manager = DatabaseManager()
