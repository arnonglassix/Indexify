"""Byparr adapter with isolated, durable sessions and guarded public networking.

Runs in the official Byparr image; no API/debug port is exposed. Upstream's
ordinary /v1 endpoint creates a fresh context per request, so Indexify owns
explicit per-source context lifetimes instead of pretending it supports sessions.
"""
import asyncio
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, '/indexify')
sys.path.insert(0, '/app')
from source_browser_bootstrap import leaf_packages
leaf_packages(Path('/indexify'))

from bs4 import BeautifulSoup
from pipeline.crawler.browser_network import PublicBrowserProxy, request_headers, frame_details, related_origins
from pipeline.crawler.access import classify_block
from pipeline.crawler import browser_backoff
from pipeline.crawler.browser_jobs import execute
from pipeline.crawler.local_browser import MAX_HTML, atomic, identity, read
from pipeline.crawler.source_session import scoped
from pipeline.source_auth import origin
from src.endpoints import challenge_present, solve_challenge
from src.utils import TimeoutTimer, get_browser

logging.disable(logging.CRITICAL)  # Upstream exception/URL logging may contain secrets.
STATE = Path('/jobs')


async def navigate(dep, url, *, navigation_timeout=25000, challenge_timeout=15, render_timeout=6000):
    response = await dep.page.goto(url, wait_until='domcontentloaded', timeout=navigation_timeout)
    if await challenge_present(dep.page):
        await solve_challenge(dep.page, TimeoutTimer(duration=challenge_timeout))
    # Live apps keep polling and CAPTCHA frames keep connections open. Their
    # network-idle state is unrelated to whether the login/content has rendered.
    try:
        if not render_timeout:
            return response
        await dep.page.wait_for_function('''() => {
            const password = document.querySelector('input[type=password]');
            return (password && password.getClientRects().length > 0)
                || document.querySelector('article')
                || (document.body && document.body.innerText.trim().split(/\\s+/).length >= 25)
                || (document.body && document.body.innerText.includes('Failed to load configuration'));
        }''', timeout=render_timeout)
    except Exception:
        pass
    return response


async def guard(context, spec):
    async def handle(route):
        try:
            request = route.request
            frame_url, main_frame = frame_details(request)
            original = await request.all_headers()
            headers = await asyncio.to_thread(request_headers, spec, request.url, request.method,
                request.resource_type, frame_url, main_frame, original,
                verification_origin=getattr(context, '_source_verification_origin', None))
            if headers is None:
                denied = getattr(context, '_source_denied_requests', [])
                if len(denied) < 20:
                    denied.append({'host': origin(request.url)[1], 'kind': request.resource_type, 'method': request.method})
                context._source_denied_requests = denied
                await route.abort()
                return
            if headers == original:
                await route.continue_()
            else:
                await route.continue_(headers=headers)
        except Exception:
            await route.abort()
    async def close_socket(connection):
        await connection.close()
    await context.route('**/*', handle)
    await context.route_web_socket('**/*', close_socket)


class Worker:
    def __init__(self):
        self.sessions = {}
        self.session_times = {}
        self.proxy = PublicBrowserProxy()

    def progress(self, spec, stage):
        atomic(STATE / 'byparr_sources' / (spec['key'] + '.json'),
               {'fingerprint': spec['fingerprint'], 'state': 'loading', 'stage': stage,
                'engine': 'byparr', 'at': time.time()})

    async def session(self, spec):
        key = spec['key'] + spec['fingerprint']
        if key in self.sessions and time.time() - self.session_times.get(key, 0) < 86400:
            return self.sessions[key][1]
        # The crawl dispatches one source at a time. Persist and evict before
        # another Firefox instance so small desktops do not exhaust process RAM.
        while len(self.sessions) >= 1:
            previous = next(iter(self.sessions))
            generator, _ = self.sessions.pop(previous)
            self.session_times.pop(previous, None)
            await asyncio.wait_for(generator.aclose(), timeout=10)
        proxy = self.proxy.settings
        generator = get_browser(x_proxy_server=proxy['server'], x_proxy_username=proxy['username'], x_proxy_password=proxy['password'])
        dep = await anext(generator)
        await guard(dep.context, spec)
        def response_received(response):
            if response.status in {429, 503}:
                dep.page._source_retry_after = max(getattr(dep.page, '_source_retry_after', 0),
                    browser_backoff.retry_seconds(response.headers.get('retry-after')))
            if response.request.resource_type == 'document' and response.frame == dep.page.main_frame:
                dep.page._source_status = response.status
            if (response.status == 403 and response.headers.get('cf-mitigated') == 'challenge'
                    and origin(response.url) in {origin(value) for value in related_origins(spec)}):
                dep.page._source_backend_challenge = True
        dep.page.on('response', response_received)
        saved = read(STATE / 'byparr_sessions' / spec['company'] / (key + '.json'), 2_100_000)
        if not (saved.get('fingerprint') == spec['fingerprint'] and 0 <= time.time() - saved.get('at', 0) < 86400):
            # A source connection verified once in the dedicated local window
            # can seed automatic Byparr on later runs. Never import raw profiles.
            saved = read(STATE / 'sessions' / spec['company'] / (spec['key'] + '.json'), 2_100_000)
        if saved.get('fingerprint') == spec['fingerprint'] and 0 <= time.time() - saved.get('at', 0) < 86400:
            storage = scoped(saved.get('state', {}), {'login_url': spec['urls'][0]}, additional_origins=related_origins(spec))
            await dep.context.add_cookies(storage['cookies'])
            script = '(origins) => { for (const item of origins) if (location.origin === item.origin) for (const v of item.localStorage) localStorage.setItem(v.name, v.value); }'
            await dep.context.add_init_script('(' + script + ')(' + json.dumps(storage['origins']) + ')')
        self.sessions[key] = (generator, dep)
        self.session_times[key] = time.time()
        return dep

    async def verify_backend(self, dep, spec):
        origins = related_origins(spec)
        if not origins:
            return False
        page = await dep.context.new_page()
        dep.context._source_verification_origin = origin(origins[0])
        try:
            await navigate(SimpleNamespace(page=page),
                origins[0] + '/Services/API/v4/API.asmx/GetSessionDetails',
                navigation_timeout=12000, challenge_timeout=12, render_timeout=0)
            return not await challenge_present(page)
        except Exception as exc:
            dep.page._source_verification_error = type(exc).__name__
            return False
        finally:
            dep.context._source_verification_origin = None
            await page.close()

    async def fetch(self, request):
        spec = request['spec']
        if spec['key'] != identity(spec['company'], spec['source']) or not re.fullmatch('[a-f0-9]{64}', spec['fingerprint']):
            raise ValueError('Scope refused')
        url = request.get('url', '')
        if request.get('action') != 'fetch' or origin(url) != origin(spec['urls'][0]):
            raise ValueError('Navigation refused')
        dep = await self.session(spec)
        dep.context._request_deadline = time.monotonic() + 55
        auth = spec.get('auth') or {}
        target = auth.get('login_url') or url
        dep.page._source_backend_challenge = False
        dep.page._source_retry_after = 0
        dep.page._source_verification_error = ''
        dep.context._source_denied_requests = []
        self.progress(spec, 'loading_page')
        navigation = await navigate(dep, target)
        if getattr(dep.page, '_source_backend_challenge', False):
            self.progress(spec, 'security_verification')
            if not await self.verify_backend(dep, spec):
                return {'ok': False, 'state': 'blocked', 'block': 'challenge',
                        'diagnostics': {'verification_error': dep.page._source_verification_error,
                                        'refused_requests': dep.context._source_denied_requests}}
            # A bootstrap error changes the SPA hash; perform a real reload.
            dep.page._source_backend_challenge = False
            await dep.page.goto(target, wait_until='domcontentloaded', timeout=12000)
            await dep.page.reload(wait_until='domcontentloaded', timeout=12000)
            navigation = await navigate(dep, target, navigation_timeout=12000)
            if dep.page._source_backend_challenge:
                return {'ok': False, 'state': 'blocked', 'block': 'challenge', 'reason': 'backend_challenge'}
        if dep.page._source_retry_after:
            return {'ok': False, 'state': 'blocked', 'block': 'rate_limited',
                    'retry_after': dep.page._source_retry_after}
        status_code = getattr(dep.page, '_source_status', navigation.status if navigation else 200)
        block = classify_block(status_code, await dep.page.content())
        if block or not 200 <= status_code < 300:
            return {'ok': False, 'state': 'blocked', 'block': block['kind'] if block else 'forbidden', 'ray_id': block['ray_id'] if block else ''}
        password = dep.page.locator(auth.get('password_selector') or "input[type='password']").first
        submitted = False
        if await password.is_visible():
            if not auth.get('username') or not auth.get('password'):
                return {'ok': False, 'state': 'awaiting_user', 'reason': 'credentials_missing'}
            if origin(dep.page.url) != origin(spec['urls'][0]):
                raise ValueError('Login origin refused')
            form = password.locator('xpath=ancestor::form[1]')
            self.progress(spec, 'signing_in')
            scope = form if await form.count() else dep.page
            await scope.locator(auth.get('username_selector') or "input[autocomplete=username],input[name=username],input[type=email],input[type=text]").first.fill(auth['username'], timeout=5000)
            await password.fill(auth['password'], timeout=5000)
            await scope.locator(auth.get('submit_selector') or 'button[type=submit],input[type=submit]').first.click(timeout=5000)
            await password.wait_for(state='hidden', timeout=10000)
            submitted = True
        if dep.page.url != url:
            navigation = await navigate(dep, url)
        markup = await dep.page.content()
        self.progress(spec, 'checking_content')
        status_code = getattr(dep.page, '_source_status', navigation.status if navigation else 200)
        block = classify_block(status_code, markup)
        if origin(dep.page.url) != origin(url) or len(markup.encode()) > MAX_HTML or block or not 200 <= status_code < 300 or await password.is_visible():
            return {'ok': False, 'state': 'blocked', 'block': block['kind'] if block else 'challenge', 'ray_id': block['ray_id'] if block else ''}
        indicator = auth.get('success_indicator')
        if indicator and not await dep.page.locator(indicator).first.is_visible():
            return {'ok': False, 'state': 'awaiting_user', 'reason': 'success_indicator_missing'}
        soup = BeautifulSoup(markup, 'lxml')
        for element in soup.select('script,style,nav,header,footer'):
            element.decompose()
        words = len(soup.get_text(' ', strip=True).split())
        if 'failed to load configuration' in soup.get_text(' ', strip=True).lower():
            return {'ok': False, 'state': 'failed', 'reason': 'configuration_error'}
        if words < max(25, int(spec.get('min_words') or 25)):
            return {'ok': False, 'state': 'awaiting_user', 'reason': 'insufficient_content', 'words': words,
                    'configuration_error': 'failed to load configuration' in soup.get_text(' ', strip=True).lower()}
        storage = scoped(await dep.context.storage_state(), {'login_url': spec['urls'][0]}, additional_origins=related_origins(spec))
        if len(json.dumps(storage).encode()) <= 2_000_000:
            key = spec['key'] + spec['fingerprint']
            atomic(STATE / 'byparr_sessions' / spec['company'] / (key + '.json'),
                   {'fingerprint': spec['fingerprint'], 'at': time.time(), 'state': storage})
        atomic(STATE / 'byparr_sources' / (spec['key'] + '.json'),
               {'fingerprint': spec['fingerprint'], 'state': 'verified', 'engine': 'byparr',
                'authentication': 'confirmed' if submitted or indicator else 'unconfirmed',
                'at': time.time(), 'verified_at': time.time(), 'words': words})
        return {'ok': True, 'html': markup, 'cookies': storage['cookies']}


async def main():
    worker = Worker()
    directory = STATE / 'requests' / 'byparr'
    directory.mkdir(parents=True, exist_ok=True)
    async def heartbeat():
        while True:
            atomic(STATE / 'byparr-heartbeat.json', {'at': time.time(), 'pid': os.getpid(), 'version': 1})
            await asyncio.sleep(5)
    worker.heartbeat = asyncio.create_task(heartbeat())
    while True:
        for path in list(directory.glob('*.json'))[:10]:
            if not re.fullmatch(r'[a-f0-9]{32}\.json', path.name):
                continue
            request = read(path)
            path.unlink(missing_ok=True)
            if request.get('id') != path.stem:
                continue
            spec = request.get('spec', {})
            try:
                valid = spec.get('key') == identity(spec.get('company', ''), spec.get('source', ''))
            except ValueError:
                valid = False
            if not valid:
                continue
            try:
                wait = browser_backoff.remaining(STATE, request['spec'])
                if wait:
                    result = {'ok': False, 'state': 'blocked', 'block': 'rate_limited', 'retry_after': wait}
                else:
                    spec = request['spec']
                    atomic(STATE / 'byparr_sources' / (spec['key'] + '.json'),
                           {'fingerprint': spec['fingerprint'], 'state': 'loading', 'engine': 'byparr', 'at': time.time()})
                    result = await execute(STATE, request, worker.fetch)
                    if result.get('ok'):
                        browser_backoff.succeeded(STATE, request['spec'])
                    elif result.get('state') in {'blocked', 'failed', 'awaiting_user'}:
                        result['retry_after'] = browser_backoff.failed(STATE, request['spec'], result.get('retry_after', 0))
            except Exception:
                result = {'ok': False, 'state': 'failed', 'retry_after': browser_backoff.failed(STATE, request['spec'])}
            if not result.get('ok'):
                spec = request.get('spec', {})
                if spec.get('key') == identity(spec.get('company', ''), spec.get('source', '')):
                    atomic(STATE / 'byparr_sources' / (spec['key'] + '.json'),
                           {'fingerprint': spec['fingerprint'], 'state': result.get('state', 'failed'),
                            'reason': result.get('reason') or result.get('block', 'connection_failed'),
                            'engine': 'byparr', 'at': time.time()})
            atomic(STATE / 'responses' / path.name, result)
        for folder in ('responses', 'cancelled', 'acknowledged'):
            for item in (STATE / folder).glob('*.json'):
                try:
                    if re.fullmatch(r'[a-f0-9]{32}\.json', item.name) and time.time() - item.stat().st_mtime > 300:
                        item.unlink(missing_ok=True)
                except FileNotFoundError:
                    pass
        await asyncio.sleep(1)


if __name__ == '__main__':
    asyncio.run(main())
