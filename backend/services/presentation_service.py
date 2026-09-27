"""Durable presentation preparation and slide citations; rendering uses an offline sidecar."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import time
from urllib.parse import quote

from ..core.config import settings
from .catalog_storage import _company_id, active_company_dir, atomic_json
from pipeline.crawler import presentations as parser

_lock = threading.RLock()


def root(cid):
    return Path(settings.STATE_ROOT) / 'presentations' / _company_id(cid)


def jobs_root():
    return Path(os.environ.get('PRESENTATION_JOBS_ROOT') or Path(settings.STATE_ROOT) / 'media_tmp' / 'presentation-jobs')


def _load(path, fallback=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return fallback if fallback is not None else {}


def _jsonl(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _copy_final(source, target):
    temporary = target.with_suffix(target.suffix + '.tmp')
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def identity(cid, index, url):
    return hashlib.sha256(f'{cid}:{index.lower()}:{url}'.encode()).hexdigest()[:40]


def sources(cid, out_root=None):
    from .index_service import index_service
    from .company_service import company_service
    from .upload_service import list_uploads, uploads_root, upload_url
    from .curation_service import load, page_curator, curate_products
    from pipeline.crawler.utils import safe_filename
    kinds = company_service.company_data_types(cid)
    indexes = {i['name'].lower(): i for i in index_service.get_indexes(cid) if i['kind'] in kinds}
    folders = {safe_filename(i['name']).lower(): i for i in indexes.values()}
    found = []
    curation = load(cid)
    curate = page_curator(curation)
    for folder in active_company_dir(out_root or settings.OUT_ROOT, cid).glob('*'):
        index = folders.get(folder.name.lower())
        if not index or not folder.is_dir():
            continue
        for item in _jsonl(folder / 'presentations.jsonl'):
            if curate and curate({'url': item['url'], 'markdown': ''}) is None:
                continue
            if index['kind'] == 'catalog' and not curate_products(curation, [{'url': item['url'], 'vendor': index['name']} ]):
                continue
            value = {**item, 'index': index['name'], 'kind': index['kind']}
            if item.get('local_path'):
                path = (folder / item['local_path']).resolve()
                if not path.is_relative_to(folder.resolve()) or not path.is_file():
                    continue
                value['path'] = str(path)
            found.append(value)
    for meta in list_uploads(cid):
        if not meta.get('presentation'):
            continue
        index = indexes.get(meta['index_name'].lower())
        if not index:
            continue
        folder = uploads_root(cid) / meta['file_id']
        path = (folder / meta['original']).resolve()
        if path.is_relative_to(folder.resolve()) and path.is_file():
            found.append({'url': upload_url(meta), 'path': str(path), 'index': index['name'], 'kind': index['kind'],
                          'title': meta['filename'], 'upload_id': meta['file_id'], 'product_id': meta.get('product_id', '')})
    for source in found:
        source['id'] = identity(cid, source['index'], source['url'])
        if not source.get('path'):
            saved = _load(root(cid) / source['id'] / 'state.json').get('downloaded', '')
            if saved:
                path = (root(cid) / source['id'] / saved).resolve()
                if path.is_relative_to((root(cid) / source['id']).resolve()) and path.is_file():
                    source['path'] = str(path)
    return found


def records(cid, out_root=None, allowed_sources=None):
    allowed = None if allowed_sources is None else {s.lower() for s in allowed_sources}
    for source in sources(cid, out_root):
        if allowed is not None and source['index'].lower() not in allowed:
            continue
        record = _load(root(cid) / source['id'] / 'state.json')
        if record:
            # Backups are portable: persisted preview paths are resolved under the restored tenant.
            for field in ('active', 'visual'):
                version = record.get(field)
                if not version:
                    continue
                folder = root(cid) / source['id'] / version['hash']
                if (folder / 'render.pdf').is_file():
                    version['render'] = str(folder / 'render.pdf')
                if (folder / 'normalized.pptx').is_file():
                    version['path'] = str(folder / 'normalized.pptx')
                elif (folder / Path(version['path']).name).is_file():
                    version['path'] = str(folder / Path(version['path']).name)
                elif source.get('path'):
                    old_path = Path(source['path']).parent / Path(version['path']).name
                    if old_path.is_file():
                        version['path'] = str(old_path)
            yield source, record


def _submit(cid, source, digest):
    key = hashlib.sha256(f'{cid}:{source["id"]}:{digest}:render-v1'.encode()).hexdigest()
    folder = jobs_root() / key
    jobs_root().mkdir(parents=True, exist_ok=True)
    jobs_root().chmod(0o1777)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / 'request.json').exists():
        # Only bounded source bytes enter the offline worker's volume. No tenant settings.
        folder.chmod(0o777)
        suffix = Path(source['path']).suffix.lower()
        target = folder / ('input' + suffix)
        if shutil.disk_usage(folder).free < Path(source['path']).stat().st_size + 64_000_000:
            raise parser.DocumentError('אין די מקום להכנת המצגת')
        shutil.copyfile(source['path'], target)
        atomic_json(folder / 'request.json', {'input': target.name, 'max_slides': parser.MAX_SLIDES})
    return folder


def _consume(cid, source, record, folder):
    result = _load(folder / 'result.json')
    if not result:
        record.update(status='waiting_renderer', error='ממתין לרכיב המרת המצגות')
        return
    if not result.get('ok'):
        raise parser.DocumentError(result.get('error') or 'המרת המצגת נכשלה')
    version = root(cid) / source['id'] / record['candidate_hash']
    version.mkdir(parents=True, exist_ok=True)
    pdf = folder / 'render.pdf'
    normalized = folder / 'normalized.pptx'
    if not pdf.is_file() or pdf.is_symlink() or pdf.stat().st_size > 300_000_000:
        raise parser.DocumentError('ההמרה לא החזירה תצוגה תקינה')
    active = record.get('active') or {}
    if record.get('legacy'):
        if not normalized.is_file() or normalized.is_symlink():
            raise parser.DocumentError('חסר קובץ מצגת מנורמל')
        slides = parser.parse(normalized)
        _copy_final(normalized, version / 'normalized.pptx')
        active = {'hash': record['candidate_hash'], 'slides': slides, 'path': str(version / 'normalized.pptx')}
    from pypdf import PdfReader
    if len(PdfReader(str(pdf)).pages) != len(active.get('slides', [])):
        raise parser.DocumentError('מספר השקופיות בתצוגה אינו תואם למקור; התצוגה לא פורסמה')
    _copy_final(pdf, version / 'render.pdf')
    active['render'] = str(version / 'render.pdf')
    record.update(active=active, visual=dict(active), status='ready', error='', dirty=True)
    # This directory is exclusively a generated job under the dedicated temporary root.
    if folder.resolve().parent == jobs_root().resolve() and len(folder.name) == 64:
        shutil.rmtree(folder)


def tick(cid):
    """Prepare text immediately, then poll the restart-safe converter. No Gemini calls."""
    with _lock:
        for source in sources(cid):
            state_path = root(cid) / source['id'] / 'state.json'
            record = _load(state_path)
            previous = json.dumps(record, sort_keys=True)
            try:
                if record.pop('download_requested', False):
                    import tempfile
                    from .media_service import require_space, _temporary_root
                    require_space(cid, parser.MAX_BYTES)
                    with tempfile.TemporaryDirectory(dir=_temporary_root(cid)) as temporary:
                        fetched = parser.fetch(source['url'], temporary)
                        target = root(cid) / source['id'] / ('retrieved' + fetched.suffix)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        _copy_final(fetched, target)
                        source['path'] = str(target)
                        record['downloaded'] = target.name
                if not source.get('path'):
                    if record.get('error') != source.get('error'):
                        atomic_json(state_path, {**record, 'source': source, 'status': 'failed', 'error': source.get('error', 'המקור אינו נגיש')})
                    continue
                path = Path(source['path'])
                stamp = [str(path), path.stat().st_size, path.stat().st_mtime_ns]
                if stamp != record.get('stamp'):
                    with path.open('rb') as handle:
                        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
                    if digest != record.get('candidate_hash'):
                        slides = parser.parse(path)
                        retained = root(cid) / source['id'] / digest / ('original' + path.suffix.lower())
                        retained.parent.mkdir(parents=True, exist_ok=True)
                        if not retained.is_file():
                            if shutil.disk_usage(retained.parent).free < path.stat().st_size + 64_000_000:
                                raise parser.DocumentError('אין די מקום לשמירת גרסת המצגת')
                            _copy_final(path, retained)
                        record.update(candidate_hash=digest, legacy=slides is None, status='pending', error='', next_attempt=0)
                        if slides is not None:
                            record.update(active={'hash': digest, 'slides': slides, 'path': str(retained)}, dirty=True)
                    record.update(stamp=stamp, source=source)
                if record.get('status') != 'ready' and time.time() >= record.get('next_attempt', 0):
                    job = _submit(cid, source, record['candidate_hash'])
                    if record.get('status') == 'failed':
                        (job / 'result.json').unlink(missing_ok=True)
                    _consume(cid, source, record, job)
                if json.dumps(record, sort_keys=True) != previous:
                    atomic_json(state_path, record)
            except Exception as exc:
                record.update(source=source, status='failed', error=str(exc) if isinstance(exc, parser.DocumentError) else 'לא ניתן להכין את המצגת', next_attempt=time.time() + 300)
                # A failed new version does not remove previously published knowledge.
                atomic_json(state_path, record)


def citation(cid, source, slide, part='slide'):
    from .media_service import safe_url
    url = f'/v1/presentations/companies/{quote(cid)}/{source["id"]}/slides/{quote(slide["slide_id"], safe="")}'
    return {'kind': 'image', 'presentation_id': source['id'], 'document_name': source.get('title', ''),
            'title': slide.get('title') or source.get('title', ''), 'slide_number': slide['slide_number'],
            'slide_id': slide['slide_id'], 'content_part': part, 'source_url': safe_url(source['url']) or url,
            'url': url, 'requires_auth': True, 'method': 'document_text' if part != 'media' else 'vision',
            'source_kind': source['kind'], 'index': source['index'], 'product_id': source.get('product_id', '')}


def pages(cid, out_root=None):
    result = []
    for source, record in records(cid, out_root):
        for slide in (record.get('active') or {}).get('slides', []):
            for part, text in [('slide', slide['text']), ('speaker_notes', slide['notes'])]:
                if not text.strip():
                    continue
                cited = citation(cid, source, slide, part)
                label = 'הערות מרצה' if part == 'speaker_notes' else 'שקופית'
                result.append((source['index'], {'url': f'presentation:{source["id"]}:{slide["slide_id"]}:{part}',
                    'title': f'{source.get("title", "")} · {label} {slide["slide_number"]}', 'markdown': text,
                    'content_hash': slide['content_hash'], 'source_kind': source['kind'], 'word_count': len(text.split()),
                    'citations': [cited], 'presentation_id': source['id'], 'links': slide['links']}))
    return result


def media_sources(cid, out_root=None):
    from .index_service import index_service
    from pipeline.crawler.media import youtube_url, VIDEO_EXTENSIONS
    indexes = {i['name'].lower(): i for i in index_service.get_indexes(cid)}
    result = []
    for source, record in records(cid, out_root):
        active = record.get('active') or {}
        visual = record.get('visual') or active
        for slide in active.get('slides', []):
            common = {'source_url': source['url'], 'title': source.get('title', ''), 'presentation_id': source['id'],
                      'slide_id': slide['slide_id'], 'slide_number': slide['slide_number'], 'document_name': source.get('title', ''),
                      'document_hash': active['hash'], 'product_id': source.get('product_id', ''), 'content_part': 'media'}
            visual_slide = next((s for s in visual.get('slides', []) if s['slide_id'] == slide['slide_id']), None)
            if visual_slide and visual.get('render') and Path(visual['render']).is_file():
                result.append((indexes[source['index'].lower()], {**common, 'document_hash': visual['hash'], 'url': f'presentation:{source["id"]}:{slide["slide_id"]}',
                    'kind': 'image', 'provider': 'presentation', 'local_path': visual['render'], 'render_page': visual_slide['render_page']}))
            videos = list(slide['videos'])
            videos += [{'url': link} for link in slide['links'] if youtube_url(link) or Path(link.split('?', 1)[0]).suffix.lower() in VIDEO_EXTENSIONS]
            for video in {json.dumps(v, sort_keys=True): v for v in videos}.values():
                item = {**common, 'kind': 'video'}
                if video.get('part'):
                    item.update(url=f'presentation:{source["id"]}:{slide["slide_id"]}:{video["part"]}',
                                provider='presentation_video', local_path=active['path'], part=video['part'])
                else:
                    item.update(url=youtube_url(video['url']) or video['url'], provider='youtube' if youtube_url(video['url']) else 'direct')
                result.append((indexes[source['index'].lower()], item))
    return result


def inventory(cid, index='', allowed_sources=None):
    return [{'id': source['id'], 'title': source.get('title', ''), 'index': source['index'], 'status': record['status'],
             'error': record.get('error', ''), 'slides': [{**citation(cid, source, slide), 'notes': slide['notes'], 'text': slide['text'],
                                                       'preview_ready': bool(_visual_slide(record, slide['slide_id']))}
                                                      for slide in (record.get('active') or {}).get('slides', [])]}
            for source, record in records(cid, allowed_sources=allowed_sources) if not index or source['index'].lower() == index.lower()]


def _visual_slide(record, slide_id):
    active = record.get('active') or {}
    if not any(s['slide_id'] == slide_id for s in active.get('slides', [])):
        return None
    visual = record.get('visual') or active
    slide = next((s for s in visual.get('slides', []) if s['slide_id'] == slide_id), None)
    return (visual, slide) if slide and visual.get('render') and Path(visual['render']).is_file() else None


def slide_preview(cid, document, slide_id, allowed_sources=None):
    from .media_provider import prepare_local
    for source, record in records(cid, allowed_sources=allowed_sources):
        if source['id'] != document:
            continue
        resolved = _visual_slide(record, slide_id)
        if not resolved:
            raise KeyError('השקופית אינה זמינה עדיין לתצוגה')
        active, slide = resolved
        folder = root(cid) / document / active['hash'] / 'previews'
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (hashlib.sha256(slide_id.encode()).hexdigest() + '.png')
        if not target.is_file():
            temporary = target.with_suffix('.tmp')
            with _lock:
                prepare_local({'provider': 'pdf', 'kind': 'image', 'local_path': active['render'], 'page': slide['render_page']}, temporary)
                temporary.replace(target)
        return target
    raise KeyError('המצגת אינה זמינה')


def publish_dirty(cid):
    from .company_publish import publish_company
    dirty = [(source, record) for source, record in records(cid) if record.get('dirty')]
    if dirty and publish_company(cid).get('published'):
        with _lock:
            for source, old in dirty:
                path = root(cid) / source['id'] / 'state.json'
                current = _load(path)
                if current.get('candidate_hash') == old.get('candidate_hash') and current.get('status') == old.get('status'):
                    atomic_json(path, {**current, 'dirty': False})


def retry(cid, document, allowed_sources=None):
    with _lock:
        for source, record in records(cid, allowed_sources=allowed_sources):
            if source['id'] == document:
                record.update(status='failed', next_attempt=0, stamp=None)
                if not source.get('upload_id') and (source.get('error') or not source.get('path')):
                    record['download_requested'] = True
                atomic_json(root(cid) / document / 'state.json', record)
                return
    raise KeyError(document)
