"""Reuse extraction only after confirming unchanged content and parser settings."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict

from ..storage import save_checkpoint


_PARSER_REVISION = hashlib.sha256(b''.join(Path(__file__).with_name(name).read_bytes()
    for name in ('parse.py', 'readable.py', 'media.py'))).hexdigest()


class PageCache:
    def __init__(self, site_dir: str, cfg: Any):
        self.folder = Path(site_dir) / "_page_cache"
        recipe = {key: getattr(cfg, key, None) for key in (
            "start_urls", "allowed_hosts", "custom_selectors", "product_keywords",
              "catalog_keywords", "use_playwright", "js_fallback", "crawl_content_types",
        )}
        if getattr(cfg, 'auth_config', None):
            recipe['auth_fingerprint'] = hashlib.sha256(json.dumps(cfg.auth_config, sort_keys=True).encode()).hexdigest()
        self.recipe_fingerprint = hashlib.sha256(json.dumps(
            {"parser": _PARSER_REVISION, "recipe": recipe}, sort_keys=True, default=str).encode()).hexdigest()

    def path(self, url: str) -> Path:
        return self.folder / (hashlib.sha256(url.encode()).hexdigest() + ".json")

    # Entries are written without an fsync: an entry lost or cut short by a crash reads
    # as missing, and the page is simply fetched and parsed again.
    def get(self, url: str) -> Dict[str, Any]:
        try:
            row = json.loads(self.path(url).read_text(encoding="utf-8"))
            if row.get("recipe") == self.recipe_fingerprint and row.get("url") == url:
                return row
        except (OSError, ValueError, AttributeError):
            pass
        return {}

    @staticmethod
    def digest(html: str) -> str:
        return hashlib.sha256(html.encode("utf-8")).hexdigest()

    @staticmethod
    def conditional_headers(cached: Dict[str, Any]) -> Dict[str, str]:
        if cached.get("rendered"):
            return {}
        headers = {}
        if cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]
        if cached.get("last_modified"):
            headers["If-Modified-Since"] = cached["last_modified"]
        return headers

    def save(self, url: str, html: str, row: Any, links: list, headers: Any, *, rendered: bool, media=None) -> None:
        save_checkpoint(str(self.path(url)), {
            "url": url, "recipe": self.recipe_fingerprint, "digest": self.digest(html),
            "row": row, "links": links, "rendered": rendered, "media": media or [],
            "etag": headers.get("ETag"), "last_modified": headers.get("Last-Modified"),
        }, durable=False)

    # A PDF is never fetched through the page path, so its sections are remembered
    # under their own key: section url -> the change stamp of that section.
    def previous_sections(self, document_url: str) -> Dict[str, Dict[str, Any]]:
        key = f"pdf:{document_url}"
        try:
            row = json.loads(self.path(key).read_text(encoding="utf-8"))
            if row.get("url") == key and isinstance(row.get("sections"), dict):
                return row["sections"]
        except (OSError, ValueError, AttributeError):
            pass
        return {}

    def remember_sections(self, document_url: str, rows: list) -> None:
        key = f"pdf:{document_url}"
        save_checkpoint(str(self.path(key)), {
            "url": key,
            "sections": {row["url"]: {key_: row.get(key_) for key_ in CHANGE_FIELDS} for row in rows},
        }, durable=False)


# Stamped on every captured page: whether this crawl found it new, updated or
# unchanged, when its text last changed, and when it was crawled. Kept out of the
# search rows, so a re-crawl that changes nothing writes nothing to the database.
CHANGE_FIELDS = ("content_hash", "crawl_status", "changed_at", "crawled_at")


def stamp_change(row: Dict[str, Any], previous: Any, now: int, *, previous_digest_matches: Any = None) -> Dict[str, Any]:
    """Marks a page row against what the previous crawl stored for the same address.

    `previous` is that crawl's row (or its change stamp). A cache written before rows
    were kept has only the HTML digest; `previous_digest_matches` then says whether
    the HTML was byte-identical, which is the best evidence left."""
    previous = previous if isinstance(previous, dict) else {}
    previous_hash = previous.get("content_hash")
    if previous_hash:
        unchanged = previous_hash == row.get("content_hash")
    elif previous_digest_matches is not None:
        unchanged = bool(previous_digest_matches)
    else:
        row.update(crawl_status="new", changed_at=now, crawled_at=now)
        return row
    if unchanged:
        row.update(crawl_status="unchanged", changed_at=previous.get("changed_at") or None, crawled_at=now)
    else:
        row.update(crawl_status="updated", changed_at=now, crawled_at=now)
    return row
