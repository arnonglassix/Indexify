"""Read a single content page on demand, without defining a crawl source.

An operator pointing the product at a new site needs to know what would actually be
captured before committing to a crawl. Some sites serve their text in the DOM and
some hydrate it from an embedded payload, and the difference decides whether a
crawl is worth configuring at all.
"""

from __future__ import annotations

from typing import Any, Dict
from urllib.parse import urlparse

from ..core.http_safety import public_http_get
from pipeline.crawler.readable import extract_readable

TIMEOUT_SECONDS = 20
MAX_BYTES = 8 * 1024 * 1024
USER_AGENT = ("Mozilla/5.0 (compatible; IndexifyBot/1.0; +https://indexify.local/bot) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def fetch_page_markdown(url: str, *, min_words: int = 25) -> Dict[str, Any]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Only http and https addresses can be read")

    # The same pinned transport the crawler uses: an address, or any redirect it
    # follows, that resolves to a private or local network is refused before a
    # connection is made, and the body is bounded while it downloads.
    response = public_http_get(url, timeout=TIMEOUT_SECONDS, max_bytes=MAX_BYTES,
                               headers={"User-Agent": USER_AGENT,
                                        "Accept": "text/html,application/xhtml+xml"})
    response.raise_for_status()
    content_type = str(response.headers.get("Content-Type") or "").lower()
    if "html" not in content_type:
        raise ValueError(f"That address returned {content_type or 'an unknown type'}, not a web page")

    page = extract_readable(response.url, response.text, min_words=min_words)
    if page is None:
        return {"captured": False, "url": response.url,
                "reason": "The page carries too little text to store as a document."}
    result = page.to_row()
    result["captured"] = True
    return result
