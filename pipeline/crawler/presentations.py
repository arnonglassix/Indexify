"""Presentation structure, independent of AI and of the rendering worker."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import urlsplit, unquote

from .documents import DocumentError, _open_zip, _xml, markdown_table

EXTENSIONS = {'.pptx', '.ppsx', '.ppt', '.odp'}
MAX_BYTES = 50_000_000
MAX_SLIDES = 500
MIME_TYPES = {'application/vnd.ms-powerpoint', 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
              'application/vnd.openxmlformats-officedocument.presentationml.slideshow', 'application/vnd.oasis.opendocument.presentation'}
NS = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
R = '{' + NS['r'] + '}'
ODF = {'draw': 'urn:oasis:names:tc:opendocument:xmlns:drawing:1.0',
       'text': 'urn:oasis:names:tc:opendocument:xmlns:text:1.0',
       'presentation': 'urn:oasis:names:tc:opendocument:xmlns:presentation:1.0',
       'style': 'urn:oasis:names:tc:opendocument:xmlns:style:1.0',
       'table': 'urn:oasis:names:tc:opendocument:xmlns:table:1.0',
       'xlink': 'http://www.w3.org/1999/xlink'}


def google_slides(url):
    """Only a canonical document URL, never an arbitrary user-supplied export target."""
    try:
        p = urlsplit(url)
        match = re.match(r'^/presentation/d/([a-zA-Z0-9_-]{10,160})(?:/|$)', p.path)
        if p.scheme == 'https' and p.hostname == 'docs.google.com' and not p.username and match:
            doc = match[1]
            return f'https://docs.google.com/presentation/d/{doc}/edit', f'https://docs.google.com/presentation/d/{doc}/export/pptx'
    except ValueError:
        pass
    return None


def is_presentation_url(url):
    return bool(google_slides(url)) or Path(urlsplit(url).path).suffix.lower() in EXTENSIONS


def is_presentation_response(response):
    """Recognize export/download endpoints without a presentation filename."""
    mime = response.headers.get('Content-Type', '').split(';')[0].strip().lower()
    if mime in MIME_TYPES:
        return True
    # A web page is never a presentation; only sniff bodies a server did not label as one.
    if mime in {'text/html', 'application/xhtml+xml'}:
        return False
    data = response.content or b''
    if isinstance(data, bytes) and data.startswith(b'PK') and len(data) <= MAX_BYTES:
        from io import BytesIO
        import zipfile
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                return 'ppt/presentation.xml' in archive.namelist() or ('mimetype' in archive.namelist()
                    and archive.getinfo('mimetype').file_size < 200
                    and archive.read('mimetype').strip() == b'application/vnd.oasis.opendocument.presentation')
        except (ValueError, OSError, zipfile.BadZipFile):
            pass
    return False


def detect(path: Path):
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise DocumentError('מצגת חייבת להיות בגודל של עד 50MB')
    with path.open('rb') as handle:
        signature = handle.read(8)
    if signature == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' and path.suffix.lower() == '.ppt':
        return 'ppt'
    with _open_zip(str(path)) as archive:
        names = set(archive.namelist())
        if 'ppt/presentation.xml' in names:
            return 'pptx'
        if 'mimetype' in names and archive.read('mimetype').strip() == b'application/vnd.oasis.opendocument.presentation':
            return 'odp'
    raise DocumentError('הקובץ אינו מצגת נתמכת')


def _rels(archive, part):
    folder, name = posixpath.split(part)
    xml = _xml(archive, f'{folder}/_rels/{name}.rels')
    result = {}
    for rel in ([] if xml is None else xml):
        target = rel.get('Target', '')
        external = rel.get('TargetMode') == 'External'
        resolved = target if external else posixpath.normpath(posixpath.join(folder, unquote(target))).lstrip('/')
        if not external and (resolved.startswith('../') or resolved not in archive.namelist()):
            continue
        result[rel.get('Id')] = {'target': resolved, 'external': external, 'type': rel.get('Type', '').rsplit('/', 1)[-1]}
    return result


def _text(element):
    return '\n'.join(''.join(p.itertext()).strip() for p in element.findall('.//a:p', NS) if ''.join(p.itertext()).strip())


def _pptx(archive):
    presentation = _xml(archive, 'ppt/presentation.xml')
    if presentation is None:
        raise DocumentError('מצגת פגומה')
    ordered = presentation.findall('p:sldIdLst/p:sldId', NS)
    if len(ordered) > MAX_SLIDES:
        raise DocumentError('מצגת מוגבלת ל־500 שקופיות; הקובץ לא נחתך')
    rels = _rels(archive, 'ppt/presentation.xml')
    slides = []
    render_page = 0
    for number, entry in enumerate(ordered, 1):
        relation = rels.get(entry.get(R + 'id'), {})
        part = relation.get('target')
        root = _xml(archive, part) if part and not relation.get('external') else None
        if root is None:
            raise DocumentError('חסרה שקופית במצגת')
        if root.get('show', '1') in {'0', 'false'}:
            continue
        render_page += 1
        relations = _rels(archive, part)
        blocks, title = [], ''
        for shape in root.findall('p:cSld/p:spTree/*', NS):
            if shape.tag == '{' + NS['p'] + '}graphicFrame':
                table = shape.find('.//a:tbl', NS)
                if table is not None:
                    rows = [[_text(cell) for cell in row.findall('a:tc', NS)] for row in table.findall('a:tr', NS)]
                    if rows:
                        blocks.append(markdown_table(rows))
                    continue
            value = _text(shape)
            if value:
                blocks.append(value)
                ph = shape.find('.//p:ph', NS)
                if ph is not None and ph.get('type') in {'title', 'ctrTitle'}:
                    title = value
        notes, links, videos = [], [], []
        # Only relationships actually referenced by a visible slide are eligible.
        used = {v for element in root.iter() for key, v in element.attrib.items() if key.startswith(R)}
        for rid, rel in relations.items():
            if rel['type'] == 'notesSlide' and not rel['external']:
                note = _xml(archive, rel['target'])
                if note is not None:
                    for shape in note.findall('.//p:sp', NS):
                        ph = shape.find('.//p:ph', NS)
                        if ph is not None and ph.get('type') != 'body':
                            continue
                        if _text(shape):
                            notes.append(_text(shape))
                    note_used = {v for e in note.iter() for k, v in e.attrib.items() if k.startswith(R)}
                    links.extend(r['target'] for key, r in _rels(archive, rel['target']).items()
                                 if key in note_used and r['external'] and r['target'].startswith(('https://', 'http://')))
            if rid not in used:
                continue
            if rel['external'] and rel['target'].startswith(('https://', 'http://')):
                links.append(rel['target'])
            if rel['type'] in {'video', 'media'}:
                if rel['external']:
                    videos.append({'url': rel['target']})
                elif Path(rel['target']).suffix.lower() in {'.mp4', '.webm', '.mov'}:
                    videos.append({'part': rel['target']})
        slides.append({'slide_id': entry.get('id') or str(number), 'slide_number': number, 'render_page': render_page,
                       'title': title, 'text': '\n\n'.join(blocks), 'notes': '\n\n'.join(notes),
                       'links': list(dict.fromkeys(links)), 'videos': list({json.dumps(v, sort_keys=True): v for v in videos}.values())})
    return slides


def _odp(archive):
    root = _xml(archive, 'content.xml')
    if root is None:
        raise DocumentError('מצגת ODP פגומה')
    pages = root.findall('.//draw:page', ODF)
    if len(pages) > MAX_SLIDES:
        raise DocumentError('מצגת מוגבלת ל־500 שקופיות; הקובץ לא נחתך')
    hidden_styles = set()
    for filename in ('content.xml', 'styles.xml'):
        xml = _xml(archive, filename)
        if xml is None:
            continue
        for style in xml.findall('.//style:style', ODF):
            props = style.find('style:drawing-page-properties', ODF)
            if props is not None and props.get('{' + ODF['presentation'] + '}visibility') == 'hidden':
                hidden_styles.add(style.get('{' + ODF['style'] + '}name'))
    slides = []
    for number, page in enumerate(pages, 1):
        if page.get('{' + ODF['draw'] + '}style-name') in hidden_styles or page.get('{' + ODF['presentation'] + '}visibility') == 'hidden':
            continue
        notes_node = page.find('presentation:notes', ODF)
        notes = '\n'.join(''.join(p.itertext()) for p in notes_node.findall('.//text:p', ODF)) if notes_node is not None else ''
        if notes_node is not None:
            page.remove(notes_node)
        tables = page.findall('.//table:table', ODF)
        table_nodes = {id(e) for table in tables for e in table.iter()}
        blocks = [''.join(p.itertext()) for p in page.findall('.//text:p', ODF) if id(p) not in table_nodes]
        for table in tables:
            rows = [[' '.join(''.join(p.itertext()) for p in cell.findall('.//text:p', ODF))
                     for cell in row.findall('table:table-cell', ODF)] for row in table.findall('.//table:table-row', ODF)]
            if rows:
                blocks.append(markdown_table(rows))
        text = '\n'.join(blocks)
        links = [e.get('{' + ODF['xlink'] + '}href') for e in page.iter() if (e.get('{' + ODF['xlink'] + '}href') or '').startswith(('https://', 'http://'))]
        videos = []
        for plugin in page.findall('.//draw:plugin', ODF):
            target = plugin.get('{' + ODF['xlink'] + '}href', '').lstrip('./')
            if Path(urlsplit(target).path).suffix.lower() in {'.mp4', '.webm', '.mov'}:
                if target.startswith(('https://', 'http://')):
                    videos.append({'url': target})
                elif target in archive.namelist():
                    videos.append({'part': target})
        slides.append({'slide_id': page.get('{' + ODF['draw'] + '}name') or str(number),
                       'slide_number': number, 'render_page': len(slides) + 1, 'title': '', 'text': text, 'notes': notes,
                       'links': list(dict.fromkeys(links)), 'videos': videos})
    return slides


def parse(path: Path):
    kind = detect(path)
    if kind == 'ppt':
        return None  # The isolated converter first normalizes this legacy format.
    with _open_zip(str(path)) as archive:
        slides = _pptx(archive) if kind == 'pptx' else _odp(archive)
    for slide in slides:
        slide['content_hash'] = hashlib.sha256(json.dumps(slide, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return slides


def document_title(path: Path, fallback=''):
    if detect(path) == 'ppt':
        return fallback
    with _open_zip(str(path)) as archive:
        for part in ('docProps/core.xml', 'meta.xml'):
            root = _xml(archive, part)
            if root is not None:
                title = root.find('.//{http://purl.org/dc/elements/1.1/}title')
                if title is not None and (title.text or '').strip():
                    return title.text.strip()[:500]
    return fallback


def fetch(url, directory):
    """Public export only, bounded and DNS-pinned; login HTML never passes detection."""
    from backend.core.http_safety import public_http_get
    google = google_slides(url)
    target = google[1] if google else url
    ext = '.pptx' if google else Path(urlsplit(url).path).suffix.lower()
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    path = directory / (hashlib.sha256(url.encode()).hexdigest()[:24] + ext)
    try:
        with path.open('wb') as handle:
            response = public_http_get(target, max_bytes=MAX_BYTES, output=handle, timeout=30)
        response.raise_for_status()
        if response.headers.get('Content-Type', '').split(';')[0].lower() == 'application/vnd.ms-powerpoint' and path.suffix != '.ppt':
            legacy = path.with_suffix('.ppt'); path.replace(legacy); path = legacy
        kind = detect(path)
        if path.suffix not in EXTENSIONS:
            normalized = path.with_suffix('.' + kind); path.replace(normalized); path = normalized
        return path
    except Exception:
        path.unlink(missing_ok=True)
        raise DocumentError('המצגת אינה זמינה לייבוא ציבורי, חסומה לייצוא או אינה קובץ תקין') from None
