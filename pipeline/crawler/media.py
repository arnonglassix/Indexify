"""Discover media before readable extraction removes embeds. No network or AI calls."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
VIDEO_EXTENSIONS = {'.mp4', '.webm', '.mov'}


def youtube_url(value: str) -> str:
    try:
        p = urlsplit(value)
        host = (p.hostname or '').lower()
        if p.scheme not in {'https', 'http'} or p.username or p.password:
            return ''
        video = ''
        if host == 'youtu.be':
            video = p.path.strip('/')
        elif host in {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'www.youtube-nocookie.com', 'youtube-nocookie.com'}:
            if p.path == '/watch':
                video = parse_qs(p.query).get('v', [''])[0]
            elif p.path.startswith(('/embed/', '/shorts/')):
                video = p.path.split('/')[2]
        return f'https://www.youtube.com/watch?v={video}' if re.fullmatch(r'[\w-]{11}', video) else ''
    except ValueError:
        return ''


def http_url(base: str, value: str) -> str:
    try:
        url = urljoin(base, value.strip())
        p = urlsplit(url)
        if p.scheme in {'http', 'https'} and p.hostname and not p.username and not p.password:
            return urlunsplit((p.scheme, p.netloc, p.path, p.query, ''))
    except ValueError:
        pass
    return ''


def discover_media(html: str, source_url: str) -> list[dict]:
    soup = BeautifulSoup(html or '', 'html.parser')
    title = soup.title.get_text(' ', strip=True) if soup.title else source_url
    found: dict[tuple, dict] = {}

    def add(value, kind, node=None, **extra):
        url = http_url(source_url, str(value or '')) if value else ''
        if not url:
            return
        yt = youtube_url(url)
        link = node.find_parent('a', href=True) if node is not None else None
        figure = node.find_parent('figure') if node is not None else None
        caption = figure.find('figcaption') if figure is not None else None
        row = {'url': yt or url, 'kind': 'video' if yt else kind, 'provider': 'youtube' if yt else 'direct',
               'source_url': source_url, 'title': title,
               'label': str(node.get('alt') or node.get('title') or '')[:500] if node is not None else '',
               'link_url': http_url(source_url, link['href']) if link else '',
               'caption': caption.get_text(' ', strip=True)[:1000] if caption else '', **extra}
        found.setdefault((row['url'], row['link_url']), row)

    for node in soup.find_all(['img', 'source', 'video', 'iframe', 'a']):
        if node.name == 'img' or (node.name == 'source' and node.find_parent('picture')):
            values = [node.get(k) for k in ('data-src', 'data-original', 'data-lazy-src', 'src')]
            srcset = node.get('data-srcset') or node.get('srcset') or ''
            candidates = [s.strip().split()[0] for s in srcset.split(',') if s.strip()]
            if candidates:
                values.insert(0, candidates[-1])
            for value in values:
                if value and not str(value).startswith(('data:', 'blob:')):
                    add(value, 'image', node)
                    break
        elif node.name == 'video' or (node.name == 'source' and node.find_parent('video')):
            add(node.get('src') or node.get('data-src'), 'video', node)
        elif node.name == 'iframe':
            value = node.get('src') or node.get('data-src')
            add(value, 'video', node, **({} if youtube_url(http_url(source_url, value or '')) else {'provider': 'unsupported'}))
        elif node.name == 'a':
            url = http_url(source_url, node.get('href') or '')
            ext = Path(urlsplit(url).path).suffix.lower()
            if youtube_url(url) or ext in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
                add(url, 'image' if ext in IMAGE_EXTENSIONS else 'video', node)
    for script in soup.find_all('script', type='application/ld+json'):
        try:
            payload = json.loads(script.string or script.get_text())
        except (ValueError, TypeError):
            continue
        def walk(obj):
            if isinstance(obj, list):
                for item in obj:
                    walk(item)
            elif isinstance(obj, dict):
                if obj.get('@type') == 'VideoObject':
                    value = obj.get('contentUrl') or obj.get('embedUrl')
                    add(value, 'video', **({} if youtube_url(str(value or '')) or obj.get('contentUrl') else {'provider': 'unsupported'}))
                for item in obj.values():
                    if isinstance(item, (dict, list)):
                        walk(item)
        walk(payload)
    return list(found.values())[:1000]


def document_media(path: Path, source_url: str, title: str = '') -> list[dict]:
    """PDF page images are rendered lazily by the worker; DOCX images keep their part id."""
    with path.open('rb') as handle:
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    common = {'source_url': source_url, 'title': title or path.name, 'kind': 'image',
              'local_path': str(path.resolve()), 'document_hash': digest}
    if path.suffix.lower() == '.pdf':
        from pypdf import PdfReader
        with path.open('rb') as handle:
            count = min(len(PdfReader(handle).pages), 500)
        return [{**common, 'url': f'{source_url.split("#")[0]}#page={n}', 'provider': 'pdf', 'page': n}
                for n in range(1, count + 1)]
    if path.suffix.lower() == '.docx':
        from .documents import _open_zip, _xml, _W, _R
        with _open_zip(str(path)) as archive:
            rels = _xml(archive, 'word/_rels/document.xml.rels')
            targets = {r.get('Id'): r.get('Target') for r in ([] if rels is None else rels) if r.get('TargetMode') != 'External'}
            body = _xml(archive, 'word/document.xml')
            rows = []
            if body is None:
                return []
            for position, paragraph in enumerate(body.iter(f'{_W}p'), 1):
                for blip in paragraph.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}blip'):
                    target = targets.get(blip.get(f'{_R}embed')) or ''
                    part = 'word/' + target
                    if target.startswith('media/') and Path(target).suffix.lower() in IMAGE_EXTENSIONS:
                        rows.append({**common, 'url': f'{source_url}#image={len(rows)+1}', 'provider': 'docx',
                                     'part': part, 'paragraph': position})
            return rows
    return []
