"""Isolated Byparr integration probe via stdin; intercepted .invalid pages only."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, '/indexify/scripts')
import byparr_source_worker as module
from pipeline.crawler.local_browser import identity
from pipeline.crawler import local_browser as bridge


async def main():
    with tempfile.TemporaryDirectory(prefix='indexify-fixture-') as folder:
        module.STATE = Path(folder)
        worker = module.Worker()
        url = 'https://fixture.invalid/article'
        text = ' '.join('knowledge' + str(i) for i in range(80))

        def spec(company, source='fixture'):
            return {'company': company, 'source': source, 'key': identity(company, source),
                    'fingerprint': hashlib.sha256((company + source).encode()).hexdigest(),
                    'urls': ['https://fixture.invalid/'], 'auth': {}, 'min_words': 25}
        first = spec('fixture_alpha')
        calls = []

        async def fixture(route):
            if not route.request.url.startswith('https://fixture.invalid/'):
                await route.abort()
                return
            headers = await route.request.all_headers()
            calls.append('signed=yes' in headers.get('cookie', ''))
            await route.fulfill(status=200, content_type='text/html',
                headers={'set-cookie': 'signed=yes; Path=/; Secure'}, body='<article>' + text + '</article>')
        try:
            dep = await worker.session(first)
            await dep.context.route('**/*', fixture)
            a = await worker.fetch({'spec': first, 'action': 'fetch', 'url': url})
            b = await worker.fetch({'spec': first, 'action': 'fetch', 'url': url})
            assert a['ok'] and b['ok'] and calls == [False, True], calls
            key = first['key'] + first['fingerprint']
            generator, _ = worker.sessions.pop(key)
            await generator.aclose()
            restarted = await worker.session(first)
            await restarted.context.route('**/*', fixture)
            assert (await worker.fetch({'spec': first, 'action': 'fetch', 'url': url}))['ok']
            assert calls[-1]
            other = await worker.session(spec('fixture_alpha', 'second-source'))
            assert not await other.context.cookies('https://fixture.invalid/')
            beta = await worker.session(spec('fixture_beta'))
            assert not await beta.context.cookies('https://fixture.invalid/')
            # Exercise the same filesystem IPC and LocalBrowserSession the real
            # crawler uses, with its consumer still confined to fixture content.
            bridge.root = lambda: module.STATE
            os.environ['CATALOG_COMPANY_ID'] = 'fixture_pipeline'
            cfg = SimpleNamespace(name='pipeline_fixture', start_urls=['https://fixture.invalid/'],
                                  auth_config=None, access_header=None, min_words=25)
            connection = bridge.LocalBrowserSession(cfg)
            dep = await worker.session(connection.spec)
            await dep.context.route('**/*', fixture)
            bridge.atomic(module.STATE / 'byparr-heartbeat.json', {'at': time.time()})
            task = asyncio.create_task(asyncio.to_thread(connection.fetch_html, url))
            while not task.done():
                for path in (module.STATE / 'requests' / 'byparr').glob('*.json'):
                    request = bridge.read(path)
                    path.unlink()
                    answer = await worker.fetch(request)
                    bridge.atomic(module.STATE / 'responses' / path.name, answer)
                await asyncio.sleep(.05)
            assert text in await task
            transfer = spec('fixture_transfer')
            bridge.atomic(module.STATE / 'sessions' / transfer['company'] / (transfer['key'] + '.json'),
                {'fingerprint': transfer['fingerprint'], 'at': time.time(), 'state': {
                    'cookies': [{'name': 'signed', 'value': 'yes', 'domain': 'fixture.invalid', 'path': '/', 'secure': True}],
                    'origins': []}})
            transferred = await worker.session(transfer)
            assert any(cookie['name'] == 'signed' for cookie in await transferred.context.cookies(url))
            async def polling(route):
                if not route.request.url.startswith('https://fixture.invalid/'):
                    await route.abort()
                elif route.request.resource_type == 'document':
                    await route.fulfill(status=200, content_type='text/html', body='<article>' + text + '</article><script>setInterval(()=>fetch("/poll"),50)</script>')
                else:
                    await asyncio.sleep(.3)
                    await route.fulfill(status=200, content_type='application/json', body='{}')
            await transferred.context.route('**/*', polling)
            # Continuous polling never reaches network-idle. Allow local Docker
            # scheduling/IPC overhead while retaining a finite readiness bound.
            assert (await asyncio.wait_for(worker.fetch({'spec': transfer, 'action': 'fetch', 'url': url}), timeout=15))['ok']
            sendix = {**spec('fixture_backend'), 'urls': ['https://sendix.wyze1.info/#/']}
            backend = 'https://sendix.backend.wyze1.info/Services/API/v4/API.asmx/GetSessionDetails'
            backend_page = await worker.session(sendix)
            cleared = False
            solves = 0
            async def paired_fixture(route):
                if route.request.url.startswith('https://sendix.wyze1.info/'):
                    body = '<article>' + text + '</article>' if cleared else '<script>fetch(' + json.dumps(backend) + ',{method:"POST"}).then(()=>document.body.innerHTML="Failed to load configuration")</script>'
                    await route.fulfill(status=200, content_type='text/html', body=body)
                elif route.request.url == backend:
                    if route.request.resource_type == 'document':
                        assert backend_page.context._source_verification_origin == ('https', 'sendix.backend.wyze1.info', 443)
                        await route.fulfill(status=200, content_type='text/html', body='{}' if cleared else '<p>fixture challenge</p>')
                    else:
                        await route.fulfill(status=403, content_type='text/html', headers={'cf-mitigated': 'challenge'}, body='fixture challenge')
                else:
                    await route.abort()
            await backend_page.context.route('**/*', paired_fixture)
            original_present, original_solve = module.challenge_present, module.solve_challenge
            async def present(page):
                return await page.get_by_text('fixture challenge', exact=True).first.is_visible()
            async def solve(page, timer):
                nonlocal cleared, solves
                solves += 1
                cleared = True
                await page.reload(wait_until='domcontentloaded')
            module.challenge_present, module.solve_challenge = present, solve
            try:
                assert (await asyncio.wait_for(worker.fetch({'spec': sendix, 'action': 'fetch', 'url': sendix['urls'][0]}), timeout=15))['ok']
                assert solves == 1 and backend_page.context._source_verification_origin is None
            finally:
                module.challenge_present, module.solve_challenge = original_present, original_solve
            print(json.dumps({'automatic_fetch': True, 'same_source_cookie_reused': True,
                'connection_restored_after_restart': True, 'other_source_isolated': True,
                'other_company_isolated': True, 'pipeline_crawl_bridge': True,
                'host_verified_connection_reused': True, 'polling_does_not_stall': True,
                'backend_verification_automatic': True}), flush=True)
        finally:
            for generator, _ in worker.sessions.values():
                await generator.aclose()
            worker.proxy.close()


if __name__ == '__main__':
    asyncio.run(main())
