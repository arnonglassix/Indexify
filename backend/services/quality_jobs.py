"""Quality checks run in the background, one at a time per company, with progress.

A check can take minutes -- up to 200 questions, and with AI two model calls each -- so
the request that starts it returns at once and the screen polls for progress. The
report is recorded by search_quality.evaluate as before; only progress lives here, in
memory, which is enough for the single backend process this service runs as.
"""

import logging
import threading
import time
import uuid
from typing import Any, Dict, Optional

from . import search_quality

logger = logging.getLogger("holycow.quality_jobs")

_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}
# A finished job is still reported for this long, so the screen can show how it ended.
FINISHED_VISIBLE_SEC = 600


def _public(job: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in job.items() if not key.startswith("_")}


def status(company_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        job = _jobs.get(company_id)
        if job and job["state"] != "running" and time.time() - job.get("finished_at", 0) > FINISHED_VISIBLE_SEC:
            _jobs.pop(company_id, None)
            return None
        return _public(job) if job else None


def start(company_id: str, *, with_ai: bool = False, agent_prompt: str = "", trigger: str = "manual",
          evaluate=None) -> Dict[str, Any]:
    if not search_quality.cases(company_id):
        raise ValueError("Add at least one test question first")
    with _lock:
        current = _jobs.get(company_id)
        if current and current["state"] == "running":
            raise RuntimeError("A quality check is already running for this company")
        job = {"id": uuid.uuid4().hex, "state": "running", "with_ai": with_ai, "trigger": trigger,
               "done": 0, "total": len(search_quality.cases(company_id)), "started_at": time.time(),
               "_cancel": threading.Event()}
        _jobs[company_id] = job
    work = evaluate or search_quality.evaluate

    def progress(done: int, total: int) -> None:
        job["done"], job["total"] = done, total

    def run() -> None:
        try:
            report = work(company_id, with_ai=with_ai, agent_prompt=agent_prompt, trigger=trigger,
                          progress=progress, cancelled=job["_cancel"].is_set)
            job.update(state="done", run_id=report["id"], score=report.get("score"))
        except search_quality.Cancelled:
            job.update(state="cancelled")
        except Exception as exc:  # the screen shows that it failed; the log keeps why
            logger.warning("Quality check failed for %s: %s", company_id, type(exc).__name__)
            job.update(state="failed", error=str(exc)[:200] if isinstance(exc, ValueError) else "The check could not finish")
        finally:
            job["finished_at"] = time.time()

    threading.Thread(target=run, name=f"quality-{company_id}", daemon=True).start()
    return _public(job)


def cancel(company_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        job = _jobs.get(company_id)
    if job and job["state"] == "running":
        job["_cancel"].set()
    return _public(job) if job else None
