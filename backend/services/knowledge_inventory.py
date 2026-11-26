"""Display saved browser articles and native migration files without indexing them."""
from functools import lru_cache
import json
from pathlib import Path
from xml.etree import ElementTree
import zipfile

from . import upload_service
from .knowledge_migration import public_url


@lru_cache(maxsize=2048)
def _article(path, modified, size):
    try:
        with zipfile.ZipFile(path) as archive:
            modern = 'indexify/article.json' in archive.namelist()
            info = archive.getinfo('indexify/article.json' if modern else 'word/document.xml')
            if info.file_size > 4_000_000:
                return {}
            raw = archive.read(info)
            if modern:
                record = json.loads(raw)
            else:
                if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
                    return {}
                root = ElementTree.fromstring(raw)  # noqa: S314 - bounded, DTD/entities refused above
                lines = [node.text or '' for node in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')]
                record = {'title': lines[0], 'url': lines[1]} if len(lines) >= 2 else {}
            if not isinstance(record, dict):
                return {}
            return {'title': str(record.get('title', ''))[:1000], 'url': public_url(record.get('url', ''))}
    except (OSError, ValueError, KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        return {}


def inventory(company, allowed_names):
    allowed = {name.lower() for name in allowed_names}
    originals, captures = [], []
    for meta in upload_service.list_uploads(company):
        if meta.get('status') != 'ready' or str(meta.get('index_name', '')).lower() not in allowed:
            continue
        common = {'id': meta['file_id'], 'index': meta['index_name'], 'uploaded_at': meta.get('uploaded_at', 0)}
        if meta.get('migration_only'):
            originals.append({**common, 'filename': meta.get('migration_filename') or meta['filename'],
                              'format': meta['format'], 'size': meta['size'],
                              'source_url': public_url(meta.get('migration_source_url', ''))})
        elif str(meta.get('filename', '')).startswith('browser-') and meta.get('format') == 'docx':
            path = upload_service._folder(company, meta['file_id']) / 'original.docx'
            try:
                stat = path.stat()
                record = _article(str(path), stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue
            if record.get('title'):
                captures.append({**common, **record})
    return {'originals': originals, 'captures': captures}


def original(company, file_id, allowed_names):
    meta = upload_service.get_upload(company, file_id)
    if (not meta.get('migration_only') or meta.get('status') != 'ready'
            or str(meta.get('index_name', '')).lower() not in {name.lower() for name in allowed_names}):
        raise upload_service.UploadError('הקובץ אינו זמין', 404)
    folder = upload_service._folder(company, file_id).resolve()
    path = (folder / meta['original']).resolve()
    if path.parent != folder or not path.is_file():
        raise upload_service.UploadError('הקובץ אינו זמין', 404)
    return path, Path(meta.get('migration_filename') or meta['filename']).name
