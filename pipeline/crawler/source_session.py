"""Private browser session cache, partitioned by tenant/source and login identity."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

from ..source_auth import origin

MAX_AGE = 24 * 3600


def session_path(source):
    cid = os.environ.get('CATALOG_COMPANY_ID', '')
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,99}', cid):
        return None  # An unscoped CLI crawl never reuses another company's login.
    key = hashlib.sha256(source.encode()).hexdigest()
    return Path(os.environ.get('GLASSIX_STATE_ROOT', './state')) / 'auth_sessions' / 'companies' / cid / f'{key}_browser.json'


def fingerprint(auth):
    return hashlib.sha256(json.dumps(auth, sort_keys=True).encode()).hexdigest()


def read(path, auth):
    if path is None:
        return None
    try:
        if path.stat().st_size > 2_000_000:
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['identity'] != fingerprint(auth) or not 0 <= time.time() - data['saved_at'] < MAX_AGE:
            return None
        return scoped(data['state'], auth)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def scoped(state, auth, *, additional_origins=()):
    destinations = {origin(auth['login_url']), *(origin(value) for value in additional_origins)}
    # Narrow parent-domain cookies to the intended source host when restored.
    cookies = []
    for cookie in state.get('cookies', []):
        domain = str(cookie.get('domain', '')).lstrip('.')
        for _, host, _ in sorted(destinations):
            if domain and (host == domain or host.endswith('.' + domain)):
                cookies.append({**cookie, 'domain': host})
    origins = [item for item in state.get('origins', []) if origin(item.get('origin')) in destinations]
    return {'cookies': cookies, 'origins': origins}


def save(path, auth, context):
    if path is None:
        return
    state = scoped(context.storage_state(), auth)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + uuid.uuid4().hex + '.tmp')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            json.dump({'identity': fingerprint(auth), 'saved_at': time.time(), 'state': state}, handle)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
