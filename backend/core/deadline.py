"""One time budget for a request, shared by everything it waits on.

A search waits on the database, on the embedding model and, for a weak Hebrew question,
on an online model, each with a timeout of its own. Added together they could hold a
request for far longer than any caller would wait. The budget is kept in a context
variable, so the steps that wait ask it how long they may, and the optional ones (the
online model) are skipped when too little is left.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import time
from typing import Callable, Iterator, Optional

# Absolute time.monotonic() at which the request has used its budget, or None for no budget.
_deadline: ContextVar[Optional[float]] = ContextVar("request_deadline", default=None)


@contextmanager
def deadline_scope(seconds: float) -> Iterator[None]:
    """Give the code inside `seconds` to finish. Nested scopes keep the earlier deadline,
    so a search called from a request that has already spent most of its budget does not
    get a fresh one. A budget of 0 or less means no budget."""
    if seconds <= 0:
        yield
        return
    end = time.monotonic() + seconds
    current = _deadline.get()
    token = _deadline.set(end if current is None else min(current, end))
    try:
        yield
    finally:
        _deadline.reset(token)


def within(seconds: Callable[[], float]) -> Callable:
    """A decorator that runs the function inside `deadline_scope(seconds())`. The budget is
    read at call time, so a changed setting applies to the next request."""
    def decorate(function: Callable) -> Callable:
        @wraps(function)
        def wrapper(*args, **kwargs):
            with deadline_scope(seconds()):
                return function(*args, **kwargs)
        return wrapper
    return decorate


def remaining() -> Optional[float]:
    """Seconds left, never negative; None when the request has no budget."""
    end = _deadline.get()
    return None if end is None else max(0.0, end - time.monotonic())


def clip(seconds: float, floor: float = 0.0) -> float:
    """`seconds`, or what is left of the budget when that is less, and never below `floor`."""
    left = remaining()
    return max(floor, seconds if left is None else min(seconds, left))


def enough_for(seconds: float) -> bool:
    """Is there time for an optional step that needs about `seconds`?"""
    left = remaining()
    return left is None or left >= seconds
