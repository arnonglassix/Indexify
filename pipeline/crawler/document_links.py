"""Bounded navigation to document landing pages linked by a source.

Some manufacturers publish a manual as HTML with a PDF download on its home page.
Treat that link as a document reference, without crawling the document host's site.
"""
import re
from urllib.parse import urlsplit

from .collection import normalize


def pdf_only(cfg):
    return normalize(getattr(cfg, 'crawl_content_types', None)) == ['pdf']


def document_landing(url):
    parsed = urlsplit(url)
    path = parsed.path.lower()
    return (parsed.scheme in {'http', 'https'} and not parsed.username and not parsed.password
            and bool(re.search(r'/(?:manuals?|webhelp|guides?|documentation|downloads?)/', path))
            and (path.endswith('/') or path.endswith(('index.html', 'index.htm', '-homepage.html'))))
