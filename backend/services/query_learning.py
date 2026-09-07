"""Bounded, tenant-scoped local learning and online request admission."""

from collections import defaultdict, deque
from contextvars import ContextVar
from functools import wraps
import threading
import time

from ..core.config import settings


company_scope = ContextVar("query_company", default="")
_lock = threading.Lock()
_running = set()
_failed_until = {}
_usage = defaultdict(deque)


def learning_context(function):
    @wraps(function)
    def wrapped(self, req, *args, **kwargs):
        token = company_scope.set(str(req.company_id or "").strip().lower())
        try:
            return function(self, req, *args, **kwargs)
        finally:
            company_scope.reset(token)
    return wrapped


def learn_once(query, fetcher):
    """Concurrent duplicate requests use existing local results without waiting."""
    tenant = (str(settings.STATE_ROOT), company_scope.get())
    key = (tenant, query.strip().lower())
    now = time.monotonic()
    with _lock:
        if key in _running or _failed_until.get(key, 0) > now:
            return None
        usage = _usage[tenant]
        while usage and usage[0] <= now - 3600:
            usage.popleft()
        if len(usage) >= settings.QUERY_AI_BUDGET:
            return None
        usage.append(now)
        _running.add(key)
    try:
        result = fetcher(query)
        if result is None:
            with _lock:
                if len(_failed_until) >= 2000:
                    _failed_until.clear()
                _failed_until[key] = time.monotonic() + 60
        return result
    finally:
        with _lock:
            _running.discard(key)
