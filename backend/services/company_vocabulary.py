"""Per-company word lists built from the published catalog, kept until it changes.

Two lists are kept: the Latin words in catalog names, for Hebrew spellings of brand and
model names (transliteration.py), and the Hebrew words in the text index, for finding a
word with a prefix glued on ("לשעון", "והמברשת") without scanning every page.
"""

from __future__ import annotations

import bisect
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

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


# The prefixes Hebrew writes onto a word: "לשעון", "והמברשת", "שבפוררנר".
GLUED_PREFIXES = ("", "ה", "ו", "ב", "ל", "מ", "ש", "כ", "וה", "וב", "ול", "ומ", "וש",
                  "שה", "שב", "של", "מה", "לה", "בה", "כש")


class HebrewWords:
    """The Hebrew words a company's text index holds, with how many rows hold each."""

    def __init__(self, counts: Iterable[Tuple[str, int]], rows: int) -> None:
        pairs = sorted((str(word), int(count)) for word, count in counts if word)
        self.words: List[str] = [word for word, _ in pairs]
        self.rows_with: Dict[str, int] = dict(pairs)
        self.rows = max(int(rows or 0), 1)

    def glued(self, forms: Iterable[str], limit: int = 64) -> List[str]:
        """Every indexed word that is one of `forms` with a prefix glued on or an ending
        added: for "שעון", "לשעון", "השעונים", "בשעון". Most used first."""
        found = set()
        for form in forms:
            for prefix in GLUED_PREFIXES:
                start = prefix + form
                i = bisect.bisect_left(self.words, start)
                while i < len(self.words) and self.words[i].startswith(start):
                    found.add(self.words[i])
                    i += 1
        return sorted(found, key=lambda word: (-self.rows_with[word], word))[:limit]

    def share(self, words: Iterable[str]) -> float:
        """At most the share of rows that hold any of `words` (an upper bound: rows that
        hold several are counted for each)."""
        return min(1.0, sum(self.rows_with.get(word, 0) for word in words) / self.rows)
