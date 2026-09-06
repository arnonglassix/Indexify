#!/usr/bin/env python
"""HOLYCOW INDEX - Migration and Ingestion CLI for PostgreSQL + PGVector."""

import argparse
import os
import sys
import time

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.core.config import settings
from backend.core.database import db_manager
from backend.services.search_service import search_service


def main():
    parser = argparse.ArgumentParser(description="Migrate and ingest scraped catalogs into HOLYCOW INDEX (PGVector).")
    parser.add_argument("--out-root", default=str(settings.OUT_ROOT), help="Path to out_catalogs directory")
    parser.add_argument("--postgres-uri", default=settings.POSTGRES_URI, help="PostgreSQL connection URI")
    args = parser.parse_args()

    print("=" * 60)
    print("🐮 HOLYCOW INDEX - PGVector Ingestion & Vector Indexer")
    print("=" * 60)
    print(f"📁 Catalogs Root: {args.out_root}")
    print(f"🐘 PostgreSQL:    {args.postgres_uri}")
    print("=" * 60)

    # 1. Connect & initialize schema
    print("\n[1/3] Connecting to PostgreSQL and verifying PGVector extension & HNSW indexes...")
    if not db_manager.connect():
        print("❌ Warning: PostgreSQL is not reachable at the specified URI. Proceeding with file-level index validation.")
    else:
        print("✅ PostgreSQL + PGVector extension and HNSW indexes verified.")

    # 2. Ingest products and compute vectors
    print("\n[2/3] Reading scraped product catalogs and computing dense vector embeddings...")
    start_time = time.time()
    res = search_service.ingest_from_out(args.out_root)
    elapsed = round(time.time() - start_time, 2)

    # 3. Print report
    print("\n[3/3] Ingestion Summary:")
    print("-" * 60)
    print(f"Status:          {'SUCCESS' if res.get('ok') else 'FAILED'}")
    print(f"Engine:          {res.get('engine')}")
    print(f"Total Products:  {res.get('total_ingested', 0):,}")
    print(f"Elapsed Time:    {elapsed}s")
    print("-" * 60)
    for v in res.get("vendors", []):
        print(f"  • {v['vendor']:<20}: {v['count']:>5} products indexed with vectors")
    print("=" * 60)
    print("🎉 HOLYCOW INDEX PGVector ingestion completed!\n")


if __name__ == "__main__":
    main()
