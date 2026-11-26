import argparse
import logging
import os
import sys
import time
import uuid
from typing import Any, Dict, List, Optional

from .config import DEPRECATION_REMOVAL_DATE, SiteConfig, build_vendor_configs, list_vendor_names, select_configs
from .crawler import CrawlResult, crawl_site, safe_filename
from .dashboard import write_dashboard_html
from .glassix import build_client_from_env, export_vendor_products_txt, sync_vendor_products
from .storage import ensure_dir, load_jsonl, log_event, read_json, write_json


def _event(run_id: str, event: str, **fields: Any) -> None:
    log_event(run_id, event, **fields)


def _warn_deprecated(flag: str, replacement: Optional[str] = None) -> None:
    if replacement:
        logging.warning(
            "%s is deprecated and will be removed after %s. Use %s instead.",
            flag,
            DEPRECATION_REMOVAL_DATE,
            replacement,
        )
    else:
        logging.warning("%s is deprecated and will be removed after %s.", flag, DEPRECATION_REMOVAL_DATE)


def build_catalog_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Catalog crawler + Glassix sync")
    parser.add_argument("--mode", choices=["crawl", "sync", "crawl-sync"], default=os.environ.get("PIPELINE_MODE", "crawl"))
    parser.add_argument("--vendors", default=os.environ.get("CATALOG_VENDORS"), help="Comma-separated vendor names")
    parser.add_argument("--out", default=os.environ.get("CATALOG_OUT", "./out_catalogs"), help="Output root folder")
    parser.add_argument("--state-root", default=os.environ.get("GLASSIX_STATE_ROOT", "./state"), help="Sync state folder")
    parser.add_argument("--lang", default=os.environ.get("GLASSIX_LANG", "en-US"), help="Language code for Glassix snippets")
    parser.add_argument("--category-map", default=os.environ.get("GLASSIX_CATEGORY_MAP"), help="JSON map: {VendorName: GlassixCategory}")
    parser.add_argument("--max-pages", type=int, help="Override max pages per vendor")
    parser.add_argument("--max-depth", type=int, help="Override max depth per vendor")
    parser.add_argument(
        "--ignore-robots",
        dest="ignore_robots",
        action="store_true",
        default=True,
        help="Ignore robots.txt (default: enabled for authorized internal crawling)",
    )
    parser.add_argument(
        "--respect-robots",
        dest="ignore_robots",
        action="store_false",
        help="Respect robots.txt disallow rules",
    )
    parser.add_argument("--force-playwright", action="store_true", help="Force Playwright rendering for all selected vendors")
    parser.add_argument("--no-js-fallback", action="store_true", help="Disable JS shell detection + Playwright fallback")
    parser.add_argument("--control-dir", help="Run-control directory for pause/stop flags (default: <out>/_control)")
    parser.add_argument("--save-html-snapshots", action="store_true", help="Save raw HTML snapshots under <out>/<vendor>/html")
    parser.add_argument("--sync-to-glassix", dest="sync_to_glassix", action="store_true", default=True, help="Enable transfer to Glassix")
    parser.add_argument("--no-sync-to-glassix", dest="sync_to_glassix", action="store_false", help="Disable transfer to Glassix")
    parser.add_argument("--dashboard", dest="dashboard", action="store_true", default=True, help="Generate tracking dashboard HTML")
    parser.add_argument("--no-dashboard", dest="dashboard", action="store_false", help="Disable dashboard HTML generation")

    # Backward-compatible aliases
    parser.add_argument("--vendor", help="(deprecated) single vendor")
    parser.add_argument("--output", help="(deprecated) alias for --out")
    parser.add_argument("--list-vendors", action="store_true", help="(deprecated) print vendors and exit")
    parser.add_argument("--resume", action="store_true", help="(deprecated) resume crawl from checkpoint")
    return parser


def normalize_catalog_args(args: argparse.Namespace) -> argparse.Namespace:
    if args.vendor:
        _warn_deprecated("--vendor", "--vendors")
        if args.vendors:
            args.vendors = f"{args.vendors},{args.vendor}"
        else:
            args.vendors = args.vendor

    if args.output:
        _warn_deprecated("--output", "--out")
        args.out = args.output

    if args.list_vendors:
        _warn_deprecated("--list-vendors")

    if args.resume:
        _warn_deprecated("--resume")

    return args


def _load_category_map(path: Optional[str]) -> Dict[str, str]:
    if not path:
        return {}
    raw = read_json(path)
    return {str(key): str(value) for key, value in raw.items()}


def _apply_vendor_overrides(
    selected: List[SiteConfig],
    max_pages: Optional[int],
    max_depth: Optional[int],
    *,
    force_playwright: bool,
    no_js_fallback: bool,
) -> None:
    for cfg in selected:
        if max_pages is not None:
            cfg.max_pages = max_pages
        if max_depth is not None:
            cfg.max_depth = max_depth
        if force_playwright:
            cfg.use_playwright = True
        if no_js_fallback:
            cfg.js_fallback = False


def _sync_selected_vendors(
    *,
    selected: List[SiteConfig],
    out_root: str,
    state_root: str,
    lang: str,
    category_map: Dict[str, str],
    run_id: str,
) -> List[Dict[str, Any]]:
    ensure_dir(state_root)
    client = build_client_from_env()
    categories = client.list_categories()

    results: List[Dict[str, Any]] = []
    for cfg in selected:
        products_path = os.path.join(out_root, safe_filename(cfg.name), "products.jsonl")
        if not os.path.exists(products_path):
            payload = {
                "vendor": cfg.name,
                "category": category_map.get(cfg.name, cfg.name),
                "items": 0,
                "created": 0,
                "updated": 0,
                "skipped": 0,
                "failed": 1,
                "error": f"Missing products file: {products_path}",
            }
            results.append(payload)
            _event(run_id, "sync_skipped", **payload)
            continue

        state_path = os.path.join(state_root, f"{safe_filename(cfg.name)}_sync_state.json")
        category_name = category_map.get(cfg.name, cfg.name)

        try:
            result = sync_vendor_products(
                client=client,
                vendor_name=cfg.name,
                category_name_in_glassix=category_name,
                products_jsonl_path=products_path,
                state_path=state_path,
                lang=lang,
                categories=categories,
            )
            payload = result.to_dict()
            results.append(payload)
            _event(run_id, "sync_done", **payload)
        except Exception as exc:
            payload = {
                "vendor": cfg.name,
                "category": category_name,
                "items": 0,
                "created": 0,
                "updated": 0,
                "skipped": 0,
                "failed": 1,
                "error": str(exc),
            }
            results.append(payload)
            _event(run_id, "sync_error", **payload)
    return results


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 1 if value else 0


def _sync_failure_messages(results: List[Dict[str, Any]]) -> List[str]:
    messages: List[str] = []
    for item in results:
        if _to_int(item.get("failed", 0)) <= 0:
            continue
        vendor = str(item.get("vendor", "unknown"))
        reason = str(item.get("error", "sync failed")).strip() or "sync failed"
        messages.append(f"sync failed vendor={vendor} reason={reason}")
    return messages


def main_catalog(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger().setLevel(logging.INFO)
    parser = build_catalog_parser()
    args = normalize_catalog_args(parser.parse_args(argv))

    configs = build_vendor_configs()
    if args.list_vendors:
        for name in list_vendor_names(configs):
            print(name)
        return 0

    run_id = uuid.uuid4().hex[:12]
    started = time.time()

    ensure_dir(args.out)
    control_dir = args.control_dir or os.path.join(args.out, "_control")
    ensure_dir(control_dir)
    for flag_name in ("pause.flag", "stop.flag"):
        flag_path = os.path.join(control_dir, flag_name)
        if os.path.exists(flag_path):
            try:
                os.remove(flag_path)
            except OSError:
                pass
    category_map = _load_category_map(args.category_map)

    try:
        selected = select_configs(configs, args.vendors)
    except Exception as exc:
        logging.error("%s", exc)
        return 2

    _apply_vendor_overrides(
        selected,
        args.max_pages,
        args.max_depth,
        force_playwright=bool(args.force_playwright),
        no_js_fallback=bool(args.no_js_fallback),
    )

    crawl_results: List[Dict[str, Any]] = []
    sync_results: List[Dict[str, Any]] = []
    errors: List[str] = []

    if args.mode in ("crawl", "crawl-sync"):
        for cfg in selected:
            try:
                result: CrawlResult = crawl_site(
                    cfg=cfg,
                    out_root=args.out,
                    run_id=run_id,
                    resume=bool(args.resume),
                    ignore_robots=bool(args.ignore_robots),
                    control_dir=control_dir,
                    save_html_snapshots=bool(args.save_html_snapshots),
                )
                crawl_results.append(result.to_dict())
                products_path = os.path.join(args.out, safe_filename(cfg.name), "products.jsonl")
                if os.path.exists(products_path):
                    items = load_jsonl(products_path)
                    txt_output_path = os.path.join(os.path.dirname(products_path), "products_for_glassix.txt")
                    export_vendor_products_txt(cfg.name, items, args.lang, txt_output_path)
            except Exception as exc:
                message = f"crawl failed vendor={cfg.name} reason={exc}"
                errors.append(message)
                logging.error(message)

    if args.mode in ("sync", "crawl-sync"):
        if args.sync_to_glassix:
            try:
                sync_results = _sync_selected_vendors(
                    selected=selected,
                    out_root=args.out,
                    state_root=args.state_root,
                    lang=args.lang,
                    category_map=category_map,
                    run_id=run_id,
                )
            except Exception as exc:
                message = f"sync pipeline failed reason={exc}"
                errors.append(message)
                logging.error(message)
        else:
            _event(run_id, "sync_disabled", reason="flag_no_sync_to_glassix")

    for message in _sync_failure_messages(sync_results):
        errors.append(message)
        logging.error(message)

    # A site that stopped the crawl by rate limiting it leaves a partial result. Reporting
    # it as an error keeps the previous catalog active instead of publishing half a site.
    for crawl in crawl_results:
        if crawl.get("finish_reason") == "rate_limited":
            message = f"crawl rate limited vendor={crawl.get('vendor')}: stopped to respect the site; resume later or enable polite mode"
            errors.append(message)
            logging.error(message)

    finished = time.time()
    summary = {
        "run_id": run_id,
        "mode": args.mode,
        "sync_to_glassix": bool(args.sync_to_glassix),
        "ignore_robots": bool(args.ignore_robots),
        "force_playwright": bool(args.force_playwright),
        "js_fallback": not bool(args.no_js_fallback),
        "save_html_snapshots": bool(args.save_html_snapshots),
        "control_dir": control_dir,
        "vendors": [cfg.name for cfg in selected],
        "started_at_epoch": int(started),
        "finished_at_epoch": int(finished),
        "duration_sec": round(finished - started, 3),
        "crawl_results": crawl_results,
        "sync_results": sync_results,
        "errors": errors,
    }

    summary_path = os.path.join(args.out, "run_summary.json")
    write_json(summary_path, summary)
    write_json(os.path.join(args.out, f"run_summary_{run_id}.json"), summary)
    if args.dashboard:
        dashboard_path = write_dashboard_html(args.out, summary)
        _event(run_id, "dashboard_written", path=dashboard_path)
    _event(run_id, "run_summary_written", path=summary_path, errors=len(errors))

    return 1 if errors else 0


def build_glassix_legacy_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Legacy Glassix sync wrapper")
    parser.add_argument("--vendor", required=True, help="Vendor name")
    parser.add_argument("--category", required=True, help="Glassix category")
    parser.add_argument("--input", required=True, help="Path to products JSONL")
    parser.add_argument("--state", required=True, help="Path to state JSON")
    parser.add_argument("--lang", default=os.environ.get("GLASSIX_LANG", "en-US"), help="Language code")
    return parser


def main_glassix_legacy(argv: Optional[List[str]] = None) -> int:
    args = build_glassix_legacy_parser().parse_args(argv)
    client = build_client_from_env()
    try:
        categories = client.list_categories()
        result = sync_vendor_products(
            client=client,
            vendor_name=args.vendor,
            category_name_in_glassix=args.category,
            products_jsonl_path=args.input,
            state_path=args.state,
            lang=args.lang,
            categories=categories,
        )
    except Exception as exc:
        logging.error("legacy sync failed: %s", exc)
        return 1

    return 1 if result.failed else 0


def main() -> int:
    return main_catalog(sys.argv[1:])
