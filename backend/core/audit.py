"""Append-only administrative audit records; request bodies and keys are excluded."""

import json
import logging
import os
import threading
import time
from collections import deque

from .config import settings

_lock = threading.Lock()
logger = logging.getLogger("holycow.audit")

# Size of the first window read back from the end of the log; it quadruples until
# enough matching records are found or the whole file has been covered.
_TAIL_CHUNK = 64 * 1024


def build_record(request, status_code: int):
    """The record for this request, or None when it is not auditable. Cheap and
    free of I/O, so the caller can decide without touching the disk."""
    path = request.url.path
    if not (path.startswith("/v1/admin/") or request.method in {"POST", "PUT", "PATCH", "DELETE"}):
        return None
    if path.startswith(("/mcp", "/api/v1/mcp")):
        return None
    principal = getattr(request.state, "principal", None)
    return {"at": int(time.time()), "method": request.method, "path": path[:512],
            "status": status_code, "role": getattr(principal, "role", "anonymous"),
            "company_id": getattr(request.state, "company_id", ""),
            "user_id": getattr(principal, 'user_id', '')}


def write_record(record) -> None:
    """Appends one record. Blocking, and therefore never called on the event loop."""
    try:
        with _lock:
            settings.STATE_ROOT.mkdir(parents=True, exist_ok=True)
            with (settings.STATE_ROOT / "security_audit.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=True) + "\n")
    except OSError:
        logger.error("Administrative audit could not be persisted")


def record_request(request, status_code: int) -> None:
    record = build_record(request, status_code)
    if record is not None:
        write_record(record)


def _matches_in(chunk: bytes, company_id: str, limit: int):
    records = deque(maxlen=limit)
    for line in chunk.decode("utf-8", errors="replace").splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not company_id or record.get("company_id") == company_id:
            records.append(record)
    return records


def recent_records(company_id: str = "", limit: int = 100):
    """Reads back from the end of the log, widening the window until it holds enough
    matching records, so answering does not depend on the size of the whole history.
    A company filter can be sparse, so the widening is driven by matches found."""
    path = settings.STATE_ROOT / "security_audit.jsonl"
    if not path.exists():
        return []
    try:
        with _lock, path.open("rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            span = 0
            while True:
                span = min(size, max(_TAIL_CHUNK, span * 4))
                stream.seek(size - span)
                chunk = stream.read(span)
                if span < size:
                    # The window almost certainly starts mid-line; drop that fragment.
                    newline = chunk.find(b"\n")
                    chunk = b"" if newline == -1 else chunk[newline + 1:]
                records = _matches_in(chunk, company_id, limit)
                if len(records) >= limit or span >= size:
                    return list(reversed(records))
    except OSError:
        return []
