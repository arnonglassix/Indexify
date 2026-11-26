"""Company crawl automation: due-schedule polling, FIFO queue, activity log."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Set

from ..core.config import settings

_TAIL_CHUNK = 64 * 1024


def _tail_lines(path: str, count: int) -> List[str]:
    """The last `count` lines of a file, read backwards from its end in chunks, so the
    cost follows the lines wanted rather than the length of the whole history."""
    if count <= 0:
        return []
    with open(path, "rb") as handle:
        end = handle.seek(0, os.SEEK_END)
        data, position = b"", end
        while position > 0 and data.count(b"\n") <= count:
            step = min(_TAIL_CHUNK, position)
            position -= step
            handle.seek(position)
            data = handle.read(step) + data
    lines = data.decode("utf-8", errors="replace").splitlines()
    if position > 0:
        lines = lines[1:]  # the first line read may start mid-line
    return lines[-count:]
from .catalog_storage import active_manifest, atomic_json, publication_pending, _company_id

logger = logging.getLogger("holycow.automation_service")


class AutomationService:
    def __init__(self, tick_interval: float = 30.0) -> None:
        self.tick_interval = tick_interval
        self._lock = threading.Lock()
        self._dispatch_lock = threading.RLock()
        self._queue: List[str] = []
        self._running_company: Optional[str] = None
        self._running_job_id: Optional[str] = None
        self._running_phase: Optional[str] = None
        self._running_output_root: Optional[str] = None
        self._running_pid: Optional[int] = None
        self._cancelled_jobs: Set[str] = set()
        self._pending_jobs: Dict[str, Dict[str, Any]] = {}
        self._interrupted: Dict[str, Dict[str, Any]] = {}
        self._loaded_state_path: Optional[str] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._healed_jobs: Set[str] = set()
        self._watchdog_pending_retry: Set[str] = set()
        self._watchdog_retried: Set[str] = set()
        self._retry_after: Dict[str, int] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._load_state()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="holycow-automation", daemon=True)
        self._thread.start()
        logger.info("Automation worker started (tick=%ss)", self.tick_interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            if not self._thread.is_alive():
                self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:
                logger.warning("Automation tick failed: %s", exc)
            self._stop.wait(self.tick_interval)

    def _jobs_file(self, company_id: str) -> str:
        os.makedirs(str(settings.COMPANY_JOBS_DIR), exist_ok=True)
        return os.path.join(str(settings.COMPANY_JOBS_DIR), f"{company_id}.jsonl")

    def _state_path(self) -> Path:
        return Path(settings.COMPANY_JOBS_DIR) / "_automation_state.json"

    def _persist_state(self) -> None:
        state = {
            "version": 1,
            "pending": [{"company_id": cid, **self._pending_jobs.get(cid, {})} for cid in self._queue],
            "running": {"company_id": self._running_company, "job_id": self._running_job_id,
                        "phase": self._running_phase, "output_root": self._running_output_root,
                        "pid": self._running_pid} if self._running_company else None,
            "interrupted": self._interrupted,
            "retry_after": self._retry_after,
            "watchdog_retried": sorted(self._watchdog_retried),
            "watchdog_pending_retry": sorted(self._watchdog_pending_retry),
            "cancelled_jobs": sorted(self._cancelled_jobs),
        }
        # Every queue or phase change passes through here, but so does _load_state,
        # re-saving what it just read on every scheduler tick. Only a real change is
        # written, and only a real change discards the cached company status; before,
        # each tick threw it away and every status poll rebuilt it from disk.
        path = self._state_path()
        if state == self.__dict__.get("_persisted_state") and os.path.exists(path):
            return
        self.invalidate_status()
        atomic_json(path, state)
        self.__dict__["_persisted_state"] = json.loads(json.dumps(state))

    def _load_state(self) -> None:
        path = self._state_path()
        if self._loaded_state_path == str(path):
            return
        self._loaded_state_path = str(path)
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._interrupted = dict(data.get("interrupted") or {})
            for interrupted_cid, interrupted in list(self._interrupted.items()):
                published_at = int(active_manifest(settings.OUT_ROOT, interrupted_cid).get("published_at") or 0)
                if published_at > int(interrupted.get("interrupted_at") or 0) > 0:
                    self._interrupted.pop(interrupted_cid, None)
            for job in data.get("pending") or []:
                cid = str(job.get("company_id") or "")
                if cid and cid not in self._queue:
                    self._queue.append(cid)
                    self._pending_jobs[cid] = job
            running = data.get("running") or {}
            cid = str(running.get("company_id") or "")
            if cid:
                manifest = active_manifest(settings.OUT_ROOT, cid)
                completed = (running.get("phase") == "publishing" and running.get("output_root")
                             and manifest.get("version") == Path(running["output_root"]).name)
                if completed:
                    from .company_service import company_service
                    company_service.save_company_crawl_schedule(cid, {
                        "last_run_status": "mcp_ready", "mcp_ready_at": manifest["published_at"],
                        "last_ingest_at": manifest["published_at"],
                    })
                    self._interrupted.pop(cid, None)
                    self.append_job(cid, {"event": "ready", "job_id": running.get("job_id"), "reason": "recovered_completed"})
                else:
                    self._interrupted[cid] = {**running, "phase": "interrupted", "interrupted_at": int(time.time()),
                                              "error": "Worker restarted before this job completed; resume explicitly"}
                    self.append_job(cid, {"event": "interrupted", "job_id": running.get("job_id"),
                                          "error": self._interrupted[cid]["error"]})
            self._retry_after = dict(data.get("retry_after") or {})
            self._watchdog_retried = set(data.get("watchdog_retried") or [])
            self._watchdog_pending_retry = set(data.get("watchdog_pending_retry") or [])
            self._cancelled_jobs = set(data.get("cancelled_jobs") or [])
            self._persist_state()
        except (ValueError, OSError, TypeError) as exc:
            # A damaged queue must be visible, never silently replaced with an empty one.
            self._loaded_state_path = None
            raise RuntimeError(f"Could not recover automation queue: {exc}") from exc

    @staticmethod
    def _pid_alive(pid: Optional[int]) -> bool:
        if not pid:
            return False
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.windll.kernel32
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            try:
                code = wintypes.DWORD()
                return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
            finally:
                kernel.CloseHandle(handle)
        try:
            os.kill(int(pid), 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def append_job(self, company_id: str, event: Dict[str, Any]) -> None:
        cid = str(company_id or "").strip().lower()
        if not cid:
            return
        line = json.dumps({**event, "company_id": cid, "ts": int(time.time())}, ensure_ascii=False)
        with self._lock:
            path = self._jobs_file(cid)
            # Advisory history: recovery reads the crawl's own state, not this log, so
            # the event is not forced to disk.
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        self.invalidate_status()

    def recent_jobs(self, company_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        cid = str(company_id or "").strip().lower()
        path = self._jobs_file(cid)
        if not os.path.exists(path):
            return []
        try:
            lines = _tail_lines(path, limit)
            rows = []
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
            return list(reversed(rows))
        except Exception:
            return []

    def queue_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "running_company_id": self._running_company,
                "running_job_id": self._running_job_id,
                "running_phase": self._running_phase,
                "pending": list(self._queue),
                "pending_count": len(self._queue),
                "interrupted": dict(self._interrupted),
            }

    def _recovered_process_alive(self) -> bool:
        from .crawler_process import process_owner

        owner = process_owner(settings.STATE_ROOT)
        return self._pid_alive(owner.get("pid")) or any(self._pid_alive(job.get("pid")) for job in self._interrupted.values())

    def _set_phase(self, phase: str) -> None:
        with self._lock:
            self._running_phase = phase
            self._persist_state()

    def start_live(self, request: Any) -> Dict[str, Any]:
        from .crawler_service import crawler_service

        with self._dispatch_lock:
            self._load_state()
            if self._running_company or self._recovered_process_alive():
                raise RuntimeError("A crawl or recovered crawler is still active")
            cid = _company_id(request.company_id)
            if publication_pending(settings.OUT_ROOT, cid):
                raise RuntimeError("Catalog publication needs recovery before another crawl")
            result = crawler_service.start_crawl(request)
            return {**result, **self.adopt_running_crawl(cid, reason="live")}

    def cancel(self, company_id: str) -> Dict[str, Any]:
        from .crawler_service import crawler_service
        from .company_service import company_service

        cid = _company_id(company_id)
        with self._dispatch_lock:
            self._load_state()
            status = "idle"
            if self._running_company == cid:
                self._cancelled_jobs.add(str(self._running_job_id))
                crawler_service.stop_crawl(company_id=cid)
                status = "stopping"
            elif cid in self._queue:
                self._queue.remove(cid)
                self._pending_jobs.pop(cid, None)
                status = "cancelled"
            elif cid in self._interrupted:
                if self._pid_alive(self._interrupted[cid].get("pid")):
                    raise RuntimeError("Recovered crawler still runs; wait for its exit before cancellation")
                self._interrupted.pop(cid, None)
                status = "cancelled"
                from .index_service import index_service
                active_names = [row['name'] for row in index_service.get_indexes(cid)
                                if row.get('last_run_status') in {'triggered_running', 'running'}]
                if active_names:
                    index_service.mark_run(cid, status='cancelled', names=active_names)
            self._retry_after.pop(cid, None)
            self._persist_state()
            if status != "idle":
                company_service.save_company_crawl_schedule(cid, {"last_run_status": status})
                self.append_job(cid, {"event": status})
            # Manual cancellation must finish even when the scheduler is disabled.
            # The cancelled-job fence prevents ingestion/healing of partial output.
            if status == "stopping" and not crawler_service.is_running():
                self._finish_running_if_idle()
                status = "cancelled"
            return {"ok": True, "company_id": cid, "status": status}

    def enqueue(self, company_id: str, *, reason: str = "manual", company_svc: Any = None) -> Dict[str, Any]:
        with self._dispatch_lock:
            self._load_state()
            return self._enqueue(company_id, reason=reason, company_svc=company_svc)

    def _enqueue(self, company_id: str, *, reason: str = "manual", company_svc: Any = None) -> Dict[str, Any]:
        from .company_service import company_service as default_cs
        from .crawler_service import crawler_service

        cs = company_svc or default_cs
        cid = _company_id(company_id)

        now = int(time.time())
        interrupted = self._interrupted.get(cid)
        if interrupted and reason not in {"manual", "live", "company_trigger"}:
            return {"ok": False, "company_id": cid, "status": "interrupted", "error": interrupted.get("error")}
        if interrupted and self._pid_alive(interrupted.get("pid")):
            raise RuntimeError("Previous crawler process is still alive; wait for it to exit before restarting")
        self._interrupted.pop(cid, None)
        if reason != "watchdog_retry":
            self._watchdog_retried.discard(cid)
        job_id = (self._pending_jobs.get(cid) or {}).get("job_id") or f"crawl_{cid}_{uuid.uuid4().hex}"
        sched = cs.get_company_crawl_schedule(cid)

        with self._lock:
            already_running = self._running_company == cid
            already_queued = cid in self._queue

        if already_running:
            return {
                "ok": True,
                "company_id": cid,
                "job_id": self._running_job_id or job_id,
                "triggered_at": now,
                "mode": sched.get("mode", "crawl-sync"),
                "status": "running",
                "message": f"סחיבה עבור {cid} כבר רצה",
            }

        if crawler_service.is_running() or already_queued or self._recovered_process_alive() or publication_pending(settings.OUT_ROOT, cid) or (self._running_company and self._running_company != cid):
            if not already_queued:
                with self._lock:
                    if cid not in self._queue:
                        self._queue.append(cid)
                        self._pending_jobs[cid] = {"job_id": job_id, "reason": reason}
                        self._persist_state()
                cs.save_company_crawl_schedule(cid, {"last_run_status": "queued", "last_run_at": now})
                self.append_job(cid, {"event": "queued", "job_id": job_id, "reason": reason})
            return {
                "ok": True,
                "company_id": cid,
                "job_id": job_id,
                "triggered_at": now,
                "mode": sched.get("mode", "crawl-sync"),
                "status": "queued",
                "message": f"סחיבה עבור {cid} נכנסה לתור (Job {job_id})",
            }

        with self._lock:
            self._queue.append(cid)
            self._pending_jobs[cid] = {"job_id": job_id, "reason": reason}
            self._persist_state()
        started = self._start_company(cid, job_id=job_id, reason=reason, company_svc=cs)
        return started

    def _start_company(self, cid: str, *, job_id: str, reason: str, company_svc: Any = None) -> Dict[str, Any]:
        from ..schemas.crawler import CrawlerRunRequest
        from .company_service import company_service as default_cs
        from .crawler_service import crawler_service
        from .index_service import index_service

        cs = company_svc or default_cs
        now = int(time.time())
        sched = cs.get_company_crawl_schedule(cid)
        vendors = index_service.enabled_names(cid)
        if not vendors:
            company = cs.get_company(cid) or {}
            vendors = company.get("vendors") or []

        if not vendors:
            # Nothing to crawl yet: accept the trigger without launching or looping.
            # Drop it from the auto-dispatch queue so the worker does not retry forever.
            with self._lock:
                self._queue = [item for item in self._queue if item != cid]
                self._pending_jobs.pop(cid, None)
                self._persist_state()
            cs.save_company_crawl_schedule(cid, {"last_run_status": "queued", "last_run_at": now})
            self.append_job(cid, {"event": "blocked", "job_id": job_id, "reason": "no_enabled_indexes"})
            return {
                "ok": True,
                "company_id": cid,
                "job_id": job_id,
                "triggered_at": now,
                "mode": sched.get("mode", "crawl-sync"),
                "status": "queued",
                "message": f"סחיבה עבור {cid} ממתינה: אין אינדקסים פעילים",
            }

        with self._lock:
            self._running_company = cid
            self._running_job_id = job_id
            self._running_phase = "starting"
            self._running_output_root = None
            self._running_pid = None
            self._queue = [item for item in self._queue if item != cid]
            self._persist_state()

        cs.save_company_crawl_schedule(cid, {
            "last_run_at": now,
            "last_run_status": "triggered_running",
            "updated_at": now,
        })
        index_service.mark_run(cid, status="triggered_running", names=vendors)

        try:
            started = crawler_service.start_crawl(
                CrawlerRunRequest(
                    mode=sched.get("mode", "crawl-sync"),
                    company_id=cid,
                    vendors=vendors,
                    max_pages=sched.get("max_pages", 1200),
                    max_depth=sched.get("max_depth", 4),
                    force_playwright=sched.get("force_playwright", False),
                    sync_to_glassix=False,
                    save_html_snapshots=True,
                )
            )
        except Exception as exc:
            logger.warning("Could not start crawl for %s: %s", cid, exc)
            cs.save_company_crawl_schedule(cid, {"last_run_status": "queued"})
            with self._lock:
                self._running_company = None
                self._running_job_id = None
                self._running_phase = None
                self._running_output_root = None
                self._running_pid = None
                if cid not in self._queue:
                    self._queue.append(cid)
                self._pending_jobs[cid] = {"job_id": job_id, "reason": reason}
                self._persist_state()
            return {
                "ok": True,
                "company_id": cid,
                "job_id": job_id,
                "triggered_at": now,
                "mode": sched.get("mode", "crawl-sync"),
                "status": "queued",
                "message": f"סחיבה עבור {cid} נכנסה לתור: {exc}",
            }

        with self._lock:
            self._running_company = cid
            self._running_job_id = job_id
            self._running_phase = "crawling"
            self._running_output_root = started.get("output_root")
            self._running_pid = started.get("pid")
            self._queue = [item for item in self._queue if item != cid]
            self._pending_jobs.pop(cid, None)
            self._persist_state()

        self.append_job(cid, {"event": "crawling", "job_id": job_id, "reason": reason, "vendors": vendors})
        return {
            "ok": True,
            "company_id": cid,
            "job_id": job_id,
            "triggered_at": now,
            "mode": sched.get("mode", "crawl-sync"),
            "status": "running",
            "message": f"סחיבה עבור חברה {cid} הופעלה בהצלחה (Job {job_id})",
        }

    def _hung_seconds(self) -> int:
        try:
            return max(30, int(os.environ.get("CRAWLER_HUNG_SEC", "900")))
        except (TypeError, ValueError):
            return 900

    def _gemini_ready(self) -> bool:
        try:
            ai_cfg = settings.load_ai_config()
            return bool(ai_cfg.get("gemini_api_key") and ai_cfg.get("auto_heal_enabled", True))
        except Exception:
            return False

    def _measure_quality(self, cid: str) -> Dict[str, Any]:
        from .catalog_quality import measure_company
        from .index_service import index_service

        import copy
        from .catalog_storage import active_company_dir

        names = index_service.enabled_names(cid)
        out_root = self._running_output_root if self._running_company == cid else None
        root = out_root or str(settings.OUT_ROOT)
        # The company status is polled every few seconds by several screens, and
        # measuring reads every catalog file. The result only changes when those files
        # do, so it is kept until one of them is rewritten.
        try:
            directory = active_company_dir(root, cid)
            signature = tuple(sorted(
                (str(path), stat.st_mtime_ns, stat.st_size)
                for pattern in ("*/products.jsonl", "*/pages.jsonl", "*/catalog_entries.jsonl")
                for path in directory.glob(pattern)
                for stat in (path.stat(),)
            ))
        except (OSError, ValueError):
            signature = None
        key = (cid, root, tuple(sorted(str(name) for name in (names or []))))
        cache = self.__dict__.setdefault("_quality_cache", {})
        cached = cache.get(key)
        if signature is not None and cached and cached[0] == signature:
            return copy.deepcopy(cached[1])
        quality = measure_company(cid, out_root=root, vendor_names=names)
        if signature is not None:
            cache[key] = (signature, copy.deepcopy(quality))
        return quality

    def _persist_index_quality(self, cid: str, quality: Dict[str, Any], *, status: str) -> None:
        from .index_service import index_service

        stats_by_name: Dict[str, Dict[str, Any]] = {}
        for item in quality.get("indexes") or []:
            name = str(item.get("vendor") or "").strip()
            # A source that was never crawled keeps its own status rather than a
            # zero count that would read as a failed crawl.
            if not name or item.get("never_crawled"):
                continue
            stats_by_name[name] = {
                "status": "needs_heal" if item.get("needs_heal") else status,
                "product_count": item.get("products_total") or 0,
                "catalog_coverage_pct": item.get("catalog_coverage_pct") or 0,
                "catalog_missing": item.get("catalog_missing") or 0,
                # Present only for a content source; the index keeps its own counters.
                "page_count": item.get("pages_total"),
                "word_count": item.get("page_words"),
            }
        if stats_by_name:
            index_service.record_run_stats(cid, stats_by_name, default_status=status)

    def _heal_vendors(self, cid: str, vendor_names: List[str]) -> List[str]:
        from .index_service import index_service

        healed: List[str] = []
        if not self._gemini_ready():
            return healed
        try:
            from .gemini_service import gemini_service
        except Exception:
            return healed

        rows = {row["name"].lower(): row for row in index_service.get_indexes(cid)}
        for name in vendor_names:
            row = rows.get(str(name).lower())
            if not row:
                continue
            sample_url = str((row.get("start_urls") or [""])[0] or "")
            sample_html = self._sample_html(cid, name, sample_url)
            if not sample_html:
                continue
            try:
                result = gemini_service.diagnose_and_heal_vendor(
                    vendor_name=name,
                    target_url=sample_url,
                    raw_html=sample_html,
                    sample_links=list(row.get("start_urls") or [])[:20],
                )
            except Exception as exc:
                logger.warning("Heal call failed for %s/%s: %s", cid, name, exc)
                continue
            if not result.get("ok"):
                continue
            index_service.apply_heal_diagnosis(cid, name, result.get("diagnosis") or {})
            healed.append(name)
        return healed

    def _sample_html(self, cid: str, vendor_name: str, fallback_url: str) -> str:
        html_dir = os.path.join(self._running_output_root or str(settings.OUT_ROOT), "companies", cid, vendor_name, "html")
        if os.path.isdir(html_dir):
            for root, _dirs, files in os.walk(html_dir):
                for filename in files:
                    if not filename.endswith(".html"):
                        continue
                    path = os.path.join(root, filename)
                    try:
                        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                            text = handle.read()
                        if len(text) > 400:
                            return text
                    except OSError:
                        continue
        if not fallback_url:
            return ""
        try:
            import requests

            resp = requests.get(fallback_url, timeout=12)
            return str(resp.text or "")
        except Exception:
            return ""

    def _ingest_company(self, cid: str, out_root: Optional[str] = None) -> Dict[str, Any]:
        from .search_service import search_service

        # Prefer an explicit staging root, then the live crawl's staging root,
        # and only fall back to the published/legacy tree when neither is set.
        root = out_root or (self._running_output_root if self._running_company == cid else None) or str(settings.OUT_ROOT)
        try:
            if Path(root).resolve() != Path(settings.OUT_ROOT).resolve():
                result = search_service.publish_catalog(cid, root)
            else:
                result = search_service.ingest_from_out(out_root=root, company_id=cid)
            result["ok"] = not result.get("error")
            return result
        except Exception as exc:
            logger.error("Ingest failed for %s (catalog files left in place): %s", cid, exc)
            return {"ok": False, "ingested": 0, "error": str(exc)}

    def ingest_now(self, cid: str, out_root: Optional[str] = None) -> Dict[str, Any]:
        with self._dispatch_lock:
            return self._ingest_now(cid, out_root)

    def _ingest_now(self, cid: str, out_root: Optional[str] = None) -> Dict[str, Any]:
        from .company_service import company_service
        from .catalog_quality import measure_company

        cid = _company_id(cid)
        if out_root:
            quality = measure_company(cid, out_root=out_root)
            if quality.get("needs_heal"):
                error = "Catalog quality is below the required 60% coverage or an index is empty"
                self.append_job(cid, {"event": "quality_failed", "error": error})
                return {"ok": False, "ingested": 0, "error": error}
        ingest = self._ingest_company(cid, out_root=out_root)
        now = int(time.time())
        if ingest.get("ok") and int(ingest.get("ingested") or 0) > 0:
            company_service.save_company_crawl_schedule(cid, {
                "mcp_ready_at": now,
                "last_ingest_at": now,
                "last_run_status": "mcp_ready",
            })
            self.append_job(cid, {"event": "ready", "reason": "ingest", "ingested": ingest.get("ingested"),
                                  "changes": ingest.get("changes")})
            self._push_to_glassix(cid)
        elif ingest.get("error"):
            self.append_job(cid, {"event": "ingest_failed", "error": str(ingest.get("error"))})
        return ingest

    def _push_to_glassix(self, cid: str) -> None:
        """Sends what was just published to the company's Glassix knowledge base, in the
        background, when the company turned that on. Never holds up or fails a publish."""
        try:
            from .glassix_kb import glassix_kb
            glassix_kb.push_after_publish(cid)
        except Exception as exc:
            logger.warning("Could not start the Glassix push for %s: %s", cid, exc)

    def _hold_if_weaker(self, cid: str, job_id: Optional[str], staging_root: Optional[str],
                        quality: Dict[str, Any], features: Dict[str, Any]) -> bool:
        """Holds a clean crawl that collected clearly less than search has now -- the
        usual sign that a site changed its layout -- instead of publishing it."""
        from . import crawl_drift
        from .catalog_quality import measure_company
        from .index_service import index_service

        threshold = crawl_drift.drop_threshold(features)
        if threshold <= 0 or not staging_root:
            return False
        try:
            if Path(staging_root).resolve() == Path(settings.OUT_ROOT).resolve():
                return False  # no separate run to keep aside
            previous = measure_company(cid, out_root=str(settings.OUT_ROOT), vendor_names=index_service.enabled_names(cid))
            findings = crawl_drift.compare(previous, quality, threshold_pct=threshold)
        except Exception as exc:
            logger.warning("Could not compare the crawl of %s with its published catalog: %s", cid, exc)
            return False
        if not findings:
            return False
        crawl_drift.save_hold(cid, job_id=job_id, run_root=staging_root, findings=findings, threshold_pct=threshold)
        self.append_job(cid, {"event": "publish_held", "job_id": job_id, "findings": findings})
        return True

    def publish_held(self, company_id: str) -> Dict[str, Any]:
        """Publishes a held run once a person has looked at what fell and approved it."""
        from . import crawl_drift
        from .configuration_history import actor_context

        cid = _company_id(company_id)
        hold = crawl_drift.get_hold(cid)
        if not hold:
            raise LookupError("No crawl is waiting for approval")
        if self._running_company == cid:
            raise RuntimeError("A crawl of this company is running; wait for it to finish")
        run_root = str(hold.get("run_root") or "")
        if not run_root or not Path(run_root).is_dir():
            crawl_drift.clear_hold(cid, remove_run=False)
            raise LookupError("The held crawl is no longer available; crawl again")
        result = self.ingest_now(cid, out_root=run_root)
        if result.get("ok") and int(result.get("ingested") or 0) > 0:
            crawl_drift.clear_hold(cid, remove_run=False)
            self.append_job(cid, {"event": "publish_approved", "job_id": hold.get("job_id"), "by": actor_context.get()})
        return result

    def discard_held(self, company_id: str) -> Dict[str, Any]:
        """Drops a held run; search keeps the catalog it already has."""
        from . import crawl_drift
        from .configuration_history import actor_context

        cid = _company_id(company_id)
        hold = crawl_drift.clear_hold(cid, remove_run=True)
        if not hold:
            raise LookupError("No crawl is waiting for approval")
        self.append_job(cid, {"event": "publish_discarded", "job_id": hold.get("job_id"), "by": actor_context.get()})
        return {"ok": True, "discarded": hold.get("version")}

    def _db_product_count(self, cid: str) -> Optional[int]:
        """Rows already in the DB for a company, or None if the DB is unreachable."""
        from ..core.database import db_manager

        if not (db_manager.is_connected() or db_manager.connect()):
            return None
        try:
            with db_manager.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT count(*) AS n FROM products WHERE company_id = %s AND doc_type <> 'media' AND (raw_data->'raw_data'->>'presentation_id') IS NULL AND COALESCE(raw_data->'raw_data'->>'source', '') <> 'presentation_pending'", (cid,))
                    row = cur.fetchone()
            if row is None:
                return 0
            return int(row["n"] if isinstance(row, dict) else row[0])
        except Exception:
            return None

    def bootstrap_existing_catalogs(self) -> List[str]:
        from .company_service import company_service
        from .search_service import search_service

        promoted: List[str] = []
        self._recover_publications(search_service)
        for company in company_service.list_companies():
            cid = str(company.get("company_id") or "").strip().lower()
            if not cid:
                continue
            if publication_pending(settings.OUT_ROOT, cid):
                continue
            # On a fresh/empty DB (e.g. a new server with restored state), load the
            # catalog even if the saved schedule claims it was ready before. Only
            # skip when the DB genuinely already holds this company's products.
            db_count = self._db_product_count(cid)
            if db_count is None:
                if company_service.get_company_crawl_schedule(cid).get("mcp_ready_at"):
                    continue
            elif db_count > 0:
                continue
            ingest = self.ingest_now(cid)
            if ingest.get("ok") and int(ingest.get("ingested") or 0) > 0:
                promoted.append(cid)
        return promoted

    def adopt_running_crawl(self, company_id: str, *, reason: str = "live") -> Dict[str, Any]:
        from .crawler_service import crawler_service

        cid = str(company_id or "").strip().lower()
        if not cid or not crawler_service.is_running():
            return {"adopted": False, "company_id": cid}
        status = crawler_service.get_status()
        active = str(status.active_company_id or "").strip().lower()
        if active and active != cid:
            return {"adopted": False, "company_id": cid, "running": active}
        with self._lock:
            if self._running_company:
                return {
                    "adopted": False,
                    "company_id": cid,
                    "already": self._running_company,
                    "job_id": self._running_job_id,
                }
            job_id = f"crawl_{cid}_{uuid.uuid4().hex}"
            self._running_company = cid
            self._running_job_id = job_id
            self._running_phase = "crawling"
            self._running_output_root = crawler_service.get_output_root(cid)
            self._running_pid = crawler_service.process_id()
            # A new live run supersedes an older interrupted job for this company.
            # Keeping that marker makes the portal report "interrupted" even after
            # the replacement run is published successfully.
            self._interrupted.pop(cid, None)
            self._queue = [item for item in self._queue if item != cid]
            self._pending_jobs.pop(cid, None)
            self._persist_state()
        self.append_job(cid, {"event": "crawling", "job_id": job_id, "reason": reason})
        return {"adopted": True, "company_id": cid, "job_id": job_id}

    def _adopt_orphan_crawler(self) -> None:
        from .crawler_service import crawler_service

        if not crawler_service.is_running():
            return
        with self._lock:
            if self._running_company:
                return
        status = crawler_service.get_status()
        cid = str(status.active_company_id or "").strip().lower()
        if cid:
            self.adopt_running_crawl(cid, reason="orphan")

    def _enqueue_recipe_recrawls(self) -> None:
        from .company_service import company_service
        from .index_service import index_service

        for company in company_service.list_companies():
            cid = str(company.get("company_id") or "").strip().lower()
            if not cid:
                continue
            if not index_service.names_needing_recrawl(cid):
                continue
            with self._lock:
                busy = self._running_company == cid or cid in self._queue
            if busy:
                continue
            try:
                self.enqueue(cid, reason="recipe_change")
            except Exception as exc:
                logger.warning("Failed enqueueing recipe recrawl for %s: %s", cid, exc)

    def _maybe_watchdog(self) -> None:
        from .crawler_service import crawler_service

        if not crawler_service.is_running():
            return
        hung_sec = self._hung_seconds()
        elapsed = crawler_service.running_elapsed_sec()
        silent = crawler_service.seconds_since_progress()
        if elapsed < min(120, hung_sec) or silent < hung_sec:
            return
        with self._lock:
            cid = self._running_company or crawler_service.get_status().active_company_id or ""
            job_id = self._running_job_id
        killed = crawler_service.kill_hung()
        if killed.get("killed"):
            self.append_job(cid, {
                "event": "watchdog_kill",
                "job_id": job_id,
                "silent_sec": int(silent),
                "elapsed_sec": int(elapsed),
            })
            if cid and cid not in self._watchdog_retried:
                self._watchdog_pending_retry.add(cid)
                self._persist_state()

    def _start_heal_recrawl(self, cid: str, *, job_id: str, vendors: List[str], company_svc: Any) -> bool:
        from ..schemas.crawler import CrawlerRunRequest
        from .crawler_service import crawler_service

        if not vendors:
            return False
        sched = company_svc.get_company_crawl_schedule(cid)
        try:
            started = crawler_service.start_crawl(
                CrawlerRunRequest(
                    mode=sched.get("mode", "crawl-sync"),
                    company_id=cid,
                    vendors=vendors,
                    max_pages=sched.get("max_pages", 1200),
                    max_depth=sched.get("max_depth", 4),
                    force_playwright=sched.get("force_playwright", False),
                    sync_to_glassix=False,
                    save_html_snapshots=True,
                ),
                seed_root=self._running_output_root,
            )
        except Exception as exc:
            logger.warning("Heal recrawl could not start for %s: %s", cid, exc)
            return False
        with self._lock:
            self._running_company = cid
            self._running_job_id = job_id
            self._running_phase = "healing"
            self._running_output_root = started.get("output_root")
            self._running_pid = started.get("pid")
            self._persist_state()
        self.append_job(cid, {"event": "heal_recrawl", "job_id": job_id, "vendors": vendors})
        return True

    def _finish_running_if_idle(self) -> None:
        from .company_service import company_service
        from .crawler_service import crawler_service
        from .index_service import index_service

        self._maybe_watchdog()
        if crawler_service.is_running():
            return

        with self._lock:
            cid = self._running_company
            job_id = self._running_job_id
            phase = self._running_phase or "crawling"
        if not cid:
            return

        status = crawler_service.get_status()
        exit_code = status.last_exit_code
        # A process we never saw exit cleanly (None or non-zero) is NOT a success:
        # never publish its partial output as the active catalog.
        cancelled = str(job_id) in self._cancelled_jobs or bool(getattr(status, "stopped", False))
        process_ok = exit_code == 0 and not cancelled
        if process_ok:
            run_status = "completed_success"
        elif cancelled:
            run_status = "cancelled"
        elif exit_code is None:
            run_status = "failed_unknown"
        else:
            run_status = f"failed_{exit_code}"
        self._set_phase("validating")
        quality = self._measure_quality(cid)
        self._persist_index_quality(cid, quality, status="cancelled" if cancelled else "success" if process_ok else "failed")

        features = company_service.get_company_features(cid)
        weak = [str(name) for name in (quality.get("weak_vendors") or []) if str(name).strip()]
        can_heal = (
            process_ok
            and phase != "healing"
            and job_id not in self._healed_jobs
            and bool(quality.get("needs_heal"))
            and bool(features.get("auto_healing_enabled", True))
            and bool(weak)
        )
        if can_heal:
            if job_id:
                self._healed_jobs.add(job_id)
            self.append_job(cid, {"event": "healing", "job_id": job_id, "vendors": weak, "coverage": quality.get("catalog_coverage_pct")})
            healed = self._heal_vendors(cid, weak) if self._gemini_ready() else []
            rows = {row["name"].lower(): row for row in index_service.get_indexes(cid)}
            has_recipe = any(bool((rows.get(name.lower()) or {}).get("custom_selectors")) for name in weak)
            if (healed or has_recipe or self._gemini_ready()) and self._start_heal_recrawl(
                cid, job_id=job_id or f"heal_{cid}", vendors=weak, company_svc=company_service
            ):
                return

        staging_root = self._running_output_root if self._running_company == cid else None
        now = int(time.time())
        sched = company_service.get_company_crawl_schedule(cid)
        next_run = None
        if sched.get("schedule_enabled"):
            next_run = company_service._calculate_next_run(
                sched.get("trigger_type", "daily"),
                sched.get("time_of_day", "02:00"),
                int(sched.get("interval_hours") or 24),
            )
        schedule_update: Dict[str, Any] = {
            "last_run_status": run_status,
            "next_run_at": next_run,
            "last_collected_at": now,
            "collected_products": int(quality.get("products_total") or 0),
        }

        if not process_ok:
            # Crawl process failed or never confirmed a clean exit: keep the last
            # good active version, do not ingest or publish the partial output.
            self.append_job(cid, {
                "event": "finished",
                "job_id": job_id,
                "status": run_status,
                "exit_code": exit_code,
                "published": False,
            })
        elif quality.get("needs_heal"):
            schedule_update["last_run_status"] = "quality_failed"
            self.append_job(cid, {"event": "quality_failed", "job_id": job_id,
                                  "error": "Catalog coverage is below 60% or an enabled index is empty; previous catalog retained"})
        elif self._hold_if_weaker(cid, job_id, staging_root, quality, features):
            schedule_update["last_run_status"] = "publish_held"
        else:
            self._set_phase("publishing")
            self.append_job(cid, {"event": "ingesting", "job_id": job_id, "coverage": quality.get("catalog_coverage_pct")})
            ingest = self._ingest_company(cid, out_root=staging_root)
            if ingest.get("ok") and int(ingest.get("ingested") or 0) > 0:
                schedule_update["mcp_ready_at"] = now
                schedule_update["last_ingest_at"] = now
                schedule_update["last_run_status"] = "mcp_ready"
                index_service.mark_run(cid, status="mcp_ready")
                # A good publish supersedes an older run that was held for review.
                from . import crawl_drift
                crawl_drift.clear_hold(cid, remove_run=True)
                self._push_to_glassix(cid)
                self.append_job(cid, {
                    "event": "ready", "job_id": job_id,
                    "ingested": ingest.get("ingested"), "coverage": quality.get("catalog_coverage_pct"),
                    # What the database actually did: rows kept as they were, replaced,
                    # added and removed, and repeated page sections left out.
                    "changes": ingest.get("changes"),
                })
                # Check the operator's calibration notes against what this crawl
                # actually captured; only fixes that worked are learned.
                try:
                    from .calibration_notes import verify_after_crawl
                    checked = verify_after_crawl(cid)
                    if checked:
                        self.append_job(cid, {"event": "calibration_notes_checked", "job_id": job_id, **checked})
                except Exception as exc:
                    logging.getLogger("holycow.automation_service").warning("Calibration note check failed for %s: %s", cid, exc)
                # Measure how well search finds the company's own pages now, and say so
                # when that is clearly worse than after the previous publish.
                try:
                    from .search_eval import check_after_publish
                    measured = check_after_publish(cid)
                    if measured:
                        self.append_job(cid, {"event": "search_quality_checked", "job_id": job_id,
                                              **{key: measured[key] for key in ("questions", "hit", "top1", "previous_hit") if key in measured}})
                        if measured.get("dropped"):
                            self.append_job(cid, {"event": "search_quality_dropped", "job_id": job_id,
                                                  "hit": measured["hit"], "previous_hit": measured.get("previous_hit")})
                except Exception as exc:
                    logging.getLogger("holycow.automation_service").warning("Search quality check failed for %s: %s", cid, exc)
            elif ingest.get("error"):
                schedule_update["last_run_status"] = "publication_pending" if ingest.get("publication_pending") else "ingest_failed"
                self.append_job(cid, {
                    "event": "ingest_failed",
                    "job_id": job_id,
                    "error": str(ingest.get("error")),
                })
            else:
                self.append_job(cid, {"event": "finished", "job_id": job_id, "status": run_status, "exit_code": exit_code})

        company_service.save_company_crawl_schedule(cid, schedule_update)

        retry_cid = ""
        with self._lock:
            if cid in self._watchdog_pending_retry and cid not in self._watchdog_retried:
                self._watchdog_pending_retry.discard(cid)
                self._watchdog_retried.add(cid)
                self._retry_after[cid] = now + 60
                retry_cid = cid
            self._running_company = None
            self._running_job_id = None
            self._running_phase = None
            self._running_output_root = None
            self._running_pid = None
            self._healed_jobs.discard(job_id)
            self._cancelled_jobs.discard(str(job_id))
            self._persist_state()
        if retry_cid:
            self.append_job(retry_cid, {"event": "watchdog_retry_scheduled", "job_id": job_id, "retry_at": now + 60})

    def _enqueue_due_retries(self) -> None:
        now = int(time.time())
        due: List[str] = []
        with self._lock:
            for cid, when in list(self._retry_after.items()):
                if int(when) <= now:
                    due.append(cid)
        for cid in due:
            try:
                self.enqueue(cid, reason="watchdog_retry")
                self._retry_after.pop(cid, None)
                self._persist_state()
            except Exception as exc:
                logger.warning("Watchdog retry enqueue failed for %s: %s", cid, exc)

    def _enqueue_due_schedules(self) -> None:
        from .company_service import company_service

        now = int(time.time())
        for company in company_service.list_companies():
            cid = str(company.get("company_id") or "").strip().lower()
            if not cid:
                continue
            features = company_service.get_company_features(cid)
            if not features.get("crawling_enabled", True):
                continue
            sched = company_service.get_company_crawl_schedule(cid)
            if not sched.get("schedule_enabled"):
                continue
            next_run = sched.get("next_run_at")
            if not next_run or int(next_run) > now:
                continue
            with self._lock:
                busy = self._running_company == cid or cid in self._queue
            if busy:
                continue
            try:
                self.enqueue(cid, reason="schedule")
            except Exception as exc:
                logger.warning("Failed enqueueing scheduled crawl for %s: %s", cid, exc)

    def _start_next_if_idle(self) -> None:
        from .crawler_service import crawler_service

        if crawler_service.is_running() or self._recovered_process_alive():
            return
        with self._lock:
            if self._running_company:
                return
            if not self._queue:
                return
            cid = self._queue[0]
            if publication_pending(settings.OUT_ROOT, cid):
                return
            job = self._pending_jobs.get(cid) or {}
        self._start_company(cid, job_id=job.get("job_id") or f"crawl_{cid}_{uuid.uuid4().hex}", reason=job.get("reason") or "queue")

    def _recover_publications(self, search_svc: Any) -> None:
        from .company_service import company_service

        for result in search_svc.recover_publications():
            cid = result["company_id"]
            if result.get("ok"):
                now = int(time.time())
                company_service.save_company_crawl_schedule(cid, {"last_run_status": "mcp_ready",
                                                                  "mcp_ready_at": now, "last_ingest_at": now})
                self._interrupted.pop(cid, None)
                self.append_job(cid, {"event": "ready", "reason": "publication_recovery", "ingested": result["ingested"]})
                self._persist_state()

    def tick(self) -> Dict[str, Any]:
        from .search_service import search_service

        with self._dispatch_lock:
            self._load_state()
            if publication_pending(settings.OUT_ROOT):
                self._recover_publications(search_service)
            self._adopt_orphan_crawler()
            self._finish_running_if_idle()
            self._enqueue_due_retries()
            self._enqueue_recipe_recrawls()
            self._enqueue_due_schedules()
            self._start_next_if_idle()
            return self.queue_snapshot()

    # How long an idle company's status may be served from memory. Several screens poll
    # it every few seconds, and building it reads the schedule, the indexes, the job log
    # and every catalog file -- slow on a mounted host folder. Any change the service
    # knows about (a job event, the queue, a phase, saved indexes or schedule) discards
    # it at once; the limit only bounds changes made to the files from outside.
    STATUS_TTL_SEC = 10.0
    BUSY_STATUS_TTL_SEC = 2.0

    def invalidate_status(self) -> None:
        self.__dict__["_status_version"] = self.__dict__.get("_status_version", 0) + 1

    def get_company_status(self, company_id: str) -> Dict[str, Any]:
        import copy
        from .crawler_service import crawler_service

        cid = str(company_id or "").strip().lower()
        snap = self.queue_snapshot()
        crawler = crawler_service.get_status(tail_lines=0)
        # A company being crawled, queued or recovered is shown live: its entry lives only
        # BUSY_STATUS_TTL_SEC, less than any screen's polling interval, so screens polling
        # together share one computation without anyone seeing an older state.
        busy = (snap["running_company_id"] == cid or cid in snap["pending"] or cid in self._interrupted
                or (crawler.running and crawler.active_company_id == cid))
        version = self.__dict__.get("_status_version", 0)
        cache = self.__dict__.setdefault("_status_cache", {})
        hit = cache.get(cid)
        now = time.monotonic()
        ttl = self.BUSY_STATUS_TTL_SEC if busy else self.STATUS_TTL_SEC
        if hit and hit[0] == version and hit[3] == busy and now - hit[1] < ttl:
            return copy.deepcopy(hit[2])
        status = self._compute_company_status(cid)
        # Stamped with the version read before building: a change made meanwhile
        # leaves this entry already stale.
        cache[cid] = (version, now, copy.deepcopy(status), busy)
        return status

    def _compute_company_status(self, company_id: str) -> Dict[str, Any]:
        from .company_service import company_service
        from .crawler_service import crawler_service
        from .index_service import index_service

        cid = str(company_id or "").strip().lower()
        snap = self.queue_snapshot()
        sched = company_service.get_company_crawl_schedule(cid)
        health = index_service.health(cid)
        position = None
        if snap["running_company_id"] == cid:
            position = 0
        elif cid in snap["pending"]:
            position = snap["pending"].index(cid) + 1
        crawler = crawler_service.get_status()
        quality = self._measure_quality(cid)
        by_vendor = {str(item.get("vendor") or "").lower(): item for item in (quality.get("indexes") or [])}
        merged_indexes = []
        for row in health.get("indexes") or []:
            item = dict(row)
            extra = by_vendor.get(str(item.get("name") or "").lower())
            if extra:
                item["catalog_coverage_pct"] = extra.get("catalog_coverage_pct")
                item["product_count"] = extra.get("products_total")
                item["catalog_missing"] = extra.get("catalog_missing")
            merged_indexes.append(item)
        health = {**health, "indexes": merged_indexes}

        # Distinguish what was collected in the latest crawl from what is actually
        # published and searchable (the active catalog version). These flat fields
        # match the portal's CompanyStatus contract in types.ts.
        try:
            manifest = active_manifest(settings.OUT_ROOT, cid)
        except ValueError:
            manifest = {}
        recent = self.recent_jobs(cid, 12)
        last_error = None
        for row in recent:
            if row.get("event") in {"ready", "crawling", "queued"}:
                break
            if row.get("error"):
                last_error = row["error"]
                break
        phase = snap["running_phase"] if snap["running_company_id"] == cid else None
        if cid in self._interrupted:
            phase = "interrupted"
            last_error = self._interrupted[cid].get("error")
        elif cid in snap["pending"]:
            phase = "queued"
        elif publication_pending(settings.OUT_ROOT, cid):
            phase = "publishing"
        from . import crawl_drift
        hold = crawl_drift.public_hold(cid)
        if hold and phase is None:
            phase = "publish_held"
        # "Searchable" = rows actually in the DB; fall back to the published
        # manifest count only when the DB is unreachable.
        db_count = self._db_product_count(cid)
        searchable = db_count if db_count is not None and not publication_pending(settings.OUT_ROOT, cid) else int(manifest.get("products") or 0)

        return {
            "ok": True,
            "company_id": cid,
            "phase": phase,
            "error": last_error,
            "collected_products": int(quality.get("products_total") or 0) if self._running_company == cid else int(sched.get("collected_products", quality.get("products_total")) or 0),
            "searchable_products": int(searchable),
            "last_collected_at": sched.get("last_collected_at"),
            "active_catalog_version": manifest.get("version"),
            "catalog_available": searchable > 0,
            "queue": {
                "position": position,
                "running_company_id": snap["running_company_id"],
                "running_phase": snap["running_phase"],
                "pending": snap["pending"],
                "pending_count": snap["pending_count"],
            },
            "crawler_running": crawler.running and crawler.active_company_id == cid,
            "schedule": sched,
            "indexes": health,
            "recent_jobs": recent,
            "mcp_ready_at": sched.get("mcp_ready_at"),
            "last_ingest_at": sched.get("last_ingest_at"),
            "quality": quality,
            # A crawl kept out of search because it came back much weaker.
            "publish_hold": hold,
        }


automation_service = AutomationService()
