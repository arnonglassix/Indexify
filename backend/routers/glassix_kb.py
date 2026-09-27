"""A company's Glassix knowledge base connection: settings, a connection test, and pushes."""

from typing import Any, Dict, Optional, Union

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services.glassix_kb import GlassixConfigError, env_available, glassix_kb, missing_fields

router = APIRouter(tags=["Glassix knowledge base"])


class GlassixSettingsPayload(BaseModel):
    enabled: Optional[bool] = None
    workspace: Optional[str] = None
    # Blank keeps the saved value: the browser is never sent the secrets back.
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    user_name: Optional[str] = None
    lang: Optional[str] = None
    category_map: Optional[Union[Dict[str, str], str]] = None
    include_pages: Optional[bool] = None
    auto_push: Optional[bool] = None
    # Copy the server's GLASSIX_* settings into this company, server-side.
    import_env: bool = False
    company_id: Optional[str] = None


def _view(company_id: str) -> Dict[str, Any]:
    return {"ok": True, "config": glassix_kb.public_config(company_id), "status": glassix_kb.status(company_id),
            "env_available": env_available()}


@router.get("/v1/admin/companies/{company_id}/glassix-kb")
def get_glassix_settings(company_id: str):
    try:
        return _view(company_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/v1/admin/companies/{company_id}/glassix-kb")
def save_glassix_settings(company_id: str, payload: GlassixSettingsPayload):
    try:
        glassix_kb.save_config(company_id, payload.model_dump(exclude_unset=True, exclude={"company_id"}))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _view(company_id)


@router.post("/v1/admin/companies/{company_id}/glassix-kb/test")
def test_glassix_connection(company_id: str, payload: GlassixSettingsPayload):
    try:
        return glassix_kb.test_connection(company_id, payload.model_dump(exclude_unset=True, exclude={"company_id"}))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/v1/admin/companies/{company_id}/glassix-kb/push")
def push_to_glassix(company_id: str):
    try:
        config = glassix_kb.get_config(company_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not config["enabled"]:
        raise HTTPException(status_code=400, detail="הפעילו את Glassix API Knowledge Base ושמרו לפני דחיפה")
    if missing_fields(config):
        raise HTTPException(status_code=400, detail="חסרים: " + ", ".join(missing_fields(config)))
    started = glassix_kb.start_push(company_id)
    return {**_view(company_id), "started": started}


@router.post("/v1/admin/companies/{company_id}/glassix-kb/status/dismiss")
def dismiss_glassix_result(company_id: str):
    try:
        glassix_kb.dismiss_status(company_id)
        return _view(company_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
