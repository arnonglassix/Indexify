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
from contextlib import contextmanager
from functools import wraps
import threading


_condition = threading.Condition()
_readers = 0
_writing = False
_writers_waiting = 0


@contextmanager
def catalog_write():
    global _writing, _writers_waiting
    with _condition:
        _writers_waiting += 1
        try:
            while _writing or _readers:
                _condition.wait()
            _writing = True
        finally:
            _writers_waiting -= 1
    try:
        yield
    finally:
        with _condition:
            _writing = False
            _condition.notify_all()


def catalog_reader(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        global _readers
        with _condition:
            while _writing or _writers_waiting:
                _condition.wait()
            _readers += 1
        try:
            return function(*args, **kwargs)
        finally:
            with _condition:
                _readers -= 1
                _condition.notify_all()
    return guarded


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
    pending = publication_journal(out_root, company_id)
    if pending:
        return dict(pending.get("previous") or {})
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


def catalog_files(out_root: str | Path, company_id: Optional[str] = None, *, overrides: Optional[Dict[str, Path]] = None) -> Iterable[Path]:
    """Only published versions and legacy catalogs are eligible for search."""
    root = Path(out_root)
    if company_id:
        directory = (overrides or {}).get(company_id) or active_company_dir(root, company_id)
        yield from directory.glob("*/products.jsonl")
        return
    companies = {p.name for p in (root / "companies").glob("*") if p.is_dir()}
    companies.update(p.stem for p in (root / "_active").glob("*.json"))
    companies.update((overrides or {}).keys())
    for cid in sorted(companies):
        yield from catalog_files(root, cid, overrides=overrides)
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
            if not vendor.is_dir() or vendor.name.startswith("_"):
                continue
            if vendor.name.lower() not in selected:
                shutil.copytree(vendor, destination / vendor.name)
            elif (vendor / "_page_cache").is_dir():
                shutil.copytree(vendor / "_page_cache", destination / vendor.name / "_page_cache")
    return run_root


def publish_run(out_root: str | Path, company_id: str, run_root: str | Path, *, products: int) -> Dict[str, Any]:
    root = Path(out_root).resolve()
    cid = _company_id(company_id)
    version_root = Path(run_root).resolve()
    if not version_root.is_relative_to(root / "_runs"):
        raise ValueError("Catalog version must be inside the run directory")
    directory = version_root / "companies" / cid
    # A run is empty only when it produced neither products nor pages. A content
    # source never writes products.jsonl, so counting products alone would refuse to
    # publish a perfectly good crawl of a knowledge base.
    has_products = products > 0 and bool(list(directory.glob("*/products.jsonl")))
    has_pages = any(path.stat().st_size > 0 for path in directory.glob("*/pages.jsonl"))
    if not has_products and not has_pages:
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


def publication_pending(out_root: str | Path, company_id: Optional[str] = None) -> bool:
    folder = Path(out_root) / "_publishing"
    if company_id:
        return (folder / f"{_company_id(company_id)}.json").exists()
    return any(folder.glob("*.json"))


def publication_journal(out_root: str | Path, company_id: str) -> Dict[str, Any]:
    path = Path(out_root) / "_publishing" / f"{_company_id(company_id)}.json"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def begin_publication(out_root: str | Path, company_id: str, run_root: str | Path) -> Dict[str, Any]:
    root = Path(out_root).resolve()
    cid = _company_id(company_id)
    candidate = Path(run_root).resolve()
    if not candidate.is_relative_to(root / "_runs") or not (candidate / "companies" / cid).is_dir():
        raise ValueError("Invalid staged catalog root")
    if publication_pending(root, cid):
        raise RuntimeError("A previous catalog publication needs recovery")
    journal = {"company_id": cid, "version": candidate.name,
               "run_root": str(candidate), "previous": active_manifest(root, cid),
               "started_at": int(time.time())}
    atomic_json(root / "_publishing" / f"{cid}.json", journal)
    return journal


def finish_publication(out_root: str | Path, company_id: str) -> None:
    (Path(out_root) / "_publishing" / f"{_company_id(company_id)}.json").unlink(missing_ok=True)


def abort_publication(out_root: str | Path, company_id: str) -> None:
    root = Path(out_root)
    cid = _company_id(company_id)
    journal = publication_journal(root, cid)
    if not journal:
        return
    manifest_file = root / "_active" / f"{cid}.json"
    if journal.get("previous"):
        atomic_json(manifest_file, journal["previous"])
    else:
        manifest_file.unlink(missing_ok=True)
    finish_publication(root, cid)
