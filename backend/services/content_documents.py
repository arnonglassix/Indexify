"""Content pages prepared for search.

A crawled page is far longer than a product row. Embedding a whole page produces an
averaged vector that matches everything weakly and nothing well, so each page is cut
into sections first. Markdown headings are the natural boundary: they are where the
author already separated one answer from the next, and on a help-centre page each
heading is usually a question a reader would ask.

The rows produced here go into the same table as products, distinguished by
`doc_type`, so a single search — and a single MCP tool — answers over both.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger("holycow.content_documents")

# Large enough to keep a section's reasoning together, small enough that a match
# points at a specific answer rather than a whole article.
MAX_CHUNK_CHARS = 1800
MIN_CHUNK_CHARS = 40

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def page_files(out_root: str | Path, company_id: Optional[str] = None) -> Iterable[Path]:
    """Mirrors catalog_storage.catalog_files, for pages instead of products."""
    from .catalog_storage import active_company_dir

    root = Path(out_root)
    if company_id:
        yield from active_company_dir(root, company_id).glob("*/pages.jsonl")
        return
    companies = {p.name for p in (root / "companies").glob("*") if p.is_dir()}
    companies.update(p.stem for p in (root / "_active").glob("*.json"))
    for cid in sorted(companies):
        yield from page_files(root, cid)


def split_sections(markdown: str) -> List[Tuple[str, str]]:
    """Splits Markdown into (heading, body) sections in document order. Text before
    the first heading becomes a section with no heading."""
    sections: List[Tuple[str, str]] = []
    heading = ""
    buffer: List[str] = []
    for line in markdown.splitlines():
        match = _HEADING_RE.match(line.strip())
        if match:
            if buffer:
                sections.append((heading, "\n".join(buffer).strip()))
                buffer = []
            heading = match.group(2).strip()
            continue
        buffer.append(line)
    if buffer:
        sections.append((heading, "\n".join(buffer).strip()))
    return [(head, body) for head, body in sections if body or head]


def _split_long(body: str) -> List[str]:
    """A section longer than the budget is split on blank lines, never mid-table."""
    if len(body) <= MAX_CHUNK_CHARS:
        return [body]
    parts: List[str] = []
    current: List[str] = []
    size = 0
    for block in body.split("\n\n"):
        if size and size + len(block) > MAX_CHUNK_CHARS:
            parts.append("\n\n".join(current).strip())
            current, size = [], 0
        current.append(block)
        size += len(block) + 2
    if current:
        parts.append("\n\n".join(current).strip())
    return [part for part in parts if part]


CAPTION_MAX_CHARS = 300


def _is_table_line(line: str) -> bool:
    return line.lstrip().startswith("|")


def _caption(text: str) -> str:
    """The paragraph just before a table, which usually says what the table is."""
    paragraphs = [part.strip() for part in text.split("\n\n") if part.strip()]
    last = paragraphs[-1] if paragraphs else ""
    return last if len(last) <= CAPTION_MAX_CHARS else ""


def _table_pieces(rows: List[str]) -> List[str]:
    """A table as pieces within the chunk budget, each repeating the header lines."""
    header, body = rows[:2], rows[2:]
    header_size = sum(len(line) + 1 for line in header)
    pieces: List[str] = []
    current: List[str] = []
    size = header_size
    for row in body:
        if current and size + len(row) + 1 > MAX_CHUNK_CHARS:
            pieces.append("\n".join(header + current))
            current, size = [], header_size
        current.append(row)
        size += len(row) + 1
    pieces.append("\n".join(header + current))
    return pieces


def _section_parts(body: str) -> List[str]:
    """A section's text split as before, except that each Markdown table becomes a part
    of its own, introduced by its caption. Buried in a long passage a table embeds as
    noise; on its own, next to what it measures, it is what a question about its
    numbers matches (a manual's VO2 max tables, for instance)."""
    segments: List[Tuple[bool, List[str]]] = []
    for line in body.splitlines():
        table = _is_table_line(line)
        if segments and (segments[-1][0] == table or not line.strip()):
            segments[-1][1].append(line)
        else:
            segments.append((table, [line]))

    parts: List[str] = []
    text: List[str] = []
    for table, lines in segments:
        rows = [line.strip() for line in lines if _is_table_line(line)]
        if table and len(rows) >= 3:
            before = "\n".join(text).strip()
            if before:
                parts.extend(_split_long(before))
            caption = _caption(before)
            text = []
            for piece in _table_pieces(rows):
                parts.append(f"{caption}\n\n{piece}" if caption else piece)
        else:
            text.extend(lines)
    rest = "\n".join(text).strip()
    if rest:
        parts.extend(_split_long(rest))
    return parts


def page_chunks(page: Dict[str, Any]) -> List[Dict[str, str]]:
    """One entry per retrievable piece of the page, each carrying enough context to
    be quoted on its own."""
    markdown = str(page.get("markdown") or "").strip()
    if not markdown:
        return []
    chunks: List[Dict[str, str]] = []
    for heading, body in split_sections(markdown):
        for part in _section_parts(body) if body else [""]:
            text = part.strip()
            if heading and text:
                text = f"{heading}\n\n{text}"
            elif heading:
                text = heading
            if len(text) < MIN_CHUNK_CHARS and chunks:
                # Too small to stand alone; fold it into the previous piece.
                chunks[-1]["text"] = f"{chunks[-1]['text']}\n\n{text}".strip()
                continue
            if text:
                chunks.append({"heading": heading, "text": text})
    # A short leading chunk has nothing behind it to fold into, so it folds forward.
    # Left alone it embeds as noise and can match queries it has no answer for.
    while len(chunks) > 1 and len(chunks[0]["text"]) < MIN_CHUNK_CHARS:
        merged = f"{chunks[0]['text']}\n\n{chunks[1]['text']}".strip()
        chunks[1] = {"heading": chunks[0]["heading"] or chunks[1]["heading"], "text": merged}
        chunks.pop(0)
    return chunks


def rows_for_page(page: Dict[str, Any], *, company_id: str, vendor: str) -> List[Dict[str, Any]]:
    url = str(page.get("url") or "").strip()
    title = str(page.get("title") or "").strip()
    if not url:
        return []
    rows: List[Dict[str, Any]] = []
    for position, chunk in enumerate(page_chunks(page)):
        rows.append({
            # Suffixed so several chunks of one page coexist under the table's
            # unique doc_id, and a re-crawl overwrites them in place.
            "doc_id": f"{url}#chunk-{position}",
            "company_id": company_id,
            "vendor": vendor,
            "doc_type": "page",
            "product_name": title or url,
            "description": chunk["text"],
            "url": url,
            'citations': page.get('citations') or [],
            "raw_data": {
                "heading": chunk["heading"],
                "markdown": chunk["text"],
                "lang": page.get("lang") or "",
                "images": page.get("images") or [],
                "content_hash": page.get("content_hash") or "",
                "word_count": page.get("word_count") or 0,
                "chunk": position,
                'citations': page.get('citations') or [],
                'presentation_id': page.get('presentation_id'),
                'source_kind': page.get('source_kind'),
                'source': page.get('source'),
                'links': page.get('links') or [],
            },
        })
    return rows


def _section_key(row: Dict[str, Any]) -> Tuple[str, str]:
    if (row.get('raw_data') or {}).get('presentation_id'):
        return str(row.get('company_id') or ''), str(row['doc_id'])
    return str(row.get("company_id") or ""), " ".join(str(row.get("description") or "").split())


def drop_repeated_sections(rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Keeps one copy of each section text per company.

    A site's menu or footer lands in every page it crawls, and one page is often
    reachable under several addresses (garmin.co.il serves its home page under six
    menu URLs). Stored as they are, those copies fill the top results with the same
    text. The copy on the shortest address is kept -- usually the canonical page --
    and the rest are dropped, keeping the original order of what remains."""
    keepers: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in rows:
        key = _section_key(row)
        if not key[1]:
            continue
        current = keepers.get(key)
        url = str(row.get("url") or "")
        current_url = str((current or {}).get("url") or "")
        if current is None or (len(url), url) < (len(current_url), current_url):
            keepers[key] = row
    kept = {id(row) for row in keepers.values()}
    result = [row for row in rows if id(row) in kept or not _section_key(row)[1]]
    return result, len(rows) - len(result)


def collect_page_rows(out_root: str | Path, company_id: Optional[str] = None, *,
                      dedupe: bool = True,
                      extra_files: Optional[Iterable[Tuple[str, Path]]] = None,
                      curate: Optional[Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]] = None,
                      ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Every content page under `out_root`, as search rows. Errors are returned
    rather than raised so one damaged file cannot block a catalog ingest.
    Repeated section text is dropped unless `dedupe` is False, for a caller that
    reports how much was dropped (see drop_repeated_sections)."""
    rows: List[Dict[str, Any]] = []
    errors: List[str] = []
    cid = str(company_id or "").strip().lower()
    sources = [(path.parent.name, path) for path in page_files(out_root, cid or None)]
    # (index name, pages.jsonl) kept elsewhere -- uploaded files -- under their index's name.
    sources.extend((str(vendor), Path(path)) for vendor, path in (extra_files or []))
    for vendor, path in sources:
        if vendor.startswith("_"):
            continue
        inferred = cid or _company_from_path(path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        page = json.loads(line)
                        if not isinstance(page, dict):
                            raise ValueError("Page must be an object")
                    except ValueError as exc:
                        errors.append(f"{vendor}/pages.jsonl:{number}: {exc}")
                        continue
                    if curate is not None:
                        # The operator's removals and edits (curation_service).
                        page = curate(page)
                        if page is None:
                            continue
                    rows.extend(rows_for_page(page, company_id=inferred, vendor=vendor))
        except OSError as exc:
            logger.error("Failed reading %s: %s", path, exc)
            errors.append(f"{vendor}/pages.jsonl: {exc}")
    if cid:
        from .presentation_service import pages as presentation_pages
        for vendor, page in presentation_pages(cid, out_root):
            if curate is None or curate(page) is not None:
                rows.extend(rows_for_page(page, company_id=cid, vendor=vendor))
    if dedupe:
        rows, dropped = drop_repeated_sections(rows)
        if dropped:
            logger.info("Dropped %d repeated page sections", dropped)
    return rows, errors


def _company_from_path(path: Path) -> str:
    parts = [part.lower() for part in path.parts]
    if "companies" in parts:
        index = parts.index("companies")
        if index + 1 < len(parts):
            return parts[index + 1]
    return ""
