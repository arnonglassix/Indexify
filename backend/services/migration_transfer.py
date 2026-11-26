"""Bounded, source-bound chunk transport for original browser download bytes."""
import hashlib
import json
from pathlib import Path
import re
import threading
import time
import uuid

from . import upload_service
from .catalog_storage import atomic_json
from .media_service import _temporary_root, require_space

LOCK = threading.RLock()
CHUNK_LIMIT = 512 * 1024
FILE_LIMIT = 250_000_000
TTL = 3600


def root(company):
    path = Path(_temporary_root(company)) / 'migration'
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(company, source, transfer):
    if not re.fullmatch('[a-f0-9]{32}', transfer):
        raise ValueError('העברת הקובץ אינה תקינה')
    folder = root(company) / transfer
    try:
        record = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ValueError('העברת הקובץ לא נמצאה') from None
    if record['source'] != source or record['company'] != company:
        raise ValueError('העברת הקובץ אינה שייכת למקור שנבחר')
    if time.time() - record['updated_at'] > TTL:
        raise ValueError('תוקף העברת הקובץ הסתיים; אפשר לנסות שוב')
    return folder, record


def validate_source(company, source, source_url):
    from .index_service import index_service
    row = next((r for r in index_service.get_indexes(company) if r['name'] == source), None)
    from .chrome_sources import article_in_source
    if not row or row.get('kind') != 'content' or not article_in_source(source_url, row.get('start_urls', [])):
        raise ValueError('הצרופה אינה שייכת למקור שנבחר')


def begin(company, source, filename, size, source_url):
    validate_source(company, source, source_url)
    display = Path(filename.replace('\\', '/')).name[:200]
    ext = Path(display).suffix.lower()
    if ext not in {'.pdf', '.docx', '.xlsx', '.csv', '.pptx', '.ppt', '.odp', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.mp4', '.webm', '.mov', '.m4v'}:
        raise ValueError('פורמט הצרופה אינו נתמך; הקישור נשמר בדוח')
    if not 0 < size <= (FILE_LIMIT if ext in {'.mp4', '.webm', '.mov', '.m4v'} else 50_000_000):
        raise ValueError('הצרופה חורגת ממגבלת הגודל')
    with LOCK:
        directory = root(company)
        active = 0
        reserved = 0
        for meta in directory.glob('*/meta.json'):
            record = json.loads(meta.read_text(encoding='utf-8'))
            if time.time() - record['updated_at'] > TTL:
                # Delete only our exact spool files inside a verified job directory.
                meta.with_name('data.part').unlink(missing_ok=True)
                meta.unlink(missing_ok=True)
            elif not record.get('result'):
                active += 1
                reserved += max(0, record['size'] - record['offset'])
        if active >= 4:
            raise ValueError('יש העברות קבצים ממתינות; נסו שוב מאוחר יותר')
        require_space(company, size + reserved)
        transfer = uuid.uuid4().hex
        folder = directory / transfer
        folder.mkdir()
        (folder / 'data.part').touch()
        atomic_json(folder / 'meta.json', {'company': company, 'source': source,
                    'filename': display, 'size': size, 'source_url': source_url,
                    'updated_at': time.time(), 'offset': 0})
        return {'id': transfer, 'offset': 0, 'chunk_size': CHUNK_LIMIT}


def append(company, source, transfer, offset, data):
    if not data or len(data) > CHUNK_LIMIT or offset < 0:
        raise ValueError('מקטע קובץ אינו תקין')
    with LOCK:
        folder, record = load(company, source, transfer)
        path = folder / 'data.part'
        current = path.stat().st_size
        if record.get('result') or offset + len(data) > record['size']:
            raise ValueError('מקטע קובץ חורג מהגודל המוצהר')
        if offset < current:
            with path.open('rb') as handle:
                handle.seek(offset)
                if handle.read(len(data)) == data and offset + len(data) <= current:
                    return {'offset': current}  # A lost ACK may safely be retried.
            raise ValueError('מקטע חוזר שונה מהקובץ שנשמר')
        if offset != current:
            raise ValueError('חסר מקטע קודם בקובץ')
        with path.open('ab') as handle:
            handle.write(data)
            handle.flush()
        record.update(offset=path.stat().st_size, updated_at=time.time())
        atomic_json(folder / 'meta.json', record)
        return {'offset': record['offset']}


def finish(company, source, transfer):
    with LOCK:
        folder, record = load(company, source, transfer)
        validate_source(company, source, record['source_url'])
        if record.get('result'):
            return record['result']
        path = folder / 'data.part'
        if path.stat().st_size != record['size']:
            raise ValueError('הקובץ טרם הועבר במלואו')
        with path.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        # Stable names prevent duplicated originals after a repeated crawl.
        existing = next((item for item in upload_service.list_uploads(company, source)
                         if item.get('sha256') == digest and item.get('migration_source_url') == record['source_url']), None)
        if existing:
            result = existing
        else:
            name = hashlib.sha256(record['source_url'].encode()).hexdigest()[:12] + '-' + digest[:12] + '-' + record['filename']
            result = upload_service.upload_history.save_original_upload(company, source, name, path)
        if result.get('status') != 'ready' or result.get('sha256') != digest:
            raise ValueError('שמירת הקובץ המקורי לא הושלמה; המקטעים נשמרו לניסיון חוזר')
        result['migration_source_url'] = record['source_url']
        result['migration_filename'] = record['filename']
        atomic_json(upload_service._folder(company, result['file_id']) / 'meta.json', result)
        record.update(result=result, updated_at=time.time())
        atomic_json(folder / 'meta.json', record)
        path.unlink(missing_ok=True)
        return result


def cancel(company, source, transfer):
    with LOCK:
        folder, record = load(company, source, transfer)
        if not record.get('result'):
            (folder / 'data.part').unlink(missing_ok=True)
            (folder / 'meta.json').unlink(missing_ok=True)
        return {'ok': True}
