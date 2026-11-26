"""URL helpers, constants, and small standalone utilities for the crawler."""

import hashlib
import os
import random
import re
import time
import urllib.parse
from typing import List

from ..config import SiteConfig


# ── Constants ──────────────────────────────────────────────────────────────────

USER_AGENT = "CatalogCrawler/1.0 (+contact: crawlerbot@holycrawler.com)"
DEFAULT_HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}

DOWNLOAD_EXTS = (".pdf", ".zip", ".rar", ".7z", ".xlsx", ".xls", ".csv", ".pptx", ".ppt", ".ppsx", ".odp")
BINARY_MIME_HINTS = ("application/pdf", "application/zip", "application/octet-stream")

STATIC_ASSET_EXTS = (
    ".js",
    ".mjs",
    ".css",
    ".map",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".webm",
    ".avi",
    ".mov",
)

EMBEDDED_LINK_RE = re.compile(r"""["'](https?://[^"'<>\\s]+|/[^"'<>\\s]+)["']""")
GENERIC_PAGES_TAILS = {
    "about",
    "contact",
    "support",
    "faq",
    "blog",
    "news",
    "careers",
    "warranty",
    "privacy-policy",
    "terms",
    "terms-and-conditions",
    "robot-vacuums",
    "robot-vacuum-cleaner",
    "spare-parts",
}
NON_PRODUCT_PAGE_TOKENS = {
    "about",
    "contact",
    "support",
    "faq",
    "blog",
    "news",
    "careers",
    "warranty",
    "privacy",
    "policy",
    "terms",
    "cookie",
    "cookies",
    "community",
    "guidelines",
    "shipping",
    "returns",
    "refund",
    "track",
    "tracking",
    "login",
    "account",
    "discountify",
    "affiliate",
    "switch",
    "country",
    "region",
    "language",
}

GENERIC_IDENTIFIER_VALUES = {
    "n/a",
    "na",
    "none",
    "null",
    "undefined",
    "unknown",
    "catalog",
    "catalogs",
    "catalogue",
    "product",
    "products",
    "all-products",
    "shop",
    "collections",
    "collection",
    "pages",
    "default",
    "custom",
    "false",
    "true",
    "yes",
    "no",
    "sku",
    "mpn",
    "gtin",
    "item",
    "select",
    "option",
    "variant",
    "new",
    "sale",
}

TRACKING_QUERY_KEYS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "mc_cid",
    "mc_eid",
}

WINDOWS_RESERVED_BASENAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    "com1",
    "com2",
    "com3",
    "com4",
    "com5",
    "com6",
    "com7",
    "com8",
    "com9",
    "lpt1",
    "lpt2",
    "lpt3",
    "lpt4",
    "lpt5",
    "lpt6",
    "lpt7",
    "lpt8",
    "lpt9",
}


# ── URL Helpers ────────────────────────────────────────────────────────────────

def norm_url(url: str) -> str:
    url = url.strip()
    if url.startswith("//"):
        return "https:" + url
    return url


def canonicalize_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    filtered = [(k, v) for (k, v) in query_pairs if k.lower() not in TRACKING_QUERY_KEYS and str(v) != ""]
    canonical_query = urllib.parse.urlencode(filtered, doseq=True)
    # "https://site" and "https://site/" are the same page; without this the home page
    # was crawled, stored and searched twice.
    path = parsed.path or ("/" if parsed.netloc else "")
    canonical = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, canonical_query, parsed.fragment if parsed.fragment.startswith('/') else ""))
    return canonical


def same_host(url: str, allowed_hosts: List[str]) -> bool:
    if not allowed_hosts:
        return True
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(host == allowed or host.endswith("." + allowed) for allowed in allowed_hosts)


def url_hash(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def safe_filename(name: str) -> str:
    text = str(name or "").strip()
    text = re.sub(r"[^\w\-.]+", "_", text, flags=re.UNICODE)
    text = re.sub(r"_+", "_", text).strip(" .")
    if text in {"", ".", ".."}:
        text = "file"

    root, ext = os.path.splitext(text)
    if not root:
        root = "file"
    if root.lower() in WINDOWS_RESERVED_BASENAMES:
        root = f"_{root}"

    max_len = 200
    ext = ext[:20]
    text = f"{root}{ext}"
    if len(text) > max_len:
        keep_root = max(1, max_len - len(ext))
        text = f"{root[:keep_root]}{ext}"
    text = text.rstrip(" .")
    return text or "file"


def is_download_link(url: str) -> bool:
    clean = url.lower().split("?")[0]
    return any(clean.endswith(ext) for ext in DOWNLOAD_EXTS)


def join_url(base: str, href: str) -> str:
    return urllib.parse.urljoin(base, href)


def guess_is_catalog_page(url: str, cfg: SiteConfig) -> bool:
    clean = url.lower()
    return any(keyword in clean for keyword in cfg.catalog_keywords)


def guess_is_productish(url: str, cfg: SiteConfig) -> bool:
    clean = url.lower()
    if any(keyword in clean for keyword in cfg.product_keywords):
        return True
    parsed = urllib.parse.urlparse(clean)
    path = parsed.path or ""
    segments = [seg for seg in path.split("/") if seg]
    if "/pages/" in path and segments:
        tail = segments[-1]
        tail_tokens = {token for token in re.split(r"[-_]+", tail) if token}
        if tail in GENERIC_PAGES_TAILS:
            return False
        if tail_tokens.intersection(NON_PRODUCT_PAGE_TOKENS):
            return False
        if tail and ("-" in tail or any(ch.isdigit() for ch in tail)):
            return True
    return False


def sleep_polite(cfg: SiteConfig) -> None:
    lo, hi = cfg.delay_range_sec
    time.sleep(random.uniform(lo, hi))
