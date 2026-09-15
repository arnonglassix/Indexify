"""Site menus and footers removed from a crawl's pages.

Readable extraction keeps whatever sits inside the page's main container, and many
sites render their navigation there (garmin.co.il's mega-menu came back with every
page, 44% of its sections). A block of text that appears on most pages of the same
crawl is the site talking about itself, not the page, so it is removed. PDF sections
are left alone: their running headers are removed when the PDF is read.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from typing import Any, Dict, List, Tuple

MIN_PAGES = 8
MIN_SHARE = 0.5
MIN_BLOCK_CHARS = 40


def _blocks(markdown: str) -> List[str]:
    return [block for block in markdown.split("\n\n")]


def _key(block: str) -> str:
    return " ".join(block.split())


def _protected(block: str) -> bool:
    """Headings and tables carry structure a page needs even when they repeat."""
    text = block.lstrip()
    return text.startswith("#") or text.startswith("|")


def _eligible(row: Dict[str, Any]) -> bool:
    return bool(row.get("markdown")) and row.get("source") != "pdf"


def strip_repeated_blocks(rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Rows with repeated blocks removed, and how many blocks went. A page that would be
    left empty is kept as it was: better a page with a menu than a page with nothing."""
    pages = [row for row in rows if _eligible(row)]
    if len(pages) < MIN_PAGES:
        return rows, 0
    counts: Counter = Counter()
    for row in pages:
        counts.update({_key(block) for block in _blocks(row["markdown"])
                       if len(_key(block)) >= MIN_BLOCK_CHARS and not _protected(block)})
    threshold = max(2, math.ceil(len(pages) * MIN_SHARE))
    repeated = {key for key, seen in counts.items() if seen >= threshold}
    if not repeated:
        return rows, 0

    removed = 0
    cleaned: List[Dict[str, Any]] = []
    for row in rows:
        if not _eligible(row):
            cleaned.append(row)
            continue
        blocks = _blocks(row["markdown"])
        kept = [block for block in blocks if _key(block) not in repeated or _protected(block)]
        markdown = "\n\n".join(kept).strip()
        if len(kept) == len(blocks) or not markdown:
            cleaned.append(row)
            continue
        removed += len(blocks) - len(kept)
        cleaned.append({
            **row,
            "markdown": markdown,
            "word_count": len(markdown.split()),
            "content_hash": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
        })
    return cleaned, removed
