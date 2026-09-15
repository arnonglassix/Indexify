"""A crawl that comes back much weaker than the published catalog is held, not published.

When a site changes its layout the crawler still exits cleanly, but it collects far
less: fewer products or pages, or products that lost their part numbers. Publishing
that would quietly replace a good catalog with a broken one. So the run is kept aside
and the portal asks a person to publish it anyway, discard it, or crawl again.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..core.config import settings
from .catalog_storage import _company_id, atomic_json

logger = logging.getLogger("holycow.crawl_drift")

DEFAULT_DROP_PCT = 30.0
# Below these sizes a swing is noise, not a site that changed.
MIN_PRODUCTS = 20
MIN_PAGES = 5
# Part-number coverage falling this many points means the product layout changed.
COVERAGE_DROP_POINTS = 25.0


def drop_threshold(features: Dict[str, Any]) -> float:
    """The company's alert threshold in percent; 0 turns the check off."""
    try:
        value = float((features or {}).get("drift_alert_pct", DEFAULT_DROP_PCT))
    except (TypeError, ValueError):
        value = DEFAULT_DROP_PCT
    return max(0.0, min(value, 100.0))


def _drop_pct(before: float, after: float) -> float:
    return round((before - after) * 100.0 / before, 1) if before > 0 else 0.0


def compare(previous: Dict[str, Any], current: Dict[str, Any], *, threshold_pct: float) -> List[Dict[str, Any]]:
    """What fell sharply per source, between the published measurement and this run's.

    Word counts are deliberately not compared: stripping repeated menu text lowers
    them on purpose, and that must not read as a broken site."""
    if threshold_pct <= 0:
        return []
    before = {
        str(item.get("vendor") or "").lower(): item
        for item in previous.get("indexes") or []
        if not item.get("never_crawled")
    }
    findings: List[Dict[str, Any]] = []
    for item in current.get("indexes") or []:
        name = str(item.get("vendor") or "")
        old = before.get(name.lower())
        if not old or item.get("never_crawled"):
            continue
        if item.get("kind") == "content" or old.get("kind") == "content":
            was, now = int(old.get("pages_total") or 0), int(item.get("pages_total") or 0)
            if was >= MIN_PAGES and _drop_pct(was, now) >= threshold_pct:
                findings.append({"vendor": name, "metric": "pages", "before": was, "after": now, "drop_pct": _drop_pct(was, now)})
            continue
        was, now = int(old.get("unique_products") or 0), int(item.get("unique_products") or 0)
        if was < MIN_PRODUCTS:
            continue
        if _drop_pct(was, now) >= threshold_pct:
            findings.append({"vendor": name, "metric": "products", "before": was, "after": now, "drop_pct": _drop_pct(was, now)})
        coverage_before = float(old.get("catalog_coverage_pct") or 0)
        coverage_after = float(item.get("catalog_coverage_pct") or 0)
        if now > 0 and coverage_before - coverage_after >= COVERAGE_DROP_POINTS:
            findings.append({"vendor": name, "metric": "coverage", "before": round(coverage_before, 1),
                             "after": round(coverage_after, 1), "drop_pct": round(coverage_before - coverage_after, 1)})
    return findings


def _hold_path(company_id: str) -> Path:
    return Path(settings.STATE_ROOT) / "publish_holds" / f"{_company_id(company_id)}.json"


def get_hold(company_id: str) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(_hold_path(company_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def public_hold(company_id: str) -> Optional[Dict[str, Any]]:
    """The hold as the portal sees it: no server paths."""
    hold = get_hold(company_id)
    if not hold:
        return None
    return {key: value for key, value in hold.items() if key != "run_root"}


def _remove_run(run_root: str) -> None:
    """Deletes a held run that will never be published. Only ever inside _runs, and
    never the version that is active for search."""
    if not run_root:
        return
    root = Path(settings.OUT_ROOT).resolve()
    candidate = Path(run_root).resolve()
    if not candidate.is_relative_to(root / "_runs") or candidate == root / "_runs":
        return
    for manifest in (root / "_active").glob("*.json"):
        try:
            if str(json.loads(manifest.read_text(encoding="utf-8")).get("version")) == candidate.name:
                return
        except (OSError, ValueError):
            continue
    shutil.rmtree(candidate, ignore_errors=True)


def save_hold(company_id: str, *, job_id: Optional[str], run_root: str, findings: List[Dict[str, Any]],
              threshold_pct: float) -> Dict[str, Any]:
    """Records the held run. A newer hold replaces an older one, whose run is removed."""
    previous = get_hold(company_id)
    hold = {
        "company_id": _company_id(company_id),
        "job_id": job_id,
        "run_root": str(run_root),
        "version": Path(str(run_root)).name,
        "findings": findings,
        "threshold_pct": threshold_pct,
        "held_at": int(time.time()),
    }
    atomic_json(_hold_path(company_id), hold)
    if previous and previous.get("run_root") and previous.get("run_root") != hold["run_root"]:
        _remove_run(str(previous["run_root"]))
    return hold


def clear_hold(company_id: str, *, remove_run: bool) -> Optional[Dict[str, Any]]:
    hold = get_hold(company_id)
    _hold_path(company_id).unlink(missing_ok=True)
    if hold and remove_run:
        _remove_run(str(hold.get("run_root") or ""))
    return hold
