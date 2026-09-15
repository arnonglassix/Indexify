"""Bringing a company's search up to date after an operator changed its data by hand."""

from typing import Any, Dict


def publish_company(company_id: str) -> Dict[str, Any]:
    """Re-ingests the company so an upload, removal or edit reaches search. Not while
    its crawl is running: an ingest then would publish the half-finished crawl, and the
    crawl's own publish at the end applies the change anyway."""
    from .automation_service import automation_service
    from .crawler_service import crawler_service

    crawling = crawler_service.is_running() and crawler_service.get_output_root(company_id)
    if crawling or getattr(automation_service, "_running_company", None) == company_id:
        return {"ok": True, "deferred": True,
                "message": "סחיבה פעילה לחברה. השינוי ייכנס לחיפוש אוטומטית כשהסחיבה תסתיים."}
    result = automation_service.ingest_now(company_id)
    return {"ok": True, "deferred": False, "published": bool(result.get("ok")),
            "ingest": {key: result.get(key) for key in ("ingested", "changes", "error", "candidate_pages", "candidate_products")}}
