"""Crawl engine: BFS crawl loop, checkpointing, pause/stop control, and CrawlResult."""

import logging
from ..source_auth import SourceLoginError
from .access import OWNER_ONLY_BLOCKS, SourceAccessError, classify_block, ray_id, require_source_content
import html as html_module
import urllib.parse
import os
import shutil
import time
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

import requests
from tqdm import tqdm

from ..config import SiteConfig
from .collection import includes, download_kind
from .document_links import pdf_only, document_landing
from ..storage import load_checkpoint, load_jsonl, log_event, remove_checkpoint, save_checkpoint, write_json, write_jsonl, write_jsonl_fresh
from .fetch import (
    PLAYWRIGHT_AVAILABLE,
    PlaywrightSession,
    download_file,
    fetch,
    RobotsCache,
)
from .parse import (
    looks_like_js_shell,
    needs_js_enrichment,
    product_row_quality_score,
    extract_links,
    extract_links_from_embedded_data,
    parse_product_page,
    ensure_catalog_number,
)
from .utils import (
    BINARY_MIME_HINTS,
    canonicalize_url,
    guess_is_catalog_page,
    guess_is_productish,
    is_download_link,
    norm_url,
    safe_filename,
    same_host,
    sleep_polite,
    url_hash,
)
from .zendesk import (discover_links_via_zendesk_api, is_cloudflare_challenge_html,
                      is_cloudflare_challenge_response, contextual_article_title,
                      list_help_center_articles,
                      parse_help_center_target)
from .politeness import PoliteThrottle, is_rate_limited
from .pdf_pages import pdf_document_pages
from .page_cache import PageCache, stamp_change
from .boilerplate import strip_repeated_blocks
from .readable import extract_readable
from .discovery import discover_urls

# Rows are buffered and appended in batches of this size; the rest is written at the end.
PRODUCT_ROWS_FLUSH_SIZE = 50


@dataclass
class CrawlResult:
    vendor: str
    pages_crawled: int
    catalog_pages: int
    downloads: int
    products_total: int
    products_new: int
    resumed: bool
    stopped: bool
    checkpoint_path: str
    elapsed_sec: float
    catalog_missing: int = 0
    catalog_coverage_pct: float = 0.0
    pages_reused: int = 0
    pages_changed: int = 0
    http_not_modified: int = 0
    fetch_failures: int = 0
    finish_reason: str = "queue_exhausted"
    kind: str = "catalog"
    pages_captured: int = 0
    pages_thin: int = 0
    page_words: int = 0
    boilerplate_blocks_removed: int = 0
    downloads_completed: int = 0
    downloads_failed: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "vendor": self.vendor,
            "pages_crawled": self.pages_crawled,
            "catalog_pages": self.catalog_pages,
            "downloads": self.downloads,
            "downloads_completed": self.downloads_completed,
            "downloads_failed": self.downloads_failed,
            "products_total": self.products_total,
            "products_new": self.products_new,
            "resumed": self.resumed,
            "stopped": self.stopped,
            "checkpoint_path": self.checkpoint_path,
            "elapsed_sec": round(self.elapsed_sec, 3),
            "catalog_missing": self.catalog_missing,
            "catalog_coverage_pct": round(self.catalog_coverage_pct, 2),
            "pages_reused": self.pages_reused,
            "pages_changed": self.pages_changed,
            "http_not_modified": self.http_not_modified,
            "fetch_failures": self.fetch_failures,
            "finish_reason": self.finish_reason,
            "kind": self.kind,
            # Documents can also belong to catalog indexes.
            "pages_captured": self.pages_captured,
            "pages_thin": self.pages_thin,
            "page_words": self.page_words,
            "boilerplate_blocks_removed": self.boilerplate_blocks_removed,
        }


def _event(run_id: str, event: str, **fields: Any) -> None:
    log_event(run_id, event, **fields)


def _checkpoint_payload(
    queue: Deque[Tuple[str, int]],
    seen: Set[str],
    enqueued: Set[str],
    parsed_product_urls: Set[str],
    parsed_catalog_urls: Set[str],
    catalog_links: Set[str],
    download_links: Set[str],
    downloaded_urls: Set[str],
    pages_crawled: int,
) -> Dict[str, Any]:
    return {
        "queue": [[url, depth] for url, depth in queue],
        "seen": sorted(seen),
        "enqueued": sorted(enqueued),
        "parsed_product_urls": sorted(parsed_product_urls),
        "parsed_catalog_urls": sorted(parsed_catalog_urls),
        "catalog_links": sorted(catalog_links),
        "download_links": sorted(download_links),
        "downloaded_urls": sorted(downloaded_urls),
        "pages_crawled": pages_crawled,
        "updated_at": int(time.time()),
    }


def _control_file_paths(control_dir: str) -> Tuple[str, str]:
    return (
        os.path.join(control_dir, "pause.flag"),
        os.path.join(control_dir, "stop.flag"),
    )


def _content_scope_allows(url: str, cfg: SiteConfig) -> bool:
    """Whether a content crawl may follow a link.

    A catalog crawl is narrowed in practice by product keywords. A content crawl has
    no such filter, so without this a "whole site" run wanders every page the host
    serves. Explicit exclude patterns win over include patterns.
    """
    scope = str(getattr(cfg, "scope", "section") or "section").lower()
    if scope in {"single", "list"}:
        return False
    lowered = url.lower()
    for pattern in getattr(cfg, "exclude_url_patterns", None) or []:
        if pattern.lower() in lowered:
            return False
    includes = getattr(cfg, "include_url_patterns", None) or []
    if includes and not any(pattern.lower() in lowered for pattern in includes):
        return False
    if scope == "site":
        return True
    # "section": stay under the directory each start URL lives in.
    for start in cfg.start_urls:
        parsed = urllib.parse.urlparse(start)
        prefix = parsed.path.rsplit("/", 1)[0] or "/"
        candidate = urllib.parse.urlparse(url)
        if candidate.netloc == parsed.netloc and candidate.path.startswith(prefix):
            return True
    return False


def _enqueue_discovered_links(
    discovered_links: List[str],
    cfg: SiteConfig,
    *,
    depth: int,
    queue: Deque[Tuple[str, int]],
    seen: Set[str],
    enqueued: Set[str],
    catalog_links: Set[str],
    download_links: Set[str],
) -> None:
    for link in list(dict.fromkeys(discovered_links)):
        normalized = canonicalize_url(link)
        if normalized in seen or normalized in enqueued:
            continue
        from .presentations import is_presentation_url
        if is_presentation_url(normalized):
            enqueued.add(normalized)
            download_links.add(normalized)
            continue
        if not same_host(normalized, cfg.allowed_hosts):
            # A content site often keeps its manuals on a document host of its own
            # (garmin.co.il links to PDFs on www8.garmin.com). Fetch the document the
            # site links to; never crawl that host.
            if _is_pdf_url(normalized) and includes(cfg, 'pdf'):
                enqueued.add(normalized)
                download_links.add(normalized)
            elif (pdf_only(cfg) and depth == 0 and document_landing(normalized)
                  and not any(p.lower() in normalized.lower() for p in (cfg.exclude_url_patterns or []))):
                # One linked landing page, never the external host's HTML tree.
                # Its outgoing PDF links still go through bounded public fetching.
                enqueued.add(normalized)
                queue.append((normalized, depth + 1))
            continue
        enqueued.add(normalized)
        if is_download_link(normalized):
            download_links.add(normalized)
        if str(getattr(cfg, "kind", "catalog")).lower() == "content":
            # Content sources follow links by scope, not by catalog/product guesses.
            if _content_scope_allows(normalized, cfg):
                queue.append((normalized, depth + 1))
            continue
        if guess_is_catalog_page(normalized, cfg):
            catalog_links.add(normalized)
            queue.appendleft((normalized, depth + 1))
        elif guess_is_productish(normalized, cfg):
            queue.appendleft((normalized, depth + 1))
        else:
            queue.append((normalized, depth + 1))


def _is_pdf_url(url: str) -> bool:
    return urllib.parse.urlparse(url).path.lower().endswith(".pdf")


def _estimated_total(done: int, queued: int, ceiling: int) -> int:
    """What the progress bar counts against: pages done plus pages still queued,
    capped at the --max-pages ceiling. Against the ceiling alone a 42-page site
    finished at "4%" of 1200; the queue makes the percentage mean something."""
    return max(1, min(max(ceiling, 1), done + queued))


def _advance(progress: Any, done: int, queued: int, ceiling: int) -> None:
    """Counts one page, re-estimating the total first so the bar's percentage and
    remaining time follow the links discovered so far."""
    progress.total = max(_estimated_total(done, queued, ceiling), done)
    progress.update(1)


def _stop_requested(stop_flag_path: str) -> bool:
    return bool(stop_flag_path) and os.path.exists(stop_flag_path)


def _wait_if_paused(pause_flag_path: str, stop_flag_path: str, vendor: str) -> bool:
    was_paused = False
    while pause_flag_path and os.path.exists(pause_flag_path):
        if _stop_requested(stop_flag_path):
            return True
        if not was_paused:
            logging.info("crawl paused vendor=%s (pause flag detected)", vendor)
            was_paused = True
        time.sleep(1.0)
    if was_paused:
        logging.info("crawl resumed vendor=%s", vendor)
    return _stop_requested(stop_flag_path)


# What a step of the crawl answers when the crawl must end there and then (the site keeps refusing us).
_STOP = object()


@dataclass
class _Fetched:
    """A page that was fetched and is about to be kept: what came back, and how."""

    url: str
    depth: int
    html: str = ""
    by_browser: bool = False
    cached: Dict[str, Any] = field(default_factory=dict)
    not_modified: bool = False
    headers: Any = field(default_factory=dict)


class _SiteCrawl:
    """One crawl of one site: the state it keeps and the steps that change that state.

    `run` is the whole of it in order -- prepare the output, restore a checkpoint, seed the queue,
    walk the queue one page at a time, then write what is left, fetch the linked documents and
    report. A step that ends the visit of a page returns; one that ends the crawl returns _STOP.
    """

    def __init__(self, cfg: SiteConfig, out_root: str, run_id: str, *, resume: bool, checkpoint_every: int,
                 ignore_robots: bool, control_dir: str, save_html_snapshots: bool) -> None:
        self.cfg = cfg
        self.run_id = run_id
        self.resume = resume
        self.checkpoint_every = checkpoint_every
        self.ignore_robots = ignore_robots
        self.save_html_snapshots = save_html_snapshots
        self.started = time.time()

        self.site_dir = os.path.join(out_root, safe_filename(cfg.name))
        self.html_dir = os.path.join(self.site_dir, "html")
        self.downloads_dir = os.path.join(self.site_dir, "downloads")
        self.checkpoint_path = os.path.join(self.site_dir, "checkpoint.json")
        self.products_path = os.path.join(self.site_dir, "products.jsonl")
        self.catalog_entries_path = os.path.join(self.site_dir, "catalog_entries.jsonl")
        self.pages_path = os.path.join(self.site_dir, "pages.jsonl")
        self.media_path = os.path.join(self.site_dir, "media.jsonl")
        self.presentations_path = os.path.join(self.site_dir, "presentations.jsonl")
        self.report_path = os.path.join(self.site_dir, "report.json")
        # An existing media.jsonl, even empty, tells the media service this crawl took its own
        # inventory (a missing one means "derive images from the pages"). It is created at the
        # first fetched page, as before, but only once rather than reopened for every page.
        self.media_file_ready = False
        self.page_cache = PageCache(self.site_dir, cfg)
        self.pages_reused = self.pages_changed = self.http_not_modified = self.fetch_failures = 0

        self.queue: Deque[Tuple[str, int]] = deque()
        self.seen: Set[str] = set()
        self.enqueued: Set[str] = set()

        self.parsed_product_urls: Set[str] = set()
        self.parsed_catalog_urls: Set[str] = set()
        self.captured_page_urls: Set[str] = set()
        self.page_rows: List[Dict[str, Any]] = []
        self.pages_captured = self.pages_thin = 0
        self.page_words = 0
        self.is_content = str(getattr(cfg, "kind", "catalog")).lower() == "content"
        self.browserless_reads = 0
        self.catalog_links: Set[str] = set()
        self.download_links: Set[str] = set()
        self.downloaded_urls: Set[str] = set()
        self.download_attempts: Set[str] = set()

        self.pages_crawled = 0
        self.resumed = False
        self.stopped = False
        self.control_dir = os.path.abspath(control_dir) if str(control_dir or "").strip() else ""
        self.pause_flag_path = ""
        self.stop_flag_path = ""

        self.rate_limited = False
        self.rate_limit_retried: Set[str] = set()
        # Polite mode obeys robots.txt for this site even when the run as a whole ignores it.
        self.respect_robots = bool(getattr(cfg, "respect_robots", False))
        self.zendesk_api_limited = False
        self.zendesk_api_seed_done = False
        self.product_rows: List[Dict[str, Any]] = []
        self.catalog_rows: List[Dict[str, Any]] = []
        self.products_before = 0

        self.use_playwright_primary = cfg.use_playwright or bool(getattr(cfg, 'auth_config', None)) or any(urllib.parse.urlsplit(url).fragment.startswith('/') for url in cfg.start_urls)
        self.use_playwright_fallback = bool(cfg.js_fallback)
        self.adaptive_force_playwright = self.use_playwright_primary
        self.requests_pages_seen = 0
        self.requests_js_shell_hits = 0
        self.playwright_enabled = False
        self.browser: Any = None

        self.session: Any = None
        self.robots: Any = None
        self.throttle: Any = None
        self.progress: Any = None

    # -- the whole crawl, in order -----------------------------------------------------------------

    def run(self) -> CrawlResult:
        cfg = self.cfg
        if getattr(cfg, 'auth_config', None):
            from ..source_auth import normalize_auth
            cfg.auth_config = normalize_auth(cfg.auth_config, cfg.start_urls, allow_incomplete=getattr(cfg, 'local_browser_enabled', False))
        self._prepare_output()
        self._load_or_reset_rows()
        self._make_control_dir()
        self._restore_checkpoint()
        self._seed_start_urls()
        _event(self.run_id, "crawl_start", vendor=cfg.name, resume=self.resume, resumed=self.resumed)

        self.session = requests.Session()
        self.session.origin_headers = self._access_headers()
        self.robots = RobotsCache()
        self.throttle = PoliteThrottle(cfg)

        if getattr(cfg, 'auth_config', None) and not PLAYWRIGHT_AVAILABLE:
            raise RuntimeError('נדרש דפדפן מותקן לצורך התחברות למקור')
        # Authenticated SPAs discover links in their signed-in DOM. Public sitemap
        # probing before login can stall and cannot discover private hash routes.
        if not getattr(cfg, 'auth_config', None) and not getattr(cfg, 'local_browser_enabled', False):
            self._seed_from_help_center_articles()
            self._seed_from_sitemap()
        self.products_before = len(self.parsed_product_urls)
        self._decide_on_the_browser()

        self.progress = tqdm(total=_estimated_total(self.pages_crawled, len(self.queue), cfg.max_pages), desc=f"Crawling {cfg.name}",
                             unit="page", initial=min(self.pages_crawled, cfg.max_pages))

        with ExitStack() as stack:
            if self.playwright_enabled and self.queue:
                try:
                    if getattr(cfg, 'local_browser_enabled', False):
                        from .local_browser import LocalBrowserSession
                        self.browser = stack.enter_context(LocalBrowserSession(cfg, self.stop_flag_path))
                    else:
                        self.browser = stack.enter_context(PlaywrightSession())
                    if getattr(self.browser, '_context', None) is not None:
                        self.browser._context._origin_headers = self.session.origin_headers
                    if getattr(cfg, 'auth_config', None) and not getattr(cfg, 'local_browser_enabled', False):
                        from .source_login import login
                        from .source_session import session_path
                        login(self.browser, cfg.auth_config, self.session, state_path=session_path(cfg.name))
                except Exception as exc:
                    if isinstance(exc, SourceAccessError):
                        raise
                    if getattr(cfg, 'auth_config', None):
                        raise RuntimeError('ההתחברות למקור נכשלה. בדקו את הפרטים; אם נדרש אימות נוסף, הסחיבה נעצרת.') from None
                    logging.warning(
                        "Playwright initialization failed for %s: %s. Falling back to requests.",
                        cfg.name,
                        exc,
                    )
                    self.browser = None
            while self.queue and self.pages_crawled < cfg.max_pages:
                if _wait_if_paused(self.pause_flag_path, self.stop_flag_path, cfg.name):
                    self.stopped = True
                    _event(self.run_id, "crawl_stop_requested", vendor=cfg.name, pages_crawled=self.pages_crawled)
                    self._save_checkpoint()
                    break
                if self._visit_next_page() is _STOP:
                    break

        self.progress.close()
        return self._finish()

    # -- setting up ----------------------------------------------------------------------------------

    def _prepare_output(self) -> None:
        os.makedirs(self.site_dir, exist_ok=True)
        if self.save_html_snapshots:
            os.makedirs(self.html_dir, exist_ok=True)
        elif os.path.isdir(self.html_dir):
            shutil.rmtree(self.html_dir, ignore_errors=True)
        os.makedirs(self.downloads_dir, exist_ok=True)

    def _load_or_reset_rows(self) -> None:
        """Resume remembers what earlier runs kept; a fresh run starts its files empty."""
        resume = self.resume
        if resume and os.path.exists(self.products_path):
            for row in load_jsonl(self.products_path):
                existing_url = canonicalize_url(str(row.get("url", "")).strip())
                if existing_url:
                    self.parsed_product_urls.add(existing_url)
        if resume and os.path.exists(self.catalog_entries_path):
            for row in load_jsonl(self.catalog_entries_path):
                existing_url = canonicalize_url(str(row.get("url", "")).strip())
                if existing_url:
                    self.parsed_catalog_urls.add(existing_url)

        # On fresh (non-resume) runs, truncate the products file so stale data
        # does not persist. We intentionally do not seed dedup from prior output
        # in this mode, so products discovered again are re-written to the fresh file.
        if not resume and os.path.exists(self.products_path):
            write_jsonl_fresh(self.products_path, [])
        if not resume and os.path.exists(self.catalog_entries_path):
            write_jsonl_fresh(self.catalog_entries_path, [])
        if resume and os.path.exists(self.pages_path):
            for row in load_jsonl(self.pages_path):
                existing_url = canonicalize_url(str(row.get("url", "")).strip())
                if existing_url:
                    self.captured_page_urls.add(existing_url)
                    # A PDF is stored as sections at "<file>#page=N"; the file itself is done.
                    if row.get("source") == "pdf":
                        self.captured_page_urls.add(canonicalize_url(existing_url.split("#", 1)[0]))
        if not resume and os.path.exists(self.pages_path):
            write_jsonl_fresh(self.pages_path, [])
        if not resume:
            write_jsonl_fresh(self.media_path, [])
            write_jsonl_fresh(self.presentations_path, [])

    def _make_control_dir(self) -> None:
        if self.control_dir:
            os.makedirs(self.control_dir, exist_ok=True)
            self.pause_flag_path, self.stop_flag_path = _control_file_paths(self.control_dir)

    def _restore_checkpoint(self) -> None:
        if not self.resume:
            return
        checkpoint = load_checkpoint(self.checkpoint_path)
        if checkpoint:
            queue = deque((str(item[0]), int(item[1])) for item in checkpoint.get("queue", []))
            self.queue = deque((canonicalize_url(url), depth) for url, depth in queue)
            self.seen = {canonicalize_url(url) for url in checkpoint.get("seen", [])}
            self.enqueued = {canonicalize_url(url) for url in checkpoint.get("enqueued", [])}
            self.parsed_product_urls.update({canonicalize_url(url) for url in checkpoint.get("parsed_product_urls", [])})
            self.parsed_catalog_urls.update({canonicalize_url(url) for url in checkpoint.get("parsed_catalog_urls", [])})
            self.catalog_links = {canonicalize_url(url) for url in checkpoint.get("catalog_links", [])}
            self.download_links = {canonicalize_url(url) for url in checkpoint.get("download_links", [])}
            self.downloaded_urls = {canonicalize_url(url) for url in checkpoint.get("downloaded_urls", [])}
            self.pages_crawled = int(checkpoint.get("pages_crawled", 0))
            self.resumed = True

    def _seed_start_urls(self) -> None:
        if not self.queue:
            for start_url in self.cfg.start_urls:
                normalized = canonicalize_url(norm_url(start_url))
                self.queue.append((normalized, 0))
                self.enqueued.add(normalized)

    def _enqueue(self, links: List[str], depth: int) -> None:
        _enqueue_discovered_links(
            links,
            self.cfg,
            depth=depth,
            queue=self.queue,
            seen=self.seen,
            enqueued=self.enqueued,
            catalog_links=self.catalog_links,
            download_links=self.download_links,
        )

    def _seed_from_help_center_articles(self) -> None:
        """A content source asks the site for its own index before following any links.
        Link-following finds only what the navigation exposes and costs a request per
        page to learn it; a sitemap is one request, authoritative, and includes pages
        nothing links to. Catalog crawls are untouched -- they are steered by product
        keywords, which a sitemap does not replace."""
        cfg = self.cfg
        if getattr(cfg, 'preferred_collection_method', '') == 'http':
            return
        if not (self.is_content and not self.resumed and len(cfg.start_urls) == 1 and includes(cfg, 'pages')):
            return
        start_url = canonicalize_url(norm_url(cfg.start_urls[0]))
        if not parse_help_center_target(start_url):
            return
        try:
            articles, self.zendesk_api_limited = list_help_center_articles(
                self.session, start_url, cfg.allowed_hosts, cfg.max_pages)
        except Exception as exc:
            logging.warning("zendesk article discovery failed for %s: %s", cfg.name, exc)
            articles = []
        if not articles:
            return
        from .media import discover_media
        logging.info("vendor=%s discovered %d public Zendesk articles", cfg.name, len(articles))
        for article in articles:
            url = canonicalize_url(str(article['html_url']))
            if url in self.captured_page_urls:
                continue
            title = contextual_article_title(cfg.name, article)
            body = str(article.get('body') or '')
            article_html = f"<html><title>{html_module.escape(title)}</title><main><h1>{html_module.escape(title)}</h1>{body}</main></html>"
            media = [item for item in discover_media(article_html, url)
                     if includes(cfg, 'images' if item['kind'] == 'image' else 'videos')]
            if media:
                write_jsonl(self.media_path, media)
            page = extract_readable(url, article_html, min_words=cfg.min_words,
                                    include_media=bool(media))
            if page is None:
                self.pages_thin += 1
            else:
                row = page.to_row()
                row['source'] = 'zendesk_api'
                row['media'] = media
                if not includes(cfg, 'images'):
                    row['images'] = []
                stamp_change(row, None, int(time.time()))
                self.page_rows.append(row)
                self.captured_page_urls.add(url)
                self.pages_captured += 1
                self.page_words += int(row['word_count'])
            self._enqueue(extract_links(url, body), 0)
            self.pages_crawled += 1
        if includes(cfg, 'pdf') or includes(cfg, 'documents'):
            try:
                attachment_links = discover_links_via_zendesk_api(
                    self.session, start_url, cfg.allowed_hosts)
            except Exception as exc:
                logging.warning("zendesk attachment discovery failed for %s: %s", cfg.name, exc)
                attachment_links = []
            self._enqueue(attachment_links, 0)
        self.seen.add(start_url)
        self.queue = deque((url, depth) for url, depth in self.queue if url != start_url)
        if self.page_rows:
            write_jsonl(self.pages_path, self.page_rows)
            self.page_rows = []
        self.zendesk_api_seed_done = True
        _event(self.run_id, "zendesk_articles", vendor=cfg.name, articles=len(articles),
               pages_captured=self.pages_captured, limited=self.zendesk_api_limited)

    def _seed_from_sitemap(self) -> None:
        cfg = self.cfg
        if not self.is_content:
            return
        sitemap_seeded = 0
        try:
            discovered = discover_urls(
                self.session,
                cfg.start_urls,
                cfg.allowed_hosts,
                include_patterns=getattr(cfg, "include_url_patterns", None) or [],
                exclude_patterns=getattr(cfg, "exclude_url_patterns", None) or [],
                limit=cfg.max_pages,
            )
        except Exception as exc:
            logging.warning("sitemap discovery failed for %s: %s", cfg.name, exc)
            discovered = []
        for location in discovered:
            normalized = canonicalize_url(norm_url(location))
            if normalized in self.enqueued or normalized in self.seen:
                continue
            self.enqueued.add(normalized)
            self.queue.append((normalized, 0))
            sitemap_seeded += 1
        if sitemap_seeded:
            logging.info("vendor=%s seeded %d urls from sitemap", cfg.name, sitemap_seeded)
            _event(self.run_id, "sitemap_seeded", vendor=cfg.name, urls=sitemap_seeded)

    def _decide_on_the_browser(self) -> None:
        cfg = self.cfg
        self.playwright_enabled = PLAYWRIGHT_AVAILABLE and (self.use_playwright_primary or self.use_playwright_fallback)
        if (self.use_playwright_primary or self.use_playwright_fallback) and not PLAYWRIGHT_AVAILABLE:
            logging.warning("Playwright requested for %s but not installed. Falling back to requests.", cfg.name)
            self.playwright_enabled = False

    # -- documents and presentations -------------------------------------------------------------------

    def _pdf_rows(self, url: str, saved_path: Optional[str]) -> List[Dict[str, Any]]:
        """A downloaded PDF's text as content pages; empty for anything else."""
        cfg = self.cfg
        if saved_path and not includes(cfg, download_kind(str(saved_path))):
            return []
        media_rows = []
        if saved_path and str(saved_path).lower().endswith(('.pdf', '.docx')):
            from .media import document_media
            try:
                media_rows = document_media(Path(saved_path), url)
                for media_row in media_rows:
                    media_row['local_path'] = os.path.relpath(saved_path, self.site_dir)
                write_jsonl(self.media_path, media_rows)
            except Exception:
                logging.warning('Document media discovery failed vendor=%s', cfg.name)
        if not saved_path or not str(saved_path).lower().endswith(".pdf") or url in self.captured_page_urls:
            return []
        # Marked before reading, so a PDF that fails is not fetched again in this run;
        # a later resume rebuilds this set from the stored pages and tries it again.
        self.captured_page_urls.add(url)
        try:
            documents = pdf_document_pages(url, saved_path, min_words=getattr(cfg, "min_words", 25))
        except Exception as exc:
            logging.warning("pdf text extraction failed %s: %s", url, exc)
            return []
        if not documents and media_rows:
            # Keep scanned sources in the published crawl so the asynchronous
            # visual worker can read them. The filename is the only text here.
            from .readable import ReadablePage
            title = Path(saved_path).stem
            documents = [ReadablePage(url=url, title=title, markdown=title,
                word_count=len(title.split()), lang='', source='pdf', media=media_rows)]
        if documents:
            logging.info("vendor=%s kept %d sections from pdf %s", cfg.name, len(documents), url)
        previous = self.page_cache.previous_sections(url)
        now = int(time.time())
        rows = [stamp_change(document.to_row(), previous.get(document.url), now) for document in documents]
        self.page_cache.remember_sections(url, rows)
        return rows

    def _keep_document(self, url: str, saved: str) -> None:
        """A downloaded document's sections join the pages of this crawl."""
        rows = self._pdf_rows(url, saved)
        self.page_rows.extend(rows)
        self.pages_captured += len(rows)
        self.page_words += sum(int(row["word_count"]) for row in rows)

    def _needs_download(self, url: str, content_kind=None) -> bool:
        """A file still to fetch. For a content source a PDF is done only once its
        sections are stored, not when the file is: a crawl resumed from a run that
        downloaded the PDF without reading it would otherwise never read it."""
        if not includes(self.cfg, content_kind or download_kind(url)):
            return False
        if url not in self.downloaded_urls:
            return True
        return _is_pdf_url(url) and url not in self.captured_page_urls

    def _capture_presentation(self, url: str) -> None:
        from . import presentations
        from .readable import ReadablePage
        cfg = self.cfg
        if url in self.downloaded_urls or not includes(cfg, 'presentations'):
            return
        descriptor = {'url': (presentations.google_slides(url) or (url,))[0],
                      'title': Path(urllib.parse.urlsplit(url).path).name or cfg.name}
        try:
            path = presentations.fetch(url, self.downloads_dir)
            descriptor['local_path'] = os.path.relpath(path, self.site_dir)
            descriptor['title'] = presentations.document_title(path, cfg.name if presentations.google_slides(url) else descriptor['title'])
        except Exception:
            descriptor['error'] = 'המצגת אינה זמינה לייבוא ציבורי, חסומה לייצוא או אינה תקינה'
        write_jsonl(self.presentations_path, [descriptor])
        # A factual source label permits publication of this asynchronous source;
        # it is not interpreted slide content and is excluded from product counts.
        page = ReadablePage(url=descriptor['url'], title=descriptor['title'], markdown=descriptor['title'],
                            word_count=len(descriptor['title'].split()), lang='', source='presentation_pending')
        write_jsonl(self.pages_path, [stamp_change(page.to_row(), None, int(time.time()))])
        self.downloaded_urls.add(url)

    # -- progress and checkpoints ----------------------------------------------------------------------

    def _save_checkpoint(self) -> None:
        save_checkpoint(
            self.checkpoint_path,
            _checkpoint_payload(
                self.queue,
                self.seen,
                self.enqueued,
                self.parsed_product_urls,
                self.parsed_catalog_urls,
                self.catalog_links,
                self.download_links,
                self.downloaded_urls,
                self.pages_crawled,
            ),
        )

    def _count_page(self) -> None:
        """One more page done: the count, the bar, and a checkpoint every so many pages."""
        self.pages_crawled += 1
        _advance(self.progress, self.pages_crawled, len(self.queue), self.cfg.max_pages)

    def _checkpoint_if_due(self) -> None:
        if self.checkpoint_every > 0 and self.pages_crawled % self.checkpoint_every == 0:
            self._save_checkpoint()

    # -- one page --------------------------------------------------------------------------------------

    def _visit_next_page(self):
        """Takes the next address off the queue and does what it calls for. Returns _STOP to end the crawl."""
        cfg = self.cfg
        url, depth = self.queue.popleft()
        url = canonicalize_url(url)
        if url in self.seen:
            return None
        self.seen.add(url)

        linked_document = pdf_only(cfg) and depth == 1 and document_landing(url)
        if depth > cfg.max_depth or (not same_host(url, cfg.allowed_hosts) and not linked_document):
            return None
        if (self.respect_robots or not self.ignore_robots) and (not self.robots.allowed(self.session, url)):
            return None

        if self._seed_from_the_first_pages(url, depth):
            return None
        if self._visit_special_address(url):
            return None
        page = self._fetch(url, depth)
        if page is _STOP:
            return _STOP
        if page is None:
            return None
        browser_page = getattr(self.browser, '_page', None) if page.by_browser else None
        if browser_page is not None and browser_page.locator("input[type='password']").first.is_visible():
            raise SourceLoginError('המקור דורש התחברות. סמנו במקור נדרשים שם משתמש וסיסמה והזינו את הפרטים.')
        if self._challenge_answered_by_the_api(page):
            return None
        try:
            require_source_content(page.html)
        except SourceAccessError as exc:
            self._report_block(exc, page.url)
            raise
        self._keep(page)
        self._count_page()
        self._checkpoint_if_due()
        sleep_polite(cfg)
        return None

    def _seed_from_the_first_pages(self, url: str, depth: int) -> bool:
        """Until one page has shown the help center's API, each page is asked about it."""
        if self.zendesk_api_seed_done:
            return False
        try:
            zendesk_links = discover_links_via_zendesk_api(self.session, url, self.cfg.allowed_hosts)
        except Exception as exc:
            logging.warning("zendesk api seed failed %s: %s", url, exc)
            zendesk_links = []
        if not zendesk_links:
            return False
        self.zendesk_api_seed_done = True
        logging.info(
            "zendesk api seed vendor=%s url=%s links=%s",
            self.cfg.name,
            url,
            len(zendesk_links),
        )
        self._enqueue(zendesk_links, depth)
        self._count_page()
        return True

    def _visit_special_address(self, url: str) -> bool:
        """A presentation, an image or a video, or a file to download: none of them is read as a page."""
        cfg = self.cfg
        from .media import youtube_url, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
        from .presentations import is_presentation_url
        if is_presentation_url(url):
            self._capture_presentation(url)
            self.pages_crawled += 1
            return True
        media_ext = Path(urllib.parse.urlsplit(url).path).suffix.lower()
        if youtube_url(url) or media_ext in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
            if not includes(cfg, 'images' if media_ext in IMAGE_EXTENSIONS else 'videos'):
                self.pages_crawled += 1
                return True
            write_jsonl(self.media_path, [{'url': youtube_url(url) or url, 'source_url': url, 'title': cfg.name,
                'kind': 'image' if media_ext in IMAGE_EXTENSIONS else 'video',
                'provider': 'youtube' if youtube_url(url) else 'direct'}])
            if self.is_content:
                from .readable import ReadablePage
                document = ReadablePage(url=url, title=cfg.name, markdown=cfg.name,
                                        word_count=len(cfg.name.split()), lang='', source='media')
                self.page_rows.append(stamp_change(document.to_row(), None, int(time.time())))
                self.pages_captured += 1
            self.pages_crawled += 1
            return True
        if is_download_link(url):
            self.download_links.add(url)
            if self._needs_download(url):
                self.throttle.before_request()
                self.download_attempts.add(url)
                saved = download_file(self.session, url, self.downloads_dir)
                if saved:
                    self.downloaded_urls.add(url)
                    self._keep_document(url, saved)
            self._count_page()
            self._checkpoint_if_due()
            sleep_polite(cfg)
            return True
        return False

    def _fetch(self, url: str, depth: int):
        """The page at `url` as a _Fetched, or None when there is nothing to keep of it, or _STOP."""
        cfg = self.cfg
        try:
            self.throttle.before_request()
            page = _Fetched(url=url, depth=depth, cached=self.page_cache.get(url))
            lower_url = url.lower()
            force_requests_for_binary_candidate = is_download_link(lower_url) or "/article_attachments/" in lower_url
            if self.adaptive_force_playwright and self.browser is not None and not force_requests_for_binary_candidate:
                try:
                    page.html = self.browser.fetch_html(url)
                    for cookie in getattr(self.browser, 'cookies', []):
                        self.session.cookies.set(cookie['name'], cookie['value'], domain=cookie['domain'],
                                                 path=cookie.get('path', '/'), secure=cookie.get('secure', False))
                    if getattr(cfg, 'auth_config', None) and getattr(self.browser, '_page', None) is not None and self.browser._page.locator(self.browser._login_password_selector).first.is_visible():
                        raise SourceLoginError('פג תוקף ההתחברות למקור. בדקו את פרטי הכניסה ונסו שוב.')
                    page.by_browser = True
                except Exception as exc:
                    if getattr(cfg, 'auth_config', None) or getattr(cfg, 'local_browser_enabled', False):
                        raise SourceLoginError('קריאת המקור המחובר נכשלה; הסחיבה נעצרה ללא פרסום.') from None
                    logging.warning("playwright fetch failed %s: %s; falling back to requests", url, exc)
            if not page.by_browser:
                return self._read_response(page)
        except SourceLoginError:
            raise
        except Exception as exc:
            logging.warning("fetch failed %s: %s", url, exc)
            self.fetch_failures += 1
            self._count_page()
            sleep_polite(cfg)
            return None
        return page

    def _read_response(self, page: _Fetched):
        """Asks the site for the page. Returns the page to keep, None when its visit is over here, or _STOP."""
        cfg = self.cfg
        url, depth, cached = page.url, page.depth, page.cached
        headers = self.page_cache.conditional_headers(cached)
        if self.is_content and not isinstance(cached.get("row"), dict):
            # A 304 carries no body, so a content page may only be revalidated
            # when its previous row is cached to stand in for it.
            headers = {}
        response = fetch(self.session, url, headers=headers) if headers else fetch(self.session, url)
        page.headers = response.headers
        error_body = response.text if response.status_code >= 400 else ""
        if self.throttle.after_response(response.status_code, error_body, response.headers):
            # The site keeps refusing us. Stop here rather than turn a rate
            # limit into a ban, and keep the page so a later run resumes at it.
            self.rate_limited = True
            self.seen.discard(url)
            self.queue.appendleft((url, depth))
            logging.warning("vendor=%s is rate limiting this crawl (HTTP %s at %s); stopping to respect the site",
                            cfg.name, response.status_code, url)
            _event(self.run_id, "crawl_rate_limited", vendor=cfg.name, url=url, status=response.status_code)
            return _STOP
        self.requests_pages_seen += 1
        content_type = (response.headers.get("Content-Type") or "").lower()
        from .presentations import is_presentation_response
        if response.status_code == 200 and is_presentation_response(response):
            self._capture_presentation(url)
            self.pages_crawled += 1
            return None
        if response.status_code == 304:
            if not cached or not headers:
                raise ValueError("Server returned 304 without a cached page")
            page.not_modified = True
            self.http_not_modified += 1
        if response.status_code >= 400:
            self._failed_response(page, response, error_body)
            return None
        if any(mime in content_type for mime in BINARY_MIME_HINTS):
            self._binary_response(url, content_type)
            return None
        page.html = "" if page.not_modified else response.text
        self._render_if_it_is_a_shell(page)
        return page

    def _failed_response(self, page: _Fetched, response: Any, error_body: str) -> None:
        cfg = self.cfg
        url, depth = page.url, page.depth
        self.fetch_failures += 1
        if is_rate_limited(response.status_code, error_body, response.headers) and url not in self.rate_limit_retried:
            # Told to slow down: back off (the throttle waits) and try the
            # page once more later instead of losing it.
            self.rate_limit_retried.add(url)
            self.seen.discard(url)
            self.queue.append((url, depth))
        if is_cloudflare_challenge_response(response.status_code, response.text):
            try:
                api_links = discover_links_via_zendesk_api(self.session, response.url or url, cfg.allowed_hosts)
            except Exception as exc:
                logging.warning("zendesk api fallback failed %s: %s", url, exc)
                api_links = []
            if api_links:
                self.zendesk_api_seed_done = True
                logging.info(
                    "zendesk api fallback vendor=%s url=%s links=%s",
                    cfg.name,
                    url,
                    len(api_links),
                )
                self._enqueue(api_links, depth)
            elif is_cloudflare_challenge_html(response.text):
                error = SourceAccessError('challenge', ray_id(response.text, response.headers))
                self._report_block(error, url)
                raise error
            self._count_page()
            return
        block = classify_block(response.status_code, error_body, response.headers)
        # A rule only the site's owner can change stops the crawl with its reason. A
        # plain 403 does so only before anything was read: one forbidden page
        # inside an open site is just a page we may not read.
        if block and (block["kind"] in OWNER_ONLY_BLOCKS
                      or (block["kind"] == "forbidden" and not self.pages_captured and not self.parsed_product_urls)):
            error = SourceAccessError(block['kind'], block['ray_id'])
            self._report_block(error, url)
            raise error
        self._count_page()

    def _access_headers(self) -> Dict[str, Dict[str, str]]:
        """The site owner's access header, keyed by the one origin it may be sent to."""
        access = getattr(self.cfg, 'access_header', None)
        if not access:
            return {}
        from ..source_auth import normalize_access_header
        access = normalize_access_header(access, self.cfg.start_urls)
        return {access['origin']: {access['name']: access['value']}}

    def _report_block(self, error: SourceAccessError, url: str) -> None:
        from .source_login import _feedback
        _feedback('blocked', error)
        _event(self.run_id, "crawl_access_blocked", vendor=self.cfg.name, url=url, block=error.kind, ray_id=error.ray_id)

    def _binary_response(self, url: str, content_type: str) -> None:
        """A page address that answered with a file: it is downloaded, if that kind of file is wanted."""
        cfg = self.cfg
        content_kind = 'pdf' if 'pdf' in content_type else 'documents'
        if not includes(cfg, content_kind):
            self.download_links.discard(url)
            self.pages_crawled += 1
            return
        self.download_links.add(url)
        if self._needs_download(url, content_kind):
            self.download_attempts.add(url)
            saved = download_file(self.session, url, self.downloads_dir)
            if saved:
                self.downloaded_urls.add(url)
                self._keep_document(url, saved)
        self._count_page()
        sleep_polite(cfg)

    def _render_if_it_is_a_shell(self, page: _Fetched) -> None:
        """A page that is an empty shell for a script is rendered by the browser, when there is one;
        a site that shows the shell on most pages is fetched by the browser from then on."""
        cfg = self.cfg
        url, html = page.url, page.html
        is_js_shell = not page.not_modified and looks_like_js_shell(html)
        if is_js_shell:
            self.requests_js_shell_hits += 1
        if self.browser is not None and self.use_playwright_fallback and is_js_shell:
            # A content site can look like an empty shell and still carry
            # its whole article in an embedded payload -- that is the
            # common case for server-rendered frameworks. Try reading it
            # before paying ~20s to render, and only escalate if the plain
            # response genuinely yields nothing usable.
            readable_without_browser = False
            if self.is_content:
                try:
                    readable_without_browser = extract_readable(
                        url, html, min_words=getattr(cfg, "min_words", 25)) is not None
                except Exception:
                    readable_without_browser = False
            if readable_without_browser:
                self.browserless_reads += 1
                logging.debug("skipping render, page is readable as served: %s", url)
            else:
                try:
                    page.html = self.browser.fetch_html(url)
                    page.by_browser = True
                except Exception as exc:
                    logging.warning("playwright fallback failed %s: %s", url, exc)
        if (
            self.browser is not None
            and not self.adaptive_force_playwright
            and self.requests_pages_seen >= 6
            and self.requests_js_shell_hits >= 3
            # A server-rendered content site trips the JS-shell heuristic
            # on every page while its text sits in an embedded payload we
            # are already reading. Switching the whole vendor to a browser
            # there costs ~20s per page and returns the same text.
            and not (self.is_content and self.browserless_reads >= 2)
        ):
            self.adaptive_force_playwright = True
            logging.info(
                "Adaptive mode enabled Playwright primary for vendor=%s (requests_pages=%s js_shell_hits=%s)",
                cfg.name,
                self.requests_pages_seen,
                self.requests_js_shell_hits,
            )

    def _challenge_answered_by_the_api(self, page: _Fetched) -> bool:
        """A page that is only a bot check: the help center's API is asked for its links instead."""
        if not is_cloudflare_challenge_html(page.html):
            return False
        try:
            api_links = discover_links_via_zendesk_api(self.session, page.url, self.cfg.allowed_hosts)
        except Exception as exc:
            logging.warning("zendesk api fallback failed %s: %s", page.url, exc)
            api_links = []
        if not api_links:
            return False
        self.zendesk_api_seed_done = True
        logging.info(
            "zendesk api fallback vendor=%s url=%s links=%s",
            self.cfg.name,
            page.url,
            len(api_links),
        )
        self._enqueue(api_links, page.depth)
        self._count_page()
        return True

    def _keep(self, page: _Fetched) -> None:
        """What a fetched page gives: its media, its content or product row, its links, and the cache."""
        cfg = self.cfg
        url = page.url
        cached = page.cached
        cache_matches = bool(cached) and (
            page.not_modified or (cached.get("digest") == self.page_cache.digest(page.html)
                                  and bool(cached.get("rendered")) == page.by_browser))
        from .media import discover_media
        captured_media = list(cached.get('media') or []) if page.not_modified else discover_media(page.html, url)
        captured_media = [m for m in captured_media if includes(cfg, 'images' if m['kind'] == 'image' else 'videos')]
        if captured_media:
            write_jsonl(self.media_path, captured_media)
        elif not self.media_file_ready:
            open(self.media_path, "a", encoding="utf-8").close()
        self.media_file_ready = True
        if cache_matches:
            self.pages_reused += 1
        else:
            self.pages_changed += 1

        if self.save_html_snapshots and not page.not_modified:
            snapshot_path = os.path.join(self.html_dir, f"{url_hash(url)}.html")
            with open(snapshot_path, "w", encoding="utf-8", errors="ignore") as file:
                file.write(page.html)

        content_row = self._keep_content_page(page, captured_media)

        if guess_is_catalog_page(url, cfg):
            self.catalog_links.add(url)

        parsed_row = self._keep_product_page(page, cache_matches)

        if cache_matches:
            discovered_links = list(cached.get("links") or [])
        else:
            discovered_links = extract_links(url, page.html)
            discovered_links.extend(extract_links_from_embedded_data(url, page.html, cfg))
        if not page.not_modified:
            # A content page is cached as its row, which is what the next crawl
            # compares against and what it serves when the site answers 304.
            cache_row = parsed_row
            if self.is_content:
                cache_row = content_row if content_row is not None else cached.get("row")
            self.page_cache.save(url, page.html, cache_row, discovered_links, page.headers, rendered=page.by_browser,
                                 media=captured_media)
        self._enqueue(discovered_links, page.depth)

    def _keep_content_page(self, page: _Fetched, captured_media: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """A content source keeps the page itself. Product extraction, catalog
        detection and their keyword heuristics do not apply here."""
        cfg = self.cfg
        url = page.url
        cached = page.cached
        content_row = None
        if self.is_content and (includes(cfg, 'pages') or captured_media):
            if url not in self.captured_page_urls:
                previous = cached.get("row") if isinstance(cached.get("row"), dict) else None
                if not includes(cfg, 'pages'):
                    from .readable import ReadablePage
                    label = captured_media[0].get('title') or cfg.name
                    content_row = ReadablePage(url=url, title=label, markdown=label, word_count=len(label.split()), lang='', source='media').to_row()
                elif page.not_modified and previous and previous.get("markdown"):
                    # The server says nothing changed and sends no body to read;
                    # the page is what the previous crawl kept.
                    content_row = dict(previous)
                else:
                    readable = extract_readable(url, page.html, min_words=getattr(cfg, "min_words", 25), include_media=True)
                    content_row = readable.to_row() if readable is not None else None
                if content_row is not None:
                    content_row['media'] = captured_media
                    if not includes(cfg, 'images'):
                        content_row['images'] = []
                if content_row is None:
                    self.pages_thin += 1
                    logging.info("skip thin page vendor=%s url=%s", cfg.name, url)
                else:
                    digest_matches = (cached.get("digest") == self.page_cache.digest(page.html)) if cached and not previous else None
                    stamp_change(content_row, previous, int(time.time()), previous_digest_matches=digest_matches)
                    self.captured_page_urls.add(url)
                    self.page_rows.append(content_row)
                    self.pages_captured += 1
                    self.page_words += int(content_row.get("word_count") or 0)
                    if len(self.page_rows) >= PRODUCT_ROWS_FLUSH_SIZE:
                        write_jsonl(self.pages_path, self.page_rows)
                        self.page_rows = []
        return content_row

    def _keep_product_page(self, page: _Fetched, cache_matches: bool) -> Optional[Dict[str, Any]]:
        cfg = self.cfg
        url = page.url
        cached = page.cached
        parsed_row = None
        if not self.is_content and guess_is_productish(url, cfg) and url not in self.parsed_product_urls and url not in self.parsed_catalog_urls:
            if cache_matches and isinstance(cached.get("row"), dict):
                parsed_row = dict(cached["row"])
            else:
                parsed_row = parse_product_page(url, page.html, getattr(cfg, "custom_selectors", None))
            ensure_catalog_number(parsed_row)
            if (
                self.browser is not None
                and self.use_playwright_fallback
                and not page.by_browser
                and not page.not_modified
                and needs_js_enrichment(parsed_row)
            ):
                try:
                    rendered_html = self.browser.fetch_html(url)
                    rendered_row = parse_product_page(url, rendered_html, getattr(cfg, "custom_selectors", None))
                    ensure_catalog_number(rendered_row)
                    if product_row_quality_score(rendered_row) >= product_row_quality_score(parsed_row):
                        parsed_row = rendered_row
                        page.html = rendered_html
                        page.by_browser = True
                        logging.info("js enrichment applied vendor=%s url=%s", cfg.name, url)
                except Exception as exc:
                    logging.warning("js enrichment failed %s: %s", url, exc)
            if str(parsed_row.get("content_type", "")).strip().lower() == "interactive_catalog":
                self.parsed_catalog_urls.add(url)
                self.catalog_rows.append(parsed_row)
                if len(self.catalog_rows) >= PRODUCT_ROWS_FLUSH_SIZE:
                    write_jsonl(self.catalog_entries_path, self.catalog_rows)
                    self.catalog_rows = []
                logging.info("capture interactive catalog page vendor=%s url=%s", cfg.name, url)
            elif not bool(parsed_row.get("is_product_detail", True)):
                logging.info("skip listing-like page vendor=%s url=%s", cfg.name, url)
            else:
                self.parsed_product_urls.add(url)
                self.product_rows.append(parsed_row)
                # Batch product writes to reduce disk I/O during long crawls.
                if len(self.product_rows) >= PRODUCT_ROWS_FLUSH_SIZE:
                    write_jsonl(self.products_path, self.product_rows)
                    self.product_rows = []
        return parsed_row

    # -- the end ---------------------------------------------------------------------------------------

    def _finish(self) -> CrawlResult:
        cfg = self.cfg
        if self.product_rows:
            write_jsonl(self.products_path, self.product_rows)
        if self.catalog_rows:
            write_jsonl(self.catalog_entries_path, self.catalog_rows)
        if self.page_rows:
            write_jsonl(self.pages_path, self.page_rows)

        with open(os.path.join(self.site_dir, "catalog_links.txt"), "w", encoding="utf-8") as file:
            for link in sorted(self.catalog_links):
                file.write(link + "\n")

        with open(os.path.join(self.site_dir, "download_links.txt"), "w", encoding="utf-8") as file:
            for link in sorted(self.download_links):
                file.write(link + "\n")

        if not self.stopped and not self.rate_limited:
            self._fetch_linked_documents()

        boilerplate_removed = 0
        if self.is_content and os.path.exists(self.pages_path):
            # Site menus and footers came with every page; text repeated across most of
            # this crawl's pages is removed so each page keeps what it actually says.
            stored = list(load_jsonl(self.pages_path))
            cleaned, boilerplate_removed = strip_repeated_blocks(stored)
            if boilerplate_removed:
                write_jsonl_fresh(self.pages_path, cleaned)
                self.page_words = sum(int(row.get("word_count") or 0) for row in cleaned)
                logging.info("vendor=%s removed %d repeated blocks (menus, footers)", cfg.name, boilerplate_removed)

        if self.stopped or self.rate_limited:
            self._save_checkpoint()
        else:
            remove_checkpoint(self.checkpoint_path)

        catalog_total = len(self.parsed_product_urls)
        catalog_missing = 0
        if os.path.exists(self.products_path):
            try:
                rows = load_jsonl(self.products_path)
                catalog_total = len(rows)
                catalog_missing = sum(1 for row in rows if not str(row.get("catalog_number", "")).strip())
            except Exception:
                catalog_missing = 0
        catalog_coverage_pct = 0.0 if catalog_total <= 0 else ((catalog_total - catalog_missing) / catalog_total) * 100.0

        # Auto-Heal: 0 products or weak catalog-number coverage, if Gemini is configured
        if not self.is_content and not self.stopped and self.pages_crawled > 0 and (catalog_total == 0 or catalog_coverage_pct < 60.0):
            _auto_heal_vendor_if_needed(cfg, self.seen, self.html_dir)

        result = CrawlResult(
            vendor=cfg.name,
            pages_crawled=self.pages_crawled,
            catalog_pages=len(self.catalog_links),
            downloads=len(self.download_links),
            downloads_completed=len(self.downloaded_urls.intersection(self.download_links)),
            downloads_failed=len(self.download_attempts - self.downloaded_urls),
            products_total=catalog_total,
            products_new=max(0, len(self.parsed_product_urls) - self.products_before),
            resumed=self.resumed,
            stopped=self.stopped,
            checkpoint_path=self.checkpoint_path,
            elapsed_sec=time.time() - self.started,
            catalog_missing=catalog_missing,
            catalog_coverage_pct=catalog_coverage_pct,
            pages_reused=self.pages_reused,
            pages_changed=self.pages_changed,
            http_not_modified=self.http_not_modified,
            fetch_failures=self.fetch_failures,
            finish_reason=("stopped" if self.stopped else "rate_limited" if self.rate_limited
                           else "page_budget" if self.queue or self.zendesk_api_limited else "queue_exhausted"),
            kind="content" if self.is_content else "catalog",
            pages_captured=self.pages_captured,
            pages_thin=self.pages_thin,
            page_words=self.page_words,
            boilerplate_blocks_removed=boilerplate_removed,
        )
        write_json(self.report_path, result.to_dict())
        _event(self.run_id, "crawl_done", **result.to_dict())
        return result

    def _fetch_linked_documents(self) -> None:
        """The files the pages linked to and the loop did not fetch (documents on another host, presentations)."""
        cfg = self.cfg
        for link in tqdm(sorted(self.download_links), desc=f"Downloading binaries {cfg.name}", unit="file"):
            if _wait_if_paused(self.pause_flag_path, self.stop_flag_path, cfg.name):
                self.stopped = True
                _event(self.run_id, "crawl_stop_requested", vendor=cfg.name, pages_crawled=self.pages_crawled)
                break
            if self._needs_download(link):
                from .presentations import is_presentation_url
                if is_presentation_url(link):
                    self._capture_presentation(link)
                    continue
                self.download_attempts.add(link)
                saved = download_file(self.session, link, self.downloads_dir)
                if saved:
                    self.downloaded_urls.add(link)
                    # Linked documents are fetched after the page loop, whose rows are
                    # already written; append the PDF's sections to the same file.
                    rows = self._pdf_rows(link, saved)
                    if rows:
                        write_jsonl(self.pages_path, rows)
                        self.pages_captured += len(rows)
                        self.page_words += sum(int(row["word_count"]) for row in rows)
            sleep_polite(cfg)


def crawl_site(
    cfg: SiteConfig,
    out_root: str,
    run_id: str,
    resume: bool = False,
    checkpoint_every: int = 20,
    ignore_robots: bool = False,
    control_dir: str = "",
    save_html_snapshots: bool = False,
) -> CrawlResult:
    return _SiteCrawl(cfg, out_root, run_id, resume=resume, checkpoint_every=checkpoint_every,
                      ignore_robots=ignore_robots, control_dir=control_dir,
                      save_html_snapshots=save_html_snapshots).run()


def _persist_healed_vendor_rules(cfg: SiteConfig, diag: Dict[str, Any]) -> None:
    """Write healed selectors to the active company indexes file, not the global template catalog."""
    vendors_file = str(os.environ.get("CATALOG_VENDORS_FILE") or "").strip()
    normalized = vendors_file.replace("\\", "/")
    if vendors_file and "company_indexes" in normalized:
        try:
            from pathlib import Path
            from backend.services.index_service import index_service

            company_id = Path(vendors_file).stem
            index_service.apply_heal_diagnosis(company_id, cfg.name, diag)
            logging.info("Saved AI-healed rules for %s to company indexes %s", cfg.name, company_id)
            return
        except Exception as exc:
            logging.warning("Could not persist company-scoped heal for %s: %s", cfg.name, exc)
            return
    try:
        from backend.services.vendor_service import vendor_service

        all_vendors = vendor_service.get_all_vendors()
        for vendor in all_vendors:
            if str(vendor.get("name") or "").lower() != cfg.name.lower():
                continue
            if diag.get("recommended_start_urls"):
                vendor["start_urls"] = diag["recommended_start_urls"]
            if diag.get("use_playwright") is not None:
                vendor["use_playwright"] = bool(diag.get("use_playwright"))
            if diag.get("product_keywords"):
                vendor["product_keywords"] = diag["product_keywords"]
            if diag.get("custom_selectors"):
                vendor["custom_selectors"] = diag["custom_selectors"]
            break
        vendor_service.save_vendors(all_vendors)
        logging.info("Saved AI-healed rules for vendor %s to global vendors.json", cfg.name)
    except Exception as exc:
        logging.warning("Could not persist global heal for %s: %s", cfg.name, exc)


def _auto_heal_vendor_if_needed(cfg: SiteConfig, seen_urls: Set[str], html_dir: str) -> None:
    """If Gemini Auto-Healing is configured and enabled, diagnose failed vendor and persist new rules."""
    try:
        from backend.core.config import settings
        from backend.services.gemini_service import gemini_service

        ai_cfg = settings.load_ai_config()
        if not ai_cfg.get("gemini_api_key") or not ai_cfg.get("auto_heal_enabled", True):
            return

        sample_html = ""
        sample_url = ""
        for url in seen_urls:
            snap = os.path.join(html_dir, f"{url_hash(url)}.html")
            if os.path.exists(snap):
                try:
                    with open(snap, "r", encoding="utf-8", errors="ignore") as f:
                        sample_html = f.read()
                        sample_url = url
                        if len(sample_html) > 1000:
                            break
                except Exception:
                    pass

        if not sample_html and cfg.start_urls:
            sample_url = cfg.start_urls[0]
            try:
                from backend.core.http_safety import public_http_get
                resp = public_http_get(sample_url, timeout=12)
                sample_html = resp.text
            except Exception:
                pass

        if not sample_html:
            return

        logging.info("Triggering Gemini AI Auto-Healing diagnosis for vendor: %s (url=%s)", cfg.name, sample_url)
        diagnosis_res = gemini_service.diagnose_and_heal_vendor(
            vendor_name=cfg.name,
            target_url=sample_url,
            raw_html=sample_html,
            sample_links=list(seen_urls)[:30],
        )

        if diagnosis_res.get("ok"):
            diag = diagnosis_res.get("diagnosis", {})
            logging.info("Gemini AI Auto-Healing succeeded for %s: %s", cfg.name, diag.get("analysis", ""))
            _persist_healed_vendor_rules(cfg, diag)
    except Exception as exc:
        logging.warning("AI Auto-Healing hook encountered error (non-fatal): %s", exc)
