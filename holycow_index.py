#!/usr/bin/env python
"""HOLYCOW INDEX 2.0 - Master Unified CLI for Vector Search, Ingestion, Crawling & Server."""

import argparse
import json
import os
import sys
import time

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def main():
    parser = argparse.ArgumentParser(
        prog="holycow-index",
        description="🐮 HOLYCOW INDEX 2.0 - Enterprise Product Intelligence, Vector Search, AI Crawling & MCP Platform",
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # 1. Serve command
    serve_parser = subparsers.add_parser("serve", help="Start the unified FastAPI backend & Glassix MCP service")
    serve_parser.add_argument("--host", default="0.0.0.0", help="Host address to bind (default: 0.0.0.0)")
    serve_parser.add_argument("--port", type=int, default=8777, help="Port to bind (default: 8777)")
    serve_parser.add_argument("--reload", action="store_true", help="Enable auto-reload on code change")

    # 2. Ingest command
    ingest_parser = subparsers.add_parser("ingest", help="Ingest catalog files into PGVector & build fast in-memory index")
    ingest_parser.add_argument("--out-root", default="out_catalogs", help="Root directory containing scraped catalogs")

    # 3. Search command
    search_parser = subparsers.add_parser("search", help="Execute hybrid dense vector + full-text search from CLI")
    search_parser.add_argument("query", help="Search query or part requirement text")
    search_parser.add_argument("--vendors", help="Comma-separated vendor filter (e.g. roborock,brady)")
    search_parser.add_argument("--limit", type=int, default=5, help="Maximum number of results to return")

    # 4. Crawl command
    crawl_parser = subparsers.add_parser("crawl", help="Trigger autonomous catalog crawling with AI self-healing")
    crawl_parser.add_argument("--vendors", default="all", help="Vendor name or 'all'")
    crawl_parser.add_argument("--max-pages", type=int, default=30, help="Max pages to crawl per vendor")
    crawl_parser.add_argument("--playwright", action="store_true", help="Force dynamic Playwright JS rendering")

    # 5. Status command
    subparsers.add_parser("status", help="Inspect system health, PGVector status, index size, and AI config")

    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn
        from backend.core.config import settings
        print(f"🐮 Starting HOLYCOW INDEX 2.0 Backend on http://{args.host}:{args.port}")
        print(f"   Admin Portal: http://{args.host}:{args.port}/portal/")
        print(f"   Glassix MCP:  http://{args.host}:{args.port}/mcp")
        print(f"   Interactive Docs: http://{args.host}:{args.port}/docs")
        uvicorn.run("backend.app:app", host=args.host, port=args.port, reload=args.reload)

    elif args.command == "ingest":
        from backend.services.search_service import search_service
        print(f"🐮 Ingesting catalogs from '{args.out_root}'...")
        start_t = time.time()
        res = search_service.ingest_from_out(args.out_root)
        duration = time.time() - start_t
        print(f"✅ Ingestion complete in {duration:.2f}s:")
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.command == "search":
        from backend.schemas.search import SearchRequest
        from backend.services.search_service import search_service
        vendors = [v.strip() for v in args.vendors.split(",")] if args.vendors else None
        req = SearchRequest(query=args.query, vendors=vendors, limit=args.limit)
        start_t = time.time()
        res = search_service.search(req)
        latency_ms = (time.time() - start_t) * 1000.0

        print(f"\n🔎 Results for '{args.query}' ({len(res.results)} items, {latency_ms:.2f}ms):")
        print("=" * 70)
        for i, item in enumerate(res.results, 1):
            matched = ", ".join(item.matched_fields) if item.matched_fields else "Semantic"
            print(f"{i}. [{item.vendor.upper()}] {item.product_name}")
            print(f"   SKU: {item.sku or 'N/A'} | MPN: {item.mpn or 'N/A'} | Score: {item.score}% ({matched})")
            if item.url:
                print(f"   URL: {item.url}")
            if item.snippet:
                print(f"   Snippet: {item.snippet}")
            print("-" * 70)

    elif args.command == "crawl":
        from backend.services.crawler_service import crawler_service
        print(f"🕷️ Starting crawler run for vendors: {args.vendors} (max_pages={args.max_pages})...")
        res = crawler_service.start_run(
            mode="crawl-sync",
            vendors=args.vendors,
            max_pages=args.max_pages,
            force_playwright=args.playwright,
        )
        print(f"✅ Crawler launched: {res}")

    elif args.command == "status":
        from backend.core.config import settings
        from backend.core.database import db_manager
        from backend.services.search_service import search_service

        ai_cfg = settings.load_ai_config()
        pg_ok = db_manager.is_connected() or db_manager.connect()
        idx_size = search_service.local_index.total_products

        print("🐮 HOLYCOW INDEX 2.0 System Status:")
        print("=" * 50)
        print(f"  • PostgreSQL / PGVector: {'🟢 Connected' if pg_ok else '🟡 Offline (Using In-Memory Fallback)'}")
        print(f"  • In-Memory Index Size:  {idx_size} products cached")
        print(f"  • AI Model:              {ai_cfg.get('gemini_model', 'gemini-3.7-flash')}")
        print(f"  • AI API Key:            {'Configured (' + ai_cfg.get('gemini_api_key')[:6] + '...)' if ai_cfg.get('gemini_api_key') else 'Not configured'}")
        print(f"  • Auto-Healing Enabled:  {ai_cfg.get('auto_heal_enabled', True)}")
        print("=" * 50)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
