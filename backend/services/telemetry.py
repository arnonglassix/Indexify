"""Bounded process metrics without query text or credentials."""

from collections import deque
from functools import wraps
import threading
import time
import logging

_lock = threading.Lock()
_latencies = deque(maxlen=1000)
_counts = {"searches": 0, "search_errors": 0, "empty_results": 0}


def measure_search(function):
    @wraps(function)
    def measured(*args, **kwargs):
        started = time.perf_counter()
        count, failed = 0, False
        try:
            result = function(*args, **kwargs)
            count = len(result.results)
            with _lock:
                _counts["empty_results"] += not bool(result.results)
            return result
        except Exception:
            failed = True
            with _lock:
                _counts["search_errors"] += 1
            raise
        finally:
            try:
                from .search_quality import record
                req = kwargs.get('req') or (args[1] if len(args) > 1 else None)
                record(req, count, (time.perf_counter() - started)*1000, failed)
            except Exception:
                logging.getLogger('holycow.search').warning('Search quality telemetry could not be saved')
            with _lock:
                _counts["searches"] += 1
                _latencies.append((time.perf_counter() - started) * 1000)
    return measured


def snapshot():
    with _lock:
        values = sorted(_latencies)
        return {**_counts, "latency_samples": len(values),
                "search_p95_ms": round(values[min(len(values) - 1, int(len(values) * .95))], 2) if values else None}
