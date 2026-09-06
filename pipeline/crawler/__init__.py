"""
Crawler sub-package.

Re-exports all public names so that ``from pipeline.crawler import X`` and
``pipeline.crawler.X`` keep working after the split into sub-modules.
"""

# ── utils ──────────────────────────────────────────────────────────────────────
from .utils import (  # noqa: F401
    BINARY_MIME_HINTS,
    DOWNLOAD_EXTS,
    EMBEDDED_LINK_RE,
    GENERIC_IDENTIFIER_VALUES,
    STATIC_ASSET_EXTS,
    TRACKING_QUERY_KEYS,
    USER_AGENT,
    DEFAULT_HEADERS,
    canonicalize_url,
    guess_is_catalog_page,
    guess_is_productish,
    is_download_link,
    join_url,
    norm_url,
    safe_filename,
    same_host,
    sleep_polite,
    url_hash,
)

# ── fetch ──────────────────────────────────────────────────────────────────────
from .fetch import (  # noqa: F401
    PLAYWRIGHT_AVAILABLE,
    PLAYWRIGHT_DOMCONTENT_TIMEOUT_MS,
    PLAYWRIGHT_NETWORKIDLE_TIMEOUT_MS,
    PLAYWRIGHT_RENDER_SETTLE_MS,
    PLAYWRIGHT_TIMEOUT_ERROR,
    NullContext,
    PlaywrightSession,
    RobotsCache,
    download_file,
    fetch,
)

# ── parse ──────────────────────────────────────────────────────────────────────
from .parse import (  # noqa: F401
    extract_links,
    extract_links_from_embedded_data,
    ensure_catalog_number,
    looks_like_js_shell,
    needs_js_enrichment,
    parse_product_page,
    product_row_quality_score,
)

# ── engine ─────────────────────────────────────────────────────────────────────
from .engine import (  # noqa: F401
    CrawlResult,
    crawl_site,
)

__all__ = [
    # utils
    "BINARY_MIME_HINTS",
    "DOWNLOAD_EXTS",
    "EMBEDDED_LINK_RE",
    "GENERIC_IDENTIFIER_VALUES",
    "STATIC_ASSET_EXTS",
    "TRACKING_QUERY_KEYS",
    "USER_AGENT",
    "DEFAULT_HEADERS",
    "canonicalize_url",
    "guess_is_catalog_page",
    "guess_is_productish",
    "is_download_link",
    "join_url",
    "norm_url",
    "safe_filename",
    "same_host",
    "sleep_polite",
    "url_hash",
    # fetch
    "PLAYWRIGHT_AVAILABLE",
    "PLAYWRIGHT_DOMCONTENT_TIMEOUT_MS",
    "PLAYWRIGHT_NETWORKIDLE_TIMEOUT_MS",
    "PLAYWRIGHT_RENDER_SETTLE_MS",
    "PLAYWRIGHT_TIMEOUT_ERROR",
    "NullContext",
    "PlaywrightSession",
    "RobotsCache",
    "download_file",
    "fetch",
    # parse
    "extract_links",
    "extract_links_from_embedded_data",
    "looks_like_js_shell",
    "needs_js_enrichment",
    "ensure_catalog_number",
    "parse_product_page",
    "product_row_quality_score",
    # engine
    "CrawlResult",
    "crawl_site",
]
