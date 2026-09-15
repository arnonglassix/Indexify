"""Remove or correct a crawled page or product, so it stays that way through re-crawls."""

from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..services import curation_service
from ..services.company_publish import publish_company
from ..services.curation_service import CurationError

router = APIRouter(tags=["Curation"])


class CurationPayload(BaseModel):
    kind: Literal["page", "product"]
    key: str
    action: Literal["remove", "restore", "edit", "revert"]
    fields: Optional[Dict[str, Any]] = None
    label: str = ""
    vendor: str = ""
    company_id: Optional[str] = None


def _company(request: Request) -> str:
    company_id = request.state.company_id or ""
    if not company_id:
        raise HTTPException(status_code=400, detail="Open a company to change its data")
    return company_id


@router.get("/v1/admin/curation")
def get_curation(request: Request):
    try:
        return {"ok": True, **curation_service.load(_company(request))}
    except CurationError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))


@router.post("/v1/admin/curation")
def curate_item(request: Request, payload: CurationPayload):
    company_id = _company(request)
    try:
        # Through the history adapter, so the change is recorded with who made it.
        entry = curation_service.curation_history.record_action(
            company_id, payload.kind, payload.key, payload.action,
            fields=payload.fields, label=payload.label, vendor=payload.vendor)
    except CurationError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    published = publish_company(company_id)
    return {"ok": True, "entry": entry, **{key: value for key, value in published.items() if key != "ok"}}
