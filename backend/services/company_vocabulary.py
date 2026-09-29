"""Per-company word lists built from the published catalog, kept until it changes:
the Latin words in catalog names, for Hebrew spellings of brand and model names
(transliteration.py).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

_lock = threading.Lock()
_cache: Dict[Tuple[str, str], tuple] = {}
# A list changes only when a company publishes: the version check notices that, and the
# age limit covers a database changed without a new manifest.
TTL_SEC = 600.0


def cached(kind: str, company_id: str, version: Optional[str], build: Callable[[], Any]) -> Any:
    """The `kind` list of a company, built again when its published version changes."""
    key = (kind, company_id)
    now = time.monotonic()
    with _lock:
        entry = _cache.get(key)
    if entry and entry[0] == version and now - entry[1] < TTL_SEC:
        return entry[2]
    value = build()
    with _lock:
        if len(_cache) > 256:
            _cache.clear()
        _cache[key] = (version, now, value)
    return value


def forget(company_id: Optional[str] = None) -> None:
    with _lock:
        for key in [k for k in _cache if company_id is None or k[1] == company_id]:
            del _cache[key]
