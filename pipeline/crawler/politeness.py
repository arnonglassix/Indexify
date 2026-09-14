"""Crawling a site at a pace it accepts.

A crawl of www.garmin.co.il ended in Cloudflare error 1015: the site's owner had
temporarily banned the server's address for sending too many requests too quickly.
The crawler paused 0.6-1.6 s between pages whatever the site was, and when the site
said "slow down" (HTTP 429, error 1015) it counted a failure and asked for the next
page straight away -- which is how a short limit becomes a ban.

Polite mode, per index, adds a longer pause, a ceiling on requests per minute and
obeying robots.txt. Independently of that, every crawl now backs off when a site
rate-limits it -- honouring Retry-After -- and stops that site after repeated refusals
instead of hammering it, keeping its place so a later run can resume.
"""

from __future__ import annotations

import email.utils
import time
from collections import deque
from typing import Any, Callable, Deque, Optional

# What smart calibration applies to a protected site, and what the index editor
# starts from when polite mode is switched on.
POLITE_DEFAULTS = {"polite_mode": True, "request_delay_sec": 4.0, "max_requests_per_minute": 10, "respect_robots": True}
POLITE_FIELDS = tuple(POLITE_DEFAULTS)

MAX_DELAY_SEC = 120.0
MAX_REQUESTS_PER_MINUTE = 600
MAX_BACKOFF_SEC = 120.0
STOP_AFTER_BLOCKS = 3


def _header(headers: Any, name: str) -> str:
    if not headers:
        return ""
    try:
        for key, value in dict(headers).items():
            if str(key).lower() == name:
                return str(value)
    except Exception:
        return ""
    return ""


def is_rate_limited(status_code: int, body: str = "", headers: Any = None) -> bool:
    """The site is telling us to slow down: HTTP 429, or Cloudflare's error 1015 page."""
    if int(status_code or 0) == 429:
        return True
    text = str(body or "")[:20000].lower()
    return "error 1015" in text or "you are being rate limited" in text


def retry_after_seconds(headers: Any) -> float:
    value = _header(headers, "retry-after").strip()
    if not value:
        return 0.0
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = email.utils.parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            return 0.0
    return max(0.0, min(MAX_BACKOFF_SEC, seconds))


def detect_protection(response: Any) -> str:
    """"rate_limited" when the site already refuses us, "cloudflare" when it is served
    through Cloudflare, otherwise empty."""
    if response is None:
        return ""
    headers = getattr(response, "headers", None) or {}
    body = getattr(response, "text", None)
    if body is None:
        content = getattr(response, "content", b"") or b""
        body = content.decode("utf-8", "replace") if isinstance(content, bytes) else str(content)
    if is_rate_limited(getattr(response, "status_code", 0), body, headers):
        return "rate_limited"
    if _header(headers, "cf-ray") or "cloudflare" in _header(headers, "server").lower():
        return "cloudflare"
    return ""


class PoliteThrottle:
    """The per-minute ceiling and the backoff for one site's crawl. The pause between
    requests stays the crawler's own, set from request_delay_sec."""

    def __init__(self, cfg: Any, *, clock: Optional[Callable[[], float]] = None,
                 sleep: Optional[Callable[[float], None]] = None) -> None:
        self.per_minute = max(0, min(MAX_REQUESTS_PER_MINUTE, int(getattr(cfg, "max_requests_per_minute", 0) or 0)))
        self.base_delay = max(0.0, float(getattr(cfg, "request_delay_sec", 0) or 0))
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self._recent: Deque[float] = deque()
        self._last: Optional[float] = None
        self.blocks = 0
        self.penalty = 0.0

    def _prune(self, now: float) -> None:
        while self._recent and self._recent[0] <= now - 60.0:
            self._recent.popleft()

    def before_request(self) -> float:
        """Wait as long as the ceiling or a backoff requires. Returns the seconds waited."""
        now = self._clock()
        wait = 0.0
        if self.penalty and self._last is not None:
            wait = max(wait, self._last + self.penalty - now)
        if self.per_minute:
            self._prune(now)
            if len(self._recent) >= self.per_minute:
                wait = max(wait, self._recent[0] + 60.0 - now)
        if wait > 0:
            self._sleep(wait)
            now = self._clock()
            self._prune(now)
        self._last = now
        if self.per_minute:
            self._recent.append(now)
        return max(wait, 0.0)

    def after_response(self, status_code: int, body: str = "", headers: Any = None) -> bool:
        """Record a response. True when the site has refused us often enough to stop."""
        if is_rate_limited(status_code, body, headers):
            self.blocks += 1
            doubled = self.penalty * 2 if self.penalty else max(self.base_delay, 5.0) * 2
            self.penalty = min(MAX_BACKOFF_SEC, max(doubled, retry_after_seconds(headers)))
            return self.blocks >= STOP_AFTER_BLOCKS
        if int(status_code or 0) < 400:
            self.blocks = 0
            self.penalty = self.penalty / 2 if self.penalty >= 1.0 else 0.0
        return False
