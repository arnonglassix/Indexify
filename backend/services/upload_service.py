"""Files an operator uploads into a catalog index or a content source.

Uploads live under STATE_ROOT/uploads/<company>/<file_id>/, outside the crawl runs:
publishing a crawl replaces the folders of the indexes it crawled, and would take any
uploaded file stored there with it. Every company ingest reads uploads from here
instead, so a crawl publish and an upload both end with the same searchable set.

    <file_id>/
      meta.json        what was uploaded, into which index, and what came of it
      original.<ext>   the file as received
      pages.jsonl      content source: the file as pages, in the crawler's format
      products.jsonl   catalog index: the confirmed rows, in the crawler's format
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import shutil
import time
import uuid
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from ..core.config import settings
from .catalog_storage import _company_id, atomic_json

logger = logging.getLogger("holycow.uploads")

MAX_UPLOAD_BYTES = 50_000_000
FORMATS_BY_KIND = {"content": ("pdf", "docx", "xlsx", "csv", "pptx", "ppt", "odp"), "catalog": ("xlsx", "csv", "pptx", "ppt", "odp")}
SAMPLE_ROWS = 5

FIELD_LABELS = {
    "product_name": "שם מוצר", "sku": 'מק"ט', "catalog_number": "מספר קטלוגי", "price": "מחיר",
    "price_currency": "מטבע", "description": "תיאור", "category": "קטגוריה", "brand": "מותג / יצרן",
    "gtin": "ברקוד", "availability": "זמינות / מלאי", "url": "קישור למוצר", "image_url": "קישור לתמונה",
    "specs": "מפרט נוסף", "ignore": "לא להוסיף",
}

_FILE_ID = re.compile(r"[0-9a-f]{32}")


class UploadError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def uploads_root(company_id: str) -> Path:
    try:
        return Path(settings.STATE_ROOT) / "uploads" / _company_id(company_id)
    except ValueError as exc:
        raise UploadError("חברה לא תקינה", 400) from exc


def upload_url(meta: Dict[str, Any]) -> str:
    """Stable address of an uploaded file's content: the doc_id prefix of its rows."""
    return f"upload://{meta['file_id']}/{quote(meta['filename'])}"


def field_options() -> List[Dict[str, str]]:
    return [{"key": key, "label": label} for key, label in FIELD_LABELS.items()]


def detect_format(filename: str, data: bytes) -> str:
    """By content, not only by name: a renamed file is read as what it really is."""
    extension = Path(filename or "").suffix.lower().lstrip(".")
    if extension == 'ppt' and data.startswith(b'\xd0\xcf\x11\xe0'):
        return 'ppt'
    if extension in {"doc", "xls", "xlsb"} or data.startswith(b"\xd0\xcf\x11\xe0"):
        target = "DOCX" if extension == "doc" else "XLSX"
        raise UploadError(f"קבצי Office ישנים (DOC/XLS) אינם נתמכים. שמרו את הקובץ כ-{target} ונסו שוב.", 415)
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
                if sum(part.file_size for part in archive.infolist()) > 300_000_000:
                    raise UploadError('הקובץ גדול מדי לאחר פריסה', 413)
        except zipfile.BadZipFile as exc:
            raise UploadError("הקובץ פגום", 400) from exc
        if "word/document.xml" in names:
            return "docx"
        if "xl/workbook.xml" in names:
            return "xlsx"
        if 'ppt/presentation.xml' in names:
            return 'pptx'
        if 'mimetype' in names:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if archive.read('mimetype').strip() == b'application/vnd.oasis.opendocument.presentation':
                    return 'odp'
        raise UploadError("סוג קובץ Office שאינו נתמך. אפשר להעלות PDF, DOCX, XLSX או CSV.", 415)
    if extension == "csv" and b"\x00" not in data[:4096]:
        return "csv"
    raise UploadError("סוג קובץ לא נתמך. אפשר להעלות PDF, DOCX, XLSX או CSV.", 415)


def _find_index(company_id: str, index_name: str) -> Dict[str, Any]:
    from .index_service import index_service

    wanted = str(index_name or "").strip().lower()
    for index in index_service.get_indexes(company_id):
        if str(index.get("name") or "").strip().lower() == wanted:
            return index
    raise UploadError("האינדקס או מקור המידע לא נמצא. שמרו אותו לפני העלאת קבצים.", 404)


def _index_names(company_id: str) -> set:
    from .index_service import index_service

    return {str(index.get("name") or "").strip().lower() for index in index_service.get_indexes(company_id)}


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    return rows


def _write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    temporary.replace(path)


def _folder(company_id: str, file_id: str) -> Path:
    if not _FILE_ID.fullmatch(str(file_id or "")):
        raise UploadError("הקובץ לא נמצא", 404)
    folder = uploads_root(company_id) / file_id
    if not (folder / "meta.json").exists():
        raise UploadError("הקובץ לא נמצא", 404)
    return folder


def get_upload(company_id: str, file_id: str) -> Dict[str, Any]:
    return json.loads((_folder(company_id, file_id) / "meta.json").read_text(encoding="utf-8"))


def list_uploads(company_id: str, index_name: Optional[str] = None) -> List[Dict[str, Any]]:
    root = uploads_root(company_id)
    if not root.is_dir():
        return []
    wanted = str(index_name or "").strip().lower()
    items = []
    for meta_path in root.glob("*/meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if wanted and str(meta.get("index_name") or "").strip().lower() != wanted:
            continue
        items.append(meta)
    return sorted(items, key=lambda meta: meta.get("uploaded_at") or 0, reverse=True)


def save_upload(company_id: str, index_name: str, filename: str, data: bytes, product_id: str = '') -> Dict[str, Any]:
    """Stores a file and converts it. A content source's file is ready at once; a
    spreadsheet for a catalog index waits for its column mapping to be confirmed.
    Uploading a file with the same name into the same index replaces it."""
    if not data:
        raise UploadError("הקובץ ריק")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError("הקובץ גדול מ-50MB", 413)
    display = Path(str(filename or "").replace("\\", "/")).name.strip() or "file"
    index = _find_index(company_id, index_name)
    kind = "content" if index.get("kind") == "content" else "catalog"
    file_format = detect_format(display, data)
    if file_format not in FORMATS_BY_KIND[kind]:
        raise UploadError("לאינדקס מוצרים אפשר להעלות XLSX, CSV ומצגות. מסמכי PDF ו-Word מתאימים למקור מידע.", 400)

    existing = next((meta for meta in list_uploads(company_id, index["name"])
                     if str(meta.get("filename") or "").lower() == display.lower()), None)
    file_id = existing["file_id"] if existing else uuid.uuid4().hex
    if existing:
        # The name is part of the rows' addresses; keeping it lets a re-upload of the
        # same file compare as unchanged rather than arrive as all-new pages.
        display = existing["filename"]
    if file_format in {'pptx', 'ppt', 'odp'}:
        from pipeline.crawler.presentations import parse
        from pipeline.crawler.documents import DocumentError
        folder = uploads_root(company_id) / file_id
        folder.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()
        original = folder / f'original-{digest}.{file_format}'
        original.write_bytes(data)
        try:
            parse(original)  # validate before replacing the previous source pointer
        except DocumentError as exc:
            original.unlink(missing_ok=True)
            raise UploadError(str(exc)) from exc
        meta = {'file_id': file_id, 'filename': display, 'index_name': index['name'], 'index_kind': kind,
                'format': file_format, 'original': original.name, 'size': len(data), 'sha256': digest,
                'uploaded_at': int(time.time()), 'status': 'ready', 'rows': 0, 'presentation': True,
                'error': None, 'replaced': existing is not None, 'product_id': product_id[:512]}
        atomic_json(folder / 'meta.json', meta)
        return meta
    folder = uploads_root(company_id) / file_id
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("original.*"):
        old.unlink()
    original = folder / f"original.{file_format}"
    original.write_bytes(data)

    meta: Dict[str, Any] = {
        "file_id": file_id, "filename": display, "index_name": index["name"], "index_kind": kind,
        "format": file_format, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        "uploaded_at": int(time.time()), "status": "processing", "rows": 0, "error": None,
        "replaced": existing is not None, "mapping": (existing or {}).get("mapping"),
    }
    from pipeline.crawler.documents import DocumentError

    try:
        if kind == "content":
            _convert_content(folder, meta, original, index)
        else:
            _prepare_catalog(folder, meta)
    except DocumentError as exc:
        meta.update(status="failed", error=str(exc))
    except Exception as exc:  # a damaged file must never take the request down
        logger.exception("Converting upload %s for %s failed", display, company_id)
        meta.update(status="failed", error=f"ההמרה נכשלה: {exc}")
    if file_format in {'pdf', 'docx'}:
        from pipeline.crawler.media import document_media
        try:
            media = document_media(original, upload_url(meta), display)
            for item in media:
                item['local_path'] = original.name
            (folder / 'media.jsonl').write_text(''.join(json.dumps(item, ensure_ascii=False) + '\n' for item in media), encoding='utf-8')
            if media and meta.pop('no_text', False):
                meta.update(status='ready', error=None, media_only=True)
        except Exception:
            logger.warning('Document media discovery failed for upload %s', file_id)
    atomic_json(folder / "meta.json", meta)
    return meta


def save_media_upload(company_id: str, index_name: str, filename: str, temporary: Path, product_id: str = '') -> Dict[str, Any]:
    """Validate before atomic publication; the request streams to temporary storage."""
    from . import media_provider
    from pipeline.crawler.media import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
    index = _find_index(company_id, index_name)
    display = Path(filename.replace('\\', '/')).name.strip()
    extension = Path(display).suffix.lower()
    if extension not in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
        raise UploadError('פורמט מדיה לא נתמך')
    kind = 'image' if extension in IMAGE_EXTENSIONS else 'video'
    try:
        info = media_provider.inspect_file(temporary, kind)
    except media_provider.MediaError as exc:
        raise UploadError(str(exc)) from exc
    file_id = uuid.uuid4().hex
    folder = uploads_root(company_id) / file_id
    folder.mkdir(parents=True)
    original = folder / f'original{extension}'
    with temporary.open('rb') as handle:
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    meta = {'file_id': file_id, 'filename': display, 'index_name': index['name'], 'index_kind': index['kind'],
            'format': extension.lstrip('.'), 'size': temporary.stat().st_size, 'sha256': digest,
            'uploaded_at': int(time.time()), 'status': 'ready', 'rows': 0, 'media_kind': kind, 'error': None,
            'replaced': False, 'product_id': product_id[:512], **info}
    shutil.move(str(temporary), original)
    row = {'url': upload_url(meta), 'source_url': upload_url(meta), 'title': display, 'kind': kind,
           'provider': 'upload', 'local_path': original.name, 'document_hash': digest, 'product_id': product_id[:512]}
    (folder / 'media.jsonl').write_text(json.dumps(row, ensure_ascii=False) + '\n', encoding='utf-8')
    atomic_json(folder / 'meta.json', meta)
    return meta


def save_original_upload(company_id: str, index_name: str, filename: str, temporary: Path) -> Dict[str, Any]:
    """Migration originals are retained without requiring text extraction or AI."""
    index = _find_index(company_id, index_name)
    if index.get('kind') != 'content':
        raise UploadError('צרופות מיגרציה נשמרות במקור ידע בלבד')
    display = Path(filename.replace('\\', '/')).name.strip()
    extension = Path(display).suffix.lower().lstrip('.')
    if not re.fullmatch(r'[a-z0-9]{1,8}', extension) or not temporary.is_file() or not 0 < temporary.stat().st_size <= 250_000_000:
        raise UploadError('קובץ המקור אינו תקין')
    with temporary.open('rb') as handle:
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    existing = next((item for item in list_uploads(company_id, index_name)
                     if item.get('migration_only') and item.get('filename') == display and item.get('sha256') == digest), None)
    if existing:
        return existing
    file_id = uuid.uuid4().hex
    folder = uploads_root(company_id) / file_id
    folder.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder.parent).free < temporary.stat().st_size + 50_000_000:
        raise UploadError('אין מספיק מקום לשמירת הצרופה המקורית')
    folder.mkdir(parents=True)
    target = folder / f'original.{extension}'
    pending = folder / 'copy.tmp'
    try:
        shutil.copyfile(temporary, pending)
        with pending.open('rb') as handle:
            copied_digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        if copied_digest != digest:
            raise UploadError('עותק הצרופה שונה מקובץ המקור')
        pending.replace(target)
        meta = {'file_id': file_id, 'filename': display, 'index_name': index['name'], 'index_kind': 'content',
                'format': extension, 'original': target.name, 'size': target.stat().st_size, 'sha256': digest,
                'uploaded_at': int(time.time()), 'status': 'ready', 'rows': 0, 'error': None,
                'migration_only': True, 'indexing_status': 'not_requested', 'replaced': False}
        atomic_json(folder / 'meta.json', meta)
    except Exception:
        # Only this new UUID folder belongs to this failed copy. The source
        # spool and all pre-existing uploads remain available for retry.
        shutil.rmtree(folder)
        raise
    return meta


def _convert_content(folder: Path, meta: Dict[str, Any], original: Path, index: Dict[str, Any]) -> None:
    from pipeline.crawler.documents import csv_rows, docx_pages, table_pages, xlsx_sheets
    from pipeline.crawler.page_cache import stamp_change
    from pipeline.crawler.pdf_pages import pdf_document_pages

    base = upload_url(meta)
    title = Path(meta["filename"]).stem
    min_words = int(index.get("min_words") or 25)
    file_format = meta["format"]
    if file_format == "pdf":
        pages = pdf_document_pages(base, str(original), min_words=min_words)
    elif file_format == "docx":
        pages = docx_pages(base, str(original), title, min_words=min_words)
    elif file_format == "xlsx":
        pages = table_pages(base, xlsx_sheets(str(original)), title)
    else:
        pages = table_pages(base, [(title, csv_rows(str(original)))], title)

    # Marked against the previous version of the same file, like a re-crawl.
    previous = {row.get("url"): row for row in _read_jsonl(folder / "pages.jsonl")}
    now = int(time.time())
    rows = []
    for page in pages:
        row = page.to_row()
        row["source_file"] = meta["filename"]
        rows.append(stamp_change(row, previous.get(row["url"]), now))
    if not rows:
        (folder / "pages.jsonl").unlink(missing_ok=True)
        meta.update(status="failed", no_text=True, error="לא נמצא בקובץ טקסט שאפשר לחפש בו (אולי זה קובץ סרוק?)")
        return
    _write_jsonl(folder / "pages.jsonl", rows)
    counts = Counter(row["crawl_status"] for row in rows)
    meta.update(status="ready", rows=len(rows), error=None,
                changes={key: counts.get(key, 0) for key in ("new", "updated", "unchanged")})


def _read_table(folder: Path, meta: Dict[str, Any]) -> Tuple[List[str], List[List[str]]]:
    """The spreadsheet's header and data rows. Further sheets are added when they share
    the first sheet's header, as a price list split over several tabs often does."""
    from pipeline.crawler.documents import DocumentError, csv_rows, split_header, xlsx_sheets

    original = folder / f"original.{meta['format']}"
    sheets = xlsx_sheets(str(original)) if meta["format"] == "xlsx" else [("", csv_rows(str(original)))]
    header: List[str] = []
    body: List[List[str]] = []
    for _, rows in sheets:
        sheet_header, sheet_body = split_header(rows)
        if not sheet_header:
            continue
        if not header:
            header, body = sheet_header, list(sheet_body)
        elif sheet_header == header:
            body.extend(sheet_body)
    if not header or not body:
        raise DocumentError("לא נמצאה בקובץ טבלה עם שורת כותרות ושורות נתונים")
    return header, body


def _prepare_catalog(folder: Path, meta: Dict[str, Any]) -> None:
    from pipeline.crawler.documents import guess_mapping

    header, body = _read_table(folder, meta)
    guessed = guess_mapping(header)
    previous = meta.get("mapping") or {}
    # A replaced file with the same columns starts from the mapping confirmed last time.
    mapping = {name: previous.get(name, guessed[name]) for name in header} if set(previous) == set(header) else guessed
    meta.update(status="needs_mapping", mapping=mapping, columns=header, rows=len(body))


def preview(company_id: str, file_id: str) -> Dict[str, Any]:
    meta = get_upload(company_id, file_id)
    if meta.get("index_kind") != "catalog":
        raise UploadError("מיפוי עמודות רלוונטי רק לאינדקס מוצרים")
    header, body = _read_table(_folder(company_id, file_id), meta)
    mapping = meta.get("mapping") or {}
    return {"columns": header, "mapping": {name: mapping.get(name, "specs") for name in header},
            "sample": body[:SAMPLE_ROWS], "rows": len(body), "fields": field_options()}


def apply_mapping(company_id: str, file_id: str, mapping: Dict[str, str]) -> Dict[str, Any]:
    from pipeline.crawler.documents import DocumentError, IGNORE, KEEP_AS_SPEC, PRODUCT_FIELDS, products_from_table

    folder = _folder(company_id, file_id)
    meta = get_upload(company_id, file_id)
    if meta.get("index_kind") != "catalog":
        raise UploadError("מיפוי עמודות רלוונטי רק לאינדקס מוצרים")
    try:
        header, body = _read_table(folder, meta)
    except DocumentError as exc:
        raise UploadError(str(exc)) from exc
    allowed = set(PRODUCT_FIELDS) | {KEEP_AS_SPEC, IGNORE}
    clean = {name: (mapping.get(name) if mapping.get(name) in allowed else KEEP_AS_SPEC) for name in header}
    used = [field for field in clean.values() if field in PRODUCT_FIELDS]
    repeated = sorted({field for field in used if used.count(field) > 1})
    if repeated:
        raise UploadError("כל שדה יכול להיבחר לעמודה אחת בלבד: " + ", ".join(FIELD_LABELS[field] for field in repeated))
    if "product_name" not in used and "description" not in used:
        raise UploadError("בחרו עמודה לשם המוצר")
    products = products_from_table(header, body, clean, base_url=upload_url(meta), company_id=_company_id(company_id),
                                   vendor=meta["index_name"], source_name=meta["filename"])
    if not products:
        raise UploadError("אף שורה לא הפכה למוצר. בדקו שהעמודה שנבחרה לשם המוצר מלאה.")
    _write_jsonl(folder / "products.jsonl", products)
    meta.update(status="ready", mapping=clean, rows=len(products), error=None, mapped_at=int(time.time()))
    atomic_json(folder / "meta.json", meta)
    return meta


def delete_upload(company_id: str, file_id: str) -> Dict[str, Any]:
    folder = _folder(company_id, file_id)
    meta = get_upload(company_id, file_id)
    shutil.rmtree(folder)
    return meta


class UploadHistory:
    """Uploads as configuration history records them: the list of files per company, so
    who added, replaced, mapped or deleted which file is on record. The files themselves
    are not kept by the history, so these revisions cannot be restored."""

    def snapshot(self, company_id: str) -> List[Dict[str, Any]]:
        fields = ("filename", "index_name", "index_kind", "format", "size", "status", "rows", "uploaded_at")
        return sorted(({field: meta.get(field) for field in fields} for meta in list_uploads(company_id)),
                      key=lambda item: (str(item.get("index_name")), str(item.get("filename"))))

    def save_upload(self, company_id: str, index_name: str, filename: str, data: bytes, product_id: str = '') -> Dict[str, Any]:
        return save_upload(company_id, index_name, filename, data, product_id)

    def save_media_upload(self, company_id: str, index_name: str, filename: str, temporary: Path, product_id: str = '') -> Dict[str, Any]:
        return save_media_upload(company_id, index_name, filename, temporary, product_id)

    def save_original_upload(self, company_id: str, index_name: str, filename: str, temporary: Path) -> Dict[str, Any]:
        return save_original_upload(company_id, index_name, filename, temporary)

    def apply_mapping(self, company_id: str, file_id: str, mapping: Dict[str, str]) -> Dict[str, Any]:
        return apply_mapping(company_id, file_id, mapping)

    def delete_upload(self, company_id: str, file_id: str) -> Dict[str, Any]:
        return delete_upload(company_id, file_id)


def _wire_history() -> None:
    from .configuration_history import tracked

    for name in ("save_upload", "save_media_upload", "save_original_upload", "apply_mapping", "delete_upload"):
        setattr(UploadHistory, name, tracked("uploads")(getattr(UploadHistory, name)))


_wire_history()
upload_history = UploadHistory()


def _ready_files(company_id: str, kind: str, name: str) -> List[Tuple[str, Path]]:
    """(index name, converted file) for every ready upload whose index still exists:
    deleting an index takes its files out of search along with it."""
    items = list_uploads(company_id)
    if not items:
        return []
    names = _index_names(company_id)
    files = []
    for meta in items:
        path = uploads_root(company_id) / meta["file_id"] / name
        if (meta.get("status") == "ready" and meta.get("index_kind") == kind and path.exists()
                and str(meta.get("index_name") or "").strip().lower() in names):
            files.append((meta["index_name"], path))
    return files


def upload_page_files(company_id: str) -> List[Tuple[str, Path]]:
    return _ready_files(company_id, "content", "pages.jsonl")


def upload_product_files(company_id: str) -> List[Tuple[str, Path]]:
    return _ready_files(company_id, "catalog", "products.jsonl")


def load_upload_products(company_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Uploaded product rows for one company, or for every company."""
    if company_id:
        companies = [company_id]
    else:
        root = Path(settings.STATE_ROOT) / "uploads"
        companies = [path.name for path in root.iterdir() if path.is_dir()] if root.is_dir() else []
    rows = []
    for cid in companies:
        try:
            for vendor, path in upload_product_files(cid):
                for row in _read_jsonl(path):
                    row["vendor"] = vendor
                    row["company_id"] = _company_id(cid)
                    rows.append(row)
        except Exception as exc:
            logger.warning("Reading uploaded products for %s failed: %s", cid, exc)
    return rows
