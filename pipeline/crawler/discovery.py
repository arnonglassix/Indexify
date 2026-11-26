"""URL discovery from a site's own sitemap.

Crawling a content site by following links finds only what the navigation happens
to expose, and pays a request per page to find out. Most sites publish the complete
list themselves. Reading it is one request, it is authoritative, and it includes
pages that nothing links to -- so this is not only faster than a blind crawl, it is
more complete.

Measured on the target that prompted this: https://freetv.tv/sitemap.xml returns 102
URLs including all 33 help-centre articles, in 16 KB. The blind crawl of the same
site was averaging 25 seconds per page.

Falls back silently: a site with no sitemap simply crawls the way it always did.
"""

from __future__ import annotations

import gzip
import logging
import re
from typing import Iterable, List, Optional, Sequence, Set
from urllib.parse import urljoin, urlparse

import requests

from backend.core.http_safety import UnsafeURL, public_http_get

from .utils import DEFAULT_HEADERS

logger = logging.getLogger(__name__)

# A sitemap index points at other sitemaps; follow a bounded number so a
# misconfigured site cannot turn discovery into its own crawl.
MAX_SITEMAPS = 25
MAX_BYTES = 20 * 1024 * 1024
TIMEOUT = 20

_LOC_RE = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.I | re.S)
_SITEMAP_DIRECTIVE_RE = re.compile(r"^\s*sitemap:\s*(\S+)", re.I | re.M)


def _get(session: requests.Session, url: str) -> Optional[bytes]:
    # A crawl's plain session goes through the network guard, like every page: a
    # sitemap may point anywhere, and the site owner's access header (on the session)
    # must reach it too. Calibration's SafeSession guards its own get.
    try:
        if type(session) is requests.Session:
            response = public_http_get(url, session=session, headers=DEFAULT_HEADERS, timeout=TIMEOUT, max_bytes=MAX_BYTES)
        else:
            response = session.get(url, timeout=TIMEOUT, allow_redirects=True)
    except (requests.RequestException, UnsafeURL) as exc:
        logger.debug("sitemap fetch failed %s: %s", url, exc)
        return None
    if response.status_code != 200 or len(response.content) > MAX_BYTES:
        return None
    body = response.content
    if url.endswith(".gz") or body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
        except OSError:
            return None
    return body


def sitemap_urls_for(session: requests.Session, origin: str) -> List[str]:
    """Sitemap locations a site declares, from robots.txt, plus the conventional path."""
    found: List[str] = []
    robots = _get(session, urljoin(origin, "/robots.txt"))
    if robots:
        text = robots.decode("utf-8", errors="replace")
        found.extend(match.strip() for match in _SITEMAP_DIRECTIVE_RE.findall(text))
    default = urljoin(origin, "/sitemap.xml")
    if default not in found:
        found.append(default)
    return found


def _matches(url: str, include: Sequence[str], exclude: Sequence[str]) -> bool:
    lowered = url.lower()
    if any(pattern.lower() in lowered for pattern in exclude if pattern):
        return False
    if include:
        return any(pattern.lower() in lowered for pattern in include if pattern)
    return True


def discover_urls(
    session: requests.Session,
    start_urls: Iterable[str],
    allowed_hosts: Sequence[str],
    *,
    include_patterns: Sequence[str] = (),
    exclude_patterns: Sequence[str] = (),
    limit: int = 500,
) -> List[str]:
    """Every URL the site's sitemaps declare that is on an allowed host and matches
    the caller's patterns. Empty when the site publishes nothing usable."""
    origins: List[str] = []
    for start in start_urls:
        parsed = urlparse(str(start))
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            origin = f"{parsed.scheme}://{parsed.netloc}"
            if origin not in origins:
                origins.append(origin)
    if not origins:
        return []

    hosts = {host.lower().lstrip(".") for host in allowed_hosts if host}
    pending: List[str] = []
    for origin in origins:
        pending.extend(sitemap_urls_for(session, origin))

    seen_sitemaps: Set[str] = set()
    discovered: List[str] = []
    seen_urls: Set[str] = set()

    while pending and len(seen_sitemaps) < MAX_SITEMAPS and len(discovered) < limit:
        sitemap = pending.pop(0)
        if sitemap in seen_sitemaps:
            continue
        seen_sitemaps.add(sitemap)
        body = _get(session, sitemap)
        if not body:
            continue
        text = body.decode("utf-8", errors="replace")
        # A sitemap index and a urlset both use <loc>; an entry that is itself a
        # sitemap is followed, anything else is a candidate page.
        is_index = "<sitemapindex" in text[:2000].lower()
        for location in _LOC_RE.findall(text):
            location = location.strip()
            if not location:
                continue
            if is_index:
                if location not in seen_sitemaps:
                    pending.append(location)
                continue
            host = (urlparse(location).hostname or "").lower()
            if hosts and not any(host == allowed or host.endswith("." + allowed) for allowed in hosts):
                continue
            if not _matches(location, include_patterns, exclude_patterns):
                continue
            if location in seen_urls:
                continue
            seen_urls.add(location)
            discovered.append(location)
            if len(discovered) >= limit:
                break

    if discovered:
        logger.info("sitemap discovery: %d urls from %d sitemap(s)", len(discovered), len(seen_sitemaps))
    return discovered
