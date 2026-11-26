"""Crawler service: process management, pause/stop controls, log streaming."""

import asyncio
from collections import deque
from itertools import islice
import logging
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from typing import Any, Deque, Dict, List, Optional, Set

from ..core.config import settings
from ..schemas.crawler import CrawlerRunRequest, CrawlerStatusResponse

logger = logging.getLogger("gamida.backend.crawler_service")

# The kinds pipeline/crawler/access.classify_block reports for a blocked source.
BLOCK_KINDS = {'challenge', 'waf_rule', 'browser_signature', 'ip_or_country', 'forbidden', 'rate_limited'}


class CrawlerService:
    def __init__(self, *, max_log_lines: int = 5000) -> None:
        self._lock = threading.Lock()
        self._process: Optional[subprocess.Popen] = None
        self._started_at: float = 0.0
        self._last_command: List[str] = []
        self._last_exit_code: Optional[int] = None
        self._log_lines: Deque[str] = deque(maxlen=max_log_lines)
        self._log_path: str = ""
        self._auth_feedback: str = ""
        self._control_dir: str = ""
        self._active_company_id: str = ""
        self._output_root: str = ""
        self._last_log_at: float = 0.0
        self._subscribers: Set[asyncio.Queue] = set()

    # Flags the caller must never override: they anchor per-company staging and
    # the control directory, so allowing them through extra_args breaks isolation.
    _RESERVED_ARGS = {"--out", "--control-dir", "--vendors"}

    @classmethod
    def _sanitize_extra_args(cls, extra_args: List[str]) -> List[str]:
        cleaned: List[str] = []
        skip_value = False
        for token in extra_args:
            text = str(token)
            if skip_value:
                skip_value = False
                continue
            flag = text.split("=", 1)[0]
            if flag in cls._RESERVED_ARGS:
                # Drop "--out value" (two tokens) and "--out=value" (one token).
                skip_value = "=" not in text
                logger.warning("Ignoring reserved crawler flag in extra_args: %s", flag)
                continue
            cleaned.append(text)
        return cleaned

    def _flag_path(self, name: str) -> str:
        if not self._control_dir:
            return ""
        return os.path.join(self._control_dir, f"{name}.flag")

    def is_flag_set(self, name: str) -> bool:
        path = self._flag_path(name)
        return bool(path and os.path.exists(path))

    def set_flag(self, name: str, enabled: bool) -> None:
        path = self._flag_path(name)
        if not path:
            return
        os.makedirs(self._control_dir, exist_ok=True)
        if enabled:
            with open(path, "w", encoding="utf-8") as f:
                f.write(str(int(time.time())))
        elif os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def start_crawl(self, req: CrawlerRunRequest, *, seed_root: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if self._process and self._process.poll() is None:
                raise RuntimeError("Crawler is already running")
            from .crawler_process import process_owner
            from .automation_service import AutomationService

            owner = process_owner(settings.STATE_ROOT)
            if owner and AutomationService._pid_alive(owner.get("pid")):
                raise RuntimeError("A crawler from the previous worker is still running")

            if req.company_id:
                from .company_service import company_service
                from .index_service import index_service
                from pipeline.source_auth import auth_enabled
                features = company_service.get_company_features(req.company_id)
                selected = req.vendors or index_service.enabled_names(req.company_id)
                if isinstance(selected, str):
                    selected = [part.strip() for part in selected.split(',') if part.strip()]
                if not features.get('auth_crawling_enabled', True) and any(
                    auth_enabled(row.get('auth_config')) for row in index_service.get_indexes(req.company_id)
                    if row['name'] in selected
                ):
                    raise RuntimeError('התחברות למקורות אינה פעילה בחברה זו')

            # Reset flags and state
            self._log_lines.clear()
            self._auth_feedback = ""
            self._started_at = time.time()
            self._last_log_at = self._started_at
            self._last_exit_code = None
            self._active_company_id = req.company_id or ""

            # Prepare control dir
            self._control_dir = str(settings.STATE_ROOT / "control" / uuid.uuid4().hex)
            os.makedirs(self._control_dir, exist_ok=True)
            self.set_flag("pause", False)
            self.set_flag("stop", False)

            # Build command
            py_exec = sys.executable
            cmd = [py_exec, "catalog_crawler.py", "--mode", req.mode]

            # Output folder
            if req.company_id:
                from .catalog_storage import prepare_run
                from .index_service import index_service

                selected = req.vendors or index_service.enabled_names(req.company_id)
                if isinstance(selected, str):
                    selected = [part.strip() for part in selected.split(",") if part.strip()]
                self._output_root = str(prepare_run(settings.OUT_ROOT, req.company_id, selected, seed_root=seed_root))
                out_dir = os.path.join(self._output_root, "companies", req.company_id)
                cmd.extend(["--out", out_dir])
            elif req.out:
                self._output_root = str(req.out)
                cmd.extend(["--out", req.out])

            cmd.extend(["--control-dir", self._control_dir])

            if req.vendors:
                if isinstance(req.vendors, list):
                    cmd.extend(["--vendors", ",".join(req.vendors)])
                else:
                    cmd.extend(["--vendors", str(req.vendors)])

            if req.sync_to_glassix:
                cmd.append("--sync-to-glassix")
            else:
                cmd.append("--no-sync-to-glassix")

            if req.max_pages:
                cmd.extend(["--max-pages", str(req.max_pages)])
            if req.max_depth:
                cmd.extend(["--max-depth", str(req.max_depth)])
            if req.force_playwright:
                cmd.append("--force-playwright")
            if req.no_js_fallback:
                cmd.append("--no-js-fallback")
            if req.save_html_snapshots:
                cmd.append("--save-html-snapshots")
            if req.ignore_robots:
                cmd.append("--ignore-robots")
            if req.dashboard:
                cmd.append("--dashboard")
            else:
                cmd.append("--no-dashboard")

            if req.extra_args:
                cmd.extend(self._sanitize_extra_args(req.extra_args))

            cmd = [py_exec, "-m", "backend.services.crawler_process", "--state", str(settings.STATE_ROOT),
                   "--company", req.company_id or "", "--output-root", self._output_root, *cmd[1:]]
            self._last_command = cmd

            # Setup log file
            ts = time.strftime("%Y%m%d_%H%M%S")
            log_dir = str(settings.LOG_ROOT)
            os.makedirs(log_dir, exist_ok=True)
            self._log_path = os.path.join(log_dir, f"crawl_{ts}.log")
            initial_message = 'מכין את תהליך הסחיבה…'
            self._log_lines.append(initial_message)
            with open(self._log_path, 'a', encoding='utf-8') as initial_log:
                initial_log.write(initial_message + '\n')

            # Launch process
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            if req.company_id:
                try:
                    from .index_service import index_service
                    env["CATALOG_VENDORS_FILE"] = str(index_service.indexes_file(req.company_id))
                    env["CATALOG_COMPANY_ID"] = req.company_id
                except Exception:
                    pass
            self._process = subprocess.Popen(
                cmd,
                cwd=str(settings.PROJECT_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )

            # Start thread to pump logs
            thread = threading.Thread(target=self._pump_output, args=(self._process, self._log_path), daemon=True)
            thread.start()

            return {
                "started": True,
                "command": cmd,
                "log_path": self._log_path,
                "active_company_id": self._active_company_id,
                "output_root": self._output_root,
                "pid": self._process.pid,
            }

    def get_output_root(self, company_id: str) -> Optional[str]:
        with self._lock:
            return self._output_root if self._active_company_id == company_id and self._output_root else None

    def process_id(self) -> Optional[int]:
        with self._lock:
            return self._process.pid if self._process else None

    def _pump_output(self, process: subprocess.Popen, log_path: str) -> None:
        file_handle = None
        try:
            if log_path:
                file_handle = open(log_path, "a", encoding="utf-8", errors="replace")
            if process.stdout:
                for line in iter(process.stdout.readline, ""):
                    clean_line = line.rstrip("\r\n")
                    with self._lock:
                        self._log_lines.append(clean_line)
                        try:
                            event = json.loads(clean_line)
                            if event.get('event') == 'source_auth' and event.get('state') in {'connecting', 'submitting', 'authenticated', 'reused', 'failed', 'blocked', 'automatic_browser', 'manual_required', 'content_verified'}:
                                feedback = {'event': 'source_auth', 'state': event['state']}
                                # The block's kind and Ray ID are fixed, non-secret fields.
                                if event['state'] == 'blocked' and str(event.get('block') or '') in BLOCK_KINDS:
                                    feedback['block'] = event['block']
                                    if re.fullmatch(r'[0-9a-f]{16}', str(event.get('ray_id') or '')):
                                        feedback['ray_id'] = event['ray_id']
                                self._auth_feedback = json.dumps(feedback)
                        except (ValueError, AttributeError, TypeError):
                            pass
                        self._last_log_at = time.time()
                    if file_handle:
                        file_handle.write(clean_line + "\n")
                        file_handle.flush()
        except Exception as exc:
            logger.error("Error pumping crawler output: %s", exc)
        finally:
            if file_handle:
                try:
                    file_handle.close()
                except Exception:
                    pass
            with self._lock:
                if process.poll() is not None:
                    self._last_exit_code = process.poll()

    def is_running(self) -> bool:
        with self._lock:
            return bool(self._process and self._process.poll() is None)

    def running_elapsed_sec(self) -> float:
        with self._lock:
            if not (self._process and self._process.poll() is None):
                return 0.0
            started = self._started_at or time.time()
            return max(0.0, time.time() - started)

    def seconds_since_progress(self) -> float:
        with self._lock:
            if not (self._process and self._process.poll() is None):
                return 0.0
            marker = self._last_log_at or self._started_at
            if not marker:
                return 0.0
            return max(0.0, time.time() - marker)

    def kill_hung(self) -> Dict[str, Any]:
        """Hard-stop a silent crawler. Soft stop flag first, then terminate/kill."""
        with self._lock:
            process = self._process
            cid = self._active_company_id
            if not process or process.poll() is not None:
                return {"killed": False, "reason": "not_running", "company_id": cid or None}
            self.set_flag("stop", True)
        try:
            process.terminate()
            process.wait(timeout=8)
        except Exception:
            try:
                process.kill()
                process.wait(timeout=3)
            except Exception:
                pass
        with self._lock:
            self._last_exit_code = process.poll() if process.poll() is not None else -9
        logger.warning("Watchdog killed hung crawler for company=%s exit=%s", cid, self._last_exit_code)
        return {"killed": True, "company_id": cid or None, "exit_code": self._last_exit_code}

    def _require_owner(self, company_id: Optional[str]) -> None:
        if company_id is not None and self._active_company_id != company_id:
            raise PermissionError("This company's crawler is not active")

    def stop_crawl(self, company_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            self._require_owner(company_id)
            self.set_flag("stop", True)
            proc = self._process
        # Escalate so "stop" reliably stops. Give the crawler a short grace period to
        # halt cleanly at the next page boundary (so it keeps its checkpoint), then
        # terminate, then hard-kill. The soft flag alone can leave a slow real crawl
        # "stopping" indefinitely, which reads to the operator as "cannot stop".
        if proc is not None and proc.poll() is None:
            for _ in range(10):  # ~5s grace for a clean stop
                if proc.poll() is not None:
                    return {"stopped": True, "stop_flag": True, "method": "graceful"}
                time.sleep(0.5)
            proc.terminate()
            try:
                proc.wait(timeout=3)
                return {"stopped": True, "stop_flag": True, "method": "terminated"}
            except Exception:
                proc.kill()
                return {"stopped": True, "stop_flag": True, "method": "killed"}
        return {"stopped": True, "stop_flag": True, "method": "not_running"}

    def pause_crawl(self, company_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            self._require_owner(company_id)
            self.set_flag("pause", True)
            return {"paused": True}

    def resume_crawl(self, company_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            self._require_owner(company_id)
            self.set_flag("pause", False)
            return {"resumed": True}

    def get_status(self, tail_lines: int = 100, company_id: Optional[str] = None) -> CrawlerStatusResponse:
        with self._lock:
            if company_id is not None and self._active_company_id != company_id:
                return CrawlerStatusResponse(running=False)
            running = bool(self._process and self._process.poll() is None)
            exit_code = self._process.poll() if self._process else self._last_exit_code
            paused = self.is_flag_set("pause")
            stopped = self.is_flag_set("stop")
            elapsed = round(time.time() - self._started_at, 2) if (running and self._started_at) else None

            logs = _tail(self._log_lines, tail_lines)

            return CrawlerStatusResponse(
                running=running,
                paused=paused,
                stopped=stopped,
                active_company_id=self._active_company_id or None,
                started_at=self._started_at or None,
                elapsed_sec=elapsed,
                last_exit_code=exit_code,
                last_command=self._last_command,
                log_path=self._log_path or None,
                log_tail=logs,
            )

    def get_logs(self, limit: int = 500, company_id: Optional[str] = None) -> List[str]:
        with self._lock:
            if company_id is not None and self._active_company_id != company_id:
                return []
            lines = _tail(self._log_lines, limit)
            if limit > 0 and self._auth_feedback and self._auth_feedback not in lines:
                lines.insert(0, self._auth_feedback)
            return lines


def _tail(lines: Deque[str], count: int) -> List[str]:
    """The last `count` lines, read from the end instead of copying the whole buffer."""
    return list(islice(reversed(lines), count))[::-1] if count > 0 else []


crawler_service = CrawlerService()
