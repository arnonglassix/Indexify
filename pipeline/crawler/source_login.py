"""Login in the crawl's own browser so SPA local/session storage remains usable."""
import json
import time
from urllib.parse import urlsplit

from ..source_auth import SourceLoginError, origin
from . import source_session
from .access import SourceAccessError, is_security_verification, ray_id, require_source_content


def _feedback(state, error=None):
    # Fixed fields only: never include credentials, request bodies or exceptions.
    # A block adds its kind and Ray ID, which the site's administrator looks up.
    event = {'event': 'source_auth', 'state': state}
    if isinstance(error, SourceAccessError):
        event.update(block=error.kind, ray_id=error.ray_id)
    print(json.dumps(event), flush=True)


def _wait_for_access(page):
    # Let the website finish its own automatic verification. Do not solve a
    # challenge or treat its "successful" placeholder as an authenticated page.
    for _ in range(20):
        content = page.content()
        if not is_security_verification(content):
            return
        page.wait_for_timeout(500)
    require_source_content(page.content())


def login(browser, auth, session, *, state_path=None):
    page, context = browser._page, browser._context
    destination = origin(auth['login_url'])

    def scoped_request(route):
        request = route.request
        # Scripts/images may be served by a CDN. Credential-bearing requests may not.
        headers = request.all_headers()
        sensitive = request.resource_type in {'document', 'xhr', 'fetch'} or request.method not in {'GET', 'HEAD', 'OPTIONS'} or bool(headers.get('authorization'))
        if sensitive and origin(request.url) != destination:
            route.abort()
        else:
            route.fallback()

    context.route('**/*', scoped_request)
    context._request_deadline = time.monotonic() + 90
    _feedback('connecting')
    username = auth.get('username_selector') or "input[autocomplete='username'], input[name='username'], input[name='email'], input[name='user'], input[type='email'], input[type='text']"
    password = auth.get('password_selector') or "input[type='password']"
    submit = auth.get('submit_selector') or "button[type='submit'], input[type='submit'], button:has-text('כניסה'), button:has-text('התחבר'), button:has-text('Login'), button:has-text('Sign in')"
    try:
        restored = False
        saved = source_session.read(state_path, auth)
        if saved:
            context.add_cookies(saved['cookies'])
            page.goto(auth['login_url'], wait_until='networkidle', timeout=30000)
            _wait_for_access(page)
            if origin(page.url) == destination:
                values = next((item.get('localStorage', []) for item in saved['origins'] if origin(item['origin']) == destination), [])
                page.evaluate('(values) => { for (const item of values) localStorage.setItem(item.name, item.value); }', values)
                page.reload(wait_until='networkidle', timeout=30000)
                _wait_for_access(page)
                restored = not page.locator(password).first.is_visible()
                if auth.get('success_indicator'):
                    restored = restored and page.locator(auth['success_indicator']).first.is_visible()
        if not restored:
            if saved:
                context.clear_cookies()
                if origin(page.url) == destination:
                    page.evaluate('() => { localStorage.clear(); sessionStorage.clear(); }')
            page.goto(auth['login_url'], wait_until='domcontentloaded', timeout=30000)
            _wait_for_access(page)
            page.locator(password).first.wait_for(state='visible', timeout=15000)
            if origin(page.url) != destination:
                raise ValueError('Unexpected login destination')
            form = page.locator(password).first.locator('xpath=ancestor::form[1]')
            scope = form if form.count() else page
            scope.locator(username).first.fill(auth['username'])
            page.locator(password).first.fill(auth['password'])
            _feedback('submitting')
            (page if auth.get('submit_selector') else scope).locator(submit).first.click(timeout=10000)
            if auth.get('success_indicator'):
                page.locator(auth['success_indicator']).first.wait_for(state='visible', timeout=15000)
            page.locator(password).first.wait_for(state='hidden', timeout=15000)
            page.wait_for_load_state('networkidle', timeout=15000)
            if page.locator(password).first.is_visible():
                raise ValueError('Login rejected')
        if origin(page.url) != destination:
            raise ValueError('Unexpected login destination')
        _wait_for_access(page)
        if not page.locator('body').inner_text(timeout=5000).strip():
            raise ValueError('Empty page cannot verify sign-in')
        source_session.save(state_path, auth, context)
        # Keep proper cookie domains; never copy a cookie as an unscoped name/value.
        for cookie in context.cookies():
            domain = cookie.get('domain', '').lstrip('.')
            host = urlsplit(auth['login_url']).hostname
            if domain and (host == domain or host.endswith('.' + domain)):
                session.cookies.set(cookie['name'], cookie['value'], domain=host,
                                    path=cookie.get('path', '/'), secure=cookie.get('secure', False))
    except SourceAccessError as exc:
        _feedback('blocked', exc)
        raise
    except Exception:
        try:
            blocked = is_security_verification(page.content())
        except Exception:
            blocked = False
        if blocked:
            error = SourceAccessError('challenge', ray_id(page.content()))
            _feedback('blocked', error)
            raise error from None
        _feedback('failed')
        # Playwright errors can contain fill values: do not log or propagate them.
        raise SourceLoginError('ההתחברות למקור נכשלה. בדקו את הפרטים; אם נדרש אימות נוסף, הסחיבה נעצרת.') from None
    finally:
        context._request_deadline = None
    browser._login_password_selector = password
    _feedback('reused' if restored else 'authenticated')
    return {'reused': restored}
