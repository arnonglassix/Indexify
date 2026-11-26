"""Bounded execution and cancellation of private browser commands."""
import asyncio
import time

from .local_browser import atomic
from .browser_backoff import path as budget_path


async def execute(state, request, operation):
    job = request['id']
    cancelled = state / 'cancelled' / (job + '.json')
    remaining = min(90, request.get('created', 0) + 90 - time.time())
    if remaining <= 0 or cancelled.exists():
        return {'ok': False, 'state': 'failed', 'reason': 'request_expired'}
    atomic(state / 'acknowledged' / (job + '.json'),
           {'at': time.time(), 'budget': budget_path(state, request['spec']).stem})
    task = asyncio.create_task(operation(request))
    deadline = time.monotonic() + remaining
    try:
        while not task.done():
            if cancelled.exists() or time.monotonic() >= deadline:
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=5)
                except (asyncio.CancelledError, TimeoutError):
                    pass
                return {'ok': False, 'state': 'failed', 'reason': 'request_expired'}
            await asyncio.wait({task}, timeout=.2)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
        (state / 'acknowledged' / (job + '.json')).unlink(missing_ok=True)
        cancelled.unlink(missing_ok=True)
