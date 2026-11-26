"""Windows host worker: guarded Chrome contexts, isolated per company/source.

Run via start-local-browser.ps1. It accepts private filesystem jobs only, never
opens a debugging/network listener and never logs credentials or page contents.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_browser_bootstrap import leaf_packages
leaf_packages(Path(__file__).resolve().parents[1])

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from backend.core.http_safety import public_address
from pipeline.crawler.browser_network import PublicBrowserProxy, request_headers, frame_details, related_origins
from pipeline.crawler.access import classify_block
from pipeline.crawler.local_browser import MAX_HTML, atomic, identity, read
from pipeline.crawler.source_session import scoped
from pipeline.source_auth import origin


class BrowserWorker:
    def __init__(self, state, profiles, playwright, *, headless=False):
        self.state, self.profiles, self.playwright = state, profiles, playwright
        self.contexts = {}
        self.visible = {}
        self.proxy = PublicBrowserProxy()
        self.headless = headless  # Isolated fixture testing only.

    def meta_path(self, spec):
        return self.state / 'sources' / (spec['key'] + '.json')

    def record(self, spec, state, **extra):
        previous = read(self.meta_path(spec))
        data = {'fingerprint': spec['fingerprint'], 'state': state, 'at': time.time(), **extra}
        if state == 'awaiting_user':
            data['prompt_id'] = (previous.get('prompt_id') if previous.get('state') == state
                                 and previous.get('fingerprint') == spec['fingerprint'] else uuid.uuid4().hex)
        atomic(self.meta_path(spec), data)
        return data

    def context(self, spec, visible=False):
        key = spec['key'] + spec['fingerprint']
        if key in self.contexts and visible and not self.visible.get(key):
            self.contexts.pop(key).close()
        if key in self.contexts:
            context = self.contexts[key]
            try:
                if context.pages:
                    return context
            except Exception:
                pass
            self.contexts.pop(key, None)
        # Bounded memory, without deleting any source's saved profile.
        while len(self.contexts) >= 2:
            old = next(iter(self.contexts))
            self.contexts.pop(old).close()
        public_address(spec['urls'][0])
        directory = self.profiles / spec['company'] / hashlib.sha256(key.encode()).hexdigest()[:32]
        context = self.playwright.chromium.launch_persistent_context(
            str(directory), channel='chrome', headless=self.headless or not visible, service_workers='block',
            chromium_sandbox=True,
            proxy=self.proxy.settings,
            args=['--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
        header = spec.get('access_header')
        if header:
            context._origin_headers = {origin(header['origin']): {header['name']: header['value']}}

        def same_source(route):
            request = route.request
            try:
                frame_url, main_frame = frame_details(request)
                original = request.all_headers()
                headers = request_headers(spec, request.url, request.method, request.resource_type,
                                          frame_url, main_frame, original)
            except Exception:
                headers = None
            if headers is None:
                route.abort()
            else:
                route.continue_() if headers == original else route.continue_(headers=headers)
        context.route('**/*', same_source)
        context.route_web_socket('**/*', lambda connection: connection.close())
        saved = read(self.state / 'sessions' / spec['company'] / (spec['key'] + '.json'), 2_100_000)
        if saved.get('fingerprint') == spec['fingerprint'] and 0 <= time.time() - saved.get('at', 0) < 86400:
            storage = scoped(saved.get('state', {}), {'login_url': spec['urls'][0]}, additional_origins=related_origins(spec))
            context.add_cookies(storage['cookies'])
            script = '(origins) => { for (const item of origins) if (location.origin === item.origin) for (const v of item.localStorage) localStorage.setItem(v.name, v.value); }'
            context.add_init_script('(' + script + ')(' + json.dumps(storage['origins']) + ')')
        def watch(page):
            def response_received(response):
                if response.request.resource_type == 'document' and response.frame == page.main_frame:
                    page._source_status = response.status
            page.on('response', response_received)
        context.on('page', watch)
        for page in context.pages:
            watch(page)
        self.contexts[key] = context
        self.visible[key] = visible
        return context

    def navigate(self, context, page, url, *, reload=False):
        public_address(url)
        context._request_deadline = time.monotonic() + 45
        try:
            page.goto(url, wait_until='domcontentloaded', timeout=30000)
            if reload:
                page.reload(wait_until='domcontentloaded', timeout=15000)
            page.wait_for_load_state('networkidle', timeout=10000)
        except Exception:
            # A rendered security page is a truthful blocked result, not success.
            pass
        finally:
            context._request_deadline = None

    def check(self, spec, page):
        markup = page.content()
        if len(markup.encode()) > MAX_HTML or origin(page.url) != origin(spec['urls'][0]) or self.configuration_failed(page):
            return False, 0
        status_code = getattr(page, '_source_status', 200)
        if not 200 <= status_code < 300 or classify_block(status_code, markup):
            return False, 0
        if page.locator("input[type='password']").first.is_visible():
            return False, 0
        indicator = (spec.get('auth') or {}).get('success_indicator')
        if indicator and not page.locator(indicator).first.is_visible():
            return False, 0
        soup = BeautifulSoup(markup, 'lxml')
        for element in soup.select('script,style,nav,header,footer'):
            element.decompose()
        words = len(soup.get_text(' ', strip=True).split())
        login = (spec.get('auth') or {}).get('login_url') or spec['urls'][0]
        article = bool(soup.select_one('article')) or page.url.rstrip('/') != login.rstrip('/')
        return bool(article and words >= max(25, int(spec.get('min_words') or 25))), words

    def configuration_failed(self, page):
        try:
            return page.get_by_text('Failed to load configuration', exact=True).first.is_visible()
        except Exception:
            return False

    def handle(self, request):
        spec, action = request['spec'], request['action']
        if spec['key'] != identity(spec['company'], spec['source']) or not re.fullmatch('[a-f0-9]{64}', spec['fingerprint']):
            raise ValueError('Invalid scope')
        if action not in {'open', 'verify', 'fetch', 'close'}:
            raise ValueError('Invalid action')
        if action == 'close':
            key = spec['key'] + spec['fingerprint']
            context = self.contexts.pop(key, None)
            if context:
                context.close()
            previous = read(self.meta_path(spec))
            if previous.get('fingerprint') != spec['fingerprint'] or previous.get('state') != 'verified':
                self.record(spec, 'closed')
            else:
                self.record(spec, 'verified', verified_at=previous['verified_at'], words=previous.get('words', 0))
            return {'ok': True, 'state': 'closed'}
        meta = read(self.meta_path(spec))
        ready = meta.get('fingerprint') == spec['fingerprint'] and meta.get('state') == 'verified' and time.time() - meta.get('verified_at', 0) < 86400
        context = self.context(spec, visible=action != 'fetch' or not ready)
        page = context.pages[0] if context.pages else context.new_page()
        if action == 'open':
            failed_configuration = self.configuration_failed(page)
            if page.url == 'about:blank' or failed_configuration:
                self.navigate(context, page, (spec.get('auth') or {}).get('login_url') or spec['urls'][0], reload=failed_configuration)
            page.bring_to_front()
            self.record(spec, 'awaiting_user')
            return {'ok': True, 'state': 'awaiting_user'}
        if action == 'verify':
            good, words = self.check(spec, page)
            if not good:
                self.record(spec, 'awaiting_user')
                return {'ok': False, 'state': 'awaiting_user'}
            # Export only this source's state for tenant backups. The Chrome
            # profile itself stays in per-user AppData outside the repository.
            auth = {'login_url': spec['urls'][0]}
            state = scoped(context.storage_state(), auth, additional_origins=related_origins(spec))
            if len(json.dumps(state).encode()) > 2_000_000:
                raise ValueError('Storage state is too large')
            atomic(self.state / 'sessions' / spec['company'] / (spec['key'] + '.json'),
                   {'fingerprint': spec['fingerprint'], 'at': time.time(), 'state': state})
            self.record(spec, 'verified', words=words, verified_at=time.time())
            return {'ok': True, 'state': 'verified', 'words': words}
        url = request.get('url', '')
        if origin(url) != origin(spec['urls'][0]):
            raise ValueError('Cross-source navigation refused')
        if not ready:
            if meta.get('state') != 'awaiting_user' or meta.get('fingerprint') != spec['fingerprint']:
                self.navigate(context, page, (spec.get('auth') or {}).get('login_url') or spec['urls'][0])
                page.bring_to_front()
                self.record(spec, 'awaiting_user')
            return {'ok': False, 'state': 'awaiting_user'}
        self.navigate(context, page, url)
        good, words = self.check(spec, page)
        if not good:
            if not self.visible.get(spec['key'] + spec['fingerprint']):
                context = self.context(spec, visible=True)
                page = context.pages[0] if context.pages else context.new_page()
                self.navigate(context, page, url)
            self.record(spec, 'awaiting_user')
            page.bring_to_front()
            return {'ok': False, 'state': 'awaiting_user'}
        storage = scoped(context.storage_state(), {'login_url': spec['urls'][0]}, additional_origins=related_origins(spec))
        if len(json.dumps(storage).encode()) <= 2_000_000:
            atomic(self.state / 'sessions' / spec['company'] / (spec['key'] + '.json'),
                   {'fingerprint': spec['fingerprint'], 'at': time.time(), 'state': storage})
        self.record(spec, 'verified', verified_at=time.time(), words=words)
        return {'ok': True, 'html': page.content(), 'cookies': storage['cookies']}


def run(state, profiles):
    state.mkdir(parents=True, exist_ok=True)
    # One worker owns all Chrome contexts; Playwright never crosses threads.
    lock = (state / 'service.lock').open('a+b')
    if os.name == 'nt':
        import msvcrt
        lock.seek(0)
        if not lock.read(1):
            lock.write(b'1'); lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stop = threading.Event()

    def heartbeat():
        while not stop.is_set():
            try:
                atomic(state / 'heartbeat.json', {'at': time.time(), 'pid': os.getpid(), 'version': 1})
            except OSError:
                # A transient Windows file lock must not permanently kill liveness.
                pass
            stop.wait(5)
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            worker = BrowserWorker(state, profiles, playwright)
            requests = state / 'requests' / 'local'
            requests.mkdir(parents=True, exist_ok=True)
            while True:
                for path in list(requests.glob('*.json'))[:10]:
                    if not re.fullmatch(r'[a-f0-9]{32}\.json', path.name):
                        continue
                    request = read(path)
                    path.unlink(missing_ok=True)
                    if request.get('id') != path.stem or not 0 <= time.time() - request.get('created', 0) < 90:
                        continue
                    try:
                        from pipeline.crawler.browser_backoff import remaining, path as budget_path
                        wait = remaining(state, request['spec']) if request.get('action') != 'close' else 0
                        if (state / 'cancelled' / path.name).exists():
                            answer = {'ok': False, 'state': 'failed', 'reason': 'request_expired'}
                        elif wait:
                            answer = {'ok': False, 'state': 'blocked', 'retry_after': wait}
                        else:
                            atomic(state / 'acknowledged' / path.name,
                                   {'at': time.time(), 'budget': budget_path(state, request['spec']).stem})
                            answer = worker.handle(request)
                    except Exception:
                        # Never write browser traces, cookies, fills or URLs to diagnostics.
                        answer = {'ok': False, 'state': 'failed'}
                        try:
                            worker.record(request['spec'], 'failed')
                        except Exception:
                            pass
                    finally:
                        (state / 'acknowledged' / path.name).unlink(missing_ok=True)
                    atomic(state / 'responses' / path.name, answer)
                # Expired command/HTML responses are ephemeral IPC, never profiles.
                for path in (state / 'responses').glob('*.json'):
                    if re.fullmatch(r'[a-f0-9]{32}\.json', path.name) and time.time() - path.stat().st_mtime > 300:
                        path.unlink(missing_ok=True)
                time.sleep(.5)
    finally:
        stop.set()
        lock.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', required=True)
    parser.add_argument('--profiles', required=True)
    arguments = parser.parse_args()
    run(Path(arguments.state).resolve(), Path(arguments.profiles).resolve())
