"""Calibration for content sources, from what the site says about itself.

The catalog calibration asks a model for product link patterns and SKU selectors.
None of that applies to a knowledge base, pricing pages or terms: what decides a good
content crawl is which part of the site to take, what to keep out, how many pages
there are and whether the text needs a browser. A site publishes most of that
itself, so this reads it rather than guessing:

- robots.txt says what it does not want crawled (FreeTV: every */sign-up page);
- the sitemap lists the pages and, grouped by path, the sections of the site;
- the start page shows whether text arrives in the markup, in an embedded data
  payload the crawler already reads, or only after JavaScript runs.

It needs no API key, so it still works when the model is rate-limited -- which is
exactly when the old calibration fell back to a catalog recipe for a content site.
"""

from __future__ import annotations

import math
import time
import html as html_module
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from pipeline.crawler.discovery import discover_urls
from pipeline.crawler.collection import includes
from pipeline.crawler.media import discover_media
from pipeline.crawler.politeness import POLITE_DEFAULTS, POLITE_FIELDS, detect_protection
from pipeline.crawler.readable import extract_readable
from pipeline.crawler.zendesk import contextual_article_title, list_help_center_articles, parse_help_center_target

from ..core.http_safety import public_http_get

# Paths that never hold content: they ask for credentials, payment or a session.
# Excluded only when the site actually has them, so the plan lists real pages.
NEVER_CONTENT = (
    "/sign-up", "/signup", "/register", "/login", "/signin", "/sign-in", "/logout",
    "/cart", "/checkout", "/my-account", "/account", "/wp-admin", "/wp-login",
)

# Payloads the content extractor reads when the markup itself is empty.
EMBEDDED_MARKERS = ('id="__NEXT_DATA__"', "id='__NEXT_DATA__'")

THIN_PAGE_WORDS = 80
MIN_PAGES, MAX_PAGES = 50, 5000


class SafeSession(requests.Session):
    """The part of requests.Session that discovery uses, sent through the pinned
    public transport so a sitemap cannot point the server at an internal address."""

    def __init__(self):
        super().__init__()

    def get(self, url: str, timeout: float = 20, allow_redirects: bool = True):
        try:
            return public_http_get(url, timeout=timeout, follow_redirects=allow_redirects, max_bytes=20_000_000)
        except requests.RequestException:
            raise
        except Exception as exc:  # UnsafeURL, DNS failure, oversized body
            raise requests.RequestException(str(exc)) from exc


def robots_exclusions(text: str) -> List[str]:
    """Disallow rules that apply to every crawler, as the substring patterns the
    content crawler matches against URLs. "Disallow: /" is not a section to skip but
    a request not to crawl at all, so it is left to the operator, not turned into a rule."""
    rules: List[str] = []
    applies = False
    in_agents = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        field, value = (part.strip() for part in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            # Consecutive User-agent lines form one group.
            applies = (applies and in_agents) or value == "*"
            in_agents = True
            continue
        in_agents = False
        if field == "disallow" and applies and value:
            pattern = value.replace("*", "").rstrip("$").strip()
            if pattern and pattern != "/" and pattern not in rules:
                rules.append(pattern)
    return rules


def section_counts(urls: Sequence[str]) -> List[Dict[str, Any]]:
    """Pages per top-level section, largest first."""
    counts: Counter = Counter()
    for url in urls:
        segment = urlparse(url).path.strip("/").split("/", 1)[0]
        counts["/" + segment if segment else "/"] += 1
    return [{"path": path, "pages": pages} for path, pages in counts.most_common()]


def page_delivery(html: str) -> Dict[str, Any]:
    """How a page delivers its text: in the markup, in an embedded payload, or not
    without running its JavaScript."""
    embedded = any(marker in html for marker in EMBEDDED_MARKERS)
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    words = len(soup.get_text(" ", strip=True).split())
    return {"embedded_data": embedded, "visible_words": words, "needs_browser": not embedded and words < THIN_PAGE_WORDS}


def _same_host_paths(html: str, base: str, host: str) -> List[str]:
    soup = BeautifulSoup(html or "", "html.parser")
    paths = []
    for anchor in soup.find_all("a", href=True):
        target = urlparse(urljoin(base, anchor["href"]))
        if (target.hostname or "").lower() == host:
            paths.append(target.path.lower())
    return paths


def _text(response) -> str:
    if response is None or getattr(response, "status_code", 0) != 200:
        return ""
    content = getattr(response, "content", b"") or b""
    return content.decode("utf-8", errors="replace") if isinstance(content, bytes) else str(content)


def _fetch(session, url: str) -> str:
    try:
        return _text(session.get(url, timeout=20, allow_redirects=True))
    except requests.RequestException:
        return ""


def _page_ceiling(pages: int, current: Optional[int]) -> int:
    if not pages:
        return int(current or 200)
    # Headroom for pages reached by links but missing from the sitemap.
    return max(MIN_PAGES, min(MAX_PAGES, int(math.ceil(pages * 1.5 / 10.0) * 10)))


def _zendesk_article_probe(session: Any, start_url: str, host: str, current: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Verify a supported public route with the same article reader as the crawler.

    Metadata alone is insufficient: an article collection can consist entirely of
    short or video-only pages that cannot become text knowledge.
    """
    if not parse_help_center_target(start_url) or not includes(current, "pages"):
        return None
    try:
        articles, limited = list_help_center_articles(session, start_url, [host], MAX_PAGES)
    except Exception:
        return None
    if not articles:
        return None
    readable = 0
    sample_url = ""
    for article in articles:
        title = contextual_article_title(str(current.get("name") or ""), article)
        body = str(article.get("body") or "")
        url = str(article.get("html_url") or "")
        markup = f"<html><title>{html_module.escape(title)}</title><main><h1>{html_module.escape(title)}</h1>{body}</main></html>"
        media = [item for item in discover_media(markup, url)
                 if includes(current, "images" if item["kind"] == "image" else "videos")]
        if extract_readable(url, markup, min_words=max(0, int(current.get("min_words") or 25)),
                            include_media=bool(media)) is not None:
            readable += 1
            if not sample_url:
                sample_url = url
    if not readable:
        return None
    return {"method": "zendesk_help_center_api", "articles": len(articles),
            "readable_articles": readable, "limited": limited, "sample_url": sample_url}


def calibrate_content_source(
    start_url: str,
    *,
    scope: str = "site",
    current: Optional[Dict[str, Any]] = None,
    session: Any = None,
) -> Dict[str, Any]:
    """A crawl plan for a content source. Nothing is saved here; see apply_content_plan."""
    session = session or SafeSession()
    current = current or {}
    parsed = urlparse(start_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    host = (parsed.hostname or "").lower()

    robots = _fetch(session, urljoin(origin, "/robots.txt"))
    from_robots = robots_exclusions(robots)

    scope = scope if scope in {"single", "list", "section", "site"} else "site"
    start_path = parsed.path.rstrip("/")
    if scope == "section" and start_path:
        include = [start_path]
    elif scope in {"single", "list"}:
        include = list(current.get("include_url_patterns") or [])
    else:
        include = []

    discovered = discover_urls(session, [start_url], [host] if host else [], exclude_patterns=from_robots, limit=MAX_PAGES)
    start_clock = time.monotonic()
    try:
        start_response = session.get(start_url, timeout=20, allow_redirects=True)
    except requests.RequestException:
        start_response = None
    start_html = _text(start_response)
    start_page = extract_readable(start_url, start_html, min_words=max(0, int(current.get('min_words') or 25)))
    start_seconds = max(.000001, time.monotonic() - start_clock)
    # A site behind Cloudflare -- or one already refusing us -- bans an address that
    # crawls at the default pace, as www.garmin.co.il did with error 1015.
    protection = detect_protection(start_response)
    delivery = page_delivery(start_html)

    seen_paths = [urlparse(url).path.lower() for url in discovered] + _same_host_paths(start_html, start_url, host)
    never = [pattern for pattern in NEVER_CONTENT
             if pattern not in from_robots and any(path.startswith(pattern) or ("/" + pattern.strip("/") + "/") in path + "/" for path in seen_paths)]
    exclude = from_robots + never

    in_scope = [url for url in discovered
                if not any(pattern.lower() in url.lower() for pattern in never)
                and (not include or any(pattern.lower() in url.lower() for pattern in include))]
    sections = section_counts(in_scope)
    max_pages = _page_ceiling(len(in_scope), current.get("max_pages"))

    summary: List[str] = []
    if in_scope:
        top = ", ".join(f"{item['path']} {item['pages']}" for item in sections[:6])
        summary.append(f"נמצאו {len(in_scope)} דפים ב-sitemap ({top})")
    else:
        summary.append("לא נמצא sitemap שימושי; הסחיבה תעקוב אחרי קישורים מדף ההתחלה")
    summary.append(f"הסחיבה מוגבלת ל-{', '.join(include)}" if include else "הסחיבה כוללת את כל האתר")
    if from_robots:
        summary.append(f"נחסמו לפי robots.txt: {', '.join(from_robots)}")
    if never:
        summary.append(f"נחסמו עמודים שאינם תוכן: {', '.join(never)}")
    if delivery["embedded_data"]:
        summary.append("התוכן מגיע בנתונים מוטבעים בדף, אין צורך בדפדפן")
    elif delivery["needs_browser"]:
        summary.append("הדף כמעט ריק בלי JavaScript, הסחיבה תשתמש בדפדפן")
    else:
        summary.append("התוכן זמין ישירות בדף, אין צורך בדפדפן")
    summary.append(f"תקרת דפים: {max_pages}")
    politeness: Dict[str, Any] = {}
    if protection:
        politeness = dict(POLITE_DEFAULTS)
        polite_line = (f"הופעל מצב נימוס: השהיה של {POLITE_DEFAULTS['request_delay_sec']:g} שניות, "
                       f"עד {POLITE_DEFAULTS['max_requests_per_minute']} בקשות לדקה, כיבוד robots.txt")
        blocked_page = (protection == "rate_limited" or
                        (getattr(start_response, "status_code", 0) in {403, 429, 503} and protection == "cloudflare"))
        if blocked_page:
            # While the site refuses us, what we read is its block page: no sitemap and an
            # "empty" page that looks like it needs a browser. Acting on that would switch
            # the crawl to a browser -- far more requests -- and forget the site's real
            # size. Keep the current settings and only slow down.
            scope = str(current.get("scope") or scope)
            include = list(current.get("include_url_patterns") or include)
            exclude = list(current.get("exclude_url_patterns") or exclude)
            max_pages = int(current.get("max_pages") or max_pages)
            delivery = {**delivery, "needs_browser": bool(current.get("use_playwright"))}
            in_scope, sections = [], []
            reason = "הגבלת קצב" if protection == "rate_limited" else "דף אתגר של Cloudflare"
            summary = [f"האתר חוסם אותנו כרגע ({reason}); {polite_line}",
                       "לא אומת עדיין מסלול חלופי; שאר ההגדרות נשארו כמו שהן"]
        else:
            summary.append(f"האתר מוגן ב-Cloudflare; {polite_line}")

    # The HTML landing page may be a challenge while the public, scoped article
    # endpoint works. Verify actual readable bodies before replacing a browser
    # recommendation or raising the crawl ceiling. A failed probe leaves the
    # conservative existing plan intact.
    api_clock = time.monotonic()
    alternative = _zendesk_article_probe(session, start_url, host, current)
    api_seconds = max(.000001, time.monotonic() - api_clock)
    if alternative:
        max_pages = min(MAX_PAGES, max(max_pages, int(current.get("max_pages") or 0),
                                       _page_ceiling(alternative["articles"], None)))
        delivery = {**delivery, "needs_browser": False}
        count = alternative["articles"]
        readable = alternative["readable_articles"]
        status = "לפחות " if alternative["limited"] else ""
        summary = [f"אומת מסלול ציבורי חלופי: Zendesk API מחזיר {status}{count} מאמרים, מתוכם {readable} עם טקסט קריא",
                   "הסחיבה תשתמש במאמרים מה-API, ללא דפדפן",
                   f"תקרת דפים: {max_pages}"]
        if alternative["limited"]:
            summary.append("הבדיקה הגיעה למגבלת הדפים; אין עדיין הוכחה שכל המאמרים נאספו")
        if protection:
            summary.append("דף הפתיחה חסום; נשמר קצב בקשות זהיר")

    from .crawl_strategy import select_strategy
    from pipeline.crawler.access import classify_block
    blocked = classify_block(getattr(start_response, 'status_code', 500), start_html, getattr(start_response, 'headers', {}))
    blocked = blocked or bool(BeautifulSoup(start_html, 'lxml').select_one('input[type="password"]'))
    required = [kind for kind in ('pages', 'pdf', 'documents', 'images', 'videos', 'presentations') if includes(current, kind)]
    candidates = [{'method': 'http', 'attempted': 1, 'accepted': int(includes(current, 'pages') and start_page is not None and not blocked and getattr(start_response, 'status_code', 500) < 400),
                   'expected': 1 if scope == 'single' else None, 'inventory_complete': scope == 'single',
                   'verified_types': ['pages'] if start_page else [], 'elapsed_seconds': start_seconds,
                   'blocked': bool(blocked), 'benchmark': 'entry_page'}]
    if alternative:
        candidates.append({'method': 'zendesk_help_center_api', 'attempted': alternative['articles'],
                           'accepted': alternative['readable_articles'], 'expected': alternative['articles'],
                           'inventory_complete': not alternative['limited'], 'verified_types': ['pages'],
                           'elapsed_seconds': api_seconds, 'benchmark': 'zendesk_inventory'})
    evaluation = select_strategy(candidates, required)
    if evaluation['status'] == 'verified':
        delivery = {**delivery, 'needs_browser': False}
    summary.append(evaluation['reason'])
    return {
        'strategy_evaluation': evaluation,
        "scope": scope,
        "include_url_patterns": include,
        "exclude_url_patterns": exclude,
        "max_pages": max_pages,
        "use_playwright": bool(delivery["needs_browser"]),
        "sitemap_pages": len(in_scope),
        "sections": sections[:12],
        "robots_exclusions": from_robots,
        "embedded_data": delivery["embedded_data"],
        "visible_words": delivery["visible_words"],
        "protection": protection,
        "verified_discovery": alternative,
        **politeness,
        "summary": " · ".join(summary),
    }


PLAN_FIELDS = ("scope", "include_url_patterns", "exclude_url_patterns", "max_pages", "use_playwright", "strategy_evaluation") + POLITE_FIELDS


def apply_content_plan(index: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """The index with the plan's crawl settings. Catalog fields are left as they are."""
    updated = dict(index)
    for field in PLAN_FIELDS:
        if field in plan:
            updated[field] = plan[field]
    updated["kind"] = "content"
    evaluation = plan.get('strategy_evaluation') or {}
    updated['preferred_collection_method'] = evaluation.get('selected', '') if evaluation.get('status') == 'verified' else ''
    return updated
