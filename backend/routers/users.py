"""Company users and team management router."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Header, Path, Query, Request

from ..core.security import API_KEY_HEADER, COMPANY_ADMIN_HEADER, SUPER_ADMIN_HEADER
from ..schemas.user import (
    CompanyLoginRequest,
    CompanyLoginResponse,
    CompanyUserCreate,
    CompanyUserRecord,
    CompanyUserUpdate,
)
from ..services.user_service import company_user_service

router = APIRouter(tags=["Company Users & Team Management"])


@router.get("/v1/admin/companies/{company_id}/users")
def list_company_users(
    company_id: str,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Lists all users belonging to this specific company."""
    cid = str(company_id or "").strip().lower()
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    users = company_user_service.list_users(cid)
    return {"ok": True, "company_id": cid, "users": [u.model_dump() for u in users], "total": len(users)}


@router.post("/v1/admin/companies/{company_id}/users")
def create_company_user(
    company_id: str,
    payload: CompanyUserCreate,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Creates a new user with an assigned role in this company."""
    cid = str(company_id or "").strip().lower()
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    try:
        user = company_user_service.create_user(cid, payload)
        return {"ok": True, "company_id": cid, "user": user.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/v1/admin/companies/{company_id}/users/{user_id}")
def update_company_user(
    company_id: str,
    user_id: str,
    payload: CompanyUserUpdate,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Updates user information, role, or active status."""
    cid = str(company_id or "").strip().lower()
    try:
        updated = company_user_service.update_user(cid, user_id, payload)
        return {"ok": True, "company_id": cid, "user": updated.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/v1/admin/companies/{company_id}/users/{user_id}")
def delete_company_user(
    company_id: str,
    user_id: str,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Deletes a user from the company."""
    cid = str(company_id or "").strip().lower()
    deleted = company_user_service.delete_user(cid, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    return {"ok": True, "company_id": cid, "user_id": user_id}


@router.post("/v1/auth/company-login")
def company_login(payload: CompanyLoginRequest):
    """Authenticates a user against their specific company partition."""
    user = company_user_service.authenticate(payload.company_id, payload.email, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password for this company")

    # In production/enterprise: signed JWT. For our backend token:
    import secrets
    session_token = f"tok_{secrets.token_urlsafe(32)}"

    return CompanyLoginResponse(
        ok=True,
        token=session_token,
        user=user,
        message=f"Welcome back, {user.full_name}!",
    )
