"""Credential boundaries and browser-only SPA login, with no external requests."""
import json
import os
from types import SimpleNamespace

import pytest
import requests

from pipeline.config import SiteConfig, normalize_vendor_definitions
from pipeline.crawler.parse import extract_links
from pipeline.crawler.page_cache import PageCache
from pipeline.crawler.utils import canonicalize_url
from pipeline.source_auth import normalize_auth, public_source, SourceLoginError
from pipeline.crawler.source_login import login
from pipeline.crawler import source_session
from pipeline.crawler.access import SourceAccessError, is_security_verification

URL = 'https://login.fixture.invalid/#/'
AUTH = {'enabled': True, 'login_url': URL, 'username': 'fixture-user', 'password': 'fixture-password'}
CHALLENGE = '''<html><title>sendix.wyze1.info</title><body><h1>Performing security verification</h1>
This website uses a security service to protect against malicious bots.
Verification successful. Waiting for sendix.wyze1.info to respond.
Ray ID: fixture. Performance and Security by Cloudflare</body></html>'''


def test_cloudflare_success_wording_is_not_knowledge_or_login_success(tmp_path, monkeypatch):
    from pipeline.crawler.engine import crawl_site
    from tests.crawl_world import World, Reply
    assert is_security_verification(CHALLENGE)
    assert not is_security_verification('<article>Guide to configuring Cloudflare security for your account.</article>')
    world = World()
    world.pages = {URL: Reply(URL, CHALLENGE)}
    world.install(monkeypatch)
    cfg = SiteConfig(name='protected', start_urls=[URL], allowed_hosts=['login.fixture.invalid'], kind='content', min_words=1)
    with pytest.raises(SourceAccessError, match='Cloudflare'):
        crawl_site(cfg, str(tmp_path), run_id='blocked-fixture')
    pages = tmp_path / 'protected' / 'pages.jsonl'
    assert not pages.exists() or not pages.read_text().strip()


def test_browser_challenge_stops_before_credentials_and_never_reports_success(browser, capsys):
    context = browser.new_context()
    context.route('**/*', lambda route: route.fulfill(status=200, body=CHALLENGE, content_type='text/html'))
    page = context.new_page()
    try:
        with pytest.raises(SourceAccessError):
            login(SimpleNamespace(_page=page, _context=context), AUTH, requests.Session())
        events = [json.loads(line)['state'] for line in capsys.readouterr().out.splitlines()]
        assert events == ['connecting', 'blocked']
    finally:
        context.close()


def test_login_waits_for_the_sites_automatic_verification_to_finish(browser, capsys):
    context = browser.new_context()
    body = CHALLENGE.replace('</body>', '<script>setTimeout(() => { document.body.innerHTML = ' + json.dumps(APP).replace('</', '<\\/') + '; }, 700);</script></body>')
    context.route('**/*', lambda route: route.fulfill(status=200, body=body, content_type='text/html'))
    page = context.new_page()
    try:
        login(SimpleNamespace(_page=page, _context=context), AUTH, requests.Session())
        events = [json.loads(line)['state'] for line in capsys.readouterr().out.splitlines()]
        assert events == ['connecting', 'submitting', 'authenticated']
    finally:
        context.close()


def test_saved_password_is_write_only_and_kept_only_for_the_same_identity():
    public = public_source({'auth_config': AUTH, 'recipe': {'auth_config': AUTH}})
    assert 'fixture-password' not in json.dumps(public)
    assert public['auth_config']['password_set']
    assert normalize_auth(public['auth_config'], [URL], AUTH)['password'] == AUTH['password']
    for changed in ({'username': 'other'}, {'login_url': 'https://other.fixture.invalid/'}):
        with pytest.raises(ValueError):
            normalize_auth({**public['auth_config'], **changed}, [URL], AUTH)
    assert normalize_auth(None, [URL], AUTH) is None


def test_auth_reaches_the_real_crawl_configuration_and_invalidates_cache(tmp_path):
    row = normalize_vendor_definitions([{'name': 'private', 'start_urls': [URL], 'auth_config': AUTH}])[0]
    assert row['use_playwright'] and row['auth_config']['password'] == AUTH['password']
    cfg = SiteConfig(name='private', start_urls=[URL], auth_config=row['auth_config'])
    before = PageCache(str(tmp_path), cfg).recipe_fingerprint
    assert AUTH['password'] not in repr(cfg)
    cfg.auth_config = {**AUTH, 'password': 'changed-fixture-password'}
    assert PageCache(str(tmp_path), cfg).recipe_fingerprint != before


def test_spa_route_identity_is_preserved_but_document_anchors_are_not_pages():
    links = extract_links(URL, '<a href="#/object/view/1">one</a><a href="#/object/view/2">two</a>')
    assert links == [URL + 'object/view/1', URL + 'object/view/2']
    assert canonicalize_url('https://fixture.invalid/manual#section') == 'https://fixture.invalid/manual'


def test_prepared_source_waits_for_credentials_and_cannot_start_a_crawl(tmp_path, monkeypatch):
    from pipeline.crawler.engine import crawl_site
    pending = normalize_auth({'enabled': True}, [URL], allow_incomplete=True)
    assert public_source({'auth_config': pending})['last_run_status'] == 'credentials_required'
    def unexpected_network():
        pytest.fail('An incomplete source must not open a network session')
    monkeypatch.setattr(requests, 'Session', unexpected_network)
    with pytest.raises(ValueError, match='שם משתמש וסיסמה'):
        crawl_site(SiteConfig(name='draft', start_urls=[URL], auth_config=pending), str(tmp_path / 'out'), run_id='pending-fixture')
    assert not (tmp_path / 'out').exists()


def test_session_cache_is_tenant_scoped_bounded_and_tied_to_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv('GLASSIX_STATE_ROOT', str(tmp_path))
    monkeypatch.setenv('CATALOG_COMPANY_ID', 'alpha')
    first = source_session.session_path('protected')
    monkeypatch.setenv('CATALOG_COMPANY_ID', 'beta')
    assert first != source_session.session_path('protected')
    monkeypatch.setenv('CATALOG_COMPANY_ID', '../alpha')
    assert source_session.session_path('protected') is None
    storage = {'cookies': [], 'origins': []}
    source_session.save(first, AUTH, SimpleNamespace(storage_state=lambda: storage))
    assert AUTH['password'] not in first.read_text()
    assert source_session.read(first, AUTH) == storage
    assert source_session.read(first, {**AUTH, 'password': 'changed'}) is None
    monkeypatch.setattr(source_session, 'MAX_AGE', 0)
    assert source_session.read(first, AUTH) is None


def test_auth_feedback_survives_log_tail_and_is_company_scoped(tmp_path):
    import io
    from backend.services.crawler_service import CrawlerService
    service = CrawlerService()
    service._active_company_id = 'alpha'
    event = {'event': 'source_auth', 'state': 'authenticated'}
    output = json.dumps(event) + '\n' + '\n'.join(f'page {i}' for i in range(300))
    process = SimpleNamespace(stdout=io.StringIO(output), poll=lambda: 0)
    service._pump_output(process, str(tmp_path / 'run.log'))
    logs = service.get_logs(2, company_id='alpha')
    assert json.loads(logs[0]) == event
    assert logs[-1] == 'page 299'
    assert service.get_logs(2, company_id='beta') == []


@pytest.fixture
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel='chrome' if os.name == 'nt' else None)
        try:
            yield browser
        finally:
            browser.close()


APP = '''<form onsubmit="event.preventDefault(); if (document.querySelector('#password').value === 'fixture-password') {
localStorage.setItem('signed', 'yes'); document.body.innerHTML='<div id=signed>Signed in</div>'; }">
<input name=username><input id=password type=password><button type=submit>Login</button></form>
<script>function render(){if(localStorage.getItem('signed'))document.body.innerHTML='<article id=signed>Private article '+location.hash+'</article>';} render(); window.addEventListener('hashchange',render);</script>'''


@pytest.mark.parametrize('accepted', [True, False])
def test_browser_login_requires_success_not_just_a_cookie_and_keeps_spa_storage(browser, accepted, capsys):
    context = browser.new_context()
    context.route('**/*', lambda route: route.fulfill(status=200, body=APP,
                  headers={'Content-Type': 'text/html', 'Set-Cookie': 'anonymous=1; Path=/; Secure'}))
    page = context.new_page()
    runtime = SimpleNamespace(_page=page, _context=context)
    try:
        if accepted:
            login(runtime, AUTH, requests.Session())
            page.goto(URL + 'object/view/1')
            assert page.locator('article').inner_text() == 'Private article #/object/view/1'
        else:
            with pytest.raises(SourceLoginError) as error:
                login(runtime, {**AUTH, 'password': 'wrong-private-password'}, requests.Session())
            assert 'wrong-private-password' not in str(error.value)
            assert context.cookies()  # A cookie by itself must never count as success.
        output = capsys.readouterr().out
        states = [json.loads(line)['state'] for line in output.splitlines()]
        assert states[:2] == ['connecting', 'submitting']
        assert states[-1] == ('authenticated' if accepted else 'failed')
        assert AUTH['username'] not in output and AUTH['password'] not in output
        assert 'wrong-private-password' not in output
        assert context._request_deadline is None
    finally:
        context.close()


def test_browser_reuses_saved_storage_and_reauthenticates_when_it_expires(browser, tmp_path):
    state = tmp_path / 'browser.json'
    app = APP.replace("if(localStorage.getItem('signed'))", "if(localStorage.getItem('signed') === 'yes')")
    def attempt():
        context = browser.new_context()
        context.route('**/*', lambda route: route.fulfill(status=200, body=app, content_type='text/html'))
        page = context.new_page()
        try:
            return login(SimpleNamespace(_page=page, _context=context), AUTH, requests.Session(), state_path=state)
        finally:
            context.close()
    assert not attempt()['reused']
    assert attempt()['reused']
    saved = json.loads(state.read_text())
    saved['state']['origins'][0]['localStorage'][0]['value'] = 'expired'
    state.write_text(json.dumps(saved))
    assert not attempt()['reused']
