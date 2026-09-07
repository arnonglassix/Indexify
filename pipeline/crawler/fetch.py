"""Network layer: HTTP fetching, Playwright rendering, robots.txt caching, and authentication cookies."""

import logging
import os
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests
from tenacity import retry, retry_if_not_exception_type, stop_after_attempt, wait_exponential_jitter
from backend.core.http_safety import public_address, public_http_get, install_browser_guard, UnsafeURL

from .utils import (
    BINARY_MIME_HINTS,
    DEFAULT_HEADERS,
    is_download_link,
    safe_filename,
    url_hash,
)

try:
    from playwright.sync_api import Browser, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

    PLAYWRIGHT_AVAILABLE = True
    PLAYWRIGHT_TIMEOUT_ERROR: Any = PlaywrightTimeoutError
except Exception:
    Browser = Any  # type: ignore[assignment]
    Page = Any  # type: ignore[assignment]
    PLAYWRIGHT_AVAILABLE = False
    PLAYWRIGHT_TIMEOUT_ERROR = None


PLAYWRIGHT_NETWORKIDLE_TIMEOUT_MS = 30000
PLAYWRIGHT_DOMCONTENT_TIMEOUT_MS = 45000
PLAYWRIGHT_RENDER_SETTLE_MS = 1500
MAX_SAFE_FILEPATH_LEN = 240


class RobotsCache:
    def __init__(self) -> None:
        self._cache: Dict[str, Tuple[float, Optional[requests.Response]]] = {}

    @staticmethod
    def _robots_url(base_url: str) -> str:
        parsed = urllib.parse.urlparse(base_url)
        return f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    def allowed(self, session: requests.Session, url: str) -> bool:
        public_address(url)
        parsed = urllib.parse.urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        robots_url = self._robots_url(base)

        now = time.time()
        if robots_url in self._cache and now - self._cache[robots_url][0] < 24 * 3600:
            response = self._cache[robots_url][1]
        else:
            try:
                response = public_http_get(robots_url, session=session, headers=DEFAULT_HEADERS, timeout=20)
            except UnsafeURL:
                return False
            except Exception:
                response = None
            self._cache[robots_url] = (now, response)

        if not response or response.status_code >= 400:
            return True

        in_star_block = False
        disallows: List[str] = []
        for line in response.text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            lower = line.lower()
            if lower.startswith("user-agent:"):
                user_agent = line.split(":", 1)[1].strip().lower()
                in_star_block = user_agent == "*"
                continue
            if in_star_block and lower.startswith("disallow:"):
                path = line.split(":", 1)[1].strip()
                if path:
                    disallows.append(path)

        path = parsed.path or "/"
        for rule in disallows:
            if rule == "/" or path.startswith(rule):
                return False
        return True


@retry(stop=stop_after_attempt(4), wait=wait_exponential_jitter(initial=1, max=12), retry=retry_if_not_exception_type(UnsafeURL))
def fetch(session: requests.Session, url: str, cookies: Optional[Dict[str, str]] = None, *, headers: Optional[Dict[str, str]] = None, max_bytes: int = 8_000_000) -> requests.Response:
    return public_http_get(url, session=session, headers={**DEFAULT_HEADERS, **(headers or {})}, cookies=cookies, timeout=40, max_bytes=max_bytes)


class PlaywrightSession:
    def __init__(self, cookies: Optional[Dict[str, str]] = None) -> None:
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._context: Any = None
        self._page: Optional[Page] = None
        self._cookies = cookies or {}

    def __enter__(self) -> "PlaywrightSession":
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=True, args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
        self._context = self._browser.new_context(extra_http_headers=DEFAULT_HEADERS, service_workers="block")
        install_browser_guard(self._context)
        if self._cookies:
            pw_cookies = []
            for k, v in self._cookies.items():
                pw_cookies.append({"name": k, "value": v, "domain": "", "path": "/"})
            try:
                self._context.add_cookies(pw_cookies)
            except Exception:
                pass
        self._page = self._context.new_page()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._page is not None:
            self._page.close()
        if self._context is not None:
            self._context.close()
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()

    def fetch_html(self, url: str) -> str:
        public_address(url)
        if self._page is None:
            raise RuntimeError("Playwright page not initialized")
        try:
            self._page.goto(url, wait_until="networkidle", timeout=PLAYWRIGHT_NETWORKIDLE_TIMEOUT_MS)
            self._page.wait_for_timeout(PLAYWRIGHT_RENDER_SETTLE_MS)
            return self._page.content()
        except Exception as exc:
            if PLAYWRIGHT_TIMEOUT_ERROR is None or not isinstance(exc, PLAYWRIGHT_TIMEOUT_ERROR):
                raise
            logging.info(
                "playwright networkidle timeout url=%s timeout_ms=%s; retrying with domcontentloaded",
                url,
                PLAYWRIGHT_NETWORKIDLE_TIMEOUT_MS,
            )

        try:
            partial = self._page.content()
            if str(partial).strip():
                return partial
        except Exception:
            pass

        self._page.goto(url, wait_until="domcontentloaded", timeout=PLAYWRIGHT_DOMCONTENT_TIMEOUT_MS)
        self._page.wait_for_timeout(PLAYWRIGHT_RENDER_SETTLE_MS)
        return self._page.content()


class NullContext:
    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


def _infer_ext_from_content_type(content_type: str) -> str:
    if "pdf" in content_type:
        return ".pdf"
    if "zip" in content_type:
        return ".zip"
    return ".bin"


def _build_download_path(out_dir: str, file_name: str, url: str, content_type: str) -> str:
    candidate = os.path.join(out_dir, file_name)
    if os.path.exists(candidate):
        root, ext = os.path.splitext(file_name)
        candidate = os.path.join(out_dir, f"{safe_filename(root)}_{url_hash(url)}{ext}")

    if len(os.path.abspath(candidate)) > MAX_SAFE_FILEPATH_LEN:
        _, ext = os.path.splitext(candidate)
        ext = ext[:20] or _infer_ext_from_content_type(content_type)
        candidate = os.path.join(out_dir, f"file_{url_hash(url)}{ext}")
    return candidate


def download_file(session: requests.Session, url: str, out_dir: str) -> Optional[str]:
    os.makedirs(out_dir, exist_ok=True)
    try:
        response = fetch(session, url, max_bytes=50_000_000)
    except Exception as exc:
        logging.warning("download failed %s: %s", url, exc)
        return None

    if response.status_code >= 400:
        return None

    content_type = (response.headers.get("Content-Type") or "").lower()
    is_binary = is_download_link(url) or any(mime in content_type for mime in BINARY_MIME_HINTS)
    if not is_binary:
        return None

    parsed = urllib.parse.urlparse(response.url)
    file_name = os.path.basename(parsed.path) or f"file_{url_hash(url)}"
    file_name = safe_filename(file_name)
    if "." not in file_name:
        if "pdf" in content_type:
            file_name += ".pdf"
        elif "zip" in content_type:
            file_name += ".zip"
        else:
            file_name += ".bin"

    file_path = _build_download_path(out_dir, file_name, url, content_type)
    try:
        with open(file_path, "wb") as file:
            file.write(response.content)
        return file_path
    except OSError as exc:
        logging.warning("download write failed %s -> %s: %s", url, file_path, exc)

    fallback_ext = os.path.splitext(file_path)[1] or _infer_ext_from_content_type(content_type)
    fallback_path = os.path.join(out_dir, f"file_{url_hash(url)}{fallback_ext[:20]}")
    if fallback_path == file_path:
        return None
    try:
        with open(fallback_path, "wb") as file:
            file.write(response.content)
        return fallback_path
    except OSError as exc:
        logging.warning("download fallback write failed %s -> %s: %s", url, fallback_path, exc)
        return None
