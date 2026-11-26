"""Source-scoped local browser persistence, with intercepted fixture pages only."""
import json
import time

import pytest

from pipeline.config import SiteConfig
from pipeline.crawler import local_browser as bridge
from scripts.local_source_browser import BrowserWorker

URL = 'https://browser.fixture.invalid/#/'
TEXT = ' '.join('knowledge' + str(i) for i in range(80))
APP = '''<form onsubmit="event.preventDefault();localStorage.setItem('signed','yes');document.body.innerHTML='<article>''' + TEXT + '''</article>'">
<input name=username><input type=password><button type=submit>Login</button></form>
<script>if(localStorage.getItem('signed')==='yes')document.body.innerHTML='<article>''' + TEXT + '''</article>';</script>'''


def spec(company='alpha', source='Knowledge'):
    return bridge.specification(company, SiteConfig(name=source, start_urls=[URL], local_browser_enabled=True, kind='content'))


def test_job_scope_expiry_and_secret_identity_invalidation(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'root', lambda: tmp_path)
    value = spec()
    bridge.atomic(tmp_path / 'heartbeat.json', {'at': time.time()})
    bridge.atomic(tmp_path / 'sources' / (value['key'] + '.json'), {'fingerprint': value['fingerprint'], 'state': 'verified', 'verified_at': time.time()})
    assert bridge.status(value)['state'] == 'verified'
    changed = bridge.specification('alpha', SiteConfig(name='Knowledge', start_urls=[URL], auth_config={'enabled': True, 'username': 'fixture', 'password': 'different-fixture-secret'}))
    assert bridge.status(changed)['state'] == 'not_opened'
    assert value['key'] != spec('beta')['key']
    job = bridge.enqueue(value, 'open')
    assert (tmp_path / 'requests' / 'local' / (job + '.json')).exists()
    assert bridge.result('../outside') == {}
    with pytest.raises(ValueError):
        spec('../outside')
    bridge.atomic(tmp_path / 'heartbeat.json', {'at': 0})
    with pytest.raises(RuntimeError):
        bridge.enqueue(value, 'open')


def test_status_reports_reason_and_remaining_pause_without_secrets(tmp_path, monkeypatch):
    from pipeline.crawler import browser_backoff
    monkeypatch.setattr(bridge, 'root', lambda: tmp_path)
    value = spec()
    bridge.atomic(tmp_path / 'byparr_sources' / (value['key'] + '.json'),
                  {'fingerprint': value['fingerprint'], 'state': 'failed', 'at': time.time(),
                   'reason': 'configuration_error', 'password': 'never-return-this'})
    browser_backoff.failed(tmp_path, value)
    result = bridge.status(value)
    assert result['reason'] == 'configuration_error'
    assert 890 <= result['retry_after'] <= 900
    assert 'never-return-this' not in json.dumps(result)


def test_automatic_byparr_is_used_once_before_manual_help(monkeypatch, capsys):
    monkeypatch.setenv('CATALOG_COMPANY_ID', 'alpha')
    monkeypatch.setattr(bridge, 'status', lambda _: {'byparr_available': True})
    monkeypatch.setattr(bridge.time, 'sleep', lambda _: None)
    calls = []
    answers = [{'ok': False, 'state': 'blocked'}, {'ok': False, 'state': 'awaiting_user'}, {'ok': True, 'html': '<article>' + TEXT + '</article>'}]
    def command(_, action, url='', **kwargs):
        calls.append(kwargs.get('engine', 'local'))
        return answers.pop(0)
    monkeypatch.setattr(bridge, 'call', command)
    cfg = SiteConfig(name='Knowledge', start_urls=[URL], local_browser_enabled=True)
    assert TEXT in bridge.LocalBrowserSession(cfg).fetch_html(URL)
    assert calls == ['byparr', 'local', 'local']
    events = [json.loads(line)['state'] for line in capsys.readouterr().out.splitlines()]
    assert events == ['automatic_browser', 'manual_required', 'reused']


def test_byparr_command_transfers_only_its_private_file(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'root', lambda: tmp_path)
    monkeypatch.setattr(bridge, 'status', lambda _: {'available': True, 'byparr_available': True})
    transferred = []
    monkeypatch.setattr(bridge.os, 'geteuid', lambda: 0, raising=False)
    monkeypatch.setattr(bridge.os, 'fchown', lambda fd, uid, gid: transferred.append((uid, gid)), raising=False)
    automatic = bridge.enqueue(spec(), 'fetch', URL, engine='byparr')
    assert transferred == [(1000, 1000)]
    assert bridge.read(tmp_path / 'requests' / 'byparr' / (automatic + '.json'))['id'] == automatic
    (tmp_path / 'requests' / 'byparr' / (automatic + '.json')).unlink()
    bridge.enqueue(spec(), 'open', engine='local')
    assert transferred == [(1000, 1000)]


def test_private_ipc_write_recovers_from_transient_windows_file_lock(tmp_path, monkeypatch):
    original = bridge.os.replace
    attempts = []
    def temporarily_locked(source, destination):
        attempts.append(destination)
        if len(attempts) < 3:
            raise PermissionError('fixture reader lock')
        original(source, destination)
    monkeypatch.setattr(bridge.os, 'replace', temporarily_locked)
    monkeypatch.setattr(bridge.time, 'sleep', lambda _: None)
    path = tmp_path / 'heartbeat.json'
    bridge.atomic(path, {'at': 123})
    assert bridge.read(path) == {'at': 123}
    assert len(attempts) == 3


def test_browser_keeps_login_across_restart_without_crossing_sources(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright
    monkeypatch.setattr('scripts.local_source_browser.public_address', lambda _: ('browser.fixture.invalid', '93.184.216.34', 443))
    with sync_playwright() as playwright:
        worker = BrowserWorker(tmp_path / 'state', tmp_path / 'profiles', playwright, headless=True)
        value = spec()
        def fixture(context):
            context.route('**/*', lambda route: route.fulfill(status=200, body=APP, content_type='text/html') if route.request.url.startswith('https://browser.fixture.invalid/') else route.abort())
        try:
            context = worker.context(value, visible=True)
            fixture(context)
            page = context.pages[0]
            page.goto(URL + 'message/view/msg9/fixture')
            page.set_content('<div>Failed to load configuration</div><button>Try Again</button>')
            assert worker.handle({'spec': value, 'action': 'open'})['ok']
            assert page.url == URL
            assert not worker.check(value, page)[0]
            page.locator('input[name=username]').fill('fixture-user')
            page.locator('input[type=password]').fill('fixture-secret')
            page.locator('button').click()
            assert worker.handle({'spec': value, 'action': 'verify'})['ok']
            worker.handle({'spec': value, 'action': 'close'})
            context = worker.context(value)
            fixture(context)
            page = context.pages[0]
            page.goto(URL + 'article')
            assert worker.check(value, page)[0]
            assert not worker.visible[value['key'] + value['fingerprint']]
            other = spec('beta')
            second = worker.context(other, visible=True)
            fixture(second)
            second.pages[0].goto(URL)
            assert not worker.check(other, second.pages[0])[0]
            with pytest.raises(ValueError):
                worker.handle({'spec': value, 'action': 'fetch', 'url': 'https://other.invalid/article'})
            exports = list((tmp_path / 'state' / 'sessions' / 'alpha').glob('*.json'))
            assert len(exports) == 1 and 'fixture-secret' not in exports[0].read_text()
        finally:
            for context in worker.contexts.values():
                context.close()
            worker.proxy.close()
