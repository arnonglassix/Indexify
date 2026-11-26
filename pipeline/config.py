import json
import os
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


DEPRECATION_REMOVAL_DATE = "2026-12-31"
DEFAULT_MAX_PAGES = 1200
DEFAULT_MAX_DEPTH = 4
DEFAULT_VENDORS_FILE = os.path.join("state", "vendors.json")


@dataclass
class SiteConfig:
    name: str
    start_urls: List[str]
    allowed_hosts: List[str] = field(default_factory=list)
    catalog_keywords: List[str] = field(
        default_factory=lambda: [
            "catalog",
            "catalogue",
            "brochure",
            "download",
            "downloads",
            "literature",
            "resources",
            "media",
        ]
    )
    product_keywords: List[str] = field(default_factory=lambda: ["/product", "/products", "/shop", "/collections", "/catalog"])
    max_pages: int = 2500
    max_depth: int = 4
    delay_range_sec: tuple[float, float] = (0.6, 1.6)
    auth_config: Optional[Dict[str, Any]] = field(default=None, repr=False)
    # A header the site's owner lets through their firewall; sent only to its origin.
    access_header: Optional[Dict[str, str]] = field(default=None, repr=False)
    use_playwright: bool = False
    local_browser_enabled: bool = False
    preferred_collection_method: str = ''
    js_fallback: bool = True
    custom_selectors: Dict[str, str] = field(default_factory=dict)
    # "catalog" extracts products; "content" keeps the pages themselves as Markdown.
    kind: str = "catalog"
    # How far a content source may wander. Catalog crawls are bounded in practice by
    # product_keywords; a content crawl has no such limit, so the scope is the guard.
    #   single  - only the start URLs, no link following
    #   list    - the given URLs, no link following (same as single, several pages)
    #   section - stay under the start URL's path prefix
    #   site    - anywhere on the allowed hosts, bounded by max_pages
    scope: str = "section"
    include_url_patterns: List[str] = field(default_factory=list)
    exclude_url_patterns: List[str] = field(default_factory=list)
    min_words: int = 25
    crawl_content_types: Optional[List[str]] = None
    # Polite mode: a slower pace for sites that protect themselves (e.g. Cloudflare).
    # request_delay_sec sets delay_range_sec; the per-minute ceiling and robots.txt are
    # applied by the crawl engine.
    polite_mode: bool = False
    request_delay_sec: float = 0.0
    max_requests_per_minute: int = 0
    respect_robots: bool = False


_DEFAULT_VENDOR_RECORDS: List[Dict[str, Any]] = [
    {
        "name": "Brady",
        "start_urls": [
            "https://catalogs.bradyid.com/BookshelfView/",
            "https://catalogs.bradyid.com/",
        ],
        "allowed_hosts": ["catalogs.bradyid.com"],
        "use_playwright": False,
    },
    {
        "name": "MasterLock",
        "start_urls": ["https://www.masterlock.com/products/commercial-business-security?business"],
        "allowed_hosts": ["www.masterlock.com", "masterlock.com"],
        "use_playwright": False,
    },
    {
        "name": "uvex",
        "start_urls": ["https://www.uvex-safety.com/en/media/catalogues-and-brochures/"],
        "allowed_hosts": ["www.uvex-safety.com", "uvex-safety.com"],
        "use_playwright": False,
    },
    {
        "name": "SYSBEL",
        "start_urls": ["https://www.sysbelglobal.com/products/"],
        "allowed_hosts": ["www.sysbelglobal.com", "sysbelglobal.com", "sysbelmfg.com", "www.sysbelmfg.com"],
        "use_playwright": False,
    },
    {
        "name": "Nightstick",
        "start_urls": ["https://www.nightstick.com/pages/catalogs", "https://www.nightstick.com/collections/all-products"],
        "allowed_hosts": ["www.nightstick.com", "nightstick.com"],
        "use_playwright": False,
    },
    {
        "name": "MarcaPL",
        "start_urls": ["https://marcapl.com/marca/eng/index.php"],
        "allowed_hosts": ["marcapl.com", "www.marcapl.com"],
        "use_playwright": False,
    },
    {
        "name": "Portwest",
        "start_urls": ["https://www.portwest.com/market/brochure", "https://portwest.co.uk/market/"],
        "allowed_hosts": ["www.portwest.com", "portwest.com", "portwest.co.uk"],
        "use_playwright": False,
    },
    {
        "name": "GlobusGroup",
        "start_urls": ["https://globusgroup.com/row/en/products"],
        "allowed_hosts": ["globusgroup.com", "www.globusgroup.com"],
        "use_playwright": False,
    },
    {
        "name": "Bullard",
        "start_urls": ["https://www.bullard.com/products/"],
        "allowed_hosts": ["www.bullard.com", "bullard.com", "www.bullardeng.com", "bullardeng.com"],
        "use_playwright": False,
    },
    {
        "name": "UCT",
        "start_urls": ["https://www.uct.com/home/default.aspx"],
        "allowed_hosts": ["www.uct.com", "uct.com", "fs-products.uct.com"],
        "use_playwright": True,
    },
    {
        "name": "CleanSpace",
        "start_urls": ["https://cleanspacetechnology.com/product-range/"],
        "allowed_hosts": ["cleanspacetechnology.com", "www.cleanspacetechnology.com"],
        "use_playwright": False,
    },
    {
        "name": "ENPAC",
        "start_urls": ["https://enpac.com/catalog/"],
        "allowed_hosts": ["enpac.com", "www.enpac.com"],
        "use_playwright": False,
    },
    {
        "name": "GoodPRO",
        "start_urls": ["https://www.goodpro.cz/en/shop/"],
        "allowed_hosts": ["www.goodpro.cz", "goodpro.cz"],
        "use_playwright": False,
    },
    {
        "name": "HexArmor",
        "start_urls": ["https://www.hexarmor.com/brochures", "https://www.hexarmor.com/"],
        "allowed_hosts": ["www.hexarmor.com", "hexarmor.com"],
        "use_playwright": False,
    },
    {
        "name": "GVS",
        "start_urls": ["https://www.gvs.com/en/catalog/?division=hs"],
        "allowed_hosts": ["www.gvs.com", "gvs.com"],
        "use_playwright": True,
    },
    {
        "name": "Enviroguard",
        "start_urls": ["https://int-enviroguard.com/literature"],
        "allowed_hosts": ["int-enviroguard.com", "www.int-enviroguard.com"],
        "use_playwright": False,
    },
    {
        "name": "Infield",
        "start_urls": ["https://infield-safety.com/en/infocenter/catalogues-brochures-flyers/"],
        "allowed_hosts": ["infield-safety.com", "www.infield-safety.com"],
        "use_playwright": False,
    },
    {
        "name": "Interspiro",
        "start_urls": ["https://interspiro.com/en-gb/service-support/downloads/catalogs-brochures"],
        "allowed_hosts": ["interspiro.com", "www.interspiro.com"],
        "use_playwright": False,
    },
    {
        "name": "PROTEKT",
        "start_urls": ["https://protekt.uk/catalogs", "https://protekt.uk/"],
        "allowed_hosts": ["protekt.uk", "www.protekt.uk"],
        "use_playwright": False,
    },
    {
        "name": "TECMEN",
        "start_urls": ["https://www.tecmen.com/"],
        "allowed_hosts": ["www.tecmen.com", "tecmen.com"],
        "use_playwright": True,
    },
    {
        "name": "DeltaPlus",
        "start_urls": ["https://www.deltaplus.eu/en-US/download-centre", "https://www.deltaplus.eu/en-US/"],
        "allowed_hosts": ["www.deltaplus.eu", "deltaplus.eu"],
        "use_playwright": True,
    },
    {
        "name": "Twig",
        "start_urls": ["https://www.twigcom.com/slides/downloads-1", "https://www.twigcom.com/"],
        "allowed_hosts": ["www.twigcom.com", "twigcom.com"],
        "use_playwright": True,
    },
    {
        "name": "BSDDresden",
        "start_urls": ["https://bsd-dresden.de/download-en.html", "https://bsd-dresden.de/products.html"],
        "allowed_hosts": ["bsd-dresden.de", "www.bsd-dresden.de"],
        "use_playwright": False,
    },
    {
        "name": "Daken",
        "start_urls": ["https://www.daken.it/en/1/toolboxes/"],
        "allowed_hosts": ["www.daken.it", "daken.it"],
        "use_playwright": False,
    },
    {
        "name": "Traustcorp",
        "start_urls": ["https://www.traustcorp.com/product-group/"],
        "allowed_hosts": ["www.traustcorp.com", "traustcorp.com"],
        "use_playwright": True,
    },
    {
        "name": "GraingerCatalog",
        "start_urls": ["https://grainger.dirxion.com/416/"],
        "allowed_hosts": ["grainger.dirxion.com"],
        "use_playwright": True,
    },
    {
        "name": "DPLGroup",
        "start_urls": ["https://www.dplgroup.com/all-products/"],
        "allowed_hosts": ["www.dplgroup.com", "dplgroup.com"],
        "use_playwright": False,
    },
    {
        "name": "HughesSafety",
        "start_urls": ["https://www.hughes-safety.com/gb/"],
        "allowed_hosts": ["www.hughes-safety.com", "hughes-safety.com"],
        "use_playwright": True,
    },
    {
        "name": "VAPO",
        "start_urls": ["https://www.vapo-sro.cz/cs/katalogy"],
        "allowed_hosts": ["www.vapo-sro.cz", "vapo-sro.cz"],
        "use_playwright": False,
    },
    {
        "name": "CNPlasticPallet",
        "start_urls": ["https://www.cnplasticpallet.com/products"],
        "allowed_hosts": ["www.cnplasticpallet.com", "cnplasticpallet.com"],
        "use_playwright": False,
    },
    {
        "name": "Tilsatec",
        "start_urls": ["https://www.tilsatec-na.com/collections/"],
        "allowed_hosts": ["www.tilsatec-na.com", "tilsatec-na.com"],
        "use_playwright": True,
    },
    {
        "name": "Klarus",
        "start_urls": ["https://www.klaruslight.com/product/"],
        "allowed_hosts": ["www.klaruslight.com", "klaruslight.com"],
        "use_playwright": True,
    },
]


def _as_text_list(value: Any) -> List[str]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = [part.strip() for part in value.split(",")]
    else:
        items = []
    return [str(item).strip() for item in items if str(item).strip()]


def _normalize_hosts(values: List[str], *, fallback_urls: List[str]) -> List[str]:
    hosts: List[str] = []
    for raw in values:
        text = str(raw or "").strip().lower()
        if not text:
            continue
        if "://" in text:
            parsed = urllib.parse.urlparse(text)
            text = str(parsed.netloc or "").strip().lower()
        text = text.split("/", 1)[0].strip().lower()
        if not text:
            continue
        hosts.append(text)

    for start_url in fallback_urls:
        parsed = urllib.parse.urlparse(str(start_url or "").strip())
        host = str(parsed.netloc or "").strip().lower()
        if host:
            hosts.append(host)

    deduped: List[str] = []
    seen: Set[str] = set()
    for host in hosts:
        if host in seen:
            continue
        seen.add(host)
        deduped.append(host)
    return deduped


def vendor_config_path(path: Optional[str] = None) -> str:
    if path and str(path).strip():
        return os.path.abspath(str(path).strip())
    env_path = str(os.environ.get("CATALOG_VENDORS_FILE", "")).strip()
    candidate = env_path or DEFAULT_VENDORS_FILE
    return os.path.abspath(candidate)


def default_vendor_definitions() -> List[Dict[str, Any]]:
    return [dict(item) for item in _DEFAULT_VENDOR_RECORDS]


def normalize_vendor_definitions(raw_vendors: Any) -> List[Dict[str, Any]]:
    items = raw_vendors
    if isinstance(raw_vendors, dict):
        items = raw_vendors.get("vendors") or raw_vendors.get("indexes") or []
    if not isinstance(items, list):
        raise RuntimeError("vendors must be a JSON list")

    normalized: List[Dict[str, Any]] = []
    seen_names: Set[str] = set()
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise RuntimeError(f"vendors[{index}] must be an object")

        name = str(item.get("name") or "").strip()
        if not name:
            raise RuntimeError(f"vendors[{index}] missing 'name'")
        name_key = name.lower()
        if name_key in seen_names:
            raise RuntimeError(f"Duplicate vendor name: {name}")
        seen_names.add(name_key)

        start_urls = _as_text_list(item.get("start_urls"))
        if not start_urls:
            raise RuntimeError(f"vendors[{index}] ({name}) must include at least one start URL")

        allowed_hosts = _normalize_hosts(_as_text_list(item.get("allowed_hosts")), fallback_urls=start_urls)
        max_pages = int(item.get("max_pages") or DEFAULT_MAX_PAGES)
        max_depth = int(item.get("max_depth") or DEFAULT_MAX_DEPTH)
        record = {
            "name": name,
            "start_urls": start_urls,
            "allowed_hosts": allowed_hosts,
            "use_playwright": bool(item.get("use_playwright", False)),
            "max_pages": max_pages,
            "max_depth": max_depth,
        }
        evaluation = item.get('strategy_evaluation')
        if isinstance(evaluation, dict):
            record['strategy_evaluation'] = evaluation
        if item.get('preferred_collection_method') in {'http', 'zendesk_help_center_api'}:
            record['preferred_collection_method'] = item['preferred_collection_method']
        if item.get('local_browser_enabled'):
            record['local_browser_enabled'] = True
            record['use_playwright'] = True
        if item.get("custom_selectors"):
            record["custom_selectors"] = item["custom_selectors"]
        if item.get("product_keywords"):
            record["product_keywords"] = _as_text_list(item["product_keywords"])
        # Content-source settings. Without these the crawl cannot tell it is meant to
        # keep pages rather than extract products, and silently runs as a catalog.
        kind = str(item.get("kind") or "").strip().lower()
        if kind == "content":
            record["kind"] = "content"
            scope = str(item.get("scope") or "").strip().lower()
            record["scope"] = scope if scope in {"single", "list", "section", "site"} else "section"
            record["include_url_patterns"] = _as_text_list(item.get("include_url_patterns"))
            record["exclude_url_patterns"] = _as_text_list(item.get("exclude_url_patterns"))
            record["min_words"] = int(item.get("min_words") or 25)
        # Polite mode travels with the index; omitted when unset so existing files stay as they were.
        if 'crawl_content_types' in item:
            from .crawler.collection import normalize
            record['crawl_content_types'] = normalize(item['crawl_content_types'])
        if any(item.get(key) for key in ("polite_mode", "request_delay_sec", "max_requests_per_minute", "respect_robots")):
            record["polite_mode"] = bool(item.get("polite_mode"))
            record["request_delay_sec"] = max(0.0, min(120.0, float(item.get("request_delay_sec") or 0)))
            record["max_requests_per_minute"] = max(0, min(600, int(item.get("max_requests_per_minute") or 0)))
            record["respect_robots"] = bool(item.get("respect_robots"))
        from .source_auth import normalize_auth
        auth = normalize_auth(item.get('auth_config'), start_urls, allow_incomplete=True)
        if auth:
            record['auth_config'] = auth
        from .source_auth import normalize_access_header
        access = normalize_access_header(item.get('access_header'), start_urls)
        if access:
            record['access_header'] = access
        if auth or any(urllib.parse.urlsplit(url).fragment.startswith('/') for url in start_urls):
            record['use_playwright'] = True
        normalized.append(record)

    return normalized


def load_vendor_definitions(path: Optional[str] = None) -> List[Dict[str, Any]]:
    config_path = vendor_config_path(path)
    if not os.path.exists(config_path):
        return normalize_vendor_definitions(default_vendor_definitions())

    try:
        with open(config_path, "r", encoding="utf-8") as file:
            parsed = json.load(file)
    except Exception as exc:
        raise RuntimeError(f"Failed reading vendors config: {config_path} ({exc})") from exc

    try:
        return normalize_vendor_definitions(parsed)
    except Exception as exc:
        raise RuntimeError(f"Invalid vendors config: {config_path} ({exc})") from exc


def save_vendor_definitions(vendors: Any, path: Optional[str] = None) -> List[Dict[str, Any]]:
    config_path = vendor_config_path(path)
    normalized = normalize_vendor_definitions(vendors)
    parent = os.path.dirname(config_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    payload = {"vendors": normalized}
    with open(config_path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    return normalized


def build_vendor_configs() -> List[SiteConfig]:
    vendor_definitions = load_vendor_definitions()
    configs: List[SiteConfig] = []
    for vendor in vendor_definitions:
        name = str(vendor["name"])
        start_urls = [str(item) for item in vendor.get("start_urls", [])]
        hosts = [str(item) for item in vendor.get("allowed_hosts", [])]
        use_pw = bool(vendor.get("use_playwright", False))
        max_pages = int(vendor.get("max_pages") or DEFAULT_MAX_PAGES)
        max_depth = int(vendor.get("max_depth") or DEFAULT_MAX_DEPTH)
        custom_sel = vendor.get("custom_selectors") or {}
        prod_kw = vendor.get("product_keywords")
        kind = "content" if str(vendor.get("kind") or "").strip().lower() == "content" else "catalog"
        scope = str(vendor.get("scope") or "").strip().lower()
        if scope not in {"single", "list", "section", "site"}:
            scope = "section"
        if kind == "content" and scope in {"single", "list"}:
            # Following links is what "one page" is asking not to do.
            max_depth = 0
        cfg = SiteConfig(
            name=name,
            start_urls=start_urls,
            allowed_hosts=hosts,
            use_playwright=use_pw,
            local_browser_enabled=bool(vendor.get('local_browser_enabled')),
            preferred_collection_method=vendor.get('preferred_collection_method', ''),
            auth_config=vendor.get('auth_config'),
            access_header=vendor.get('access_header'),
            max_pages=max_pages,
            max_depth=max_depth,
            custom_selectors=custom_sel if isinstance(custom_sel, dict) else {},
            kind=kind,
            scope=scope,
            include_url_patterns=[str(item) for item in (vendor.get("include_url_patterns") or [])],
            exclude_url_patterns=[str(item) for item in (vendor.get("exclude_url_patterns") or [])],
            min_words=int(vendor.get("min_words") or 25),
            crawl_content_types=vendor.get('crawl_content_types'),
        )
        delay = float(vendor.get("request_delay_sec") or 0)
        if delay > 0:
            cfg.delay_range_sec = (delay, delay * 1.5)
        cfg.polite_mode = bool(vendor.get("polite_mode"))
        cfg.request_delay_sec = delay
        cfg.max_requests_per_minute = int(vendor.get("max_requests_per_minute") or 0)
        cfg.respect_robots = bool(vendor.get("respect_robots"))
        if prod_kw and isinstance(prod_kw, list):
            cfg.product_keywords = prod_kw
        configs.append(cfg)
    return configs


def list_vendor_names(configs: List[SiteConfig]) -> List[str]:
    return [cfg.name for cfg in configs]


def select_configs(configs: List[SiteConfig], vendors_filter: Optional[str]) -> List[SiteConfig]:
    if not vendors_filter:
        return configs

    wanted: Set[str] = {part.strip().lower() for part in vendors_filter.split(",") if part.strip()}
    selected = [cfg for cfg in configs if cfg.name.lower() in wanted]
    if not selected:
        available = ", ".join(list_vendor_names(configs))
        raise RuntimeError(f"No matching vendors. requested={sorted(wanted)} available={available}")
    return selected
