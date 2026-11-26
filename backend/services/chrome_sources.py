"""Exact browser-source scope shared by captures and native attachments."""
import re
from urllib.parse import urlsplit

HOSTS = frozenset({'consist.wyze1.info', 'sendix.wyze1.info'})


def article_in_source(url, starts):
    try:
        parsed = urlsplit(url)
        expected = urlsplit(starts[0]) if starts else None
        return bool(expected and parsed.scheme == expected.scheme == 'https'
                    and parsed.netloc == expected.netloc and parsed.netloc in HOSTS
                    and parsed.path == '/' and not parsed.query
                    and re.fullmatch(r'/object/view/[\w-]+', parsed.fragment))
    except (ValueError, TypeError):
        return False
