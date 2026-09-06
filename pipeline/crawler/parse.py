"""HTML parsing, link extraction, product-page data extraction, and quality scoring."""

import json
import re
import urllib.parse
from typing import Any, Dict, Iterable, List, Optional, Set

from bs4 import BeautifulSoup

from ..config import SiteConfig
from .utils import (
    EMBEDDED_LINK_RE,
    GENERIC_IDENTIFIER_VALUES,
    STATIC_ASSET_EXTS,
    canonicalize_url,
    guess_is_catalog_page,
    guess_is_productish,
    is_download_link,
    join_url,
    norm_url,
    same_host,
)

ESCAPED_EMBEDDED_LINK_RE = re.compile(r'\\"(https?://[^"\'<>\s\\]+|/[^"\'<>\s\\]+)\\"')


# ── Link Extraction ───────────────────────────────────────────────────────────

def extract_links(base_url: str, html: str) -> List[str]:
    soup = BeautifulSoup(html, "lxml")
    links: List[str] = []
    for node in soup.select("a[href], area[href], link[href]"):
        href = node.get("href", "").strip()
        if not href:
            continue
        if href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        normalized = canonicalize_url(norm_url(join_url(base_url, href)))
        if _is_probably_asset(normalized):
            continue
        links.append(normalized)
    for meta in soup.select('meta[property="og:url"], meta[name="og:url"], meta[property="twitter:url"]'):
        content = str(meta.get("content", "")).strip()
        if content:
            normalized = canonicalize_url(norm_url(join_url(base_url, content)))
            if _is_probably_asset(normalized):
                continue
            links.append(normalized)
    return list(dict.fromkeys(links))


def _iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _iter_strings(item)


def _is_probably_asset(url: str) -> bool:
    clean = url.lower().split("?", 1)[0]
    return any(clean.endswith(ext) for ext in STATIC_ASSET_EXTS)


def _looks_promising_url(url: str, cfg: SiteConfig) -> bool:
    clean = url.lower()
    return (
        guess_is_catalog_page(clean, cfg)
        or guess_is_productish(clean, cfg)
        or is_download_link(clean)
        or any(token in clean for token in ("item", "sku", "shop", "category", "collection", "brochure"))
    )


def extract_links_from_embedded_data(base_url: str, html: str, cfg: SiteConfig) -> List[str]:
    soup = BeautifulSoup(html, "lxml")
    raw_candidates: List[str] = []

    # JSON blobs used by frameworks like Next.js and Shopify.
    for script in soup.select("script"):
        text = script.get_text(" ", strip=True)
        if not text:
            continue
        script_type = str(script.get("type", "")).lower().strip()
        script_id = str(script.get("id", "")).lower().strip()
        should_parse_json = script_type in {"application/json", "application/ld+json"} or "__next_data__" in script_id
        if should_parse_json and len(text) <= 2_000_000:
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = None
            if parsed is not None:
                for value in _iter_strings(parsed):
                    if value.startswith(("http://", "https://", "/")):
                        raw_candidates.append(value)
        search_texts = [text]
        if "\\/" in text:
            search_texts.append(text.replace("\\/", "/"))
        for blob in search_texts:
            for match in EMBEDDED_LINK_RE.findall(blob):
                raw_candidates.append(match)
            for match in ESCAPED_EMBEDDED_LINK_RE.findall(blob):
                raw_candidates.append(match)

    links: List[str] = []
    for candidate in raw_candidates:
        candidate = str(candidate).strip()
        if not candidate or candidate.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        normalized = canonicalize_url(norm_url(join_url(base_url, candidate)))
        if not same_host(normalized, cfg.allowed_hosts):
            continue
        if _is_probably_asset(normalized):
            continue
        if _looks_promising_url(normalized, cfg):
            links.append(normalized)
    return list(dict.fromkeys(links))


# ── JSON-LD / Structured Data ─────────────────────────────────────────────────

def _iter_jsonld_objects(value: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(value, list):
        for item in value:
            yield from _iter_jsonld_objects(item)
        return
    if isinstance(value, dict):
        yield value
        graph = value.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from _iter_jsonld_objects(item)


def _first_nonempty(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _jsonld_name(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("name", "")).strip()
    return ""


def _offers_primary(product: Dict[str, Any]) -> Dict[str, Any]:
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


# ── Identifier Extraction ─────────────────────────────────────────────────────

CATALOG_NUMBER_LABELS = [
    "catalog number",
    "catalogue number",
    "catalog no",
    "catalogue no",
    "cat no",
    "cat. no",
    "cat#",
    "product number",
    "product no",
    "product #",
    "item number",
    "item no",
    "model no",
    "model number",
    "מספר קטלוגי",
    "מק״ט",
    'מק"ט',
    "מקט",
]

_CATALOG_LABEL_RE = re.compile(
    r"(catalog(?:ue)?\s*(?:number|no\.?|#)|cat(?:alog)?\.?\s*(?:no\.?|#)|"
    r"product\s*(?:number|no\.?|#)|item\s*(?:number|no\.?|#)|"
    r"model\s*no\.?|מספר\s*קטלוגי|מק[\"״]?ט)",
    flags=re.IGNORECASE,
)


def _extract_labeled_identifier(text: str, labels: List[str]) -> str:
    if not text:
        return ""
    for label in labels:
        pattern = re.compile(
            rf"(?:{re.escape(label)})\s*[:#\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_./]{{0,90}})",
            re.IGNORECASE,
        )
        match = pattern.search(text)
        if match:
            return str(match.group(1)).strip()
    return ""


def _normalize_identifier(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.strip(" \t\r\n:;,.#()[]{}")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _is_valid_identifier(value: str) -> bool:
    text = _normalize_identifier(value)
    if not text:
        return False
    low = text.lower()
    if low in GENERIC_IDENTIFIER_VALUES:
        return False
    if low.startswith(("http://", "https://", "www.")):
        return False
    if len(text) > 90:
        return False
    if len(text) == 1 and not text.isdigit() and not text.isalnum():
        return False
    if len(text) == 1 and not re.search(r"[A-Za-z0-9]", text):
        return False
    if not re.search(r"[A-Za-z0-9]", text):
        return False
    return True


def _looks_like_platform_id(value: str) -> bool:
    """Shopify product/variant IDs and other internal numeric keys."""
    text = _normalize_identifier(value)
    digits = re.sub(r"\D", "", text)
    compact = re.sub(r"[\s-]", "", text)
    return bool(digits) and digits == compact and len(digits) >= 11


def _looks_like_gtin(value: str) -> bool:
    text = _normalize_identifier(value)
    digits = re.sub(r"\D", "", text)
    compact = re.sub(r"[\s-]", "", text)
    return bool(digits) and digits == compact and len(digits) in {8, 12, 13, 14}


def _looks_like_dirxion_book_code(value: str) -> bool:
    return bool(re.fullmatch(r"[a-z]{2,10}\d{2}flx", _normalize_identifier(value), flags=re.IGNORECASE))


def _is_plausible_catalog_number(value: Any) -> bool:
    """True only for a catalog number as printed in the vendor index, not platform IDs."""
    text = _normalize_identifier(value)
    if not _is_valid_identifier(text):
        return False
    if _looks_like_platform_id(text):
        return False
    if _looks_like_gtin(text):
        return False
    if _looks_like_dirxion_book_code(text):
        return False
    return True


def _first_valid_identifier(*values: Any) -> str:
    for value in values:
        text = _normalize_identifier(value)
        if _is_valid_identifier(text):
            return text
    return ""


def _first_catalog_number(*values: Any) -> str:
    for value in values:
        text = _normalize_identifier(value)
        if _is_plausible_catalog_number(text):
            return text
    return ""


def _extract_identifier_from_html_keys(html: str, keys: List[str]) -> str:
    if not html:
        return ""
    for key in keys:
        pattern = re.compile(
            rf"""(?:"|'){re.escape(key)}(?:"|')\s*[:=]\s*(?:"([^"]{{1,90}})"|'([^']{{1,90}})')""",
            flags=re.IGNORECASE,
        )
        for match in pattern.finditer(html):
            candidate = _first_nonempty(match.group(1), match.group(2))
            value = _normalize_identifier(candidate)
            if _is_valid_identifier(value):
                return value
    return ""


def _extract_catalog_from_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    segments = [urllib.parse.unquote(seg).strip() for seg in (parsed.path or "").split("/") if seg.strip()]
    for segment in reversed(segments):
        clean = segment.strip(" \t\r\n:;,.#()[]{}")
        low = clean.lower()
        if not clean or low in GENERIC_IDENTIFIER_VALUES:
            continue
        if low in {"en", "us", "en-us", "products", "product", "item", "items"}:
            continue
        if not re.search(r"[0-9]", clean):
            continue
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9\-_./]{0,90}$", clean):
            continue
        if _is_plausible_catalog_number(clean):
            return clean
    return ""


def _extract_catalog_from_title(name: str) -> str:
    text = _normalize_space(name)
    if not text:
        return ""
    prefixed = re.match(r"^([A-Za-z0-9][A-Za-z0-9._/-]{0,40})\s*[:–—]\s+\S", text)
    if prefixed and _is_plausible_catalog_number(prefixed.group(1)):
        return prefixed.group(1)
    model_no = re.search(r"\bmodel\s*no\.?\s*([A-Za-z0-9][A-Za-z0-9._/-]{0,40})", text, flags=re.IGNORECASE)
    if model_no and _is_plausible_catalog_number(model_no.group(1)):
        return model_no.group(1)
    return ""


def _extract_catalog_from_tables(soup: BeautifulSoup) -> str:
    for row in soup.select("table tr"):
        cells = row.find_all(["th", "td"])
        if len(cells) < 2:
            continue
        key = _normalize_space(cells[0].get_text(" ", strip=True))
        value = _normalize_identifier(cells[1].get_text(" ", strip=True))
        if _CATALOG_LABEL_RE.search(key) and _is_plausible_catalog_number(value):
            return value
    for dt in soup.select("dt"):
        key = _normalize_space(dt.get_text(" ", strip=True))
        dd = dt.find_next_sibling("dd")
        if not dd:
            continue
        value = _normalize_identifier(dd.get_text(" ", strip=True))
        if _CATALOG_LABEL_RE.search(key) and _is_plausible_catalog_number(value):
            return value
    return ""


def _extract_catalog_from_itemprop(soup: BeautifulSoup) -> str:
    for el in soup.select('[itemprop="sku"], [itemprop="mpn"]'):
        val = el.get("content") or el.get_text(" ", strip=True)
        if _is_plausible_catalog_number(val):
            return _normalize_identifier(val)
    return ""


def _extract_catalog_from_jsonld(primary: Dict[str, Any]) -> str:
    props = primary.get("additionalProperty")
    if isinstance(props, list):
        for prop in props:
            if not isinstance(prop, dict):
                continue
            name = _normalize_space(prop.get("name", ""))
            value = _normalize_identifier(prop.get("value"))
            if _CATALOG_LABEL_RE.search(name) and _is_plausible_catalog_number(value):
                return value
    return _first_catalog_number(primary.get("productID"), primary.get("sku"), primary.get("mpn"))


def ensure_catalog_number(row: Dict[str, Any]) -> str:
    """Keep only a real vendor catalog number. Never invent IDs."""
    real = _first_catalog_number(row.get("catalog_number"), row.get("sku"), row.get("mpn"))
    row["catalog_number"] = real
    if real:
        if not str(row.get("catalog_source") or "").strip():
            row["catalog_source"] = "extracted"
    else:
        row["catalog_source"] = ""
        row["catalog_from_url"] = False
    return real


# ── Page-Structure Heuristics ─────────────────────────────────────────────────

def _looks_like_product_detail_url(path_lower: str) -> bool:
    segments = [seg for seg in (path_lower or "").split("/") if seg]
    if not segments:
        return False
    tail = segments[-1]
    generic_tails = {
        "products",
        "product",
        "all-products",
        "shop",
        "catalog",
        "catalogs",
        "collections",
        "collection",
        "media",
        "resources",
        "downloads",
        "brochure",
        "brochures",
    }
    if tail in generic_tails:
        return False
    if "/products/" in path_lower and len(segments) >= 2:
        return True
    if "/product/" in path_lower and len(segments) >= 2:
        return True
    if "/pages/" in path_lower and len(segments) >= 2 and any(ch.isdigit() for ch in tail):
        return True
    return False


def _looks_like_generic_listing_heading(text: str) -> bool:
    heading = _normalize_space(text).lower()
    if not heading:
        return True
    generic_headings = {
        "products",
        "all products",
        "catalog",
        "catalogs",
        "collection",
        "collections",
        "shop",
        "our products",
        "robot vacuums",
        "robot vacuum cleaner",
        "3d printers",
        "spare parts",
        "all printers",
    }
    return heading in generic_headings


def _count_unique_product_links(soup: BeautifulSoup, page_url: str, cap: int = 8) -> int:
    seen: Set[str] = set()
    for anchor in soup.select('a[href*="/products/"], a[href*="/product/"]'):
        href = str(anchor.get("href", "")).strip()
        if not href:
            continue
        seen.add(canonicalize_url(norm_url(join_url(page_url, href))))
        if len(seen) >= cap:
            return len(seen)
    return len(seen)


def looks_like_js_shell(html: str) -> bool:
    if not html:
        return True
    lower = html.lower()
    if "__next_data__" in lower or "window.__initial_state__" in lower:
        return True
    soup = BeautifulSoup(html, "lxml")
    body = soup.body
    if body is None:
        return False
    visible_text = body.get_text(" ", strip=True)
    scripts = len(soup.select("script"))
    anchors = len(soup.select("a[href]"))
    # Typical SPA shell: lots of script, little content, and almost no links.
    return scripts >= 8 and len(visible_text) < 450 and anchors < 3


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _looks_like_noise_line(text: str) -> bool:
    lower = text.lower()
    noise_tokens = (
        "cookie",
        "privacy",
        "javascript",
        "enable",
        "accept all",
        "subscribe",
        "newsletter",
        "terms of service",
        "sign in",
        "log in",
    )
    return any(token in lower for token in noise_tokens)


def _clean_text_candidates(values: Iterable[str], *, min_len: int = 20, max_len: int = 1800, limit: int = 12) -> List[str]:
    cleaned: List[str] = []
    seen: Set[str] = set()
    for value in values:
        text = _normalize_space(value)
        if len(text) < min_len or len(text) > max_len:
            continue
        if _looks_like_noise_line(text):
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned


# ── Rich Field Extraction ─────────────────────────────────────────────────────

def _extract_clean_description(soup: BeautifulSoup, primary: Dict[str, Any], meta_desc: str, og: Dict[str, str]) -> str:
    candidates: List[str] = []
    candidates.append(str(primary.get("description", "")))
    candidates.append(meta_desc)
    candidates.append(str(og.get("og:description", "")))

    selectors = [
        '[itemprop="description"]',
        ".product-description",
        ".product__description",
        ".description",
        '[class*="description"]',
        '[id*="description"]',
        ".overview",
        '[class*="overview"]',
    ]
    for selector in selectors:
        for node in soup.select(selector):
            candidates.append(node.get_text(" ", strip=True))

    cleaned = _clean_text_candidates(candidates, min_len=25, max_len=2400, limit=20)
    if not cleaned:
        body_text = _normalize_space(soup.get_text(" ", strip=True))
        return body_text[:1200] if body_text else ""
    cleaned.sort(key=len, reverse=True)
    return cleaned[0]


def _extract_key_features(soup: BeautifulSoup, primary: Dict[str, Any]) -> List[str]:
    features: List[str] = []

    selectors = [
        ".features li",
        ".feature li",
        '[class*="feature"] li',
        ".benefits li",
        ".key-features li",
        ".product-features li",
        '[id*="feature"] li',
    ]
    for selector in selectors:
        for item in soup.select(selector):
            features.append(item.get_text(" ", strip=True))

    additional_props = primary.get("additionalProperty")
    if isinstance(additional_props, list):
        for prop in additional_props:
            if not isinstance(prop, dict):
                continue
            name = _normalize_space(prop.get("name", ""))
            value = _normalize_space(prop.get("value", ""))
            if name and value:
                features.append(f"{name}: {value}")
            elif value:
                features.append(value)

    return _clean_text_candidates(features, min_len=4, max_len=220, limit=20)


def _extract_specs_text(soup: BeautifulSoup, primary: Dict[str, Any]) -> str:
    pairs: List[str] = []
    for row in soup.select("table tr"):
        cells = row.find_all(["th", "td"])
        if len(cells) < 2:
            continue
        key = _normalize_space(cells[0].get_text(" ", strip=True))
        value = _normalize_space(cells[1].get_text(" ", strip=True))
        if key and value and len(key) <= 80 and len(value) <= 240:
            pairs.append(f"{key}: {value}")

    additional_props = primary.get("additionalProperty")
    if isinstance(additional_props, list):
        for prop in additional_props:
            if not isinstance(prop, dict):
                continue
            key = _normalize_space(prop.get("name", ""))
            value = _normalize_space(prop.get("value", ""))
            if key and value and len(key) <= 80 and len(value) <= 240:
                pairs.append(f"{key}: {value}")

    cleaned = _clean_text_candidates(pairs, min_len=5, max_len=320, limit=30)
    return " | ".join(cleaned)


def _first_srcset_url(srcset: str) -> str:
    raw = str(srcset or "").strip()
    if not raw:
        return ""
    first = raw.split(",", 1)[0].strip()
    if not first:
        return ""
    return first.split(" ", 1)[0].strip()


def _normalize_image_url(candidate: Any, page_url: str) -> str:
    value = str(candidate or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        value = f"https:{value}"
    elif value.startswith("/"):
        value = urllib.parse.urljoin(page_url, value)
    elif not value.lower().startswith(("http://", "https://")):
        value = urllib.parse.urljoin(page_url, value)
    if not value.lower().startswith(("http://", "https://")):
        return ""
    return value.split("#", 1)[0].strip()


def _iter_image_values(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
        return
    if isinstance(value, list):
        for item in value:
            yield from _iter_image_values(item)
        return
    if isinstance(value, dict):
        for key in ("url", "src", "contentUrl", "thumbnailUrl"):
            if key in value:
                yield from _iter_image_values(value.get(key))
        for key in ("image", "images", "thumbnail", "primaryImageOfPage"):
            if key in value:
                yield from _iter_image_values(value.get(key))


def _extract_product_images(
    soup: BeautifulSoup,
    *,
    page_url: str,
    primary: Dict[str, Any],
    jsonld_products: List[Dict[str, Any]],
    og: Dict[str, str],
) -> List[str]:
    blocked_tokens = ("logo", "icon", "sprite", "placeholder", "spacer", "blank")
    raw_candidates: List[str] = []

    raw_candidates.extend(_iter_image_values(primary.get("image")))
    raw_candidates.extend(_iter_image_values(primary.get("images")))
    raw_candidates.extend(_iter_image_values(primary.get("thumbnailUrl")))
    for item in jsonld_products[:5]:
        raw_candidates.extend(_iter_image_values(item.get("image")))
        raw_candidates.extend(_iter_image_values(item.get("images")))
        raw_candidates.extend(_iter_image_values(item.get("thumbnailUrl")))
        raw_candidates.extend(_iter_image_values(item.get("primaryImageOfPage")))

    raw_candidates.append(str(og.get("og:image", "")).strip())
    raw_candidates.append(str(og.get("og:image:url", "")).strip())

    for meta_tag in soup.select(
        'meta[property="og:image"], meta[property="og:image:url"], meta[name="twitter:image"], meta[property="twitter:image"]'
    ):
        raw_candidates.append(str(meta_tag.get("content", "")).strip())

    for img in soup.select("img"):
        src = str(img.get("src", "")).strip()
        data_src = str(img.get("data-src", "")).strip()
        srcset = _first_srcset_url(img.get("srcset", ""))
        data_srcset = _first_srcset_url(img.get("data-srcset", ""))
        for candidate in (src, data_src, srcset, data_srcset):
            if candidate:
                raw_candidates.append(candidate)

    out: List[str] = []
    seen: Set[str] = set()
    for candidate in raw_candidates:
        normalized = _normalize_image_url(candidate, page_url)
        if not normalized:
            continue
        low = normalized.lower()
        if any(token in low for token in blocked_tokens):
            continue
        if low.endswith(".svg"):
            continue
        if normalized in seen:
            continue
        seen.add(normalized)
        out.append(normalized)
        if len(out) >= 12:
            break
    return out


def _extract_dirxion_command_value(html: str, key: str) -> str:
    pattern = rf"""CommandLine\.getInstance\(\)\.set\(\s*['\"]{re.escape(key)}['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)"""
    match = re.search(pattern, html, flags=re.IGNORECASE)
    if not match:
        return ""
    return str(match.group(1) or "").strip()


def _extract_server_query_string_value(html: str, key: str) -> str:
    match = re.search(r"""SERVER_QUERY_STRING\s*=\s*['"]([^'"]+)['"]""", html, flags=re.IGNORECASE)
    if not match:
        return ""
    raw_query = str(match.group(1) or "").strip()
    if not raw_query:
        return ""
    decoded = urllib.parse.unquote(raw_query)
    parsed = urllib.parse.parse_qs(decoded, keep_blank_values=True)
    values = parsed.get(key) or parsed.get(key.lower()) or parsed.get(key.upper())
    if not values:
        return ""
    return str(values[0] or "").strip()


# ── Quality Scoring ───────────────────────────────────────────────────────────

def product_row_quality_score(row: Dict[str, Any]) -> int:
    score = 0
    if bool(row.get("is_product_detail", True)):
        score += 3
    else:
        score -= 4
    for key in ("catalog_number", "sku", "mpn", "gtin", "book_code"):
        if str(row.get(key, "")).strip():
            score += 3
    if str(row.get("product_name", "")).strip():
        score += 1
    desc = str(row.get("product_description", "")).strip()
    if len(desc) >= 40:
        score += 1
    jsonld = row.get("jsonld_products") or []
    if isinstance(jsonld, list) and jsonld:
        score += 2
    return score


def needs_js_enrichment(row: Dict[str, Any]) -> bool:
    if str(row.get("source_platform", "")).strip().lower() == "dirxion":
        return False
    catalog_number = str(row.get("catalog_number", "")).strip()
    has_strong_identity = any(str(row.get(key, "")).strip() for key in ("sku", "mpn", "gtin", "book_code"))
    if not has_strong_identity and catalog_number and not bool(row.get("catalog_from_url", False)):
        has_strong_identity = True
    if not has_strong_identity:
        return True
    if bool(row.get("catalog_from_url", False)) and not (row.get("jsonld_products") or []):
        return True
    if not bool(row.get("is_product_detail", True)):
        return True
    if not str(row.get("product_description", "")).strip() and not (row.get("jsonld_products") or []):
        return True
    return False


# ── Main Page Parser ──────────────────────────────────────────────────────────

def parse_product_page(
    url: str,
    html: str,
    custom_selectors: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")

    jsonld_products: List[Dict[str, Any]] = []
    for script in soup.select('script[type="application/ld+json"]'):
        raw_json = script.get_text(strip=True)
        if not raw_json:
            continue
        try:
            data = json.loads(raw_json)
        except Exception:
            continue
        for item in _iter_jsonld_objects(data):
            typ = item.get("@type")
            if typ == "Product" or typ == "ProductGroup" or (isinstance(typ, list) and ("Product" in typ or "ProductGroup" in typ)):
                jsonld_products.append(item)

    title = soup.title.get_text(strip=True) if soup.title else ""
    h1_tag = soup.select_one("h1")
    h1 = h1_tag.get_text(strip=True) if h1_tag else ""
    book_code = _extract_dirxion_command_value(html, "BookCode")
    book_title = _first_nonempty(
        _extract_dirxion_command_value(html, "BookTitle"),
        _extract_server_query_string_value(html, "BookTitle"),
    )

    meta_desc = ""
    md = soup.select_one('meta[name="description"]')
    if md and md.get("content"):
        meta_desc = md["content"].strip()

    og: Dict[str, str] = {}
    for meta_tag in soup.select('meta[property^="og:"]'):
        prop = meta_tag.get("property")
        content = meta_tag.get("content")
        if prop and content:
            og[prop] = content

    crumbs: List[str] = []
    for selector in ['nav[aria-label="breadcrumb"] a', ".breadcrumb a", '[class*="breadcrumb"] a']:
        for anchor in soup.select(selector):
            text = anchor.get_text(strip=True)
            if text:
                crumbs.append(text)
        if crumbs:
            break

    primary = jsonld_products[0] if jsonld_products else {}
    offers = _offers_primary(primary)
    page_text = soup.get_text(" ", strip=True)

    sku = _first_valid_identifier(
        primary.get("sku"),
        _extract_identifier_from_html_keys(html, ["sku", "SKU", "itemSku", "item_sku"]),
    )
    mpn = _first_valid_identifier(
        primary.get("mpn"),
        _extract_identifier_from_html_keys(html, ["mpn", "MPN", "partNumber", "part_number"]),
    )
    gtin = _first_valid_identifier(
        primary.get("gtin"),
        primary.get("gtin13"),
        primary.get("gtin12"),
        primary.get("gtin14"),
        _extract_identifier_from_html_keys(html, ["gtin", "gtin13", "gtin12", "gtin14", "ean", "upc"]),
    )
    product_name = _first_nonempty(primary.get("name"), book_title, h1, title)
    brand = _first_nonempty(_jsonld_name(primary.get("brand")))
    model = _first_nonempty(primary.get("model"))
    price = _first_nonempty(offers.get("price"))
    currency = _first_nonempty(offers.get("priceCurrency"))
    availability = _availability_label(offers.get("availability"))
    if not sku:
        sku = _first_valid_identifier(_extract_labeled_identifier(page_text, ["sku", "stock keeping unit", "item sku"]))
    if not mpn:
        mpn = _first_valid_identifier(_extract_labeled_identifier(page_text, ["mpn", "part number", "part no", "p/n"]))
    if not gtin:
        gtin = _first_valid_identifier(_extract_labeled_identifier(page_text, ["gtin", "ean", "upc"]))

    catalog_number = _first_catalog_number(
        _extract_catalog_from_tables(soup),
        _extract_catalog_from_itemprop(soup),
        _extract_catalog_from_jsonld(primary),
        _extract_labeled_identifier(page_text, CATALOG_NUMBER_LABELS),
        _extract_identifier_from_html_keys(html, ["catalogNumber", "catalog_number", "catalogNo", "itemNumber", "item_number"]),
        _extract_catalog_from_title(product_name),
        _extract_catalog_from_title(h1),
        _extract_catalog_from_title(title),
        sku,
        mpn,
    )
    catalog_from_url = False
    if not brand:
        brand = _extract_labeled_identifier(page_text, ["brand", "manufacturer"])
    if not model:
        model = _extract_labeled_identifier(page_text, ["model", "model no", "model number"])
    if not price:
        price_match = re.search(r"(?:[$€£]|usd|eur)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", page_text, flags=re.IGNORECASE)
        if price_match:
            price = str(price_match.group(1)).strip()
    if not currency:
        currency_match = re.search(r"\b(USD|EUR|GBP|ILS|NIS)\b", page_text, flags=re.IGNORECASE)
        if currency_match:
            currency = str(currency_match.group(1)).upper()

    clean_description = _extract_clean_description(soup, primary, meta_desc, og)
    if clean_description.lower() == "this page intentionally left blank" and book_code:
        clean_description = ""
    source_platform = "Dirxion" if (book_code or "dirxion" in url.lower()) else "Web"
    content_type = "interactive_catalog" if source_platform == "Dirxion" else "web_page"
    url_path_lower = urllib.parse.urlparse(url).path.lower()
    looks_detail_url = _looks_like_product_detail_url(url_path_lower)
    page_heading = _first_nonempty(h1, title)
    generic_listing_heading = _looks_like_generic_listing_heading(page_heading)
    linked_product_count = _count_unique_product_links(soup, url, cap=8)
    total_anchor_count = len(soup.select("a[href]"))
    catalog_identity = str(catalog_number or "").strip()
    catalog_identity_strong = bool(catalog_identity and not catalog_from_url)
    if catalog_identity_strong and not re.search(r"[0-9]", catalog_identity) and len(catalog_identity) < 5:
        catalog_identity_strong = False
    has_strong_identity = bool(_first_nonempty(sku, mpn, gtin, book_code)) or catalog_identity_strong
    is_product_detail = True
    if linked_product_count >= 8 and "/products/" not in url_path_lower and "/product/" not in url_path_lower:
        is_product_detail = False
    elif linked_product_count >= 8 and not has_strong_identity and not jsonld_products and (not looks_detail_url or generic_listing_heading):
        is_product_detail = False
    elif (
        not has_strong_identity
        and not jsonld_products
        and not looks_detail_url
        and any(token in url_path_lower for token in ("/collections/", "/pages/catalog", "/catalogs", "/brochure", "/shop", "/categories/", "/category/"))
    ):
        is_product_detail = False
    elif not has_strong_identity and not jsonld_products and generic_listing_heading and not looks_detail_url:
        is_product_detail = False
    elif not has_strong_identity and not jsonld_products and total_anchor_count >= 25 and not looks_detail_url:
        is_product_detail = False

    features = _extract_key_features(soup, primary)
    specs_text = _extract_specs_text(soup, primary)
    image_urls = _extract_product_images(
        soup,
        page_url=url,
        primary=primary,
        jsonld_products=jsonld_products,
        og=og,
    )

    # Apply Custom Selectors (from AI Auto-Healing / Gemini)
    if custom_selectors and isinstance(custom_selectors, dict):
        if custom_selectors.get("product_name"):
            el = soup.select_one(custom_selectors["product_name"])
            if el and el.get_text(strip=True):
                product_name = el.get_text(strip=True)
        if custom_selectors.get("catalog_number"):
            el = soup.select_one(custom_selectors["catalog_number"])
            if el:
                val = el.get("data-catalog") or el.get("content") or el.get("data-sku") or el.get_text(strip=True)
                if val and _is_plausible_catalog_number(val):
                    catalog_number = _normalize_identifier(val)
                    is_product_detail = True
        if custom_selectors.get("sku"):
            el = soup.select_one(custom_selectors["sku"])
            if el:
                val = el.get("data-sku") or el.get("content") or el.get_text(strip=True)
                if val:
                    sku = str(val).strip()
                    is_product_detail = True
                    if _is_plausible_catalog_number(sku):
                        catalog_number = _normalize_identifier(sku)
        if custom_selectors.get("price"):
            el = soup.select_one(custom_selectors["price"])
            if el and el.get_text(strip=True):
                price = el.get_text(strip=True)
        if custom_selectors.get("description"):
            el = soup.select_one(custom_selectors["description"])
            if el and el.get_text(strip=True):
                clean_description = el.get_text(strip=True)
        if custom_selectors.get("image_url"):
            el = soup.select_one(custom_selectors["image_url"])
            if el:
                val = el.get("src") or el.get("content") or el.get("data-src")
                if val:
                    primary_image = _normalize_image_url(val, url)
                    if primary_image and primary_image not in image_urls:
                        image_urls.insert(0, primary_image)

    og_image = _first_nonempty(og.get("og:image"), og.get("og:image:url"))
    row = {
        "url": url,
        "title": title,
        "h1": h1,
        "product_name": product_name,
        "catalog_number": catalog_number,
        "catalog_from_url": catalog_from_url,
        "sku": sku,
        "mpn": mpn,
        "gtin": gtin,
        "brand": brand,
        "model": model,
        "book_code": book_code,
        "book_title": book_title,
        "source_platform": source_platform,
        "content_type": content_type,
        "is_product_detail": is_product_detail,
        "price": price,
        "price_currency": currency,
        "availability": availability,
        "image_url": image_urls[0] if image_urls else "",
        "image_urls": image_urls,
        "og_image": og_image,
        "product_description": clean_description,
        "key_features": features,
        "specifications_text": specs_text,
        "meta_description": meta_desc,
        "og": og,
        "breadcrumbs": list(dict.fromkeys(crumbs)),
        "jsonld_products": jsonld_products[:3],
    }
    ensure_catalog_number(row)
    return row
