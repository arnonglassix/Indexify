"""Crawl engine: BFS crawl loop, checkpointing, pause/stop control, and CrawlResult."""

import logging
import html as html_module
import urllib.parse
import os
import shutil
import time
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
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
    started = time.time()

    site_dir = os.path.join(out_root, safe_filename(cfg.name))
    html_dir = os.path.join(site_dir, "html")
    downloads_dir = os.path.join(site_dir, "downloads")
    checkpoint_path = os.path.join(site_dir, "checkpoint.json")
    products_path = os.path.join(site_dir, "products.jsonl")
    catalog_entries_path = os.path.join(site_dir, "catalog_entries.jsonl")
    pages_path = os.path.join(site_dir, "pages.jsonl")
    media_path = os.path.join(site_dir, "media.jsonl")
    # An existing media.jsonl, even empty, tells the media service this crawl took its own
    # inventory (a missing one means "derive images from the pages"). It is created at the
    # first fetched page, as before, but only once rather than reopened for every page.
    media_file_ready = False
    report_path = os.path.join(site_dir, "report.json")
    page_cache = PageCache(site_dir, cfg)
    pages_reused = pages_changed = http_not_modified = fetch_failures = 0

    os.makedirs(site_dir, exist_ok=True)
    if save_html_snapshots:
        os.makedirs(html_dir, exist_ok=True)
    elif os.path.isdir(html_dir):
        shutil.rmtree(html_dir, ignore_errors=True)
    os.makedirs(downloads_dir, exist_ok=True)

    queue: Deque[Tuple[str, int]] = deque()
    seen: Set[str] = set()
    enqueued: Set[str] = set()

    parsed_product_urls: Set[str] = set()
    parsed_catalog_urls: Set[str] = set()
    captured_page_urls: Set[str] = set()
    page_rows: List[Dict[str, Any]] = []
    pages_captured = pages_thin = 0
    page_words = 0
    is_content = str(getattr(cfg, "kind", "catalog")).lower() == "content"
    browserless_reads = 0
    catalog_links: Set[str] = set()
    download_links: Set[str] = set()
    downloaded_urls: Set[str] = set()
    download_attempts: Set[str] = set()

    if resume and os.path.exists(products_path):
        for row in load_jsonl(products_path):
            existing_url = canonicalize_url(str(row.get("url", "")).strip())
            if existing_url:
                parsed_product_urls.add(existing_url)
    if resume and os.path.exists(catalog_entries_path):
        for row in load_jsonl(catalog_entries_path):
            existing_url = canonicalize_url(str(row.get("url", "")).strip())
            if existing_url:
                parsed_catalog_urls.add(existing_url)

    # On fresh (non-resume) runs, truncate the products file so stale data
    # does not persist. We intentionally do not seed dedup from prior output
    # in this mode, so products discovered again are re-written to the fresh file.
    if not resume and os.path.exists(products_path):
        write_jsonl_fresh(products_path, [])
    if not resume and os.path.exists(catalog_entries_path):
        write_jsonl_fresh(catalog_entries_path, [])
    if resume and os.path.exists(pages_path):
        for row in load_jsonl(pages_path):
            existing_url = canonicalize_url(str(row.get("url", "")).strip())
            if existing_url:
                captured_page_urls.add(existing_url)
                # A PDF is stored as sections at "<file>#page=N"; the file itself is done.
                if row.get("source") == "pdf":
                    captured_page_urls.add(canonicalize_url(existing_url.split("#", 1)[0]))
    if not resume and os.path.exists(pages_path):
        write_jsonl_fresh(pages_path, [])
    if not resume:
        write_jsonl_fresh(media_path, [])
        write_jsonl_fresh(os.path.join(site_dir, 'presentations.jsonl'), [])

    pages_crawled = 0
    resumed = False
    stopped = False
    control_dir = os.path.abspath(control_dir) if str(control_dir or "").strip() else ""
    pause_flag_path = ""
    stop_flag_path = ""
    if control_dir:
        os.makedirs(control_dir, exist_ok=True)
        pause_flag_path, stop_flag_path = _control_file_paths(control_dir)

    if resume:
        checkpoint = load_checkpoint(checkpoint_path)
        if checkpoint:
            queue = deque((str(item[0]), int(item[1])) for item in checkpoint.get("queue", []))
            queue = deque((canonicalize_url(url), depth) for url, depth in queue)
            seen = {canonicalize_url(url) for url in checkpoint.get("seen", [])}
            enqueued = {canonicalize_url(url) for url in checkpoint.get("enqueued", [])}
            parsed_product_urls.update({canonicalize_url(url) for url in checkpoint.get("parsed_product_urls", [])})
            parsed_catalog_urls.update({canonicalize_url(url) for url in checkpoint.get("parsed_catalog_urls", [])})
            catalog_links = {canonicalize_url(url) for url in checkpoint.get("catalog_links", [])}
            download_links = {canonicalize_url(url) for url in checkpoint.get("download_links", [])}
            downloaded_urls = {canonicalize_url(url) for url in checkpoint.get("downloaded_urls", [])}
            pages_crawled = int(checkpoint.get("pages_crawled", 0))
            resumed = True

    if not queue:
        for start_url in cfg.start_urls:
            normalized = canonicalize_url(norm_url(start_url))
            queue.append((normalized, 0))
            enqueued.add(normalized)

    _event(run_id, "crawl_start", vendor=cfg.name, resume=resume, resumed=resumed)

    session = requests.Session()
    robots = RobotsCache()
    throttle = PoliteThrottle(cfg)
    rate_limited = False
    rate_limit_retried: Set[str] = set()
    # Polite mode obeys robots.txt for this site even when the run as a whole ignores it.
    respect_robots = bool(getattr(cfg, "respect_robots", False))

    def pdf_rows(url: str, saved_path: Optional[str]) -> List[Dict[str, Any]]:
        """A downloaded PDF's text as content pages; empty for anything else."""
        if saved_path and not includes(cfg, download_kind(str(saved_path))):
            return []
        media_rows = []
        if saved_path and str(saved_path).lower().endswith(('.pdf', '.docx')):
            from pathlib import Path
            from .media import document_media
            try:
                media_rows = document_media(Path(saved_path), url)
                for media_row in media_rows:
                    media_row['local_path'] = os.path.relpath(saved_path, site_dir)
                write_jsonl(media_path, media_rows)
            except Exception:
                logging.warning('Document media discovery failed vendor=%s', cfg.name)
        if not saved_path or not str(saved_path).lower().endswith(".pdf") or url in captured_page_urls:
            return []
        # Marked before reading, so a PDF that fails is not fetched again in this run;
        # a later resume rebuilds this set from the stored pages and tries it again.
        captured_page_urls.add(url)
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
        previous = page_cache.previous_sections(url)
        now = int(time.time())
        rows = [stamp_change(document.to_row(), previous.get(document.url), now) for document in documents]
        page_cache.remember_sections(url, rows)
        return rows

    def needs_download(url: str, content_kind=None) -> bool:
        """A file still to fetch. For a content source a PDF is done only once its
        sections are stored, not when the file is: a crawl resumed from a run that
        downloaded the PDF without reading it would otherwise never read it."""
        if not includes(cfg, content_kind or download_kind(url)):
            return False
        if url not in downloaded_urls:
            return True
        return _is_pdf_url(url) and url not in captured_page_urls

    def capture_presentation(url):
        from pathlib import Path
        from . import presentations
        from .readable import ReadablePage
        if url in downloaded_urls or not includes(cfg, 'presentations'):
            return
        descriptor = {'url': (presentations.google_slides(url) or (url,))[0],
                      'title': Path(urllib.parse.urlsplit(url).path).name or cfg.name}
        try:
            path = presentations.fetch(url, downloads_dir)
            descriptor['local_path'] = os.path.relpath(path, site_dir)
            descriptor['title'] = presentations.document_title(path, cfg.name if presentations.google_slides(url) else descriptor['title'])
        except Exception:
            descriptor['error'] = 'המצגת אינה זמינה לייבוא ציבורי, חסומה לייצוא או אינה תקינה'
        write_jsonl(os.path.join(site_dir, 'presentations.jsonl'), [descriptor])
        # A factual source label permits publication of this asynchronous source;
        # it is not interpreted slide content and is excluded from product counts.
        page = ReadablePage(url=descriptor['url'], title=descriptor['title'], markdown=descriptor['title'],
                            word_count=len(descriptor['title'].split()), lang='', source='presentation_pending')
        write_jsonl(pages_path, [stamp_change(page.to_row(), None, int(time.time()))])
        downloaded_urls.add(url)

    # A content source asks the site for its own index before following any links.
    # Link-following finds only what the navigation exposes and costs a request per
    # page to learn it; a sitemap is one request, authoritative, and includes pages
    # nothing links to. Catalog crawls are untouched -- they are steered by product
    # keywords, which a sitemap does not replace.
    zendesk_api_limited = False
    zendesk_api_seed_done = False
    if is_content and not resumed and len(cfg.start_urls) == 1 and includes(cfg, 'pages'):
        start_url = canonicalize_url(norm_url(cfg.start_urls[0]))
        if parse_help_center_target(start_url):
            try:
                articles, zendesk_api_limited = list_help_center_articles(
                    session, start_url, cfg.allowed_hosts, cfg.max_pages)
            except Exception as exc:
                logging.warning("zendesk article discovery failed for %s: %s", cfg.name, exc)
                articles = []
            if articles:
                from .media import discover_media
                logging.info("vendor=%s discovered %d public Zendesk articles", cfg.name, len(articles))
                for article in articles:
                    url = canonicalize_url(str(article['html_url']))
                    if url in captured_page_urls:
                        continue
                    title = contextual_article_title(cfg.name, article)
                    body = str(article.get('body') or '')
                    article_html = f"<html><title>{html_module.escape(title)}</title><main><h1>{html_module.escape(title)}</h1>{body}</main></html>"
                    media = [item for item in discover_media(article_html, url)
                             if includes(cfg, 'images' if item['kind'] == 'image' else 'videos')]
                    if media:
                        write_jsonl(media_path, media)
                    page = extract_readable(url, article_html, min_words=cfg.min_words,
                                            include_media=bool(media))
                    if page is None:
                        pages_thin += 1
                    else:
                        row = page.to_row()
                        row['source'] = 'zendesk_api'
                        row['media'] = media
                        if not includes(cfg, 'images'):
                            row['images'] = []
                        stamp_change(row, None, int(time.time()))
                        page_rows.append(row)
                        captured_page_urls.add(url)
                        pages_captured += 1
                        page_words += int(row['word_count'])
                    _enqueue_discovered_links(
                        extract_links(url, body), cfg, depth=0, queue=queue,
                        seen=seen, enqueued=enqueued, catalog_links=catalog_links,
                        download_links=download_links)
                    pages_crawled += 1
                if includes(cfg, 'pdf') or includes(cfg, 'documents'):
                    try:
                        attachment_links = discover_links_via_zendesk_api(
                            session, start_url, cfg.allowed_hosts)
                    except Exception as exc:
                        logging.warning("zendesk attachment discovery failed for %s: %s", cfg.name, exc)
                        attachment_links = []
                    _enqueue_discovered_links(
                        attachment_links, cfg, depth=0, queue=queue,
                        seen=seen, enqueued=enqueued, catalog_links=catalog_links,
                        download_links=download_links)
                seen.add(start_url)
                queue = deque((url, depth) for url, depth in queue if url != start_url)
                if page_rows:
                    write_jsonl(pages_path, page_rows)
                    page_rows = []
                zendesk_api_seed_done = True
                _event(run_id, "zendesk_articles", vendor=cfg.name, articles=len(articles),
                       pages_captured=pages_captured, limited=zendesk_api_limited)

    sitemap_seeded = 0
    if is_content:
        try:
            discovered = discover_urls(
                session,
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
            if normalized in enqueued or normalized in seen:
                continue
            enqueued.add(normalized)
            queue.append((normalized, 0))
            sitemap_seeded += 1
        if sitemap_seeded:
            logging.info("vendor=%s seeded %d urls from sitemap", cfg.name, sitemap_seeded)
            _event(run_id, "sitemap_seeded", vendor=cfg.name, urls=sitemap_seeded)
    product_rows: List[Dict[str, Any]] = []
    catalog_rows: List[Dict[str, Any]] = []
    products_before = len(parsed_product_urls)

    use_playwright_primary = cfg.use_playwright
    use_playwright_fallback = bool(cfg.js_fallback)
    adaptive_force_playwright = use_playwright_primary
    requests_pages_seen = 0
    requests_js_shell_hits = 0
    playwright_enabled = PLAYWRIGHT_AVAILABLE and (use_playwright_primary or use_playwright_fallback)
    if (use_playwright_primary or use_playwright_fallback) and not PLAYWRIGHT_AVAILABLE:
        logging.warning("Playwright requested for %s but not installed. Falling back to requests.", cfg.name)
        playwright_enabled = False

    progress = tqdm(total=_estimated_total(pages_crawled, len(queue), cfg.max_pages), desc=f"Crawling {cfg.name}",
                    unit="page", initial=min(pages_crawled, cfg.max_pages))

    with ExitStack() as stack:
        playwright_session = None
        if playwright_enabled and queue:
            try:
                playwright_session = stack.enter_context(PlaywrightSession())
            except Exception as exc:
                logging.warning(
                    "Playwright initialization failed for %s: %s. Falling back to requests.",
                    cfg.name,
                    exc,
                )
                playwright_session = None
        while queue and pages_crawled < cfg.max_pages:
            if _wait_if_paused(pause_flag_path, stop_flag_path, cfg.name):
                stopped = True
                _event(run_id, "crawl_stop_requested", vendor=cfg.name, pages_crawled=pages_crawled)
                save_checkpoint(
                    checkpoint_path,
                    _checkpoint_payload(
                        queue,
                        seen,
                        enqueued,
                        parsed_product_urls,
                        parsed_catalog_urls,
                        catalog_links,
                        download_links,
                        downloaded_urls,
                        pages_crawled,
                    ),
                )
                break

            url, depth = queue.popleft()
            url = canonicalize_url(url)
            if url in seen:
                continue
            seen.add(url)

            linked_document = pdf_only(cfg) and depth == 1 and document_landing(url)
            if depth > cfg.max_depth or (not same_host(url, cfg.allowed_hosts) and not linked_document):
                continue
            if (respect_robots or not ignore_robots) and (not robots.allowed(session, url)):
                continue

            if not zendesk_api_seed_done:
                try:
                    zendesk_links = discover_links_via_zendesk_api(session, url, cfg.allowed_hosts)
                except Exception as exc:
                    logging.warning("zendesk api seed failed %s: %s", url, exc)
                    zendesk_links = []
                if zendesk_links:
                    zendesk_api_seed_done = True
                    logging.info(
                        "zendesk api seed vendor=%s url=%s links=%s",
                        cfg.name,
                        url,
                        len(zendesk_links),
                    )
                    _enqueue_discovered_links(
                        zendesk_links,
                        cfg,
                        depth=depth,
                        queue=queue,
                        seen=seen,
                        enqueued=enqueued,
                        catalog_links=catalog_links,
                        download_links=download_links,
                    )
                    pages_crawled += 1
                    _advance(progress, pages_crawled, len(queue), cfg.max_pages)
                    continue

            from .media import youtube_url, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
            from pathlib import Path
            from .presentations import is_presentation_url
            if is_presentation_url(url):
                capture_presentation(url)
                pages_crawled += 1
                continue
            media_ext = Path(urllib.parse.urlsplit(url).path).suffix.lower()
            if youtube_url(url) or media_ext in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
                if not includes(cfg, 'images' if media_ext in IMAGE_EXTENSIONS else 'videos'):
                    pages_crawled += 1
                    continue
                write_jsonl(media_path, [{'url': youtube_url(url) or url, 'source_url': url, 'title': cfg.name,
                    'kind': 'image' if media_ext in IMAGE_EXTENSIONS else 'video',
                    'provider': 'youtube' if youtube_url(url) else 'direct'}])
                if is_content:
                    from .readable import ReadablePage
                    document = ReadablePage(url=url, title=cfg.name, markdown=cfg.name,
                                            word_count=len(cfg.name.split()), lang='', source='media')
                    page_rows.append(stamp_change(document.to_row(), None, int(time.time())))
                    pages_captured += 1
                pages_crawled += 1
                continue
            if is_download_link(url):
                download_links.add(url)
                if needs_download(url):
                    throttle.before_request()
                    download_attempts.add(url)
                    saved = download_file(session, url, downloads_dir)
                    if saved:
                        downloaded_urls.add(url)
                        rows = pdf_rows(url, saved)
                        page_rows.extend(rows)
                        pages_captured += len(rows)
                        page_words += sum(int(row["word_count"]) for row in rows)
                pages_crawled += 1
                _advance(progress, pages_crawled, len(queue), cfg.max_pages)
                if checkpoint_every > 0 and pages_crawled % checkpoint_every == 0:
                    save_checkpoint(
                        checkpoint_path,
                        _checkpoint_payload(
                            queue,
                            seen,
                            enqueued,
                            parsed_product_urls,
                            parsed_catalog_urls,
                            catalog_links,
                            download_links,
                            downloaded_urls,
                            pages_crawled,
                        ),
                    )
                sleep_polite(cfg)
                continue

            try:
                throttle.before_request()
                html = ""
                fetched_by_playwright = False
                cached = page_cache.get(url)
                not_modified = False
                response_headers = {}
                lower_url = url.lower()
                force_requests_for_binary_candidate = is_download_link(lower_url) or "/article_attachments/" in lower_url
                if adaptive_force_playwright and playwright_session is not None and not force_requests_for_binary_candidate:
                    try:
                        html = playwright_session.fetch_html(url)
                        fetched_by_playwright = True
                    except Exception as exc:
                        logging.warning("playwright fetch failed %s: %s; falling back to requests", url, exc)

                if not fetched_by_playwright:
                    headers = page_cache.conditional_headers(cached)
                    if is_content and not isinstance(cached.get("row"), dict):
                        # A 304 carries no body, so a content page may only be revalidated
                        # when its previous row is cached to stand in for it.
                        headers = {}
                    response = fetch(session, url, headers=headers) if headers else fetch(session, url)
                    response_headers = response.headers
                    error_body = response.text if response.status_code >= 400 else ""
                    if throttle.after_response(response.status_code, error_body, response.headers):
                        # The site keeps refusing us. Stop here rather than turn a rate
                        # limit into a ban, and keep the page so a later run resumes at it.
                        rate_limited = True
                        seen.discard(url)
                        queue.appendleft((url, depth))
                        logging.warning("vendor=%s is rate limiting this crawl (HTTP %s at %s); stopping to respect the site",
                                        cfg.name, response.status_code, url)
                        _event(run_id, "crawl_rate_limited", vendor=cfg.name, url=url, status=response.status_code)
                        break
                    requests_pages_seen += 1
                    content_type = (response.headers.get("Content-Type") or "").lower()
                    from .presentations import is_presentation_response
                    if response.status_code == 200 and is_presentation_response(response):
                        capture_presentation(url)
                        pages_crawled += 1
                        continue
                    if response.status_code == 304:
                        if not cached or not headers:
                            raise ValueError("Server returned 304 without a cached page")
                        not_modified = True
                        http_not_modified += 1
                    if response.status_code >= 400:
                        fetch_failures += 1
                        if is_rate_limited(response.status_code, error_body, response.headers) and url not in rate_limit_retried:
                            # Told to slow down: back off (the throttle waits) and try the
                            # page once more later instead of losing it.
                            rate_limit_retried.add(url)
                            seen.discard(url)
                            queue.append((url, depth))
                        if is_cloudflare_challenge_response(response.status_code, response.text):
                            try:
                                api_links = discover_links_via_zendesk_api(session, response.url or url, cfg.allowed_hosts)
                            except Exception as exc:
                                logging.warning("zendesk api fallback failed %s: %s", url, exc)
                                api_links = []
                            if api_links:
                                zendesk_api_seed_done = True
                                logging.info(
                                    "zendesk api fallback vendor=%s url=%s links=%s",
                                    cfg.name,
                                    url,
                                    len(api_links),
                                )
                                _enqueue_discovered_links(
                                    api_links,
                                    cfg,
                                    depth=depth,
                                    queue=queue,
                                    seen=seen,
                                    enqueued=enqueued,
                                    catalog_links=catalog_links,
                                    download_links=download_links,
                                )
                        pages_crawled += 1
                        _advance(progress, pages_crawled, len(queue), cfg.max_pages)
                        continue
                    if any(mime in content_type for mime in BINARY_MIME_HINTS):
                        content_kind = 'pdf' if 'pdf' in content_type else 'documents'
                        if not includes(cfg, content_kind):
                            download_links.discard(url)
                            pages_crawled += 1
                            continue
                        download_links.add(url)
                        if needs_download(url, content_kind):
                            download_attempts.add(url)
                            saved = download_file(session, url, downloads_dir)
                            if saved:
                                downloaded_urls.add(url)
                                rows = pdf_rows(url, saved)
                                page_rows.extend(rows)
                                pages_captured += len(rows)
                                page_words += sum(int(row["word_count"]) for row in rows)
                        pages_crawled += 1
                        _advance(progress, pages_crawled, len(queue), cfg.max_pages)
                        sleep_polite(cfg)
                        continue
                    html = "" if not_modified else response.text
                    is_js_shell = not not_modified and looks_like_js_shell(html)
                    if is_js_shell:
                        requests_js_shell_hits += 1
                    if playwright_session is not None and use_playwright_fallback and is_js_shell:
                        # A content site can look like an empty shell and still carry
                        # its whole article in an embedded payload -- that is the
                        # common case for server-rendered frameworks. Try reading it
                        # before paying ~20s to render, and only escalate if the plain
                        # response genuinely yields nothing usable.
                        readable_without_browser = False
                        if is_content:
                            try:
                                readable_without_browser = extract_readable(
                                    url, html, min_words=getattr(cfg, "min_words", 25)) is not None
                            except Exception:
                                readable_without_browser = False
                        if readable_without_browser:
                            browserless_reads += 1
                            logging.debug("skipping render, page is readable as served: %s", url)
                        else:
                            try:
                                html = playwright_session.fetch_html(url)
                                fetched_by_playwright = True
                            except Exception as exc:
                                logging.warning("playwright fallback failed %s: %s", url, exc)
                    if (
                        playwright_session is not None
                        and not adaptive_force_playwright
                        and requests_pages_seen >= 6
                        and requests_js_shell_hits >= 3
                        # A server-rendered content site trips the JS-shell heuristic
                        # on every page while its text sits in an embedded payload we
                        # are already reading. Switching the whole vendor to a browser
                        # there costs ~20s per page and returns the same text.
                        and not (is_content and browserless_reads >= 2)
                    ):
                        adaptive_force_playwright = True
                        logging.info(
                            "Adaptive mode enabled Playwright primary for vendor=%s (requests_pages=%s js_shell_hits=%s)",
                            cfg.name,
                            requests_pages_seen,
                            requests_js_shell_hits,
                        )
            except Exception as exc:
                logging.warning("fetch failed %s: %s", url, exc)
                fetch_failures += 1
                pages_crawled += 1
                _advance(progress, pages_crawled, len(queue), cfg.max_pages)
                sleep_polite(cfg)
                continue

            if is_cloudflare_challenge_html(html):
                try:
                    api_links = discover_links_via_zendesk_api(session, url, cfg.allowed_hosts)
                except Exception as exc:
                    logging.warning("zendesk api fallback failed %s: %s", url, exc)
                    api_links = []
                if api_links:
                    zendesk_api_seed_done = True
                    logging.info(
                        "zendesk api fallback vendor=%s url=%s links=%s",
                        cfg.name,
                        url,
                        len(api_links),
                    )
                    _enqueue_discovered_links(
                        api_links,
                        cfg,
                        depth=depth,
                        queue=queue,
                        seen=seen,
                        enqueued=enqueued,
                        catalog_links=catalog_links,
                        download_links=download_links,
                    )
                    pages_crawled += 1
                    _advance(progress, pages_crawled, len(queue), cfg.max_pages)
                    continue

            cache_matches = bool(cached) and (
                not_modified or (cached.get("digest") == page_cache.digest(html)
                                 and bool(cached.get("rendered")) == fetched_by_playwright))
            from .media import discover_media
            captured_media = list(cached.get('media') or []) if not_modified else discover_media(html, url)
            captured_media = [m for m in captured_media if includes(cfg, 'images' if m['kind'] == 'image' else 'videos')]
            if captured_media:
                write_jsonl(media_path, captured_media)
            elif not media_file_ready:
                open(media_path, "a", encoding="utf-8").close()
            media_file_ready = True
            if cache_matches:
                pages_reused += 1
            else:
                pages_changed += 1

            if save_html_snapshots and not not_modified:
                snapshot_path = os.path.join(html_dir, f"{url_hash(url)}.html")
                with open(snapshot_path, "w", encoding="utf-8", errors="ignore") as file:
                    file.write(html)

            content_row = None
            if is_content and (includes(cfg, 'pages') or captured_media):
                # A content source keeps the page itself. Product extraction, catalog
                # detection and their keyword heuristics do not apply here.
                if url not in captured_page_urls:
                    previous = cached.get("row") if isinstance(cached.get("row"), dict) else None
                    if not includes(cfg, 'pages'):
                        from .readable import ReadablePage
                        label = captured_media[0].get('title') or cfg.name
                        content_row = ReadablePage(url=url, title=label, markdown=label, word_count=len(label.split()), lang='', source='media').to_row()
                    elif not_modified and previous and previous.get("markdown"):
                        # The server says nothing changed and sends no body to read;
                        # the page is what the previous crawl kept.
                        content_row = dict(previous)
                    else:
                        page = extract_readable(url, html, min_words=getattr(cfg, "min_words", 25), include_media=True)
                        content_row = page.to_row() if page is not None else None
                    if content_row is not None:
                        content_row['media'] = captured_media
                        if not includes(cfg, 'images'):
                            content_row['images'] = []
                    if content_row is None:
                        pages_thin += 1
                        logging.info("skip thin page vendor=%s url=%s", cfg.name, url)
                    else:
                        digest_matches = (cached.get("digest") == page_cache.digest(html)) if cached and not previous else None
                        stamp_change(content_row, previous, int(time.time()), previous_digest_matches=digest_matches)
                        captured_page_urls.add(url)
                        page_rows.append(content_row)
                        pages_captured += 1
                        page_words += int(content_row.get("word_count") or 0)
                        if len(page_rows) >= PRODUCT_ROWS_FLUSH_SIZE:
                            write_jsonl(pages_path, page_rows)
                            page_rows = []

            if guess_is_catalog_page(url, cfg):
                catalog_links.add(url)

            parsed_row = None
            if not is_content and guess_is_productish(url, cfg) and url not in parsed_product_urls and url not in parsed_catalog_urls:
                if cache_matches and isinstance(cached.get("row"), dict):
                    parsed_row = dict(cached["row"])
                else:
                    parsed_row = parse_product_page(url, html, getattr(cfg, "custom_selectors", None))
                ensure_catalog_number(parsed_row)
                if (
                    playwright_session is not None
                    and use_playwright_fallback
                    and not fetched_by_playwright
                    and not not_modified
                    and needs_js_enrichment(parsed_row)
                ):
                    try:
                        rendered_html = playwright_session.fetch_html(url)
                        rendered_row = parse_product_page(url, rendered_html, getattr(cfg, "custom_selectors", None))
                        ensure_catalog_number(rendered_row)
                        if product_row_quality_score(rendered_row) >= product_row_quality_score(parsed_row):
                            parsed_row = rendered_row
                            html = rendered_html
                            fetched_by_playwright = True
                            logging.info("js enrichment applied vendor=%s url=%s", cfg.name, url)
                    except Exception as exc:
                        logging.warning("js enrichment failed %s: %s", url, exc)
                if str(parsed_row.get("content_type", "")).strip().lower() == "interactive_catalog":
                    parsed_catalog_urls.add(url)
                    catalog_rows.append(parsed_row)
                    if len(catalog_rows) >= PRODUCT_ROWS_FLUSH_SIZE:
                        write_jsonl(catalog_entries_path, catalog_rows)
                        catalog_rows = []
                    logging.info("capture interactive catalog page vendor=%s url=%s", cfg.name, url)
                elif not bool(parsed_row.get("is_product_detail", True)):
                    logging.info("skip listing-like page vendor=%s url=%s", cfg.name, url)
                else:
                    parsed_product_urls.add(url)
                    product_rows.append(parsed_row)
                    # Batch product writes to reduce disk I/O during long crawls.
                    if len(product_rows) >= PRODUCT_ROWS_FLUSH_SIZE:
                        write_jsonl(products_path, product_rows)
                        product_rows = []

            if cache_matches:
                discovered_links = list(cached.get("links") or [])
            else:
                discovered_links = extract_links(url, html)
                discovered_links.extend(extract_links_from_embedded_data(url, html, cfg))
            if not not_modified:
                # A content page is cached as its row, which is what the next crawl
                # compares against and what it serves when the site answers 304.
                cache_row = parsed_row
                if is_content:
                    cache_row = content_row if content_row is not None else cached.get("row")
                page_cache.save(url, html, cache_row, discovered_links, response_headers, rendered=fetched_by_playwright,
                                media=captured_media)
            _enqueue_discovered_links(
                discovered_links,
                cfg,
                depth=depth,
                queue=queue,
                seen=seen,
                enqueued=enqueued,
                catalog_links=catalog_links,
                download_links=download_links,
            )

            pages_crawled += 1
            _advance(progress, pages_crawled, len(queue), cfg.max_pages)

            if checkpoint_every > 0 and pages_crawled % checkpoint_every == 0:
                save_checkpoint(
                    checkpoint_path,
                    _checkpoint_payload(
                        queue,
                        seen,
                        enqueued,
                        parsed_product_urls,
                        parsed_catalog_urls,
                        catalog_links,
                        download_links,
                        downloaded_urls,
                        pages_crawled,
                    ),
                )

            sleep_polite(cfg)

    progress.close()

    if product_rows:
        write_jsonl(products_path, product_rows)
    if catalog_rows:
        write_jsonl(catalog_entries_path, catalog_rows)
    if page_rows:
        write_jsonl(pages_path, page_rows)

    with open(os.path.join(site_dir, "catalog_links.txt"), "w", encoding="utf-8") as file:
        for link in sorted(catalog_links):
            file.write(link + "\n")

    with open(os.path.join(site_dir, "download_links.txt"), "w", encoding="utf-8") as file:
        for link in sorted(download_links):
            file.write(link + "\n")

    if not stopped and not rate_limited:
        for link in tqdm(sorted(download_links), desc=f"Downloading binaries {cfg.name}", unit="file"):
            if _wait_if_paused(pause_flag_path, stop_flag_path, cfg.name):
                stopped = True
                _event(run_id, "crawl_stop_requested", vendor=cfg.name, pages_crawled=pages_crawled)
                break
            if needs_download(link):
                from .presentations import is_presentation_url
                if is_presentation_url(link):
                    capture_presentation(link)
                    continue
                download_attempts.add(link)
                saved = download_file(session, link, downloads_dir)
                if saved:
                    downloaded_urls.add(link)
                    # Linked documents are fetched after the page loop, whose rows are
                    # already written; append the PDF's sections to the same file.
                    rows = pdf_rows(link, saved)
                    if rows:
                        write_jsonl(pages_path, rows)
                        pages_captured += len(rows)
                        page_words += sum(int(row["word_count"]) for row in rows)
            sleep_polite(cfg)

    boilerplate_removed = 0
    if is_content and os.path.exists(pages_path):
        # Site menus and footers came with every page; text repeated across most of
        # this crawl's pages is removed so each page keeps what it actually says.
        stored = list(load_jsonl(pages_path))
        cleaned, boilerplate_removed = strip_repeated_blocks(stored)
        if boilerplate_removed:
            write_jsonl_fresh(pages_path, cleaned)
            page_words = sum(int(row.get("word_count") or 0) for row in cleaned)
            logging.info("vendor=%s removed %d repeated blocks (menus, footers)", cfg.name, boilerplate_removed)

    if stopped or rate_limited:
        save_checkpoint(
            checkpoint_path,
            _checkpoint_payload(
                queue,
                seen,
                enqueued,
                parsed_product_urls,
                parsed_catalog_urls,
                catalog_links,
                download_links,
                downloaded_urls,
                pages_crawled,
            ),
        )
    else:
        remove_checkpoint(checkpoint_path)

    catalog_total = len(parsed_product_urls)
    catalog_missing = 0
    if os.path.exists(products_path):
        try:
            rows = load_jsonl(products_path)
            catalog_total = len(rows)
            catalog_missing = sum(1 for row in rows if not str(row.get("catalog_number", "")).strip())
        except Exception:
            catalog_missing = 0
    catalog_coverage_pct = 0.0 if catalog_total <= 0 else ((catalog_total - catalog_missing) / catalog_total) * 100.0

    # Auto-Heal: 0 products or weak catalog-number coverage, if Gemini is configured
    if not is_content and not stopped and pages_crawled > 0 and (catalog_total == 0 or catalog_coverage_pct < 60.0):
        _auto_heal_vendor_if_needed(cfg, seen, html_dir)

    result = CrawlResult(
        vendor=cfg.name,
        pages_crawled=pages_crawled,
        catalog_pages=len(catalog_links),
        downloads=len(download_links),
        downloads_completed=len(downloaded_urls.intersection(download_links)),
        downloads_failed=len(download_attempts - downloaded_urls),
        products_total=catalog_total,
        products_new=max(0, len(parsed_product_urls) - products_before),
        resumed=resumed,
        stopped=stopped,
        checkpoint_path=checkpoint_path,
        elapsed_sec=time.time() - started,
        catalog_missing=catalog_missing,
        catalog_coverage_pct=catalog_coverage_pct,
        pages_reused=pages_reused,
        pages_changed=pages_changed,
        http_not_modified=http_not_modified,
        fetch_failures=fetch_failures,
        finish_reason="stopped" if stopped else "rate_limited" if rate_limited else "page_budget" if queue or zendesk_api_limited else "queue_exhausted",
        kind="content" if is_content else "catalog",
        pages_captured=pages_captured,
        pages_thin=pages_thin,
        page_words=page_words,
        boilerplate_blocks_removed=boilerplate_removed,
    )
    write_json(report_path, result.to_dict())
    _event(run_id, "crawl_done", **result.to_dict())
    return result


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
