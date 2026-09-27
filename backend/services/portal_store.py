"""Durable portal metadata. One connection per worker thread; never shared between them."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading
from ..core.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
 digest TEXT PRIMARY KEY, company_id TEXT NOT NULL, user_id TEXT NOT NULL,
 csrf TEXT NOT NULL, expires REAL NOT NULL, credential_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(company_id,user_id);
CREATE TABLE IF NOT EXISTS search_events (
 id INTEGER PRIMARY KEY, company_id TEXT NOT NULL, at REAL NOT NULL,
 query TEXT NOT NULL, count INTEGER NOT NULL, latency REAL NOT NULL, failed INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS searches_tenant ON search_events(company_id,at);
CREATE TABLE IF NOT EXISTS quality_cases (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL, query TEXT NOT NULL,
 expected TEXT NOT NULL, created REAL NOT NULL, UNIQUE(company_id,query,expected)
);
CREATE TABLE IF NOT EXISTS quality_runs (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL, at REAL NOT NULL, report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL, domain TEXT NOT NULL,
 at REAL NOT NULL, actor TEXT NOT NULL, before_json TEXT NOT NULL,
 after_json TEXT, state TEXT NOT NULL, restored_from TEXT
);
CREATE INDEX IF NOT EXISTS revisions_tenant ON revisions(company_id,at);
"""

_local = threading.local()
_schema_lock = threading.Lock()
_schema_ready: set = set()


def database_path() -> Path:
    return settings.STATE_ROOT / 'portal_operations.sqlite3'


def _prepare(db: sqlite3.Connection, key: str) -> None:
    """Journal mode is a durable property of the file and the schema is idempotent,
    so both are applied once per database rather than on every connection."""
    with _schema_lock:
        if key in _schema_ready:
            return
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(SCHEMA)
        _add_missing_columns(db)
        _schema_ready.add(key)


# Columns added after a table was first created. SQLite has no ADD COLUMN IF NOT EXISTS,
# so each is added only when the table lacks it; existing rows take the default.
COLUMN_MIGRATIONS = (
    ('quality_cases', 'answer', "TEXT NOT NULL DEFAULT ''"),     # key facts an answer must contain
    ('quality_cases', 'origin', "TEXT NOT NULL DEFAULT 'manual'"),  # manual, suggested, imported, titles
)


def _add_missing_columns(db: sqlite3.Connection) -> None:
    for table, column, definition in COLUMN_MIGRATIONS:
        present = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
        if column not in present:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
    db.commit()


@contextmanager
def connection():
    """Reuses this thread's connection. Opening a SQLite connection and replaying the
    schema on every call showed up on every authenticated request, since session
    lookup goes through here."""
    path = database_path()
    key = str(path)
    db = getattr(_local, 'db', None)
    if db is None or getattr(_local, 'key', None) != key:
        # The path changes when STATE_ROOT is repointed (isolated test storage).
        if db is not None:
            db.close()
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=15)
        db.row_factory = sqlite3.Row
        _prepare(db, key)
        _local.db, _local.key = db, key
    with db:
        yield db

def export_tenant(company_id):
    """Portable company metadata; browser sessions are intentionally excluded."""
    with connection() as db:
        db.execute('BEGIN')
        return {table: [dict(row) for row in db.execute(f'SELECT * FROM {table} WHERE company_id=?', (company_id,))]
                for table in ('search_events', 'quality_cases', 'quality_runs', 'revisions')}
