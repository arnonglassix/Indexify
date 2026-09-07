"""Append-only administrative audit records; request bodies and keys are excluded."""

import json
import logging
import threading
import time
from collections import deque

from .config import settings

_lock = threading.Lock()
logger = logging.getLogger("holycow.audit")


def record_request(request, status_code: int) -> None:
    path = request.url.path
    if not (path.startswith("/v1/admin/") or request.method in {"POST", "PUT", "PATCH", "DELETE"}):
        return
    if path.startswith(("/mcp", "/api/v1/mcp")):
        return
    principal = getattr(request.state, "principal", None)
    record = {"at": int(time.time()), "method": request.method, "path": path[:512],
              "status": status_code, "role": getattr(principal, "role", "anonymous"),
              "company_id": getattr(request.state, "company_id", "")}
    try:
        with _lock:
            settings.STATE_ROOT.mkdir(parents=True, exist_ok=True)
            with (settings.STATE_ROOT / "security_audit.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=True) + "\n")
    except OSError:
        logger.error("Administrative audit could not be persisted")


def recent_records(company_id: str = "", limit: int = 100):
    path = settings.STATE_ROOT / "security_audit.jsonl"
    if not path.exists():
        return []
    records = deque(maxlen=limit)
    with _lock, path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not company_id or record.get("company_id") == company_id:
                records.append(record)
    return list(reversed(records))
