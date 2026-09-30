"""Tenant media inventory, durable work queue and searchable, cited knowledge.

The active crawl/upload snapshot owns references. Assets outlive individual pages,
but completed work is visible only while at least one allowed reference still exists.
SQLite claims and generation fencing prevent stale workers resurrecting removed media.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import shutil
from urllib.parse import parse_qsl, urlsplit, urlunsplit, quote

from ..core.config import settings
from .catalog_storage import _company_id, atomic_json, active_company_dir
from .tenant_sources import contained, real_folder
from . import media_provider as provider

DEFAULTS = {'model': 'gemini-3.8-flash', 'daily_images': 200, 'daily_video_minutes': 60,
            'api_key': '', 'verified': False}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS assets (
 id TEXT PRIMARY KEY, identity TEXT NOT NULL, descriptor TEXT NOT NULL, refs TEXT NOT NULL,
 status TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 1, result TEXT, content_hash TEXT,
 processed REAL NOT NULL DEFAULT 0, checked REAL NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0,
 lease REAL NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', excluded INTEGER NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0, dirty INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, images INTEGER NOT NULL DEFAULT 0, seconds REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, result TEXT NOT NULL);
'''
_stop = threading.Event()
_worker = None
_sync_lock = threading.RLock()
reader_sources = ContextVar('media_reader_sources', default=None)


def root(cid):
    return Path(settings.STATE_ROOT) / 'media' / _company_id(cid)


_schema_lock = threading.Lock()
_schema_ready: set = set()


@contextmanager
def database(cid):
    folder = root(cid)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'media.sqlite3'
    fresh = not path.exists()
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        # Journal mode is a property of the file and the schema is idempotent, so both
        # are applied once per database (again if the file was removed), not per call.
        key = str(path)
        with _schema_lock:
            if fresh or key not in _schema_ready:
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript(SCHEMA)
                _schema_ready.add(key)
        with db:
            yield db
    finally:
        db.close()


def config(cid):
    try:
        saved = json.loads((root(cid) / 'config.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **saved}


def api_key(cid, cfg=None):
    from .ai_gateway import ai_gateway
    from ..schemas.ai import AiProvider
    cfg = cfg or config(cid)
    company = ai_gateway.get_company_ai_config(cid)
    return ai_gateway.resolve_api_key(AiProvider.GEMINI, cfg.get('api_key') or
                                     (company.api_key if company.provider == AiProvider.GEMINI else None))


def public_config(cid):
    cfg = config(cid)
    return {**{k: v for k, v in cfg.items() if k != 'api_key'}, 'has_key': bool(api_key(cid, cfg))}


def _save_config(cid, changes, *, keep_secrets=True):
    cfg = config(cid)
    for field in ('model', 'daily_images', 'daily_video_minutes', 'api_key'):
        if field in changes and changes[field] is not None:
            if field == 'api_key' and not changes[field] and keep_secrets:
                continue
            cfg[field] = changes[field]
    if not re.fullmatch(r'gemini-[a-zA-Z0-9.-]{1,80}', str(cfg['model'])):
        raise ValueError('מודל Gemini לא תקין')
    if not 1 <= int(cfg['daily_images']) <= 10000 or not 1 <= int(cfg['daily_video_minutes']) <= 1440:
        raise ValueError('מכסת המדיה אינה בטווח המותר')
    if cfg['model'] != config(cid)['model'] or cfg['api_key'] != config(cid)['api_key']:
        cfg['verified'] = False
    atomic_json(root(cid) / 'config.json', cfg)
    return public_config(cid)


class MediaSettings:
    def get_config(self, cid):
        return config(cid)

    def save_config(self, cid, changes, *, keep_secrets=True):
        return _save_config(cid, changes, keep_secrets=keep_secrets)


from .configuration_history import tracked
MediaSettings.save_config = tracked('media')(MediaSettings.save_config)
media_settings = MediaSettings()
save_config = media_settings.save_config


def verify(cid):
    cfg = config(cid)
    key = api_key(cid, cfg)
    if not key:
        raise provider.MediaError('חסר מפתח Gemini לפענוח מדיה')
    provider.test_connection(cfg, key)
    if config(cid) != cfg:
        raise provider.MediaError('ההגדרות השתנו במהלך הבדיקה; בדקו שוב את ההגדרות החדשות')
    cfg['verified'] = True
    atomic_json(root(cid) / 'config.json', cfg)
    return {'ok': True}


def _jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


_snapshot_lock = threading.Lock()
_snapshot_cache = {}
# A snapshot is rebuilt when any input that decides what may be shown changes (see
# _snapshot_inputs), and in any case after this long, which bounds how stale the one
# thing not fingerprinted -- whether a listed local file still exists -- can be.
SNAPSHOT_TTL_SEC = 30.0


def _stamp(path):
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _snapshot_inputs(cid, out_root):
    """Everything _media_snapshot reads that decides which media a company may show: its
    kinds and indexes, curation, the published catalog version, each folder's lists and
    its uploads. Comparing these costs a few stat() calls; rebuilding cost seconds."""
    from .index_service import index_service
    from .upload_service import list_uploads, uploads_root
    from .curation_service import _path as curation_path
    from .company_service import company_service
    base = active_company_dir(out_root or settings.OUT_ROOT, cid)
    folders = sorted(p.name for p in base.glob('*') if p.is_dir()) if base.exists() else []
    uploads = list_uploads(cid)
    return (str(base), tuple(company_service.company_data_types(cid)),
            json.dumps(index_service.get_indexes(cid), sort_keys=True, default=str),
            _stamp(curation_path(cid)),
            tuple((name, _stamp(base / name / 'media.jsonl'), _stamp(base / name / 'pages.jsonl'),
                   _stamp(base / name / 'products.jsonl')) for name in folders),
            json.dumps(uploads, sort_keys=True, default=str),
            tuple((u.get('file_id'), _stamp(uploads_root(cid) / str(u.get('file_id')) / 'media.jsonl'),
                   _stamp(uploads_root(cid) / str(u.get('file_id')) / f"original.{u.get('format')}")) for u in uploads))


def source_snapshot(cid, out_root=None):
    """Every media item the company's current sources list, as (index, item) pairs.
    Built on every media list, thumbnail, media search result and worker cycle, so the
    media part is kept per company until one of its inputs changes. Callers must not
    modify the returned items."""
    from .presentation_service import media_sources
    key = (cid, str(out_root or ''))
    inputs = _snapshot_inputs(cid, out_root)
    now = time.monotonic()
    with _snapshot_lock:
        cached = _snapshot_cache.get(key)
    if cached and cached[0] == inputs and now - cached[1] < SNAPSHOT_TTL_SEC:
        found = list(cached[2])
    else:
        found = _media_snapshot(cid, out_root)
        with _snapshot_lock:
            if len(_snapshot_cache) > 64:
                _snapshot_cache.clear()
            _snapshot_cache[key] = (inputs, now, list(found))
    # Presentation slides have their own state and are cheap to list; always current.
    found.extend(media_sources(cid, out_root))
    return found


def _media_snapshot(cid, out_root=None):
    from .index_service import index_service
    from .upload_service import list_uploads, uploads_root
    from .curation_service import load, page_curator, curate_products
    from .company_service import company_service
    from pipeline.crawler.media import document_media
    kinds = company_service.company_data_types(cid)
    from pipeline.crawler.utils import safe_filename
    indexes = {}
    for i in index_service.get_indexes(cid):
        if i['kind'] in kinds:
            indexes[i['name'].lower()] = i
            indexes[safe_filename(i['name']).lower()] = i
    curation = load(cid)
    curate_page = page_curator(curation)
    base = active_company_dir(out_root or settings.OUT_ROOT, cid)
    found = []
    for folder in sorted(base.glob('*')):
        index = indexes.get(folder.name.lower())
        if not index or not folder.is_dir():
            continue
        folder_real = real_folder(folder)
        inventory = _jsonl(folder / 'media.jsonl')
        if not (folder / 'media.jsonl').exists():
            # Existing image references become useful immediately, before a new crawl.
            for parent in _jsonl(folder / 'pages.jsonl') + _jsonl(folder / 'products.jsonl'):
                candidates = list(parent.get('images') or []) + list(parent.get('image_urls') or [])
                if parent.get('image_url'):
                    candidates.append(parent['image_url'])
                for candidate in candidates:
                    url = candidate.get('url') if isinstance(candidate, dict) else candidate
                    if url:
                        inventory.append({'url': url, 'source_url': parent.get('url', ''), 'kind': 'image',
                            'provider': 'direct', 'title': parent.get('title') or parent.get('product_name', ''),
                            'product_id': parent.get('doc_id') or parent.get('sku', '')})
        for row in inventory:
            source = row.get('source_url', '')
            if index['kind'] == 'content':
                if curate_page is not None and curate_page({'url': source, 'markdown': ''}) is None:
                    continue
            elif not curate_products(curation, [{'url': source, 'vendor': index['name'], 'sku': row.get('sku', '')}]):
                continue
            item = dict(row)
            if item.get('local_path'):
                path = contained(folder_real, item['local_path'])
                if path is None:
                    continue
                item['local_path'] = path
            found.append((index, item))
    for upload in list_uploads(cid):
        if upload.get('status') == 'failed':
            continue
        index = indexes.get(str(upload.get('index_name', '')).lower())
        if not index:
            continue
        folder = uploads_root(cid) / upload['file_id']
        folder_real = real_folder(folder)
        for item in _jsonl(folder / 'media.jsonl'):
            path = contained(folder_real, str(item.get('local_path', '')))
            if path is None:
                continue
            found.append((index, {**item, 'local_path': path, 'upload_id': upload['file_id']}))
        # Backfill previously uploaded PDFs and Word files without re-uploading them.
        if upload.get('format') in {'pdf', 'docx'} and not (folder / 'media.jsonl').exists() and index.get('media_enabled'):
            path = folder / f'original.{upload["format"]}'
            if path.is_file():
                from .upload_service import upload_url
                for item in document_media(path, upload_url(upload), upload.get('filename', '')):
                    found.append((index, {**item, 'upload_id': upload['file_id']}))
    return found


def _identity(item):
    # Source identity survives a new version; content hashes belong to the cache.
    return json.dumps([item['url'], item.get('part', ''), item.get('page'),
                       item.get('upload_id', '')], ensure_ascii=False)


def _reference_key(index, identity, ref):
    # Reusing video/image bytes never restores a removed page or slide citation.
    return (index.lower(), identity, ref.get('source_url', ''),
            ref.get('presentation_id', ''), ref.get('slide_id', ''))


def sync_sources(cid):
    with _sync_lock:
        snapshot = source_snapshot(cid)
        assets = {}
        for index, item in snapshot:
            identity = _identity(item)
            mid = hashlib.sha256((cid + identity).encode()).hexdigest()[:40]
            ref = {'index': index['name'], 'kind': index['kind'], 'enabled': bool(index.get('media_enabled')),
                   'source_url': item.get('source_url', ''), 'link_url': item.get('link_url', ''),
                   'title': item.get('title', ''), 'page': item.get('page'), 'paragraph': item.get('paragraph'),
                   'product_id': item.get('product_id') or (item.get('source_url', '') if index['kind'] == 'catalog' else ''), 'upload_id': item.get('upload_id', '')}
            ref.update({k: item.get(k) for k in ('presentation_id', 'slide_number', 'slide_id', 'document_name', 'content_part') if item.get(k) is not None})
            value = assets.setdefault(mid, {'identity': identity, 'descriptor': item, 'refs': []})
            if ref not in value['refs']:
                value['refs'].append(ref)
        with database(cid) as db:
            db.execute('BEGIN IMMEDIATE')
            known = {r['id']: r for r in db.execute('SELECT * FROM assets')}
            for mid, value in assets.items():
                refs = json.dumps(value['refs'], sort_keys=True, ensure_ascii=False)
                descriptor = json.dumps(value['descriptor'], ensure_ascii=False)
                active = any(r['enabled'] for r in value['refs'])
                old = known.get(mid)
                if not old:
                    status = 'pending' if active else 'disabled'
                    if value['descriptor'].get('provider') == 'unsupported':
                        status = 'unsupported'
                    db.execute('INSERT INTO assets(id,identity,descriptor,refs,status,error) VALUES(?,?,?,?,?,?)',
                        (mid, value['identity'], descriptor, refs, status, 'הטמעה זו אינה נתמכת' if status == 'unsupported' else ''))
                else:
                    status = old['status']
                    version_changed = value['descriptor'].get('document_hash') != json.loads(old['descriptor']).get('document_hash')
                    changed = refs != old['refs'] or version_changed
                    if version_changed and active:
                        status = 'pending'
                    if changed and status == 'processing':
                        status = 'pending'
                    if not active:
                        status = 'disabled'
                    elif status in {'removed', 'disabled'}:
                        status = 'ready' if old['result'] else 'pending'
                    db.execute('UPDATE assets SET descriptor=?,refs=?,status=?,generation=generation+?,dirty=MAX(dirty,?),next_attempt=CASE WHEN ? THEN 0 ELSE next_attempt END WHERE id=?',
                               (descriptor, refs, status, int(changed), int(changed), int(version_changed), mid))
            for mid in set(known) - set(assets):
                if known[mid]['status'] != 'removed':
                    db.execute("UPDATE assets SET refs='[]',status='removed',generation=generation+1,dirty=1 WHERE id=?", (mid,))
    return len(assets)


_SENSITIVE = re.compile(r'token|secret|sign|key|auth|credential|password|session|expires|policy', re.I)
_PUBLIC_PARAMETERS = frozenset({'v', 't', 'id', 'page', 'p', 'lang', 'width', 'height', 'w', 'h', 'format', 'quality', 'q'})


def safe_url(url):
    """Public citations never carry credentials, signed query strings or secret path components."""
    return _safe_url(str(url or ''))


# A pure function of the address, asked about the same addresses on every media list:
# three times per asset, some five thousand assets for a large tenant.
@lru_cache(maxsize=65536)
def _safe_url(url):
    from pipeline.crawler.media import youtube_url
    yt = youtube_url(url)
    if yt:
        return yt
    try:
        p = urlsplit(url)
        if p.scheme not in {'http', 'https'} or not p.hostname or p.username or p.password:
            return ''
        if _SENSITIVE.search(p.path) or any(_SENSITIVE.search(k) or k.lower() not in _PUBLIC_PARAMETERS for k, _ in parse_qsl(p.query)):
            return ''
        return urlunsplit((p.scheme, p.netloc, p.path, p.query, p.fragment))
    except ValueError:
        return ''


def citation(cid, mid, asset, ref, segment=None):
    segment = segment or {}
    source = safe_url(ref.get('source_url'))
    url = safe_url(asset.get('url'))
    protected = bool(asset.get('local_path')) or not url
    if protected:
        variant = 'thumbnail' if asset['kind'] == 'image' and not asset.get('upload_id') else 'file'
        url = f'/v1/media/companies/{quote(cid)}/{mid}/{variant}'
    if asset.get('provider') == 'presentation':
        url = f'/v1/presentations/companies/{quote(cid)}/{ref["presentation_id"]}/slides/{quote(ref["slide_id"], safe="")}'
    start = segment.get('start_seconds')
    if start is not None:
        url += ('&t=' if asset.get('provider') == 'youtube' else '#t=') + str(int(start))
    return {'media_id': mid, 'kind': asset['kind'], 'source_url': source or url,
            'index': ref['index'], 'source_kind': ref['kind'],
            'url': url, 'link_url': safe_url(ref.get('link_url')), 'title': safe_url(ref.get('title', '')) if str(ref.get('title', '')).startswith(('http:', 'https:')) else ref.get('title', ''),
            'page': ref.get('page'), 'paragraph': ref.get('paragraph'),
            'start_seconds': start, 'end_seconds': segment.get('end_seconds'),
            'method': segment.get('method', ''), 'requires_auth': protected,
            'product_id': safe_url(ref.get('product_id')) if str(ref.get('product_id', '')).startswith(('http:', 'https:')) else ref.get('product_id', ''),
            **{k: ref[k] for k in ('presentation_id', 'slide_number', 'slide_id', 'document_name', 'content_part') if k in ref}}


def list_assets(cid, index=None, sources=None):
    allowed = None if sources is None else {s.lower() for s in sources}
    live = {_reference_key(source['name'], _identity(item), item) for source, item in source_snapshot(cid)}
    # One listing of the previews folder, not a stat for each of some five thousand assets.
    try:
        previews = set(os.listdir(root(cid) / 'previews'))
    except OSError:
        previews = set()
    items = []
    with database(cid) as db:
        for row in db.execute("SELECT * FROM assets WHERE status!='removed' ORDER BY id"):
            refs = [r for r in json.loads(row['refs']) if (not index or r['index'].lower() == index.lower())
                    and (allowed is None or r['index'].lower() in allowed)
                    and _reference_key(r['index'], row['identity'], r) in live]
            if not refs:
                continue
            asset = json.loads(row['descriptor'])
            items.append({'id': row['id'], 'kind': asset['kind'], 'status': 'excluded' if row['excluded'] else row['status'],
                          'error': row['error'], 'processed': row['processed'], 'refs': [citation(cid, row['id'], asset, r) for r in refs],
                          'result': json.loads(row['result']) if row['result'] else None,
                          'thumbnail_url': f'/v1/media/companies/{cid}/{row["id"]}/thumbnail' if f'{row["id"]}.jpg' in previews else None})
    return items


def get_asset(cid, mid, sources=None):
    if not re.fullmatch(r'[a-f0-9]{40}', mid):
        raise KeyError(mid)
    with database(cid) as db:
        row = db.execute("SELECT * FROM assets WHERE id=? AND status!='removed'", (mid,)).fetchone()
    if row is None:
        raise KeyError(mid)
    refs = json.loads(row['refs'])
    live = {_reference_key(source['name'], _identity(item), item) for source, item in source_snapshot(cid)}
    refs = [r for r in refs if _reference_key(r['index'], row['identity'], r) in live]
    if not refs:
        raise KeyError(mid)
    if sources is not None and not any(r['index'].lower() in {s.lower() for s in sources} for r in refs):
        raise PermissionError('אין הרשאה למקור זה')
    return dict(row)


def filter_response(response, cid, doc_type=''):
    """Publication failure or a late worker must never expose excluded/stale media."""
    if not cid:
        # Global catalog consumers do not gain access to tenant media files.
        response.results = [r for r in response.results if r.doc_type != 'media' and not any(c.get('presentation_id') for c in r.citations)]
        response.related = [r for r in response.related if r.doc_type != 'media' and not any(c.get('presentation_id') for c in r.citations)]
    else:
        sources = reader_sources.get()
        allowed_sources = None if sources is None else {s.lower() for s in sources}
        wanted_media = any(r.doc_type == 'media' for r in response.results + response.related)
        allowed_ids = {r['doc_id'] for r in search_rows(cid)} if wanted_media else set()
        from .company_service import company_service, doc_types_for
        allowed_types = doc_types_for(company_service.company_data_types(cid))
        from .presentation_service import pages as presentation_pages
        from .content_documents import rows_for_page
        presentation_ids = {r['doc_id'] for vendor, page in presentation_pages(cid)
                            for r in rows_for_page(page, company_id=cid, vendor=vendor)} if any(c.get('presentation_id') for item in response.results + response.related for c in item.citations) else set()
        def visible(item):
            if doc_type and item.doc_type != doc_type:
                return False
            if item.doc_type == 'media':
                return item.doc_id in allowed_ids and (allowed_sources is None or item.vendor.lower() in allowed_sources)
            if any(c.get('presentation_id') for c in item.citations):
                return item.doc_id in presentation_ids and (allowed_sources is None or item.vendor.lower() in allowed_sources)
            return item.doc_type in allowed_types
        response.results = [r for r in response.results if visible(r)]
        response.related = [r for r in response.related if visible(r)]
    response.count = len(response.results)
    response.total = len(response.results)
    return response


def action(cid, mid, operation):
    get_asset(cid, mid)
    with database(cid) as db:
        if operation == 'exclude':
            db.execute('UPDATE assets SET excluded=1,generation=generation+1,dirty=1 WHERE id=?', (mid,))
        elif operation == 'retry':
            db.execute("UPDATE assets SET excluded=0,status='pending',generation=generation+1,next_attempt=0,checked=0,error='',dirty=1 WHERE id=?", (mid,))
        else:
            raise ValueError('פעולה לא מוכרת')


def usage(cid):
    with database(cid) as db:
        row = db.execute('SELECT * FROM usage WHERE day=?', (_day(),)).fetchone()
    return dict(row) if row else {'day': _day(), 'images': 0, 'seconds': 0}


def _day():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def _claim(cid):
    cfg = config(cid)
    if not cfg.get('verified') or not api_key(cid, cfg):
        return None
    now = time.time()
    with database(cid) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("UPDATE assets SET status='pending',generation=generation+1 WHERE status='processing' AND lease<?", (now,))
        for row in db.execute("SELECT * FROM assets WHERE excluded=0 AND status IN ('pending','ready','failed','quota') AND next_attempt<=? ORDER BY checked,id", (now,)).fetchall():
            if not any(r['enabled'] for r in json.loads(row['refs'])):
                continue
            asset = json.loads(row['descriptor'])
            interval = 30 * 86400 if asset['provider'] == 'youtube' else 86400
            if row['checked'] and now - row['checked'] < interval and row['status'] == 'ready':
                continue
            db.execute("UPDATE assets SET status='processing',lease=?,generation=generation+1 WHERE id=?", (now + 1800, row['id']))
            return {**dict(row), 'generation': row['generation'] + 1}
    return None


def _reserve(cid, image, seconds):
    cfg = config(cid)
    with database(cid) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR IGNORE INTO usage(day) VALUES(?)', (_day(),))
        used = db.execute('SELECT * FROM usage WHERE day=?', (_day(),)).fetchone()
        if used['images'] + image > cfg['daily_images'] or used['seconds'] + seconds > cfg['daily_video_minutes'] * 60:
            return False
        db.execute('UPDATE usage SET images=images+?,seconds=seconds+? WHERE day=?', (image, seconds, _day()))
    return True


def process_one(cid):
    row = _claim(cid)
    if not row:
        return False
    asset = json.loads(row['descriptor'])
    cfg = config(cid)
    try:
        required = provider.IMAGE_LIMIT if asset['kind'] == 'image' else provider.VIDEO_LIMIT
        if asset.get('local_path') and asset['provider'] not in {'pdf', 'docx'}:
            required = min(required, Path(asset['local_path']).stat().st_size)
        if asset['provider'] == 'youtube':
            required = 0
        require_space(cid, required)
        with tempfile.TemporaryDirectory(prefix='media-', dir=_temporary_root(cid)) as tmp:
            path = Path(tmp) / 'input.bin'
            info = {}
            if asset['provider'] == 'youtube':
                from ..core.http_safety import public_http_get
                response = public_http_get(asset['url'], max_bytes=4_000_000)
                response.raise_for_status()
                match = re.search(r'"lengthSeconds"\s*:\s*"(\d+)"', response.text)
                if not match or '"isLiveContent":true' in response.text:
                    raise provider.MediaError('לא ניתן לאמת משך סרטון ציבורי; שידורים חיים אינם נתמכים')
                seconds = int(match.group(1))
                if not 0 < seconds <= provider.VIDEO_SECONDS:
                    raise provider.MediaError('הסרטון ארוך מ־30 דקות')
                info = {'seconds': seconds}
                revision = f'manual-{row["generation"]}' if not row['checked'] and row['result'] else str(int(time.time() // (30 * 86400)))
                digest = hashlib.sha256(f'{asset["url"]}:{revision}'.encode()).hexdigest()
                path = None
            else:
                if asset.get('local_path'):
                    info = provider.prepare_local(asset, path)
                else:
                    from ..core.http_safety import public_http_get
                    with path.open('wb') as output:
                        response = public_http_get(asset['url'], output=output,
                            max_bytes=provider.IMAGE_LIMIT if asset['kind'] == 'image' else provider.VIDEO_LIMIT, timeout=30)
                    response.raise_for_status()
                    info = provider.inspect_file(path, asset['kind'])
                with path.open('rb') as handle:
                    digest = hashlib.file_digest(handle, 'sha256').hexdigest()
            cache_key = hashlib.sha256(f'{digest}:{asset["kind"]}:{cfg["model"]}:{provider.EXTRACTOR_VERSION}'.encode()).hexdigest()
            with database(cid) as db:
                cached = db.execute('SELECT result FROM cache WHERE key=?', (cache_key,)).fetchone()
            if cached:
                result = json.loads(cached['result'])
            else:
                if not _reserve(cid, int(asset['kind'] == 'image'), info.get('seconds', 0)):
                    with database(cid) as db:
                        db.execute("UPDATE assets SET status='quota',next_attempt=?,error=? WHERE id=? AND generation=? AND status='processing'",
                            (time.time() + 300, 'ממתין לחידוש המכסה היומית (UTC)', row['id'], row['generation']))
                    return True
                result = provider.extract(asset, cfg, api_key(cid, cfg), path, info)
            # Only a complete, validated result is cached and published.
            if path is not None and asset['kind'] == 'image':
                preview = root(cid) / 'previews'
                preview.mkdir(exist_ok=True)
                provider.thumbnail(path, Path(tmp) / 'preview.jpg')
            with database(cid) as db:
                db.execute('INSERT OR REPLACE INTO cache VALUES(?,?)', (cache_key, json.dumps(result, ensure_ascii=False)))
                updated = db.execute("UPDATE assets SET status='ready',result=?,content_hash=?,processed=?,checked=?,error='',next_attempt=0,attempts=attempts+?,dirty=1 WHERE id=? AND generation=? AND excluded=0 AND status='processing'",
                    (json.dumps(result, ensure_ascii=False), digest, time.time(), time.time(), int(not cached), row['id'], row['generation']))
                if updated.rowcount and (Path(tmp) / 'preview.jpg').exists():
                    (Path(tmp) / 'preview.jpg').replace(preview / f'{row["id"]}.jpg')
    except Exception as exc:
        error = str(exc) if isinstance(exc, provider.MediaError) else 'לא ניתן לקרוא או לעבד את מקור המדיה'
        with database(cid) as db:
            db.execute("UPDATE assets SET status='failed',error=?,next_attempt=?,attempts=attempts+1 WHERE id=? AND generation=? AND status='processing'",
                       (error, time.time() + min(86400, 300 * 2 ** min(row['attempts'], 8)), row['id'], row['generation']))
    return True


def _temporary_root(cid):
    folder = Path(settings.STATE_ROOT) / 'media_tmp' / _company_id(cid)
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder)


def require_space(cid, size):
    if shutil.disk_usage(_temporary_root(cid)).free < size + 64_000_000:
        raise provider.MediaError('אין די מקום פנוי לעיבוד המדיה; פנו מקום ונסו שוב')


def search_rows(cid, out_root=None):
    from .content_documents import _split_long
    # Check live ownership again during every publication, including candidate crawl snapshots.
    snapshot = source_snapshot(cid, out_root)
    allowed = {_reference_key(i['name'], _identity(item), item) for i, item in snapshot if i.get('media_enabled')}
    rows = []
    with database(cid) as db:
        for record in db.execute("SELECT * FROM assets WHERE result IS NOT NULL AND excluded=0 AND status NOT IN ('removed','disabled')"):
            asset = json.loads(record['descriptor'])
            for ref in json.loads(record['refs']):
                if _reference_key(ref['index'], record['identity'], ref) not in allowed:
                    continue
                result = json.loads(record['result'])
                for n, segment in enumerate(result['segments']):
                    cited = citation(cid, record['id'], asset, ref, segment)
                    text = '\n\n'.join(f'{label}: {segment[key]}' for key, label in
                        [('original_text', 'מקור'), ('visual_description', 'תיאור חזותי'), ('hebrew_text', 'מידע בעברית'), ('uncertainties', 'אי־ודאות')]
                        if segment.get(key))
                    for part, piece in enumerate(_split_long(text)):
                        ref_id = hashlib.sha256(json.dumps(ref, sort_keys=True).encode()).hexdigest()[:16]
                        rows.append({'doc_id': f'media:{cid}:{record["id"]}:{ref_id}:{n}:{part}', 'company_id': cid,
                            'vendor': ref['index'], 'doc_type': 'media', 'product_name': ref.get('title') or 'מדיה',
                            'description': piece, 'url': cited['source_url'], 'media': [cited], 'citations': [cited],
                            'raw_data': {'media': [cited], 'citations': [cited], 'source_kind': ref['kind'],
                                         'content_hash': record['content_hash'], 'heading': ref.get('title', ''), 'chunk': f'{n}:{part}'}})
    return rows


def export_tenant(cid):
    with database(cid) as db:
        db.execute('BEGIN')
        return {table: [dict(row) for row in db.execute(f'SELECT * FROM {table}')]
                for table in ('assets', 'usage', 'cache')}


def restore_export(snapshot, target):
    """Rebuild a verified backup into a NEW staging database, never a live database.

    After a full company restore sync_sources rebinds stored local paths to the
    restored catalog/uploads. No interrupted processing claim is resumed as owned.
    """
    target = Path(target)
    if target.exists():
        raise ValueError('Media restore requires a new staging database')
    target.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidental replacement even with concurrent callers.
    with target.open('xb'):
        pass
    db = sqlite3.connect(target)
    try:
        db.executescript(SCHEMA)
        with db:
            for table in ('assets', 'usage', 'cache'):
                columns = [row[1] for row in db.execute(f'PRAGMA table_info({table})')]
                for row in snapshot.get(table, []):
                    if set(row) != set(columns):
                        raise ValueError('Unsupported media backup schema')
                    db.execute(f'INSERT INTO {table} ({",".join(columns)}) VALUES ({",".join("?" for _ in columns)})',
                               [row[column] for column in columns])
            db.execute("UPDATE assets SET status='pending',lease=0,generation=generation+1 WHERE status='processing'")
            db.execute('UPDATE assets SET dirty=1')
    finally:
        db.close()


# While a backlog of media is being processed, the worker publishes the results together
# at most this often, instead of a full company publish after every single asset.
MEDIA_PUBLISH_INTERVAL_SEC = 60.0
_last_publish: dict = {}


def publish_dirty(cid, *, force=False):
    """Publishes changed media results. A person's action passes `force` and is published
    at once; the worker's are batched while more media is waiting, and the last result
    is published as soon as the backlog is done. Excluded media is filtered at search
    time as well, so a batch never delays hiding it."""
    with database(cid) as db:
        dirty = [(r['id'], r['generation']) for r in db.execute('SELECT id,generation FROM assets WHERE dirty=1')]
        waiting = db.execute("SELECT count(*) FROM assets WHERE excluded=0 AND status IN ('pending','processing')").fetchone()[0] if dirty else 0
    if not dirty:
        return
    if not force and waiting and time.monotonic() - _last_publish.get(cid, float('-inf')) < MEDIA_PUBLISH_INTERVAL_SEC:
        return
    _last_publish[cid] = time.monotonic()
    from .company_publish import publish_company
    result = publish_company(cid)
    if result.get('published'):
        with database(cid) as db:
            for mid, generation in dirty:
                db.execute('UPDATE assets SET dirty=0 WHERE id=? AND generation=?', (mid, generation))


def _run():
    import logging
    from .crawler_process import crawler_lease
    try:
        with crawler_lease(Path(settings.STATE_ROOT) / 'media-worker.lock'):
            # Holding the process lease proves earlier processing claims have no live owner.
            for folder in (Path(settings.STATE_ROOT) / 'media').glob('*'):
                if folder.is_dir() and (folder / 'media.sqlite3').is_file():
                    with database(folder.name) as db:
                        db.execute("UPDATE assets SET status='pending',lease=0,generation=generation+1 WHERE status='processing'")
            _run_owned()
    except Exception:
        logging.getLogger(__name__).warning('Media worker lease unavailable; no duplicate worker started')


def _run_owned():
    import logging
    from .company_service import company_service
    while not _stop.is_set():
        worked = False
        for company in company_service.list_companies():
            if _stop.is_set():
                break
            if not company.get('active', True):
                continue
            cid = company['company_id']
            try:
                from . import presentation_service
                presentation_service.tick(cid)
                presentation_service.publish_dirty(cid)
                sync_sources(cid)
                worked = process_one(cid) or worked
                publish_dirty(cid)
            except Exception:
                logging.getLogger(__name__).warning('Media cycle failed for company %s; retry scheduled', cid)
        _stop.wait(1 if worked else 30)


def start():
    global _worker
    from .presentation_service import jobs_root
    jobs_root().mkdir(parents=True, exist_ok=True)
    jobs_root().chmod(0o1777)
    if _worker is None or not _worker.is_alive():
        _stop.clear()
        _worker = threading.Thread(target=_run, name='indexify-media', daemon=True)
        _worker.start()


def stop():
    _stop.set()
