"""Private file bridge to the user's local, source-scoped browser worker.

No network listener, public debugging port, or portal credential fallback.
Only the authenticated backend and its crawler write commands in STATE_ROOT.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

from ..source_auth import SourceLoginError, normalize_auth

MAX_HTML = 8_000_000


def root():
    return Path(os.environ.get('GLASSIX_STATE_ROOT', './state')) / 'local_browser'


def identity(company, source):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,99}', company):
        raise ValueError('Invalid company scope')
    return hashlib.sha256((company + '\0' + source).encode()).hexdigest()


def specification(company, cfg):
    value = {'company': company, 'source': cfg.name, 'urls': cfg.start_urls,
             'auth': normalize_auth(cfg.auth_config, cfg.start_urls, allow_incomplete=True) or {}, 'min_words': cfg.min_words,
             'access_header': getattr(cfg, 'access_header', None)}
    value['key'] = identity(company, cfg.name)
    value['fingerprint'] = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    return value


def atomic(path, data, *, owner=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + uuid.uuid4().hex + '.tmp')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            # Backend runs as root; the isolated Byparr worker runs as UID 1000.
            # Transfer only its command file, retaining private 0600 permissions.
            if owner is not None and hasattr(os, 'fchown') and os.geteuid() == 0:
                os.fchown(handle.fileno(), owner, owner)
            json.dump(data, handle, ensure_ascii=False)
        for attempt in range(5):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.05)
    finally:
        temporary.unlink(missing_ok=True)


def read(path, limit=65536):
    try:
        if path.stat().st_size > limit:
            return {}
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def status(spec):
    from .browser_backoff import remaining
    heartbeat = read(root() / 'heartbeat.json')
    available = 0 <= time.time() - heartbeat.get('at', 0) < 20
    data = read(root() / 'sources' / (spec['key'] + '.json'))
    if data.get('fingerprint') != spec['fingerprint']:
        data = {}
    automatic = read(root() / 'byparr_sources' / (spec['key'] + '.json'))
    if automatic.get('fingerprint') == spec['fingerprint'] and automatic.get('at', 0) > data.get('at', 0):
        data = automatic
    if data.get('state') == 'verified' and time.time() - data.get('verified_at', 0) > 86400:
        data = {**data, 'state': 'expired'}
    if data.get('state') == 'loading' and time.time() - data.get('at', 0) > 110:
        data = {**data, 'state': 'failed', 'reason': 'request_expired'}
    byparr = read(root() / 'byparr-heartbeat.json')
    return {'available': available, 'byparr_available': 0 <= time.time() - byparr.get('at', 0) < 20,
            'state': data.get('state', 'not_opened'),
            'engine': data.get('engine', 'local'),
            'reason': data.get('reason', ''), 'retry_after': remaining(root(), spec),
            'stage': data.get('stage', ''), 'authentication': data.get('authentication', 'unconfirmed'),
            'prompt_id': data.get('prompt_id', ''), 'words': data.get('words', 0), 'updated_at': data.get('at', 0)}


def enqueue(spec, action, url='', engine='local'):
    from .browser_backoff import remaining, path as budget_path
    wait = remaining(root(), spec) if action != 'close' else 0
    if wait:
        raise SourceLoginError('הגישה למקור בהשהיה כדי למנוע ניסיונות חוזרים. נותרו ' + str(wait) + ' שניות.')
    if engine not in {'local', 'byparr'} or not status(spec)['byparr_available' if engine == 'byparr' else 'available']:
        raise SourceLoginError('שירות הדפדפן המקומי אינו פועל. הפעילו את קיצור הדרך של Indexify.')
    job = uuid.uuid4().hex
    budget = budget_path(root(), spec).stem
    if action != 'close':
        for queued in (root() / 'requests').glob('*/*.json'):
            data = read(queued)
            if data.get('action') == 'close' or time.time() - data.get('created', 0) > 90:
                continue
            if data.get('spec', {}).get('urls') and budget_path(root(), data['spec']).stem == budget:
                raise SourceLoginError('כבר ממתינה בקשה למקור זה. המתינו לתוצאה.')
        for active in (root() / 'acknowledged').glob('*.json'):
            data = read(active)
            if data.get('budget') == budget and time.time() - data.get('at', 0) < 100:
                raise SourceLoginError('כבר מתבצעת בקשה למקור זה. המתינו לתוצאה.')
    atomic(root() / 'requests' / engine / (job + '.json'),
           {'id': job, 'created': time.time(), 'action': action, 'spec': spec, 'url': url},
           owner=1000 if engine == 'byparr' else None)
    return job


def result(job):
    if not re.fullmatch('[a-f0-9]{32}', job):
        return {}
    return read(root() / 'responses' / (job + '.json'), MAX_HTML + 2_100_000)


def call(spec, action, url='', timeout=65, engine='local'):
    job = enqueue(spec, action, url, engine=engine)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = result(job)
        if response:
            (root() / 'responses' / (job + '.json')).unlink(missing_ok=True)
            return response
        time.sleep(.2)
    atomic(root() / 'cancelled' / (job + '.json'), {'at': time.time()},
           owner=1000 if engine == 'byparr' else None)
    (root() / 'requests' / engine / (job + '.json')).unlink(missing_ok=True)
    raise SourceLoginError('הדפדפן המקומי לא השיב בזמן. בדקו את חלון המקור ונסו שוב.')


class LocalBrowserSession:
    _page = None
    _context = None

    def __init__(self, cfg, stop_path=None):
        self.spec = specification(os.environ.get('CATALOG_COMPANY_ID', ''), cfg)
        self.stop_path = stop_path
        self.cookies = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        # The dedicated connection remains owned by this source for later runs.
        pass

    def fetch_html(self, url):
        from .source_login import _feedback
        # One bounded automatic Byparr attempt, then the saved/manual Chrome
        # connection. No retry loop that repeatedly solves or opens windows.
        if status(self.spec)['byparr_available']:
            _feedback('automatic_browser')
            try:
                response = call(self.spec, 'fetch', url, engine='byparr', timeout=105)
            except SourceLoginError:
                # An unknown/late automatic result must not trigger extra traffic.
                raise
            if response.get('retry_after'):
                raise SourceLoginError('הניסיון האוטומטי נעצר כדי למנוע בקשות חוזרות לאתר. יש להמתין לפחות ' + str(response['retry_after']) + ' שניות לפני ניסיון נוסף.')
            if response.get('block') in {'waf_rule', 'rate_limited', 'ip_or_country'}:
                from .access import SourceAccessError
                error = SourceAccessError(response['block'], response.get('ray_id', ''))
                _feedback('blocked', error)
                raise error
            if response.get('ok') and isinstance(response.get('html'), str):
                self.cookies = response.get('cookies', [])
                _feedback('content_verified')
                return response['html']
        deadline = time.monotonic() + 300
        prompted = False
        while time.monotonic() < deadline:
            if self.stop_path and Path(self.stop_path).exists():
                raise SourceLoginError('הסחיבה נעצרה בזמן ההמתנה להתחברות ידנית.')
            response = call(self.spec, 'fetch', url)
            if response.get('ok') and isinstance(response.get('html'), str):
                self.cookies = response.get('cookies', [])
                _feedback('reused')
                return response['html']
            if response.get('state') != 'awaiting_user':
                raise SourceLoginError('הגישה דרך הדפדפן המקומי נכשלה. בדקו את חלון המקור.')
            if not prompted:
                _feedback('manual_required')
                prompted = True
            time.sleep(2)
        raise SourceLoginError('לא הושלם אימות ידני בזמן. החיבור נשמר; אפשר לנסות שוב.')
