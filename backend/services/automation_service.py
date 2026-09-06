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
from .catalog_storage import active_manifest, atomic_json, publish_run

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
        atomic_json(self._state_path(), {
            "version": 1,
            "pending": [{"company_id": cid, **self._pending_jobs.get(cid, {})} for cid in self._queue],
            "running": {"company_id": self._running_company, "job_id": self._running_job_id,
                        "phase": self._running_phase, "output_root": self._running_output_root,
                        "pid": self._running_pid} if self._running_company else None,
            "interrupted": self._interrupted,
            "retry_after": self._retry_after,
            "watchdog_retried": sorted(self._watchdog_retried),
        })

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
            for job in data.get("pending") or []:
                cid = str(job.get("company_id") or "")
                if cid and cid not in self._queue:
                    self._queue.append(cid)
                    self._pending_jobs[cid] = job
            running = data.get("running") or {}
            cid = str(running.get("company_id") or "")
            if cid:
                self._interrupted[cid] = {**running, "phase": "interrupted", "interrupted_at": int(time.time()),
                                          "error": "Worker restarted before this job completed; resume explicitly"}
                self.append_job(cid, {"event": "interrupted", "job_id": running.get("job_id"),
                                      "error": self._interrupted[cid]["error"]})
            self._retry_after = dict(data.get("retry_after") or {})
            self._watchdog_retried = set(data.get("watchdog_retried") or [])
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
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                return bool(ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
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
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
                os.fsync(handle.fileno())

    def recent_jobs(self, company_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        cid = str(company_id or "").strip().lower()
        path = self._jobs_file(cid)
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as handle:
                lines = handle.readlines()[-limit:]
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
            }

    def enqueue(self, company_id: str, *, reason: str = "manual", company_svc: Any = None) -> Dict[str, Any]:
        with self._dispatch_lock:
            self._load_state()
            return self._enqueue(company_id, reason=reason, company_svc=company_svc)

    def _enqueue(self, company_id: str, *, reason: str = "manual", company_svc: Any = None) -> Dict[str, Any]:
        from .company_service import company_service as default_cs
        from .crawler_service import crawler_service
        from .index_service import index_service

        cs = company_svc or default_cs
        cid = str(company_id or "").strip().lower()
        if not cid:
            raise ValueError("company_id is required")

        now = int(time.time())
        interrupted = self._interrupted.get(cid)
        if interrupted and self._pid_alive(interrupted.get("pid")):
            raise RuntimeError("Previous crawler process is still alive; wait for it to exit before restarting")
        self._interrupted.pop(cid, None)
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

        if crawler_service.is_running() or already_queued or (self._running_company and self._running_company != cid):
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

        names = index_service.enabled_names(cid)
        out_root = self._running_output_root if self._running_company == cid else None
        return measure_company(cid, out_root=out_root or str(settings.OUT_ROOT), vendor_names=names)

    def _persist_index_quality(self, cid: str, quality: Dict[str, Any], *, status: str) -> None:
        from .index_service import index_service

        stats_by_name: Dict[str, Dict[str, Any]] = {}
        for item in quality.get("indexes") or []:
            name = str(item.get("vendor") or "").strip()
            if not name:
                continue
            stats_by_name[name] = {
                "status": "needs_heal" if item.get("needs_heal") else status,
                "product_count": item.get("products_total") or 0,
                "catalog_coverage_pct": item.get("catalog_coverage_pct") or 0,
                "catalog_missing": item.get("catalog_missing") or 0,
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
            result = search_service.ingest_from_out(out_root=root, company_id=cid)
            result["ok"] = not result.get("error")
            return result
        except Exception as exc:
            logger.error("Ingest failed for %s (catalog files left in place): %s", cid, exc)
            return {"ok": False, "ingested": 0, "error": str(exc)}

    def _publish_version(self, cid: str, staging_root: str, products: int) -> Dict[str, Any]:
        """Atomically promote a staged crawl to the active catalog pointer."""
        manifest = publish_run(settings.OUT_ROOT, cid, staging_root, products=products)
        self.append_job(cid, {"event": "published", "version": manifest.get("version"), "products": products})
        return manifest

    def ingest_now(self, cid: str, out_root: Optional[str] = None) -> Dict[str, Any]:
        from .company_service import company_service

        cid = str(cid or "").strip().lower()
        ingest = self._ingest_company(cid, out_root=out_root)
        now = int(time.time())
        if ingest.get("ok") and int(ingest.get("ingested") or 0) > 0:
            # Swap the active file pointer only after the DB transaction committed,
            # so a failed ingest leaves the previous good version searchable.
            if out_root:
                try:
                    self._publish_version(cid, out_root, int(ingest.get("ingested") or 0))
                except Exception as exc:
                    logger.error("Publish failed for %s after ingest: %s", cid, exc)
                    self.append_job(cid, {"event": "publish_failed", "error": str(exc)})
                    return {**ingest, "ok": False, "error": f"publish failed: {exc}"}
            company_service.save_company_crawl_schedule(cid, {
                "mcp_ready_at": now,
                "last_ingest_at": now,
                "last_run_status": "mcp_ready",
            })
            self.append_job(cid, {"event": "ready", "reason": "ingest", "ingested": ingest.get("ingested")})
        elif ingest.get("error"):
            self.append_job(cid, {"event": "ingest_failed", "error": str(ingest.get("error"))})
        return ingest

    def _db_product_count(self, cid: str) -> Optional[int]:
        """Rows already in the DB for a company, or None if the DB is unreachable."""
        from ..core.database import db_manager

        if not (db_manager.is_connected() or db_manager.connect()):
            return None
        try:
            with db_manager.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT count(*) AS n FROM products WHERE company_id = %s", (cid,))
                    row = cur.fetchone()
            if row is None:
                return 0
            return int(row["n"] if isinstance(row, dict) else row[0])
        except Exception:
            return None

    def bootstrap_existing_catalogs(self) -> List[str]:
        from .company_service import company_service

        promoted: List[str] = []
        for company in company_service.list_companies():
            cid = str(company.get("company_id") or "").strip().lower()
            if not cid:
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
        now = int(time.time())
        with self._lock:
            if self._running_company:
                return {
                    "adopted": False,
                    "company_id": cid,
                    "already": self._running_company,
                    "job_id": self._running_job_id,
                }
            job_id = f"crawl_{cid}_{now}"
            self._running_company = cid
            self._running_job_id = job_id
            self._running_phase = "crawling"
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

    def _start_heal_recrawl(self, cid: str, *, job_id: str, vendors: List[str], company_svc: Any) -> bool:
        from ..schemas.crawler import CrawlerRunRequest
        from .crawler_service import crawler_service

        if not vendors:
            return False
        sched = company_svc.get_company_crawl_schedule(cid)
        try:
            crawler_service.start_crawl(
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
            logger.warning("Heal recrawl could not start for %s: %s", cid, exc)
            return False
        with self._lock:
            self._running_company = cid
            self._running_job_id = job_id
            self._running_phase = "healing"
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
        process_ok = exit_code == 0
        if process_ok:
            run_status = "completed_success"
        elif exit_code is None:
            run_status = "failed_unknown"
        else:
            run_status = f"failed_{exit_code}"
        quality = self._measure_quality(cid)
        self._persist_index_quality(cid, quality, status="success" if process_ok else "failed")

        features = company_service.get_company_features(cid)
        weak = [str(name) for name in (quality.get("weak_vendors") or []) if str(name).strip()]
        can_heal = (
            phase != "healing"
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
            "last_ingest_at": now,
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
        else:
            self.append_job(cid, {"event": "ingesting", "job_id": job_id, "coverage": quality.get("catalog_coverage_pct")})
            ingest = self._ingest_company(cid, out_root=staging_root)
            if ingest.get("ok") and int(ingest.get("ingested") or 0) > 0:
                published = True
                if staging_root:
                    try:
                        self._publish_version(cid, staging_root, int(ingest.get("ingested") or 0))
                    except Exception as exc:
                        published = False
                        logger.error("Publish failed for %s (kept previous active): %s", cid, exc)
                        self.append_job(cid, {"event": "publish_failed", "job_id": job_id, "error": str(exc)})
                if published:
                    schedule_update["mcp_ready_at"] = now
                    schedule_update["last_run_status"] = "mcp_ready"
                    index_service.mark_run(cid, status="mcp_ready")
                    self.append_job(cid, {
                        "event": "ready",
                        "job_id": job_id,
                        "ingested": ingest.get("ingested"),
                        "coverage": quality.get("catalog_coverage_pct"),
                    })
                else:
                    schedule_update["last_run_status"] = "publish_failed"
            elif ingest.get("error"):
                schedule_update["last_run_status"] = "ingest_failed"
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
        if retry_cid:
            self.append_job(retry_cid, {"event": "watchdog_retry_scheduled", "job_id": job_id, "retry_at": now + 60})

    def _enqueue_due_retries(self) -> None:
        now = int(time.time())
        due: List[str] = []
        with self._lock:
            for cid, when in list(self._retry_after.items()):
                if int(when) <= now:
                    due.append(cid)
                    self._retry_after.pop(cid, None)
        for cid in due:
            try:
                self.enqueue(cid, reason="watchdog_retry")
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

        if crawler_service.is_running():
            return
        with self._lock:
            if self._running_company:
                return
            if not self._queue:
                return
            cid = self._queue.pop(0)
        now = int(time.time())
        self._start_company(cid, job_id=f"crawl_{cid}_{now}", reason="queue")

    def tick(self) -> Dict[str, Any]:
        self._adopt_orphan_crawler()
        self._finish_running_if_idle()
        self._enqueue_due_retries()
        self._enqueue_recipe_recrawls()
        self._enqueue_due_schedules()
        self._start_next_if_idle()
        return self.queue_snapshot()

    def get_company_status(self, company_id: str) -> Dict[str, Any]:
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
        last_error = next((row.get("error") for row in recent if row.get("error")), None)
        phase = snap["running_phase"] if snap["running_company_id"] == cid else None
        # "Searchable" = rows actually in the DB; fall back to the published
        # manifest count only when the DB is unreachable.
        db_count = self._db_product_count(cid)
        searchable = db_count if db_count is not None else int(manifest.get("products") or 0)

        return {
            "ok": True,
            "company_id": cid,
            "phase": phase,
            "error": last_error,
            "collected_products": int(quality.get("products_total") or 0),
            "searchable_products": int(searchable),
            "last_collected_at": sched.get("last_run_at"),
            "active_catalog_version": manifest.get("version"),
            "catalog_available": bool(manifest),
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
        }


automation_service = AutomationService()
