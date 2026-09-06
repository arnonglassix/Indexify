import json
import os
import re
from typing import Any, Dict, List

import jinja2

from .config import build_vendor_configs, list_vendor_names
from .storage import load_jsonl, read_json

_TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")
_JINJA_ENV = jinja2.Environment(
    loader=jinja2.FileSystemLoader(_TEMPLATE_DIR),
    autoescape=True,
    keep_trailing_newline=True,
)


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except Exception:
        return 0


def _safe_filename(name: str) -> str:
    return re.sub(r"[^\w\-.]+", "_", name, flags=re.UNICODE)[:200]


def _extract_failed_vendors(errors: List[str]) -> List[str]:
    names: List[str] = []
    seen = set()
    pattern = re.compile(r"vendor=([^ ]+)")
    for message in errors:
        match = pattern.search(str(message))
        if not match:
            continue
        vendor = match.group(1).strip()
        if vendor and vendor not in seen:
            seen.add(vendor)
            names.append(vendor)
    return names


def _percent(part: int, total: int) -> int:
    if total <= 0:
        return 0
    value = int(round((part / total) * 100))
    return max(0, min(100, value))


def _json_for_html_script(value: Any) -> str:
    """Serialize JSON safely for embedding inside <script type="application/json">."""
    text = json.dumps(value, ensure_ascii=False)
    return (
        text.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def load_summary_history(out_root: str, max_items: int = 30) -> List[Dict[str, Any]]:
    if not os.path.isdir(out_root):
        return []

    candidates: List[tuple[float, str]] = []
    try:
        with os.scandir(out_root) as entries:
            for entry in entries:
                if not entry.is_file():
                    continue
                file_name = entry.name
                if not file_name.startswith("run_summary_") or not file_name.endswith(".json"):
                    continue
                try:
                    candidates.append((entry.stat().st_mtime, entry.path))
                except OSError:
                    continue
    except OSError:
        return []

    candidates.sort(key=lambda item: item[0], reverse=True)
    history: List[Dict[str, Any]] = []
    for _, path in candidates[:max_items]:
        try:
            history.append(read_json(path))
        except Exception:
            continue
    return history


def load_products_for_dashboard(out_root: str, summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    vendors = [str(v) for v in (summary.get("vendors", []) or []) if str(v).strip()]
    if not vendors:
        vendors = [str(item.get("vendor", "")).strip() for item in (summary.get("crawl_results", []) or []) if str(item.get("vendor", "")).strip()]

    products: List[Dict[str, Any]] = []
    for vendor in vendors:
        path = os.path.join(out_root, _safe_filename(vendor), "products.jsonl")
        if not os.path.exists(path):
            continue
        try:
            rows = load_jsonl(path)
        except Exception:
            continue
        for row in rows:
            products.append({"vendor": vendor, "data": row})
    return products


def load_available_vendors() -> List[str]:
    try:
        return list_vendor_names(build_vendor_configs())
    except Exception:
        return []


def _aggregate(summary: Dict[str, Any]) -> Dict[str, Any]:
    crawl = summary.get("crawl_results", []) or []
    sync = summary.get("sync_results", []) or []
    errors = summary.get("errors", []) or []
    vendors = [str(v) for v in (summary.get("vendors", []) or []) if str(v).strip()]
    vendors_total = len(vendors)

    completed_vendors = {str(item.get("vendor", "")).strip() for item in crawl if str(item.get("vendor", "")).strip()}
    failed_vendors = set(_extract_failed_vendors([str(item) for item in errors]))
    processed_vendors = completed_vendors | failed_vendors

    return {
        "vendors_count": len(summary.get("vendors", []) or []),
        "vendors_total": vendors_total,
        "vendors_completed": len(completed_vendors),
        "vendors_failed": len(failed_vendors),
        "vendors_processed": len(processed_vendors),
        "progress_pct": _percent(len(processed_vendors), vendors_total),
        "success_pct": _percent(len(completed_vendors), vendors_total),
        "failure_pct": _percent(len(failed_vendors), vendors_total),
        "pages_crawled": sum(_safe_int(item.get("pages_crawled")) for item in crawl),
        "products_total": sum(_safe_int(item.get("products_total")) for item in crawl),
        "downloads_total": sum(_safe_int(item.get("downloads")) for item in crawl),
        "sync_created": sum(_safe_int(item.get("created")) for item in sync),
        "sync_updated": sum(_safe_int(item.get("updated")) for item in sync),
        "sync_skipped": sum(_safe_int(item.get("skipped")) for item in sync),
        "sync_failed": sum(_safe_int(item.get("failed")) for item in sync),
        "errors_count": len(errors),
    }


def render_dashboard_html(
    summary: Dict[str, Any],
    history: List[Dict[str, Any]],
    products: List[Dict[str, Any]] | None = None,
    available_vendors: List[str] | None = None,
) -> str:
    """Render the pipeline dashboard as a standalone HTML page.

    Uses the Jinja2 template at ``pipeline/templates/dashboard.html.j2``.
    """
    metrics = _aggregate(summary)
    status = "FAILED" if metrics["errors_count"] > 0 else "OK"
    status_class = "status-bad" if status == "FAILED" else "status-good"
    if products is None:
        products = []
    if available_vendors is None:
        available_vendors = []

    template = _JINJA_ENV.get_template("dashboard.html.j2")
    return template.render(
        summary_json=_json_for_html_script(summary),
        history_json=_json_for_html_script(history),
        metrics_json=_json_for_html_script(metrics),
        products_json=_json_for_html_script(products),
        available_vendors_json=_json_for_html_script(available_vendors),
        status=status,
        status_class=status_class,
    )


def write_dashboard_html(out_root: str, summary: Dict[str, Any]) -> str:
    history = load_summary_history(out_root)
    products = load_products_for_dashboard(out_root, summary)
    available_vendors = load_available_vendors()
    html = render_dashboard_html(summary, history, products, available_vendors)
    path = os.path.join(out_root, "dashboard.html")
    with open(path, "w", encoding="utf-8") as file:
        file.write(html)
    return path
