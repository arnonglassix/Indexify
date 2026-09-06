"""Immutable crawl versions with one atomic active pointer per company."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any, Dict, Iterable, Optional
import uuid


def atomic_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _company_id(company_id: str) -> str:
    cid = str(company_id or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}", cid):
        raise ValueError("Invalid company_id")
    return cid


def active_manifest(out_root: str | Path, company_id: str) -> Dict[str, Any]:
    path = Path(out_root) / "_active" / f"{_company_id(company_id)}.json"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Invalid active catalog manifest")
    return data


def active_company_dir(out_root: str | Path, company_id: str) -> Path:
    root = Path(out_root).resolve()
    cid = _company_id(company_id)
    manifest = active_manifest(root, cid)
    if not manifest:
        return root / "companies" / cid
    candidate = (root / str(manifest.get("path") or "")).resolve()
    if not candidate.is_relative_to(root / "_runs") or candidate.name != cid or not candidate.is_dir():
        raise ValueError("Active catalog version is missing or invalid")
    return candidate


def catalog_files(out_root: str | Path, company_id: Optional[str] = None) -> Iterable[Path]:
    """Only published versions and legacy catalogs are eligible for search."""
    root = Path(out_root)
    if company_id:
        yield from active_company_dir(root, company_id).glob("*/products.jsonl")
        return
    companies = {p.name for p in (root / "companies").glob("*") if p.is_dir()}
    companies.update(p.stem for p in (root / "_active").glob("*.json"))
    for cid in sorted(companies):
        yield from catalog_files(root, cid)
    for path in root.glob("*/products.jsonl"):
        if not path.parent.name.startswith("_"):
            yield path


def prepare_run(out_root: str | Path, company_id: str, vendors: Iterable[str], *, seed_root: Optional[str] = None) -> Path:
    root = Path(out_root).resolve()
    cid = _company_id(company_id)
    run_root = root / "_runs" / uuid.uuid4().hex
    destination = run_root / "companies" / cid
    source = active_company_dir(seed_root or root, cid)
    selected = {str(name).lower() for name in vendors}
    destination.mkdir(parents=True)
    # Preserve untouched indexes when a live run refreshes only selected vendors.
    if source.exists():
        for vendor in source.iterdir():
            if vendor.is_dir() and not vendor.name.startswith("_") and vendor.name.lower() not in selected:
                shutil.copytree(vendor, destination / vendor.name)
    return run_root


def publish_run(out_root: str | Path, company_id: str, run_root: str | Path, *, products: int) -> Dict[str, Any]:
    root = Path(out_root).resolve()
    cid = _company_id(company_id)
    version_root = Path(run_root).resolve()
    if not version_root.is_relative_to(root / "_runs"):
        raise ValueError("Catalog version must be inside the run directory")
    directory = version_root / "companies" / cid
    if products <= 0 or not list(directory.glob("*/products.jsonl")):
        raise ValueError("Cannot publish an empty catalog")
    previous = active_manifest(root, cid)
    manifest = {
        "version": version_root.name,
        "path": directory.relative_to(root).as_posix(),
        "published_at": int(time.time()),
        "products": products,
        "previous_version": previous.get("version"),
        "previous_path": previous.get("path") or f"companies/{cid}",
    }
    atomic_json(root / "_active" / f"{cid}.json", manifest)
    return manifest
