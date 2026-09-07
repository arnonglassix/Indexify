"""Reuse extraction only after confirming unchanged content and parser settings."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict

from ..storage import save_checkpoint


_PARSER_REVISION = hashlib.sha256(Path(__file__).with_name("parse.py").read_bytes()).hexdigest()


class PageCache:
    def __init__(self, site_dir: str, cfg: Any):
        self.folder = Path(site_dir) / "_page_cache"
        recipe = {key: getattr(cfg, key, None) for key in (
            "start_urls", "allowed_hosts", "custom_selectors", "product_keywords",
            "catalog_keywords", "use_playwright", "js_fallback",
        )}
        self.recipe_fingerprint = hashlib.sha256(json.dumps(
            {"parser": _PARSER_REVISION, "recipe": recipe}, sort_keys=True, default=str).encode()).hexdigest()

    def path(self, url: str) -> Path:
        return self.folder / (hashlib.sha256(url.encode()).hexdigest() + ".json")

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

    def save(self, url: str, html: str, row: Any, links: list, headers: Any, *, rendered: bool) -> None:
        save_checkpoint(str(self.path(url)), {
            "url": url, "recipe": self.recipe_fingerprint, "digest": self.digest(html),
            "row": row, "links": links, "rendered": rendered,
            "etag": headers.get("ETag"), "last_modified": headers.get("Last-Modified"),
        })
