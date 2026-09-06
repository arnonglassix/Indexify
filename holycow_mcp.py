#!/usr/bin/env python
"""HOLYCOW INDEX - Model Context Protocol (MCP) Server CLI for Glassix AI."""

import argparse
import json
import logging
import os
import sys

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.mcp.tools import MCP_TOOLS_DEFINITIONS, execute_mcp_tool
from backend.mcp.server import _process_single_mcp_request

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("holycow.mcp.cli")


def run_stdio():
    """Run MCP Server over standard input/output (stdio JSON-RPC 2.0)."""
    logger.info("🐮 Starting HOLYCOW INDEX MCP Server in stdio mode for AI Agents...")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            res = _process_single_mcp_request(req)
            sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception as exc:
            err_res = {
                "jsonrpc": "2.0",
                "error": {"code": -32603, "message": str(exc)},
                "id": None,
            }
            sys.stdout.write(json.dumps(err_res) + "\n")
            sys.stdout.flush()


def run_http(host: str = "0.0.0.0", port: int = 8777):
    """Run MCP Server as part of the HOLYCOW FastAPI backend."""
    import uvicorn
    logger.info("🐮 Starting HOLYCOW INDEX Backend & MCP Server on http://%s:%s/mcp", host, port)
    uvicorn.run("backend.app:app", host=host, port=port, reload=False)


def main():
    parser = argparse.ArgumentParser(description="🐮 HOLYCOW INDEX - MCP Server for Glassix AI Agents")
    parser.add_argument("--mode", choices=["http", "stdio"], default="http", help="Transport mode (http or stdio)")
    parser.add_argument("--host", default="0.0.0.0", help="HTTP host to bind")
    parser.add_argument("--port", type=int, default=8777, help="HTTP port to bind")
    args = parser.parse_args()

    if args.mode == "stdio":
        run_stdio()
    else:
        run_http(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
