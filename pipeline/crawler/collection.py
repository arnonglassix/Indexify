"""Saved per-source crawl inclusion choices, shared with the portal."""
from pathlib import Path
from urllib.parse import urlsplit

CONTENT_TYPES = ('pages', 'pdf', 'documents', 'images', 'videos', 'presentations')


def normalize(value):
    if value is None:
        return list(CONTENT_TYPES)
    if not isinstance(value, list) or any(v not in CONTENT_TYPES for v in value):
        raise ValueError('סוג תוכן לסחיבה אינו נתמך')
    return [v for v in CONTENT_TYPES if v in value]


def includes(config, kind):
    value = config.get('crawl_content_types') if isinstance(config, dict) else getattr(config, 'crawl_content_types', None)
    return kind in normalize(value)


def download_kind(url):
    from .presentations import is_presentation_url
    if is_presentation_url(url):
        return 'presentations'
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix == '.pdf':
        return 'pdf'
    if suffix in {'.jpg', '.jpeg', '.png', '.webp'}:
        return 'images'
    if suffix in {'.mp4', '.webm', '.mov'}:
        return 'videos'
    return 'documents'
