"""A bounded, read-only one-page extraction preview for the calibration dialog.

This uses the crawler's page parsers and public network guard. It never writes a
catalog, starts a crawl, or calls an external knowledge destination.
"""

from __future__ import annotations

import html as html_module
from typing import Any, Dict
from urllib.parse import urlparse

from pipeline.config import SiteConfig
from pipeline.crawler.collection import includes
from pipeline.crawler.discovery import discover_urls
from pipeline.crawler.fetch import PlaywrightSession
from pipeline.crawler.media import discover_media
from pipeline.crawler.parse import extract_links, parse_product_page
from pipeline.crawler.readable import extract_readable
from pipeline.crawler.utils import guess_is_productish, same_host
from pipeline.crawler.zendesk import contextual_article_title, list_help_center_articles

from .content_calibration import SafeSession


def _empty(kind: str, url: str, status: str, reason: str) -> Dict[str, Any]:
    return {"kind": kind, "status": status, "url": url, "reason": reason,
            "title": "", "excerpt": "", "word_count": 0, "fields": {}}


def _read_page(session: SafeSession, url: str):
    try:
        return session.get(url, timeout=20, allow_redirects=True)
    except Exception:
        return None


def _content_preview(start_url: str, plan: Dict[str, Any], index: Dict[str, Any]) -> Dict[str, Any]:
    if not includes(index, "pages"):
        return _empty("content", start_url, "skipped", "pages_disabled")
    host = (urlparse(start_url).hostname or "").lower()
    min_words = max(0, int(index.get("min_words") or 25))
    session = SafeSession()
    verified = plan.get("verified_discovery") or {}
    sample_url = str(verified.get("sample_url") or "")
    if verified.get("method") == "zendesk_help_center_api" and sample_url:
        try:
            articles, _ = list_help_center_articles(session, sample_url, [host], 1)
        except Exception:
            articles = []
        if not articles:
            return _empty("content", sample_url, "error", "sample_unavailable")
        article = articles[0]
        title = contextual_article_title(str(index.get("name") or ""), article)
        url = str(article.get("html_url") or sample_url)
        body = str(article.get("body") or "")
        markup = f"<html><title>{html_module.escape(title)}</title><main><h1>{html_module.escape(title)}</h1>{body}</main></html>"
        source = "zendesk_api"
    else:
        url = start_url
        if plan.get("sitemap_pages") and plan.get("scope") not in {"single", "list"}:
            try:
                candidates = discover_urls(
                    session, [start_url], [host],
                    include_patterns=plan.get("include_url_patterns") or [],
                    exclude_patterns=plan.get("exclude_url_patterns") or [], limit=30,
                )
                url = next((candidate for candidate in candidates if candidate.rstrip("/") != start_url.rstrip("/")), start_url)
            except Exception:
                pass
        response = _read_page(session, url)
        if response is None:
            return _empty("content", url, "error", "fetch_failed")
        if response.status_code >= 400:
            return _empty("content", url, "blocked", f"http_{response.status_code}")
        markup = response.text
        source = "html"

    media = [item for item in discover_media(markup, url)
             if includes(index, "images" if item["kind"] == "image" else "videos")]
    page = extract_readable(url, markup, min_words=min_words, include_media=bool(media))
    if page is None and source == "html" and plan.get("use_playwright"):
        try:
            with PlaywrightSession() as browser:
                markup = browser.fetch_html(url)
            media = [item for item in discover_media(markup, url)
                     if includes(index, "images" if item["kind"] == "image" else "videos")]
            page = extract_readable(url, markup, min_words=min_words, include_media=bool(media))
            source = "browser"
        except Exception:
            return _empty("content", url, "error", "browser_failed")
    if page is None:
        return _empty("content", url, "empty", "below_text_threshold")
    return {"kind": "content", "status": "captured", "url": page.url,
            "reason": "", "title": page.title, "excerpt": page.markdown[:1500],
            "word_count": page.word_count, "fields": {"source": source, "media_count": len(media)}}


def _catalog_preview(start_url: str, recipe: Any, index: Dict[str, Any]) -> Dict[str, Any]:
    host = (urlparse(start_url).hostname or "").lower()
    patterns = list(recipe.product_link_patterns or index.get("product_keywords") or [])
    cfg = SiteConfig(name=str(index.get("name") or recipe.vendor_name), start_urls=[start_url],
                     allowed_hosts=[host], product_keywords=patterns)
    session = SafeSession()
    response = _read_page(session, start_url)
    if response is None:
        return _empty("catalog", start_url, "error", "fetch_failed")
    if response.status_code >= 400:
        return _empty("catalog", start_url, "blocked", f"http_{response.status_code}")
    url, markup = start_url, response.text
    if not guess_is_productish(url, cfg):
        candidate = next((link for link in extract_links(start_url, markup)
                          if same_host(link, [host]) and guess_is_productish(link, cfg)), "")
        if candidate:
            response = _read_page(session, candidate)
            if response is None:
                return _empty("catalog", candidate, "error", "fetch_failed")
            if response.status_code >= 400:
                return _empty("catalog", candidate, "blocked", f"http_{response.status_code}")
            url, markup = candidate, response.text
    row = parse_product_page(url, markup, recipe.extraction_selectors or index.get("custom_selectors") or {})
    if bool(recipe.stealth_settings.get("force_playwright")) and not row.get("is_product_detail"):
        try:
            with PlaywrightSession() as browser:
                markup = browser.fetch_html(url)
            row = parse_product_page(url, markup, recipe.extraction_selectors or index.get("custom_selectors") or {})
        except Exception:
            return _empty("catalog", url, "error", "browser_failed")
    if not row.get("is_product_detail") or row.get("content_type") == "interactive_catalog":
        return _empty("catalog", url, "empty", "no_product_on_page")
    fields = {key: str(row.get(key) or "")[:400] for key in
              ("product_name", "model", "catalog_number", "sku", "brand", "price", "product_description")
              if row.get(key)}
    return {"kind": "catalog", "status": "captured", "url": url, "reason": "",
            "title": fields.get("product_name") or str(row.get("title") or ""),
            "excerpt": fields.get("product_description", ""), "word_count": 0, "fields": fields}


def preview_calibrated_page(start_url: str, recipe: Any, index: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Extract one representative page without persisting or publishing it."""
    index = index or {}
    if recipe.content_plan is not None:
        return _content_preview(start_url, recipe.content_plan, index)
    return _catalog_preview(start_url, recipe, index)
