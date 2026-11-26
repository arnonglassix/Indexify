"""Source-owned login settings. Passwords are write-only in portal responses."""
import re
from copy import deepcopy
from urllib.parse import urlsplit


class SourceLoginError(RuntimeError):
    """Safe, actionable failure; never includes credentials or browser traces."""


def auth_enabled(auth):
    return isinstance(auth, dict) and auth.get('enabled', bool(auth.get('login_url') and auth.get('username'))) and auth.get('auth_mode', 'form') != 'none'


def origin(url):
    parsed = urlsplit(str(url or ''))
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('כתובת ההתחברות אינה תקינה')
    return parsed.scheme, parsed.hostname.lower(), parsed.port or (443 if parsed.scheme == 'https' else 80)


def normalize_auth(auth, urls, previous=None, *, allow_incomplete=False):
    if not auth_enabled(auth):
        return None
    value = {key: str(auth.get(key) or '').strip() for key in (
        'login_url', 'username', 'username_selector', 'password_selector', 'submit_selector', 'success_indicator')}
    value['login_url'] = value['login_url'] or (urls[0] if urls else '')
    destination = origin(value['login_url'])
    if not urls or destination != origin(urls[0]):
        raise ValueError('כתובת ההתחברות חייבת להיות באותו אתר של מקור הידע')
    value['password'] = str(auth.get('password') or '')
    if not value['password'] and previous and previous.get('username') == value['username'] and origin(previous.get('login_url')) == destination:
        value['password'] = str(previous.get('password') or '')
    if not allow_incomplete and (not value['username'] or not value['password']):
        raise ValueError('יש להזין שם משתמש וסיסמה למקור שדורש התחברות')
    value.update(enabled=True, auth_mode='form')
    return value


_ACCESS_HEADER_NAME = re.compile(r'^X-[A-Za-z0-9-]{1,60}$')
_ACCESS_HEADER_VALUE = re.compile(r'^[\x21-\x7e]{16,256}$')


def normalize_access_header(value, urls, previous=None):
    """The header a site's owner lets through their firewall (e.g. a Cloudflare WAF
    skip rule). It is sent only to the exact origin of the source's first address,
    and, like a password, never returned by the portal."""
    if not isinstance(value, dict) or not str(value.get('name') or '').strip():
        return None
    name = str(value['name']).strip()
    if not _ACCESS_HEADER_NAME.match(name):
        raise ValueError('שם כותרת הגישה חייב להתחיל ב-X- ולהכיל אותיות באנגלית, ספרות ומקפים בלבד')
    if not urls:
        raise ValueError('כותרת גישה דורשת כתובת מקור')
    scheme, host, port = origin(urls[0])
    # The network guard compares origins by their IDNA (ASCII) host name.
    destination = f"{scheme}://{host.encode('idna').decode('ascii')}:{port}"
    secret = str(value.get('value') or '').strip()
    if (not secret and isinstance(previous, dict) and str(previous.get('name') or '').lower() == name.lower()
            and previous.get('origin') == destination):
        secret = str(previous.get('value') or '')
    if not _ACCESS_HEADER_VALUE.match(secret):
        raise ValueError('ערך כותרת הגישה חייב להכיל 16 עד 256 תווים באנגלית, ספרות או סימנים, ללא רווחים')
    return {'name': name, 'value': secret, 'origin': destination}


def public_source(record):
    """Do not return saved secrets, including legacy calibration recipe copies."""
    value = deepcopy(record)
    def clean(item):
        if isinstance(item, dict):
            for key, child in list(item.items()):
                if key == 'auth_config' and isinstance(child, dict):
                    child['password_set'] = bool(child.pop('password', '') or child.get('password_set'))
                if key == 'access_header' and isinstance(child, dict):
                    child['value_set'] = bool(child.pop('value', '') or child.get('value_set'))
                clean(child)
        elif isinstance(item, list):
            for child in item:
                clean(child)
    clean(value)
    auth = value.get('auth_config') if isinstance(value, dict) else None
    if auth_enabled(auth) and (not auth.get('username') or not auth.get('password_set')):
        value['last_run_status'] = 'credentials_required'
    return value
