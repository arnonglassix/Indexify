"""Zendesk Help Center API helpers used when HTML pages are bot-blocked."""

import re
import urllib.parse
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

import requests

from .fetch import fetch
from .utils import canonicalize_url, same_host


_HELP_CENTER_KINDS = {"categories", "sections", "articles"}
_ID_RE = re.compile(r"^(\d+)")


@dataclass(frozen=True)
class HelpCenterTarget:
    base_url: str
    locale: str
    kind: str
    object_id: str
    section_id: str = ""
    label_filter: str = ""


def is_cloudflare_challenge_response(status_code: int, body: str) -> bool:
    if status_code not in {403, 429, 503}:
        return False
    return is_cloudflare_challenge_html(body)


def is_cloudflare_challenge_html(body: str) -> bool:
    from .access import is_security_verification
    if is_security_verification(body):
        return True
    text = str(body or "").lower()
    if "just a moment" not in text:
        return False
    return any(token in text for token in ("cloudflare", "cf-ray", "challenge-platform", "browser integrity check"))


def parse_help_center_target(url: str) -> Optional[HelpCenterTarget]:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None

    segments = [part.strip() for part in (parsed.path or "").split("/") if part.strip()]
    if not segments or segments[0].lower() != "hc":
        return None

    locale = "en-us"
    kind = ""
    object_id = ""
    if len(segments) >= 4 and segments[2].lower() in _HELP_CENTER_KINDS:
        locale = segments[1].lower()
        kind = segments[2].lower()
        match = _ID_RE.match(segments[3])
        object_id = str(match.group(1) if match else "").strip()
    elif len(segments) >= 3 and segments[1].lower() in _HELP_CENTER_KINDS:
        kind = segments[1].lower()
        match = _ID_RE.match(segments[2])
        object_id = str(match.group(1) if match else "").strip()
    if not kind or not object_id:
        return None

    params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
    sid_raw = str((params.get("sid") or [""])[0] or "").strip()
    sid_match = _ID_RE.match(sid_raw)
    section_id = str(sid_match.group(1) if sid_match else "").strip()

    label_filter = str((params.get("label") or [""])[0] or "").strip()
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    return HelpCenterTarget(
        base_url=base_url,
        locale=locale,
        kind=kind,
        object_id=object_id,
        section_id=section_id,
        label_filter=label_filter,
    )


def _normalized_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _article_matches_label_filter(article: Dict[str, Any], label_filter: str) -> bool:
    needle = _normalized_text(label_filter)
    if not needle:
        return True

    words = {word for word in (_normalized_text(part) for part in re.split(r"[\s,_-]+", str(label_filter))) if len(word) >= 3}
    words.add(needle)

    title = _normalized_text(article.get("title") or article.get("name"))
    labels = _normalized_text(" ".join(article.get("label_names") or []))
    haystack = f"{title} {labels}".strip()
    if not haystack:
        return False
    return any(token and token in haystack for token in words)


def list_help_center_articles(
    session: requests.Session, start_url: str, allowed_hosts: List[str], limit: int,
) -> tuple[List[Dict[str, Any]], bool]:
    """Read public article bodies from the exact Zendesk category or section.

    The Help Center HTML may be challenged even while its public article API is
    available. The API's category/section endpoint supplies the source boundary;
    article URLs need not repeat the category path.
    """
    target = parse_help_center_target(start_url)
    if target is None or not same_host(start_url, allowed_hosts) or limit <= 0:
        return [], False
    root = f"{target.base_url}/api/v2/help_center/{target.locale}"
    if target.kind == "categories" and target.section_id:
        path = f"sections/{target.section_id}/articles.json"
    elif target.kind in {"categories", "sections"}:
        path = f"{target.kind}/{target.object_id}/articles.json"
    else:
        path = f"articles/{target.object_id}.json"
    next_url = f"{root}/{path}"
    if target.kind != "articles":
        next_url += "?page[size]=100"
    articles: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    limited = False
    while next_url and next_url not in seen and len(seen) < 200:
        parsed = urllib.parse.urlparse(next_url)
        if (f"{parsed.scheme}://{parsed.netloc}" != target.base_url
                or not parsed.path.startswith(f"{root.split(target.base_url, 1)[1]}/")):
            limited = bool(articles)
            break
        seen.add(next_url)
        response = fetch(session, next_url)
        if response.status_code >= 400:
            limited = bool(articles)
            break
        try:
            payload = response.json()
        except Exception:
            limited = bool(articles)
            break
        batch = [payload.get("article")] if target.kind == "articles" else payload.get("articles", [])
        if not isinstance(batch, list):
            limited = bool(articles)
            break
        for article in batch:
            if not isinstance(article, dict) or not _article_matches_label_filter(article, target.label_filter):
                continue
            article_url = str(article.get("html_url") or "")
            if not same_host(article_url, allowed_hosts):
                continue
            if len(articles) >= limit:
                limited = True
                break
            articles.append(article)
        if limited or target.kind == "articles":
            break
        has_more = bool(payload.get("meta", {}).get("has_more"))
        raw_next = str(payload.get("links", {}).get("next") or "").strip()
        if len(articles) >= limit:
            limited = has_more
            break
        if has_more and not raw_next:
            limited = True
        next_url = urllib.parse.urljoin(next_url, raw_next) if has_more and raw_next else ""
    if next_url and len(seen) >= 200:
        limited = True
    section_names: Dict[str, str] = {}
    for section_id in {str(item.get("section_id") or "") for item in articles}:
        if not section_id.isdigit():
            continue
        try:
            response = fetch(session, f"{root}/sections/{section_id}.json")
            if response.status_code == 200:
                section_names[section_id] = str(response.json().get("section", {}).get("name") or "").strip()
        except Exception:
            continue
    return [{**item, "section_name": section_names.get(str(item.get("section_id") or ""), "")}
            for item in articles], limited


def contextual_article_title(source_name: str, article: Dict[str, Any]) -> str:
    """Keep the product/model section beside the article's subject in retrieval."""
    source = str(source_name or "").strip()
    section = str(article.get("section_name") or "").strip()
    subject = str(article.get("title") or article.get("name") or "").strip()
    if source and section.casefold().startswith(source.casefold()):
        section = section[len(source):].strip(" -|–—")
    parts = [part for part in (source, section, subject) if part]
    return " | ".join(part for index, part in enumerate(parts)
                      if part.casefold() not in {previous.casefold() for previous in parts[:index]})


def _load_paged_objects(session: requests.Session, first_url: str, key: str, max_pages: int = 200) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    next_url = str(first_url or "").strip()
    seen_urls: Set[str] = set()
    pages = 0
    while next_url and pages < max_pages:
        if next_url in seen_urls:
            break
        seen_urls.add(next_url)
        response = fetch(session, next_url)
        if response.status_code >= 400:
            break
        try:
            payload = response.json()
        except Exception:
            break

        batch = payload.get(key, [])
        if isinstance(batch, list):
            out.extend(item for item in batch if isinstance(item, dict))

        pages += 1
        has_more = bool(payload.get("meta", {}).get("has_more"))
        raw_next = str(payload.get("links", {}).get("next") or "").strip()
        if not has_more or not raw_next:
            break
        next_url = urllib.parse.urljoin(next_url, raw_next)
    return out


def _collect_article_ids(
    session: requests.Session,
    target: HelpCenterTarget,
) -> Set[str]:
    api_root = f"{target.base_url}/api/v2/help_center"
    api_locale = f"{api_root}/{target.locale}"
    article_ids: Set[str] = set()

    if target.kind == "article":
        article_ids.add(target.object_id)
        return article_ids

    if target.kind == "section" or (target.kind == "category" and target.section_id):
        section_id = target.object_id if target.kind == "section" else target.section_id
        endpoint = f"{api_locale}/sections/{section_id}/articles.json?page[size]=100"
        articles = _load_paged_objects(session, endpoint, "articles")
    else:
        endpoint = f"{api_locale}/categories/{target.object_id}/articles.json?page[size]=100"
        articles = _load_paged_objects(session, endpoint, "articles")

    for article in articles:
        if not _article_matches_label_filter(article, target.label_filter):
            continue
        article_id = str(article.get("id") or "").strip()
        if article_id:
            article_ids.add(article_id)
    return article_ids


def _collect_attachment_links(
    session: requests.Session,
    base_url: str,
    article_ids: Set[str],
    allowed_hosts: List[str],
) -> Set[str]:
    api_root = f"{base_url}/api/v2/help_center"
    links: Set[str] = set()
    for article_id in sorted(article_ids):
        endpoint = f"{api_root}/articles/{article_id}/attachments.json?page[size]=100"
        attachments = _load_paged_objects(session, endpoint, "article_attachments", max_pages=40)
        for attachment in attachments:
            candidate = str(attachment.get("content_url") or "").strip()
            if not candidate:
                relative = str(attachment.get("relative_path") or "").strip()
                if relative:
                    candidate = urllib.parse.urljoin(base_url, relative)
            if not candidate:
                continue
            normalized = canonicalize_url(candidate)
            if not same_host(normalized, allowed_hosts):
                continue
            links.add(normalized)
    return links


def discover_links_via_zendesk_api(
    session: requests.Session,
    blocked_url: str,
    allowed_hosts: List[str],
) -> List[str]:
    target = parse_help_center_target(blocked_url)
    if target is None:
        return []

    article_ids = _collect_article_ids(session, target)
    if not article_ids:
        return []
    links = _collect_attachment_links(session, target.base_url, article_ids, allowed_hosts)
    return sorted(links)
