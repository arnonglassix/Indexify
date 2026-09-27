import json
import logging
import os
from typing import Any, Dict, Iterable, List


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def write_jsonl(path: str, rows: Iterable[Dict[str, Any]]) -> None:
    with open(path, "a", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_jsonl_fresh(path: str, rows: Iterable[Dict[str, Any]]) -> None:
    """Write rows to a JSONL file, truncating any existing content."""
    with open(path, "w", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


def log_event(run_id: str, event: str, **fields: Any) -> None:
    """Structured JSON log event used by both the crawler engine and CLI."""
    payload = {"run_id": run_id, "event": event, **fields}
    logging.info("%s", json.dumps(payload, ensure_ascii=False, sort_keys=True))


def load_jsonl(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as file:
        for i, line in enumerate(file, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at line {i} in {path}: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"JSONL line {i} in {path} is not an object.")
            rows.append(value)
    return rows


def read_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as file:
        value = json.load(file)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object at {path}")
    return value


def write_json(path: str, value: Dict[str, Any]) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)


def load_sync_state(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"fingerprint_to_id": {}, "fingerprint_to_checksum": {}}
    value = read_json(path)
    if "fingerprint_to_id" not in value or not isinstance(value["fingerprint_to_id"], dict):
        value["fingerprint_to_id"] = {}
    if "fingerprint_to_checksum" not in value or not isinstance(value["fingerprint_to_checksum"], dict):
        value["fingerprint_to_checksum"] = {}
    return value


def save_sync_state(path: str, state: Dict[str, Any]) -> None:
    write_json(path, state)


def load_checkpoint(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    return read_json(path)


def save_checkpoint(path: str, checkpoint: Dict[str, Any], *, durable: bool = True) -> None:
    """Atomically replaces `path`. `durable` also flushes it to disk first, for state a
    crawl resumes from; a cache that is rebuilt when unreadable skips that per-file
    fsync, which cost the most on a mounted Windows volume."""
    import tempfile

    parent = os.path.dirname(path) or "."
    os.makedirs(parent, exist_ok=True)
    temporary = ""
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=parent, delete=False) as handle:
            temporary = handle.name
            json.dump(checkpoint, handle, ensure_ascii=False, indent=2 if durable else None)
            if durable:
                handle.flush()
                os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.remove(temporary)


def remove_checkpoint(path: str) -> None:
    if os.path.exists(path):
        os.remove(path)
