"""Company users and team management router."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Header, Path, Query, Request, Response
from pydantic import BaseModel, Field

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

def guard_user_change(request, cid, user_id='', role=None, active=None, deleting=False):
    principal = request.state.principal
    if not principal.user_id: return
    target = company_user_service.get_user(cid, user_id) if user_id else None
    if principal.user_role != 'owner' and ((target and target.role.value == 'owner') or getattr(role, 'value', role) == 'owner'):
        raise HTTPException(403, 'Only an owner can manage company owners')
    loses_owner = deleting or active is False or (role is not None and getattr(role, 'value', role) != 'owner')
    if target and target.active and target.role.value == 'owner' and loses_owner:
        owners = [u for u in company_user_service.list_users(cid) if u.active and u.role.value == 'owner']
        if len(owners) <= 1: raise HTTPException(409, 'Keep at least one active company owner')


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
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Creates a new user with an assigned role in this company."""
    cid = str(company_id or "").strip().lower()
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    try:
        with company_user_service._lock:
            guard_user_change(request, cid, role=payload.role)
            user = company_user_service.create_user(cid, payload)
        return {"ok": True, "company_id": cid, "user": user.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/v1/admin/companies/{company_id}/users/{user_id}")
def update_company_user(
    company_id: str,
    user_id: str,
    payload: CompanyUserUpdate,
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Updates user information, role, or active status."""
    cid = str(company_id or "").strip().lower()
    try:
        with company_user_service._lock:
            guard_user_change(request, cid, user_id, payload.role, payload.active)
            updated = company_user_service.update_user(cid, user_id, payload)
        return {"ok": True, "company_id": cid, "user": updated.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/v1/admin/companies/{company_id}/users/{user_id}")
def delete_company_user(
    company_id: str,
    user_id: str,
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="x-api-key"),
    x_company_admin_key: Optional[str] = Header(default=None, alias="x-company-admin-key"),
):
    """Deletes a user from the company."""
    cid = str(company_id or "").strip().lower()
    with company_user_service._lock:
        guard_user_change(request, cid, user_id, deleting=True)
        deleted = company_user_service.delete_user(cid, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    return {"ok": True, "company_id": cid, "user_id": user_id}


from ..core.security import SlidingWindowRateLimiter, get_client_ip, normalize_company_scope
from ..services import session_service

login_limiter = SlidingWindowRateLimiter(max_requests=10, window_sec=900)
login_ip_limiter = SlidingWindowRateLimiter(max_requests=60, window_sec=900)

@router.post('/v1/auth/company-login')
def company_login(payload: CompanyLoginRequest, request: Request, response: Response):
    session_service.check_origin(request)
    cid = normalize_company_scope(payload.company_id)
    ip = get_client_ip(request)
    for limiter, identity in [(login_ip_limiter, ip), (login_limiter, f'{ip}:{cid}:{payload.email.lower()}')]:
        allowed, retry = limiter.check(identity)
        if not allowed:
            raise HTTPException(429, 'Too many sign-in attempts. Try again later.', headers={'Retry-After': str(retry)})
    from ..services.company_service import company_service
    company = company_service.get_company_raw(cid)
    user = company_user_service.authenticate(cid, payload.email, payload.password) if company and company.get('active', True) else None
    if not user:
        raise HTTPException(401, 'Invalid company, email or password')
    session_service.revoke(request.headers)
    token, csrf, expires = session_service.issue(user)
    response.set_cookie(session_service.COOKIE, token, max_age=session_service.SESSION_SECONDS,
                        httponly=True, secure=request.url.scheme == 'https', samesite='strict', path='/')
    response.headers['Cache-Control'] = 'no-store'
    request.state.company_id = cid
    return {'ok': True, 'user': user.model_dump(mode='json'), 'csrf': csrf, 'expires_at': expires}

@router.get('/v1/auth/session')
def current_session(request: Request, response: Response):
    session = session_service.resolve(request.headers)
    if not session:
        raise HTTPException(401, 'Sign in to continue')
    response.headers['Cache-Control'] = 'no-store'
    return {'ok': True, **session}

@router.post('/v1/auth/logout')
def logout(request: Request, response: Response):
    session_service.check_origin(request)
    if request.headers.get('x-portal-client') != '1':
        raise HTTPException(403, 'Portal client header required')
    session_service.revoke(request.headers)
    response.delete_cookie(session_service.COOKIE, path='/', httponly=True, samesite='strict')
    response.headers['Cache-Control'] = 'no-store'
    return {'ok': True}

class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)

@router.post('/v1/auth/password')
def change_password(payload: PasswordChange, request: Request, response: Response):
    session = session_service.resolve(request.headers)
    if not session:
        raise HTTPException(401, 'Sign in to continue')
    session_service.check_csrf(request, session)
    user = session['user']
    if not company_user_service.authenticate(user.company_id, user.email, payload.current_password):
        raise HTTPException(400, 'Current password is incorrect')
    company_user_service.update_user(user.company_id, user.user_id, CompanyUserUpdate(password=payload.new_password))
    response.delete_cookie(session_service.COOKIE, path='/')
    return {'ok': True}
