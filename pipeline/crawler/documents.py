"""Uploaded Word, Excel and CSV files as pages, tables and product rows.

The Office formats are read straight from their XML parts with zipfile and lxml: the
image carries neither python-docx nor openpyxl, and both formats are plain XML in a
zip. Word keeps text in reading order, so Hebrew is never reversed the way a PDF's
drawn glyphs can be. PDFs go through pdf_pages, which already handles that.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote

from lxml import etree

from .readable import ReadablePage

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_HEBREW_RE = re.compile(r"[֐-׿]")

# A table block this size stays one search chunk (content_documents.MAX_CHUNK_CHARS
# is 1800), and every block repeats the header so each chunk can be read on its own.
MAX_TABLE_BLOCK_CHARS = 1400
# Unpacked size a document may reach; guards against zip bombs.
MAX_UNPACKED_BYTES = 300_000_000


class DocumentError(ValueError):
    """A file that cannot be read as the format it claims to be."""


# ── Shared helpers ───────────────────────────────────────────────────────────

def _clean(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def _lang(text: str) -> str:
    return "he" if _HEBREW_RE.search(text) else "en"


def _open_zip(path: str) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DocumentError("הקובץ פגום או שאינו קובץ Office תקין") from exc
    if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
        archive.close()
        raise DocumentError("הקובץ גדול מדי לאחר פריסה")
    return archive


def _xml(archive: zipfile.ZipFile, name: str):
    try:
        data = archive.read(name)
    except KeyError:
        return None
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    try:
        return etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise DocumentError(f"חלק פגום בקובץ: {name}") from exc


def _cell(text: str) -> str:
    return _clean(text).replace("|", "\\|")


def markdown_table(rows: Sequence[Sequence[str]]) -> str:
    """The first row is the header."""
    width = max(len(row) for row in rows)
    padded = [list(row) + [""] * (width - len(row)) for row in rows]
    lines = ["| " + " | ".join(_cell(cell) for cell in padded[0]) + " |",
             "| " + " | ".join("---" for _ in padded[0]) + " |"]
    lines += ["| " + " | ".join(_cell(cell) for cell in row) + " |" for row in padded[1:]]
    return "\n".join(lines)


def table_blocks(header: Sequence[str], rows: Sequence[Sequence[str]], max_chars: int = MAX_TABLE_BLOCK_CHARS) -> List[str]:
    """A long table as several tables, each repeating the header. A single giant table
    would be one search chunk that matches everything weakly."""
    blocks: List[str] = []
    current: List[Sequence[str]] = []
    size = 0
    for row in rows:
        line = len(" | ".join(_cell(cell) for cell in row)) + 4
        if current and size + line > max_chars:
            blocks.append(markdown_table([header, *current]))
            current, size = [], 0
        current.append(row)
        size += line
    if current:
        blocks.append(markdown_table([header, *current]))
    return blocks


def _drop_empty_columns(rows: List[List[str]]) -> List[List[str]]:
    if not rows:
        return rows
    width = max(len(row) for row in rows)
    padded = [row + [""] * (width - len(row)) for row in rows]
    keep = [column for column in range(width) if any(row[column] for row in padded)]
    return [[row[column] for column in keep] for row in padded]


def split_header(rows: List[List[str]]) -> Tuple[List[str], List[List[str]]]:
    """The header is the first row with at least two filled cells; title rows above
    it are not data."""
    for position, row in enumerate(rows):
        if sum(1 for cell in row if cell) >= 2:
            width = max(len(item) for item in rows[position:])
            header = [cell or f"עמודה {number + 1}" for number, cell in enumerate(row + [""] * (width - len(row)))]
            body = [item + [""] * (width - len(item)) for item in rows[position + 1:]]
            return header, [item for item in body if any(item)]
    return [], []


# ── Word ─────────────────────────────────────────────────────────────────────

_HEADING_STYLE = re.compile(r"^(?:heading|כותרת)\s*([1-6])$")


def _style_names(archive: zipfile.ZipFile) -> Dict[str, str]:
    root = _xml(archive, "word/styles.xml")
    names: Dict[str, str] = {}
    if root is None:
        return names
    for style in root.iter(f"{_W}style"):
        style_id = style.get(f"{_W}styleId") or ""
        name = style.find(f"{_W}name")
        names[style_id] = (name.get(f"{_W}val") if name is not None else "") or style_id
    return names


def _heading_level(style_id: str, names: Dict[str, str]) -> int:
    for candidate in (names.get(style_id, ""), style_id):
        value = candidate.strip().lower()
        if value in {"title", "כותרת טקסט"}:
            return 1
        match = _HEADING_STYLE.match(value)
        if match:
            return int(match.group(1))
    return 0


def _paragraph_text(paragraph) -> str:
    parts = []
    for node in paragraph.iter(f"{_W}t", f"{_W}tab", f"{_W}br", f"{_W}cr"):
        parts.append((node.text or "") if node.tag == f"{_W}t" else " ")
    return _clean("".join(parts))


def _body_elements(container):
    """Body children, looking through content controls that wrap paragraphs."""
    for child in container:
        if child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                yield from _body_elements(content)
        else:
            yield child


def _docx_blocks(path: str) -> List[Tuple[str, int, Any]]:
    with _open_zip(path) as archive:
        document = _xml(archive, "word/document.xml")
        if document is None:
            raise DocumentError("לא נמצא תוכן Word בקובץ")
        names = _style_names(archive)
    body = document.find(f"{_W}body")
    blocks: List[Tuple[str, int, Any]] = []
    for child in _body_elements(body if body is not None else []):
        if child.tag == f"{_W}p":
            text = _paragraph_text(child)
            if not text:
                continue
            level, is_list = 0, False
            properties = child.find(f"{_W}pPr")
            if properties is not None:
                style = properties.find(f"{_W}pStyle")
                style_id = style.get(f"{_W}val") if style is not None else ""
                level = _heading_level(style_id or "", names)
                outline = properties.find(f"{_W}outlineLvl")
                if not level and outline is not None and str(outline.get(f"{_W}val") or "").isdigit():
                    value = int(outline.get(f"{_W}val")) + 1
                    level = value if value <= 6 else 0
                is_list = properties.find(f"{_W}numPr") is not None or names.get(style_id or "", "").lower().startswith("list")
            if level:
                blocks.append(("heading", level, text))
            else:
                blocks.append(("list" if is_list else "text", 0, text))
        elif child.tag == f"{_W}tbl":
            rows = []
            for row in child.findall(f"{_W}tr"):
                cells = [_clean(" ".join(_paragraph_text(p) for p in cell.iter(f"{_W}p"))) for cell in row.findall(f"{_W}tc")]
                if any(cells):
                    rows.append(cells)
            if not rows:
                continue
            if all(len(row) == 1 for row in rows):
                # A one-column table is a layout box, not data.
                blocks.extend(("text", 0, row[0]) for row in rows if row[0])
            else:
                blocks.append(("table", 0, rows))
    return blocks


def docx_pages(url: str, path: str, title: str, *, min_words: int = 25) -> List[ReadablePage]:
    """One page per top-level section when the document has several; otherwise one."""
    blocks = _docx_blocks(path)
    levels = [level for kind, level, _ in blocks if kind == "heading"]
    split_level = min(levels) if levels and levels.count(min(levels)) >= 2 else 0

    sections: List[Dict[str, Any]] = [{"heading": "", "lines": [], "tables": 0}]
    for kind, level, value in blocks:
        if kind == "heading" and split_level and level == split_level:
            sections.append({"heading": value, "lines": [f"# {value}"], "tables": 0})
            continue
        section = sections[-1]
        if kind == "heading":
            depth = level - split_level + 1 if split_level else level
            section["lines"].append(f"{'#' * max(1, min(depth, 6))} {value}")
        elif kind == "list":
            section["lines"].append(f"- {value}")
        elif kind == "table":
            section["lines"].append(markdown_table(value))
            section["tables"] += 1
        else:
            section["lines"].append(value)
    sections = [section for section in sections if section["lines"]]

    # A short section is folded into the previous one rather than kept on its own.
    merged: List[Dict[str, Any]] = []
    for section in sections:
        text = "\n\n".join(section["lines"])
        if merged and _words(text) < min_words:
            merged[-1]["lines"].extend(section["lines"])
            merged[-1]["tables"] += section["tables"]
        else:
            merged.append(section)
    if len(merged) > 1 and _words("\n\n".join(merged[0]["lines"])) < min_words:
        merged[1]["lines"][:0] = merged[0]["lines"]
        merged[1]["tables"] += merged[0]["tables"]
        merged.pop(0)

    pages = []
    several = len(merged) > 1
    for number, section in enumerate(merged, 1):
        markdown = "\n\n".join(section["lines"]).strip()
        if not markdown:
            continue
        heading = section["heading"]
        pages.append(ReadablePage(
            url=f"{url}#section-{number}" if several else url,
            title=f"{title} - {heading}" if several and heading else title,
            markdown=markdown, word_count=_words(markdown), lang=_lang(markdown),
            tables=section["tables"], source="upload",
        ))
    return pages


# ── Excel and CSV ────────────────────────────────────────────────────────────

_BUILTIN_DATE_FORMATS = set(range(14, 23)) | {45, 46, 47}


def _column_index(reference: str) -> int:
    letters = re.match(r"[A-Z]+", reference or "")
    index = 0
    for letter in letters.group(0) if letters else "":
        index = index * 26 + (ord(letter) - 64)
    return max(index - 1, 0)


def _is_date_format(code: str) -> bool:
    stripped = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", code or "")
    return "general" not in stripped.lower() and bool(re.search(r"[dmyhs]", stripped, re.I))


def _number(raw: str) -> str:
    value = float(raw)
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return format(value, ".15g")


def _excel_date(raw: str, date1904: bool) -> str:
    serial = float(raw)
    # A spreadsheet date has no zone.
    moment = (datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)) + timedelta(days=serial)  # noqa: DTZ001
    if serial.is_integer():
        return moment.date().isoformat()
    if int(serial) == 0:
        return moment.strftime("%H:%M")
    return moment.strftime("%Y-%m-%d %H:%M")


def _sheet_rows(root, shared: List[str], date_styles: set, date1904: bool) -> List[List[str]]:
    grid: Dict[int, Dict[int, str]] = {}
    for row in root.iter(f"{_S}row"):
        number = int(row.get("r")) if str(row.get("r") or "").isdigit() else (max(grid) + 1 if grid else 1)
        values: Dict[int, str] = {}
        next_column = 0
        for cell in row.findall(f"{_S}c"):
            column = _column_index(cell.get("r")) if cell.get("r") else next_column
            next_column = column + 1
            kind = cell.get("t") or "n"
            node = cell.find(f"{_S}v")
            raw = node.text if node is not None else None
            if kind == "s":
                text = shared[int(raw)] if raw and raw.isdigit() and int(raw) < len(shared) else ""
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{_S}t"))
            elif kind == "b":
                text = "TRUE" if raw == "1" else "FALSE"
            elif kind == "e":
                text = ""
            elif kind == "str":
                text = raw or ""
            elif raw is None:
                text = ""
            else:
                try:
                    style = int(cell.get("s") or 0)
                    text = _excel_date(raw, date1904) if style in date_styles else _number(raw)
                except (ValueError, OverflowError):
                    text = raw
            values[column] = _clean(text)
        if any(values.values()):
            grid[number] = values
    if not grid:
        return []
    width = max(max(values) for values in grid.values()) + 1
    return _drop_empty_columns([[grid[number].get(column, "") for column in range(width)] for number in sorted(grid)])


def xlsx_sheets(path: str) -> List[Tuple[str, List[List[str]]]]:
    """Visible sheets as (name, rows of cell text)."""
    with _open_zip(path) as archive:
        workbook = _xml(archive, "xl/workbook.xml")
        if workbook is None:
            raise DocumentError("לא נמצא גיליון Excel בקובץ")
        targets: Dict[str, str] = {}
        relationships = _xml(archive, "xl/_rels/workbook.xml.rels")
        if relationships is not None:
            for relationship in relationships.iter(f"{_PKG}Relationship"):
                target = relationship.get("Target") or ""
                targets[relationship.get("Id") or ""] = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        properties = workbook.find(f"{_S}workbookPr")
        date1904 = properties is not None and properties.get("date1904") in {"1", "true"}

        shared: List[str] = []
        strings = _xml(archive, "xl/sharedStrings.xml")
        if strings is not None:
            for item in strings.findall(f"{_S}si"):
                # Phonetic guides (rPh) repeat the text in another script; leave them out.
                shared.append("".join(t.text or "" for t in item.iter(f"{_S}t") if t.getparent().tag != f"{_S}rPh"))

        date_styles = set()
        styles = _xml(archive, "xl/styles.xml")
        if styles is not None:
            custom = {int(fmt.get("numFmtId")): fmt.get("formatCode") or ""
                      for fmt in styles.iter(f"{_S}numFmt") if str(fmt.get("numFmtId") or "").isdigit()}
            formats = styles.find(f"{_S}cellXfs")
            for position, xf in enumerate(formats.findall(f"{_S}xf") if formats is not None else []):
                format_id = int(xf.get("numFmtId") or 0)
                if format_id in _BUILTIN_DATE_FORMATS or (format_id in custom and _is_date_format(custom[format_id])):
                    date_styles.add(position)

        sheets = []
        for sheet in workbook.iter(f"{_S}sheet"):
            if sheet.get("state") in {"hidden", "veryHidden"}:
                continue
            target = targets.get(sheet.get(f"{_R}id") or "")
            root = _xml(archive, target) if target else None
            if root is None:
                continue
            rows = _sheet_rows(root, shared, date_styles, date1904)
            if rows:
                sheets.append((sheet.get("name") or "", rows))
    return sheets


def csv_rows(path: str) -> List[List[str]]:
    with open(path, "rb") as handle:
        data = handle.read()
    if b"\x00" in data[:4096]:
        raise DocumentError("הקובץ אינו קובץ CSV טקסטואלי")
    for encoding in ("utf-8-sig", "cp1255"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("latin-1")
    try:
        dialect = csv.Sniffer().sniff(text[:20000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [[_clean(cell) for cell in row] for row in csv.reader(io.StringIO(text), dialect)]
    return _drop_empty_columns([row for row in rows if any(row)])


def table_pages(url: str, sheets: List[Tuple[str, List[List[str]]]], title: str) -> List[ReadablePage]:
    """A spreadsheet in a content source: one page per sheet, as header-repeating tables."""
    pages = []
    several = len(sheets) > 1
    for number, (name, rows) in enumerate(sheets, 1):
        header, body = split_header(rows)
        if not header or not body:
            continue
        blocks = table_blocks(header, body)
        heading = name if several and name else title
        markdown = f"# {heading}\n\n" + "\n\n".join(blocks)
        pages.append(ReadablePage(
            url=f"{url}#sheet-{number}" if several else url,
            title=f"{title} - {name}" if several and name else title,
            markdown=markdown, word_count=_words(" ".join(" ".join(row) for row in body)),
            lang=_lang(markdown), tables=len(blocks), source="upload",
        ))
    return pages


# ── Spreadsheet rows as products ─────────────────────────────────────────────

# Field -> header names it is recognised by, Hebrew and English, most specific first.
PRODUCT_FIELDS: Dict[str, List[str]] = {
    "product_name": ["שם מוצר", "שם המוצר", "שם פריט", "שם הפריט", "תיאור פריט", "שם", "מוצר", "פריט",
                     "product name", "item name", "product", "name", "title", "item"],
    "sku": ["מקט", "מק ט", "קוד פריט", "קוד מוצר", "מספר פריט", "sku", "item code", "item number", "code"],
    "catalog_number": ["מספר קטלוגי", "מס קטלוגי", "קטלוגי", "מספר יצרן", "catalog number", "catalog no",
                       "part number", "mpn", "דגם", "model"],
    "price": ["מחיר לצרכן", "מחיר כולל מעמ", "מחיר", "price", "unit price", "cost"],
    "price_currency": ["מטבע", "currency"],
    "description": ["תיאור מוצר", "תיאור", "פירוט", "הערות", "description", "details", "notes"],
    "category": ["קטגוריה", "משפחה", "תת קטגוריה", "category", "family", "type", "סוג"],
    "brand": ["מותג", "יצרן", "brand", "manufacturer", "vendor"],
    "gtin": ["ברקוד", "barcode", "ean", "gtin", "upc"],
    "availability": ["זמינות", "מלאי", "availability", "stock", "in stock"],
    "url": ["קישור", "כתובת", "url", "link", "product url"],
    "image_url": ["תמונה", "קישור לתמונה", "image", "image url", "picture"],
}
# Not a field: kept under specs (the default for anything unrecognised), or left out.
KEEP_AS_SPEC = "specs"
IGNORE = "ignore"


def _normalize_header(text: str) -> str:
    value = re.sub(r"[\"'׳״`.:()\[\]_\-/#]", " ", str(text or "").lower())
    return re.sub(r"\s+", " ", value).strip()


def guess_mapping(header: Sequence[str]) -> Dict[str, str]:
    """Column name -> product field, KEEP_AS_SPEC when nothing matches. Exact names win
    over partial ones, and each field is given to one column only."""
    normalized = [_normalize_header(name) for name in header]
    mapping = {name: KEEP_AS_SPEC for name in header}
    taken = set()
    for exact in (True, False):
        for field, synonyms in PRODUCT_FIELDS.items():
            if field in taken:
                continue
            for synonym in synonyms:
                target = _normalize_header(synonym)
                found = next((position for position, value in enumerate(normalized)
                              if mapping[header[position]] == KEEP_AS_SPEC
                              and (value == target if exact else (len(target) > 2 and target in value))), None)
                if found is not None:
                    mapping[header[found]] = field
                    taken.add(field)
                    break
    return mapping


def parse_price(text: str) -> Optional[float]:
    value = re.sub(r"[^\d.,\-]", "", str(text or ""))
    if not value or not re.search(r"\d", value):
        return None
    if "," in value and "." in value:
        value = value.replace(",", "")
    elif "," in value:
        value = value.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", value) else value.replace(",", ".")
    try:
        return float(value)
    except ValueError:
        return None


def _currency(text: str) -> str:
    if "₪" in text or re.search(r"ש\"?ח|ש״ח|nis|ils", text, re.I):
        return "ILS"
    if "$" in text or re.search(r"usd", text, re.I):
        return "USD"
    if "€" in text or re.search(r"eur", text, re.I):
        return "EUR"
    return ""


def products_from_table(header: Sequence[str], body: Sequence[Sequence[str]], mapping: Dict[str, str], *,
                        base_url: str, company_id: str, vendor: str, source_name: str) -> List[Dict[str, Any]]:
    """Product rows in the crawler's products.jsonl shape. A row with neither a name nor
    a description is not a product and is skipped."""
    products = []
    for number, cells in enumerate(body, 1):
        row: Dict[str, Any] = {"company_id": company_id, "vendor": vendor, "source": "upload", "source_file": source_name}
        specs: Dict[str, str] = {}
        for position, name in enumerate(header):
            value = _clean(cells[position] if position < len(cells) else "")
            field = mapping.get(name, KEEP_AS_SPEC)
            if not value or field == IGNORE:
                continue
            if field == "price":
                price = parse_price(value)
                if price is not None:
                    row["price"] = price
                    currency = _currency(value)
                    if currency:
                        row.setdefault("price_currency", currency)
            elif field in PRODUCT_FIELDS:
                row[field] = value
            else:
                specs[name] = value
        if not row.get("product_name") and row.get("description"):
            row["product_name"] = row["description"][:120]
        if not row.get("product_name"):
            continue
        if specs:
            row["specs"] = specs
        identity = row.get("sku") or row.get("catalog_number")
        row["url"] = row.get("url") or f"{base_url}#row-{number}"
        # Keyed on the item's own code when it has one, so re-sorting the sheet does not
        # turn every row into a different product.
        row["doc_id"] = f"{base_url}#item-{quote(str(identity), safe='')}" if identity else f"{base_url}#row-{number}"
        products.append(row)
    return products
