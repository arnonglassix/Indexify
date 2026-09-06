#!/usr/bin/env python
"""Run HOLYCOW INDEX locally with a real PostgreSQL + pgvector, without Docker.

Uses the `pgserver` package, which bundles a self-contained PostgreSQL 16 with
the pgvector extension (no system install, no admin, no Docker daemon). It
starts the embedded database, then launches the FastAPI backend pointed at it.

Prerequisites:
    pip install -r requirements.txt
    pip install -r requirements-local.txt   # adds pgserver

Usage:
    python scripts/run_local.py
    HOST=0.0.0.0 PORT=8777 python scripts/run_local.py

The database files persist under .localdb/pgdata (gitignored), so ingested
catalogs survive restarts. The backend auto-creates the schema/HNSW indexes on
first connect and, unless RETRIEVAL_DISABLE_AUTOMATION=true, promotes existing
catalogs from out_catalogs/ into the DB at startup.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    try:
        import pgserver
    except ImportError:
        print("pgserver is required for the no-Docker local DB. Install it with:", file=sys.stderr)
        print("    pip install -r requirements-local.txt", file=sys.stderr)
        return 2

    root = Path(__file__).resolve().parents[1]
    pgdata = Path(os.environ.get("LOCAL_PGDATA") or (root / ".localdb" / "pgdata"))
    pgdata.mkdir(parents=True, exist_ok=True)

    print(f"[run_local] starting embedded PostgreSQL at {pgdata} ...", flush=True)
    # Default cleanup_mode='stop' stops PostgreSQL when this process exits.
    srv = pgserver.get_server(str(pgdata))
    srv.psql("CREATE EXTENSION IF NOT EXISTS vector;")
    uri = srv.get_uri()
    print(f"[run_local] PostgreSQL ready: {uri}", flush=True)

    env = dict(os.environ)
    env["DATABASE_URL"] = uri
    env.setdefault("RETRIEVAL_REQUIRE_API_KEY", "true")

    host = os.environ.get("HOST", "127.0.0.1")
    port = os.environ.get("PORT", "8777")
    cmd = [sys.executable, "-m", "uvicorn", "backend.app:app", "--host", host, "--port", str(port)]
    print(f"[run_local] launching backend on http://{host}:{port} ...", flush=True)
    try:
        return subprocess.call(cmd, cwd=str(root), env=env)
    finally:
        print("[run_local] backend exited; stopping embedded PostgreSQL.", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
