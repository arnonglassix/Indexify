"""Opaque, revocable company-user sessions. Tokens are stored only as digests."""
import hashlib
import hmac
import secrets
import time
from http.cookies import SimpleCookie
from fastapi import HTTPException
from .portal_store import connection

COOKIE = 'holycow_session'
SESSION_SECONDS = 12 * 3600

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def credential_version(company_id, user_id):
    from .user_service import company_user_service
    with company_user_service._lock:
        row = company_user_service._load_tenant_users(company_id).get(user_id)
        if not row or not row.get('active', True):
            return None
        return digest(str(row.get('password_hash', '')) + ':' + str(row.get('password_salt', '')))

def issue(user):
    token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    expires = time.time() + SESSION_SECONDS
    version = credential_version(user.company_id, user.user_id)
    if not version:
        raise HTTPException(401, 'Account changed. Sign in again.')
    with connection() as db:
        db.execute('DELETE FROM sessions WHERE expires <= ?', (time.time(),))
        db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?)',
                   (digest(token), user.company_id, user.user_id, csrf, expires,
                    version))
    return token, csrf, expires

def token_from_headers(headers):
    cookie = SimpleCookie()
    try:
        cookie.load(headers.get('cookie', ''))
        return cookie[COOKIE].value if COOKIE in cookie else ''
    except Exception:
        return ''

def resolve(headers):
    from .user_service import company_user_service
    from .company_service import company_service
    token = token_from_headers(headers)
    if not token:
        return None
    with connection() as db:
        row = db.execute('SELECT * FROM sessions WHERE digest=? AND expires>?', (digest(token), time.time())).fetchone()
    if row:
        company = company_service.get_company_raw(row['company_id'])
        user = company_user_service.get_user(row['company_id'], row['user_id'])
        version = credential_version(row['company_id'], row['user_id'])
        if company and company.get('active', True) and user and user.active and version and hmac.compare_digest(version, row['credential_version']):
            return {'user': user, 'csrf': row['csrf'], 'expires_at': row['expires']}
    raise HTTPException(status_code=401, detail='User session expired. Sign in again.')

def revoke(headers):
    token = token_from_headers(headers)
    if token:
        with connection() as db:
            db.execute('DELETE FROM sessions WHERE digest=?', (digest(token),))

def revoke_user(company_id, user_id):
    with connection() as db:
        db.execute('DELETE FROM sessions WHERE company_id=? AND user_id=?', (company_id, user_id))

def check_origin(request):
    origin = request.headers.get('origin')
    if (origin and origin != str(request.base_url).rstrip('/')) or request.headers.get('sec-fetch-site') == 'cross-site':
        raise HTTPException(status_code=403, detail='Cross-site sign-in is not allowed')

def check_csrf(request, session):
    """`session` may be a callable returning the session. Safe reads never consult it,
    so callers on the hot path avoid a second session lookup per request."""
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        check_origin(request)
        resolved = session() if callable(session) else session
        if not hmac.compare_digest(request.headers.get('x-portal-csrf', ''), resolved['csrf']):
            raise HTTPException(status_code=403, detail='Session verification required. Refresh the page.')
