"""Durable per-origin cooling-off shared by companies using the same website."""
import hashlib
import math
import time
from email.utils import parsedate_to_datetime

from ..source_auth import origin
from .local_browser import atomic, read


def path(state, spec):
    site = origin(spec['urls'][0])
    if site == ('https', 'sendix.backend.wyze1.info', 443):
        site = ('https', 'sendix.wyze1.info', 443)
    key = hashlib.sha256(repr(site).encode()).hexdigest()
    return state / 'cooldowns' / (key + '.json')


def remaining(state, spec):
    return max(0, math.ceil(read(path(state, spec)).get('until', 0) - time.time()))


def retry_seconds(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        try:
            return max(0, math.ceil(parsedate_to_datetime(value).timestamp() - time.time()))
        except (ValueError, TypeError, OverflowError):
            return 0


def failed(state, spec, retry_after=0):
    previous = read(path(state, spec))
    now = time.time()
    count = min(6, previous.get('failures', 0) + 1) if now - previous.get('at', 0) < 86400 else 1
    seconds = max(min(21600, 900 * 2 ** (count - 1)), retry_seconds(retry_after), remaining(state, spec))
    atomic(path(state, spec), {'at': now, 'until': now + seconds, 'failures': count})
    return seconds


def succeeded(state, spec):
    atomic(path(state, spec), {'at': time.time(), 'until': 0, 'failures': 0})
