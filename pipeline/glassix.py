import hashlib
import logging
import os
import re
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from .storage import load_jsonl, load_sync_state, save_sync_state
from .crawler.parse import ensure_catalog_number, _is_plausible_catalog_number

API_TIMEOUT_SEC = 60
TOKEN_SKEW_SEC = 60
MAX_CHARS_PER_CHUNK = 12_000
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GlassixApiError(RuntimeError):
    def __init__(self, status_code: int, endpoint: str, body: str):
        super().__init__(f"Glassix API error status={status_code} endpoint={endpoint}")
        self.status_code = status_code
        self.endpoint = endpoint
        self.body = body


class RetryableGlassixError(GlassixApiError):
    pass


class RateLimitedGlassixError(GlassixApiError):
    """429: Glassix allows a fixed number of requests per endpoint per minute."""


@dataclass
class SyncResult:
    vendor: str
    category: str
    items: int
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "vendor": self.vendor,
            "category": self.category,
            "items": self.items,
            "created": self.created,
            "updated": self.updated,
            "skipped": self.skipped,
            "failed": self.failed,
        }


def _json_or_empty(response: requests.Response) -> Dict[str, Any]:
    """A response body as JSON, or {} when Glassix sent none."""
    if not (response.content or b"").strip():
        return {}
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


class GlassixClient:
    def __init__(self, workspace: str, api_key: str, api_secret: str, user_name: str):
        self.workspace = workspace
        self.api_key = api_key
        self.api_secret = api_secret
        self.user_name = user_name
        self.base = f"https://{workspace}.glassix.com/api/v1.2"
        self._token: Optional[str] = None
        self._token_expiry_epoch = 0.0
        self._session = requests.Session()
        self._categories_cache: Optional[List[Dict[str, Any]]] = None

    @retry(
        retry=retry_if_exception_type((requests.RequestException, RetryableGlassixError)),
        stop=stop_after_attempt(4),
        wait=wait_exponential_jitter(initial=1, max=10),
        reraise=True,
    )
    def _request(self, method: str, endpoint: str, *, json_body: Optional[Dict[str, Any]] = None, params: Optional[Dict[str, Any]] = None, auth: bool = True) -> requests.Response:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if auth:
            if not self._token or time.time() > (self._token_expiry_epoch - TOKEN_SKEW_SEC):
                self.get_token()
            headers["Authorization"] = f"Bearer {self._token}"

        url = f"{self.base}{endpoint}"
        response = self._session.request(method=method, url=url, headers=headers, json=json_body, params=params, timeout=API_TIMEOUT_SEC)

        if response.status_code == 429:
            # The limit is counted per minute, so retrying within seconds only spends
            # more of the same minute; the caller waits for the next window instead.
            raise RateLimitedGlassixError(response.status_code, endpoint, response.text)
        if response.status_code in RETRYABLE_STATUS:
            raise RetryableGlassixError(response.status_code, endpoint, response.text)
        if response.status_code >= 400:
            raise GlassixApiError(response.status_code, endpoint, response.text)
        return response

    def get_token(self) -> str:
        payload = {"apiKey": self.api_key, "apiSecret": self.api_secret, "userName": self.user_name}
        response = self._request("POST", "/token/get", json_body=payload, auth=False)
        data = response.json()
        self._token = data["access_token"]
        self._token_expiry_epoch = time.time() + int(data.get("expires_in", 10800))
        return self._token

    def list_categories(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        if self._categories_cache is not None and not force_refresh:
            return self._categories_cache
        response = self._request("GET", "/contents/categories/getall")
        data = response.json()
        if isinstance(data, list):
            self._categories_cache = data
            return data
        if isinstance(data, dict):
            for key in ("items", "data", "categories", "result"):
                value = data.get(key)
                if isinstance(value, list):
                    self._categories_cache = value
                    return value
        raise RuntimeError("Unexpected categories response format from Glassix API.")

    def create_content(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        response = self._request("POST", "/contents/create", json_body=payload)
        return response.json()

    def update_content(self, content_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        response = self._request("PUT", f"/contents/update/{content_id}", json_body=payload)
        # Glassix answers an update with 200 and no body: the update runs asynchronously.
        return _json_or_empty(response)


def fingerprint(*parts: str) -> str:
    raw = "||".join((part or "").strip() for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def content_checksum(*parts: str) -> str:
    raw = "||".join((part or "") for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def chunk_text(text: str, max_chars: int = MAX_CHARS_PER_CHUNK) -> List[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]

    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            split_at = text.rfind("\n", start, end)
            if split_at > start + int(max_chars * 0.6):
                end = split_at
        chunks.append(text[start:end].strip())
        start = end
    return [chunk for chunk in chunks if chunk]


def _first_nonempty(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _jsonld_primary(item: Dict[str, Any]) -> Dict[str, Any]:
    products = item.get("jsonld_products") or []
    if products and isinstance(products[0], dict):
        return products[0]
    return {}


def _jsonld_name(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("name", "")).strip()
    return ""


def _primary_offers(product: Dict[str, Any]) -> Dict[str, Any]:
    offers = product.get("offers")
    if isinstance(offers, dict):
        return offers
    if isinstance(offers, list) and offers and isinstance(offers[0], dict):
        return offers[0]
    return {}


def _availability_label(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if "/" in raw:
        return raw.rsplit("/", 1)[-1]
    return raw


def _catalog_from_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or ""))
    segments = [urllib.parse.unquote(seg).strip() for seg in (parsed.path or "").split("/") if seg.strip()]
    for segment in reversed(segments):
        clean = segment.strip(" \t\r\n:;,.#()[]{}")
        low = clean.lower()
        if not clean or low in {"products", "product", "catalog", "catalogs", "collections", "collection", "shop", "pages"}:
            continue
        if not re.search(r"[0-9]", clean):
            continue
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9\-_. /]{1,90}$", clean):
            continue
        return clean
    return ""


def _first_image_url(value: Any) -> str:
    if isinstance(value, str):
        text = str(value or "").strip()
        if text:
            return text
        return ""
    if isinstance(value, list):
        for item in value:
            url = _first_image_url(item)
            if url:
                return url
        return ""
    if isinstance(value, dict):
        for key in ("url", "src", "contentUrl", "thumbnailUrl"):
            if key in value:
                url = _first_image_url(value.get(key))
                if url:
                    return url
        for key in ("image", "images", "thumbnail", "primaryImageOfPage"):
            if key in value:
                url = _first_image_url(value.get(key))
                if url:
                    return url
        return ""
    return ""


def _product_profile(item: Dict[str, Any], vendor: str) -> Dict[str, str]:
    url = str(item.get("url", "")).strip()
    og = item.get("og") or {}
    primary = _jsonld_primary(item)
    offers = _primary_offers(primary)

    sku = _first_nonempty(item.get("sku"), primary.get("sku"))
    mpn = _first_nonempty(item.get("mpn"), primary.get("mpn"))
    gtin = _first_nonempty(
        item.get("gtin"),
        primary.get("gtin"),
        primary.get("gtin13"),
        primary.get("gtin12"),
        primary.get("gtin14"),
    )
    catalog_number = _first_nonempty(
        item.get("catalog_number") if _is_plausible_catalog_number(item.get("catalog_number")) else "",
        sku if _is_plausible_catalog_number(sku) else "",
        mpn if _is_plausible_catalog_number(mpn) else "",
    )

    price = _first_nonempty(item.get("price"), offers.get("price"))
    currency = _first_nonempty(item.get("price_currency"), offers.get("priceCurrency"))
    availability = _first_nonempty(item.get("availability"), _availability_label(offers.get("availability")))
    image_url = _first_nonempty(
        item.get("image_url"),
        item.get("og_image"),
        _first_image_url(item.get("image_urls")),
        _first_image_url(item.get("image")),
        _first_image_url(primary.get("image")),
        _first_image_url(primary.get("images")),
        str(og.get("og:image", "")).strip(),
        str(og.get("og:image:url", "")).strip(),
    )

    breadcrumbs = " > ".join(item.get("breadcrumbs") or [])
    category_path = vendor.strip() or "UnknownVendor"
    features = item.get("key_features") or []
    if isinstance(features, list):
        features_text = " | ".join(str(part).strip() for part in features if str(part).strip())
    else:
        features_text = str(features).strip()
    specs_text = str(item.get("specifications_text", "")).strip()

    profile = {
        "url": url,
        "title": _first_nonempty(item.get("title")),
        "h1": _first_nonempty(item.get("h1")),
        "product_name": _first_nonempty(item.get("product_name"), primary.get("name"), item.get("h1"), item.get("title"), url, "Untitled"),
        "catalog_number": catalog_number,
        "sku": sku,
        "mpn": mpn,
        "gtin": gtin,
        "brand": _first_nonempty(item.get("brand"), _jsonld_name(primary.get("brand"))),
        "model": _first_nonempty(item.get("model"), primary.get("model")),
        "book_code": _first_nonempty(item.get("book_code")),
        "book_title": _first_nonempty(item.get("book_title")),
        "source_platform": _first_nonempty(item.get("source_platform"), "Web"),
        "content_type": _first_nonempty(item.get("content_type"), "web_page"),
        "price": price,
        "price_currency": currency,
        "availability": availability,
        "image_url": image_url,
        "category_path": category_path,
        "source_breadcrumbs": breadcrumbs,
        "description": _first_nonempty(
            item.get("product_description"),
            item.get("meta_description"),
            primary.get("description"),
            og.get("og:description"),
        ),
        "features": features_text,
        "specifications": specs_text,
    }
    ensure_catalog_number(profile)
    return profile


def _render_product_txt(vendor: str, profile: Dict[str, str], item: Dict[str, Any], lang: str) -> str:
    price_text = ""
    if profile["price"] and profile["price_currency"]:
        price_text = f"{profile['price']} {profile['price_currency']}"
    elif profile["price"]:
        price_text = profile["price"]

    def val(key: str) -> str:
        return profile.get(key) or "N/A"

    lines = [
        f"Product Name: {val('product_name')}",
        f"Vendor: {vendor}",
        f"Catalog Number: {val('catalog_number')}",
        f"SKU: {val('sku')}",
        f"MPN: {val('mpn')}",
        f"GTIN: {val('gtin')}",
        f"Brand: {val('brand')}",
        f"Model: {val('model')}",
        f"Book Code: {val('book_code')}",
        f"Book Title: {val('book_title')}",
        f"Source Platform: {val('source_platform')}",
        f"Content Type: {val('content_type')}",
        f"Price: {price_text or 'N/A'}",
        f"Availability: {val('availability')}",
        f"Image URL: {val('image_url')}",
        f"Category Path: {val('category_path')}",
        f"Product Description: {val('description')}",
        f"Key Features: {val('features')}",
        f"Specifications: {val('specifications')}",
        f"Source URL: {val('url')}",
        f"Language: {lang}",
    ]
    if profile.get("source_breadcrumbs"):
        lines.append(f"Source Breadcrumbs: {profile.get('source_breadcrumbs')}")
    return "\n".join(lines)


def export_vendor_products_txt(vendor: str, items: List[Dict[str, Any]], lang: str, output_path: str) -> None:
    sections: List[str] = []
    for idx, item in enumerate(items, start=1):
        profile = _product_profile(item, vendor)
        title = f"{vendor} | {profile['product_name']}"
        full_text = _render_product_txt(vendor, profile, item, lang)
        sections.append(f"================ Product {idx} ================")
        sections.append(f"Title: {title}")
        sections.append(full_text)
        sections.append("")

    with open(output_path, "w", encoding="utf-8") as file:
        file.write("\n".join(sections).strip() + "\n")


def build_snippet(vendor: str, item: Dict[str, Any], lang: str) -> Tuple[str, str]:
    profile = _product_profile(item, vendor)
    title = f"{vendor} | {profile['product_name']}"
    full_text = _render_product_txt(vendor, profile, item, lang)
    return (title, full_text)


def pick_category_id(categories: List[Dict[str, Any]], preferred_name: str) -> Optional[str]:
    target = preferred_name.strip().lower()
    for category in categories:
        if str(category.get("name", "")).strip().lower() == target:
            return category.get("id")
    for category in categories:
        if target in str(category.get("name", "")).strip().lower():
            return category.get("id")
    return None


def language_code(lang: str) -> str:
    """Glassix takes a two-letter language code ("he", "en"), not a locale like "he-IL"."""
    return (str(lang or "").strip().split("-")[0] or "en").lower()[:2]


def build_payload(*, category_id: str, lang: str, title: str, full_text: str, availability_flags: Dict[str, bool]) -> Dict[str, Any]:
    return {
        "type": "SnippetContent",
        "languageCode": language_code(lang),
        "categoryId": category_id,
        "title": title,
        "fullText": full_text,
        "isAvailableToAiBot": availability_flags.get("isAvailableToAiBot", True),
        "isAvailableToAgentSuggestions": availability_flags.get("isAvailableToAgentSuggestions", True),
        "isDisabled": availability_flags.get("isDisabled", False),
    }


def _upsert_content(
    client: GlassixClient,
    fp_to_id: Dict[str, str],
    fp_to_checksum: Dict[str, str],
    chunk_fp: str,
    payload: Dict[str, Any],
    payload_checksum: str,
) -> str:
    existing_id = fp_to_id.get(chunk_fp)
    existing_checksum = fp_to_checksum.get(chunk_fp)

    if existing_id and existing_checksum == payload_checksum:
        return "skipped"

    update_payload = {
        "title": payload["title"],
        "fullText": payload["fullText"],
        "categoryId": payload["categoryId"],
    }
    # Supported by contents/update as well as create; media retirement must
    # disable the old knowledge, and a restored source must enable it again.
    if 'isAvailableToAiBot' in payload:
        update_payload['isAvailableToAiBot'] = bool(payload['isAvailableToAiBot'])

    if existing_id:
        try:
            client.update_content(existing_id, update_payload)
            fp_to_checksum[chunk_fp] = payload_checksum
            return "updated"
        except GlassixApiError as exc:
            if exc.status_code not in (404, 410):
                raise
            fp_to_id.pop(chunk_fp, None)
            fp_to_checksum.pop(chunk_fp, None)

    created = client.create_content(payload)
    created_id = created.get("id")
    if not created_id:
        raise RuntimeError("Create response missing 'id'.")
    fp_to_id[chunk_fp] = created_id
    fp_to_checksum[chunk_fp] = payload_checksum
    return "created"


def sync_vendor_products(
    *,
    client: GlassixClient,
    vendor_name: str,
    category_name_in_glassix: str,
    products_jsonl_path: str,
    state_path: str,
    lang: str,
    availability_flags: Optional[Dict[str, bool]] = None,
    categories: Optional[List[Dict[str, Any]]] = None,
) -> SyncResult:
    availability_flags = availability_flags or {
        "isAvailableToAiBot": True,
        "isAvailableToAgentSuggestions": True,
        "isDisabled": False,
    }

    categories = categories or client.list_categories()
    category_id = pick_category_id(categories, category_name_in_glassix)
    if not category_id:
        raise RuntimeError(
            f"Category '{category_name_in_glassix}' not found in Glassix. "
            f"Create it first and rerun. Fetched {len(categories)} categories."
        )

    state = load_sync_state(state_path)
    fp_to_id: Dict[str, str] = state["fingerprint_to_id"]
    fp_to_checksum: Dict[str, str] = state["fingerprint_to_checksum"]
    items = load_jsonl(products_jsonl_path)
    txt_output_path = os.path.join(os.path.dirname(products_jsonl_path), "products_for_glassix.txt")
    try:
        export_vendor_products_txt(vendor_name, items, lang, txt_output_path)
        logging.info("Prepared TXT for Glassix: %s", txt_output_path)
    except Exception as exc:
        logging.warning("Failed to write TXT export for %s: %s", vendor_name, exc)

    result = SyncResult(vendor=vendor_name, category=category_name_in_glassix, items=len(items))

    for i, item in enumerate(items, start=1):
        url = str(item.get("url", ""))
        base_fp = fingerprint(vendor_name, url)
        title, full_text = build_snippet(vendor_name, item, lang)
        chunks = chunk_text(full_text)

        for idx, chunk in enumerate(chunks, start=1):
            chunk_fp = base_fp if len(chunks) == 1 else fingerprint(base_fp, str(idx - 1))
            marker = f"\n\n[glassix_sync_fingerprint]={chunk_fp}\n"
            chunk_with_marker = (chunk + marker).strip()
            chunk_title = title if len(chunks) == 1 else f"{title} (part {idx}/{len(chunks)})"

            payload = build_payload(
                category_id=category_id,
                lang=lang,
                title=chunk_title,
                full_text=chunk_with_marker,
                availability_flags=availability_flags,
            )
            checksum = content_checksum(payload["title"], payload["fullText"], payload["categoryId"], payload["languageCode"])

            try:
                outcome = _upsert_content(client, fp_to_id, fp_to_checksum, chunk_fp, payload, checksum)
                if outcome == "created":
                    result.created += 1
                elif outcome == "updated":
                    result.updated += 1
                else:
                    result.skipped += 1
            except GlassixApiError as exc:
                result.failed += 1
                logging.error(
                    "sync failed vendor=%s status=%s endpoint=%s body=%s",
                    vendor_name,
                    exc.status_code,
                    exc.endpoint,
                    exc.body[:500],
                )
            except Exception as exc:
                result.failed += 1
                logging.error("sync failed vendor=%s reason=%s", vendor_name, exc)

        state["fingerprint_to_id"] = fp_to_id
        state["fingerprint_to_checksum"] = fp_to_checksum
        save_sync_state(state_path, state)
        logging.info("[%s/%s] synced %s", i, len(items), url or "(missing url)")

    logging.info("Done sync: %s -> %s | created=%s updated=%s skipped=%s failed=%s", vendor_name, category_name_in_glassix, result.created, result.updated, result.skipped, result.failed)
    return result


def required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def build_client_from_env() -> GlassixClient:

    workspace = required_env("GLASSIX_WORKSPACE")
    api_key = required_env("GLASSIX_API_KEY")
    api_secret = required_env("GLASSIX_API_SECRET")
    user_name = required_env("GLASSIX_USER_NAME")
    return GlassixClient(workspace, api_key, api_secret, user_name)
