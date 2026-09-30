"""PDF documents kept as content pages.

A content site often carries most of its answers in PDF manuals rather than in HTML --
Garmin's product manuals are PDFs on www8.garmin.com, linked from garmin.co.il. The
crawler downloaded them and stopped there, so none of that text reached search.

Each PDF becomes pages the rest of the pipeline already understands: one page per
chapter of the document's own outline (bookmarks), its sub-sections as Markdown
headings, and a URL that opens the PDF at that chapter (#page=N). A PDF without an
outline is kept in groups of a few pages.

Text comes from pypdf's default extraction mode. On Garmin's Hebrew manual it returns
Hebrew in reading order (135 of 135 probe words forward); the "layout" mode returned
every one of them reversed.

Tables need more than that text. The default mode glues neighbouring cells together
("מעולה9555 . 45452 . 5" for "מעולה | 95 | 55.4 | 54 | 52.5") and the layout mode
reverses Hebrew and numbers (".455" for 55.4, "29–20" for 20–29). Two things pypdf
gives are reliable, though: each text run in reading order with where it starts, and
each glyph group with its true extent on the page. Cells come from real gaps between
glyph groups, columns from alignment across rows, and the text of every cell from the
runs. A Hebrew table keeps right-to-left column order as a whole, so a row of numbers
is never flipped on its own. A table replaces the plain text only when its cells,
without spaces, are exactly the lines it replaces -- otherwise the plain text stays.
"""

from __future__ import annotations

import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple, Union

from .readable import ReadablePage

try:
    from pypdf import PdfReader
except Exception:  # pragma: no cover - pypdf is in requirements.txt
    PdfReader = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 500
PAGES_PER_GROUP = 3
_HEBREW_RE = re.compile(r"[֐-׿]")
_INVISIBLE_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\ufeff]")
_TOC_TITLES = ("תוכן עניינים", "table of contents", "contents")


def _clean(text: str) -> str:
    return re.sub(r"[ \t ]+", " ", _INVISIBLE_RE.sub("", str(text or ""))).strip()


def _outline(reader: Any) -> List[Tuple[int, str, int]]:
    """(depth, title, zero-based page) for every bookmark, in document order."""
    entries: List[Tuple[int, str, int]] = []

    def walk(items: Any, depth: int) -> None:
        for item in items or []:
            if isinstance(item, list):
                walk(item, depth + 1)
                continue
            try:
                title = _clean(getattr(item, "title", ""))
                page = int(reader.get_destination_page_number(item))
            except Exception:
                continue
            if title and page >= 0:
                entries.append((depth, title, page))

    try:
        walk(reader.outline, 0)
    except Exception:
        return []
    return entries


_DECIMAL_RE = re.compile(r"(?<=\d) \. (?=\d)")
_PUNCTUATION_RE = re.compile(r"^[,.:;!?]+$")


def _fix_numbers(line: str) -> str:
    """Decimals come out as "55 . 4"; the value is 55.4."""
    return _DECIMAL_RE.sub(".", line)


def _fix_hebrew_line(line: str) -> str:
    """Repairs what visual-order Hebrew PDFs do to a line: mirrored brackets ")bpm .("
    and a step number glued to its first word ("1גע נגיעה")."""
    if not _HEBREW_RE.search(line):
        return line
    close, open_ = line.find(")"), line.find("(")
    if close != -1 and (open_ == -1 or close < open_):
        line = line.translate(str.maketrans({"(": ")", ")": "("}))
    return re.sub(r"^(\d{1,2})(?=[א-ת])", r"\1. ", line)


def _page_lines(texts: List[str]) -> List[List[str]]:
    """Each page's lines, without running headers, footers and page numbers: a line
    that repeats on most pages is furniture, not content."""
    pages = [[_fix_hebrew_line(_fix_numbers(_clean(line))) for line in text.splitlines()] for text in texts]
    pages = [[line for line in lines if line] for lines in pages]
    if len(pages) >= 4:
        counts = Counter(line for lines in pages for line in set(lines))
        repeated = {line for line, count in counts.items() if count >= max(3, len(pages) // 2)}
        pages = [[line for line in lines if line not in repeated] for lines in pages]
    return [[line for line in lines if not re.fullmatch(r"\d{1,4}", line)] for lines in pages]


# ── Tables ────────────────────────────────────────────────────────────────────

@dataclass
class _Segment:
    """Glyph groups on one line with no real gap between them: a cell, or a line of prose."""
    y: float
    left: float
    right: float
    size: float


def _layout_words(page: Any) -> List[Tuple[float, float, float, float, str]]:
    """(y, left, right, font size, text) for every glyph group, with true extents."""
    from pypdf._text_extraction import _layout_mode
    from pypdf.generic import ContentStream

    fonts = page._layout_mode_fonts()
    operations = iter(ContentStream(page["/Contents"].get_object(), page.pdf, "bytes").operations)
    groups = _layout_mode.text_show_operations(operations, fonts, True, None)
    return [(float(g["ty"]), float(g["tx"]), float(g["displaced_tx"]), float(g["font_size"]), str(g["text"]))
            for g in groups if str(g["text"]).strip()]


def _visitor_runs(page: Any) -> List[Tuple[float, float, str]]:
    """(y, x, text) for every text run, its text in reading order."""
    runs: List[Tuple[float, float, str]] = []

    def visit(text: str, cm: Any, tm: Any, font: Any, size: Any) -> None:
        if text and text.strip():
            runs.append((float(tm[5] * cm[3] + cm[5]), float(tm[4] * cm[0] + cm[4]), text))

    page.extract_text(visitor_text=visit)
    return runs


def _offset(words: List[Tuple[float, float, float, float, str]], runs: List[Tuple[float, float, str]]) -> Optional[float]:
    """The horizontal shift between the two coordinate systems, from runs whose text
    appears in both (a Hebrew run appears reversed among the glyph groups)."""
    by_line: Dict[float, List[Tuple[float, str]]] = defaultdict(list)
    for y, left, _, _, text in words:
        by_line[round(y)].append((left, text.strip()))
    deltas: List[float] = []
    for y, x, text in runs:
        token = text.strip()
        if len(token) < 2:
            continue
        for left, candidate in by_line.get(round(y), []):
            if candidate in (token, token[::-1]):
                deltas.append(x - left)
    if len(deltas) < 2:
        return None
    deltas.sort()
    median = deltas[len(deltas) // 2]
    agreeing = sum(1 for delta in deltas if abs(delta - median) < 1.5)
    return median if agreeing >= max(2, len(deltas) // 2) else None


def _segments(words: List[Tuple[float, float, float, float, str]], offset: float) -> List[_Segment]:
    lines: Dict[float, List[Tuple[float, float, float]]] = defaultdict(list)
    for y, left, right, size, _ in words:
        lines[round(y, 1)].append((left, right, size))
    segments: List[_Segment] = []
    for y in sorted(lines, reverse=True):
        items = sorted(lines[y])
        left, right, size = items[0]
        for next_left, next_right, next_size in items[1:]:
            # Words inside a cell touch through their spaces; columns are separated by
            # a real gap. Half a character is the line between the two.
            if next_left - right <= max(size, next_size) * 0.5:
                right, size = max(right, next_right), max(size, next_size)
            else:
                segments.append(_Segment(y, left + offset, right + offset, size))
                left, right, size = next_left, next_right, next_size
        segments.append(_Segment(y, left + offset, right + offset, size))
    return segments


def _join_runs(texts: List[str]) -> str:
    """Runs of one cell as text: punctuation sticks to the word before it, and a hyphen
    or slash joins its neighbours ("קרדיו-וסקולרי", not "קרדיו - וסקולרי")."""
    out, glue = "", False
    for text in (t.strip() for t in texts):
        if not text:
            continue
        if text in {"-", "/"}:
            out, glue = f"{out}{text}", True
        elif glue or (out and _PUNCTUATION_RE.match(text)):
            out, glue = f"{out}{text}", False
        else:
            out = f"{out} {text}".strip()
    return out


Table = List[List[str]]


def _cell_texts(members: List[_Segment], runs: List[Tuple[float, float, str]]) -> Dict[int, List[Tuple[float, float, str]]]:
    texts: Dict[int, List[Tuple[float, float, str]]] = defaultdict(list)
    for y, x, text in runs:
        for position, segment in enumerate(members):
            if abs(segment.y - y) < 0.8 and segment.left - 3 <= x <= segment.right + 1:
                texts[position].append((y, x, text))
                break
    return texts


def _looks_like_table(table: Table) -> bool:
    """A grid, not a list that happens to line up. Garmin's steps ("• | בחר את | [icon] |
    כדי לשמור את הפעילות.") align in columns because of the icon in the middle."""
    rows, width = len(table), len(table[0]) if table else 0
    if rows < 3 or width < 2:
        return False
    if any(sum(1 for cell in row if cell) < 2 for row in table):
        return False  # a row that is one stray mark ("™" on a line of its own) is not a table row
    for column in range(width):
        values = [row[column] for row in table if row[column]]
        if len(values) < rows * 0.6:
            return False  # mostly empty: text around an inline icon
        if len(values) >= 3 and len(set(values)) == 1:
            return False  # the same bullet or words on every line: a list
    return True


def _build_table(columns: List[List[float]], members: List[_Segment],
                 texts: Dict[int, List[Tuple[float, float, str]]], rtl: bool) -> Optional[Table]:
    def column_of(segment: _Segment) -> Optional[int]:
        hits = [k for k, (left, right) in enumerate(columns) if segment.left < right + 1 and segment.right > left - 1]
        return hits[0] if len(hits) == 1 else None

    # One direction for the whole table: a row of numbers must not flip on its own.
    order = sorted(range(len(columns)), key=lambda k: columns[k][0], reverse=rtl)
    place = {k: position for position, k in enumerate(order)}
    anchors = sorted({s.y for s in members if column_of(s) == order[0]}, reverse=True)
    if len(columns) < 2 or len(anchors) < 3:
        return None
    cells: List[List[List[Tuple[float, float, str]]]] = [[[] for _ in columns] for _ in anchors]
    for position, segment in enumerate(members):
        k = column_of(segment)
        if k is None:
            return None
        row = min(range(len(anchors)), key=lambda r: abs(anchors[r] - segment.y))
        cells[row][place[k]].extend(texts[position])
    table: List[List[str]] = []
    for row in cells:
        table.append([
            _fix_hebrew_line(_fix_numbers(_clean(_join_runs([t for _, _, t in sorted(
                cell, key=lambda r: (-round(r[0]), -r[1] if rtl else r[1]))]))))
            for cell in row
        ])
    return table if _looks_like_table(table) else None


def _tables_from_geometry(segments: List[_Segment], runs: List[Tuple[float, float, str]]) -> List[List[Table]]:
    """Each table found, as its candidate readings: right-to-left and left-to-right.
    Which one is right is decided against the page's text, not guessed."""
    ys = sorted({s.y for s in segments}, reverse=True)
    by_y = {y: sorted((s for s in segments if s.y == y), key=lambda s: s.left) for y in ys}
    tables: List[List[Table]] = []
    index = 0
    while index < len(ys):
        start = by_y[ys[index]]
        if len(start) < 3:
            index += 1
            continue
        columns = [[s.left, s.right] for s in start]
        members, last_y, size = list(start), ys[index], max(s.size for s in start)
        end = index + 1
        while end < len(ys):
            line = by_y[ys[end]]
            if last_y - ys[end] > size * 3.0:
                break
            placed = []
            for segment in line:
                hits = [k for k, (left, right) in enumerate(columns) if segment.left < right + 1 and segment.right > left - 1]
                if len(hits) != 1:
                    placed = None
                    break
                placed.append((hits[0], segment))
            if placed is None:
                break
            for k, segment in placed:
                columns[k] = [min(columns[k][0], segment.left), max(columns[k][1], segment.right)]
            members.extend(line)
            last_y = ys[end]
            end += 1
        texts = _cell_texts(members, runs)
        with_text = [p for p in range(len(members)) if texts[p]]
        hebrew = sum(1 for p in with_text if any(_HEBREW_RE.search(t) for _, _, t in texts[p]))
        # Only an order of preference. A Hebrew table of numbers has few Hebrew cells
        # (7 of 48 in Garmin's VO2 max table), so the count alone got its columns reversed.
        prefer_rtl = bool(with_text) and hebrew >= len(with_text) * 0.3
        variants = [table for table in (_build_table(columns, members, texts, prefer_rtl),
                                        _build_table(columns, members, texts, not prefer_rtl)) if table]
        if variants:
            tables.append(variants)
            index = end
        else:
            index += 1
    return tables


def _page_tables(page: Any) -> List[List[Table]]:
    try:
        words, runs = _layout_words(page), _visitor_runs(page)
        offset = _offset(words, runs) if words and runs else None
        return _tables_from_geometry(_segments(words, offset), runs) if offset is not None else []
    except Exception as exc:
        logger.debug("pdf table detection skipped: %s", exc)
        return []


def _despace(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _table_markdown(rows: List[List[str]]) -> str:
    width = max(len(row) for row in rows)

    def line(row: List[str]) -> str:
        padded = row + [""] * (width - len(row))
        return "| " + " | ".join(cell.replace("|", "\\|") for cell in padded) + " |"

    return "\n".join([line(rows[0]), "| " + " | ".join(["---"] * width) + " |"] + [line(row) for row in rows[1:]])


def _splice_one(lines: List[str], rows: Table) -> Optional[List[str]]:
    target = _despace("".join(cell for row in rows for cell in row))
    if not target:
        return None
    for start in range(len(lines)):
        first = _despace(lines[start])
        if not first or not target.startswith(first):
            continue
        position, end = 0, start
        while end < len(lines) and position < len(target):
            piece = _despace(lines[end])
            if not piece or not target.startswith(piece, position):
                break
            position += len(piece)
            end += 1
        if position == len(target):
            return lines[:start] + [_table_markdown(rows)] + lines[end:]
    return None


def _splice_tables(lines: List[str], tables: List[List[Table]]) -> List[str]:
    """Replace each table's plain lines with the table -- only a reading whose cells,
    without spaces and in order, are exactly those lines. That match is also what
    settles the column direction: a reversed reading never matches the page's text.
    Anything less keeps the plain text."""
    for variants in tables:
        for rows in variants:
            spliced = _splice_one(lines, rows)
            if spliced is not None:
                lines = spliced
                break
    return lines


def _markdown(lines_by_page: List[List[str]], first: int, last: int, headings: List[Tuple[int, str, int]]) -> str:
    """Pages first..last as Markdown, a sub-section's title turned into a heading where
    it starts."""
    wanted = {(page, title): depth for depth, title, page in headings}
    blocks: List[str] = []
    for page in range(first, last + 1):
        for line in lines_by_page[page]:
            depth = wanted.pop((page, line), None)
            if depth is not None:
                blocks.append(f"{'#' * min(6, depth + 1)} {line}")
            else:
                blocks.append(line)
    return "\n\n".join(blocks).strip()


def _document(url: str, title: str, markdown: str, min_words: int) -> Optional[ReadablePage]:
    words = len(markdown.split())
    if not markdown or words < min_words:
        return None
    tables = sum(1 for block in markdown.split("\n\n") if block.startswith("| ") and "\n| --- |" in block)
    return ReadablePage(url=url, title=title, markdown=markdown, word_count=words,
                        lang="he" if _HEBREW_RE.search(markdown) else "en", tables=tables, source="pdf")


def pdf_document_pages(url: str, source: Union[str, bytes], *, min_words: int = 25,
                       max_pages: int = MAX_PDF_PAGES) -> List[ReadablePage]:
    """The PDF at `url` (a file path or its bytes) as content pages."""
    if PdfReader is None:
        raise RuntimeError("pypdf is not installed")
    reader = PdfReader(BytesIO(source) if isinstance(source, (bytes, bytearray)) else source)
    total = min(len(reader.pages), max_pages)
    if not total:
        return []
    texts = [(reader.pages[index].extract_text() or "") for index in range(total)]
    lines_by_page = _page_lines(texts)
    lines_by_page = [_splice_tables(lines, _page_tables(reader.pages[index])) for index, lines in enumerate(lines_by_page)]

    base = url.split("#", 1)[0]
    metadata = getattr(reader, "metadata", None) or {}
    fallback = base.rsplit("/", 1)[-1] or base
    doc_title = _clean(metadata.get("/Title") if hasattr(metadata, "get") else "") or fallback

    outline = [entry for entry in _outline(reader) if entry[2] < total]
    chapters = [entry for entry in outline if entry[0] == 0]
    documents: List[ReadablePage] = []
    if chapters:
        # Chapters that start on the same page share their text and their #page link,
        # so they are one document: kept apart, the second would overwrite the first.
        groups: List[List[Tuple[int, str, int]]] = []
        for entry in chapters:
            if entry[1].lower() in _TOC_TITLES:
                continue
            if groups and groups[-1][0][2] == entry[2]:
                groups[-1].append(entry)
            else:
                groups.append([entry])
        for position, group in enumerate(groups):
            start = group[0][2]
            nxt = groups[position + 1][0][2] if position + 1 < len(groups) else total
            end = max(start, nxt - 1)
            sections = [entry for entry in outline
                        if start <= entry[2] <= end and (entry[0] > 0 or entry in group[1:])]
            markdown = _markdown(lines_by_page, start, min(end, total - 1), sections)
            name = " / ".join(title for _, title, _ in group)
            page = _document(f"{base}#page={start + 1}", f"{doc_title} - {name}", markdown, min_words)
            if page:
                documents.append(page)
    else:
        for start in range(0, total, PAGES_PER_GROUP):
            end = min(total, start + PAGES_PER_GROUP) - 1
            label = f"עמוד {start + 1}" if start == end else f"עמודים {start + 1}-{end + 1}"
            page = _document(f"{base}#page={start + 1}", f"{doc_title} - {label}",
                             _markdown(lines_by_page, start, end, []), min_words)
            if page:
                documents.append(page)
    logger.info("pdf %s: %d pages -> %d documents", base, total, len(documents))
    return documents
