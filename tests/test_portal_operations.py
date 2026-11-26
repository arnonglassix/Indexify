"""Real tenant authorization and durable portal workflows; no live company data."""
import importlib
import json
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from backend.app import app
from backend.core.config import settings
from backend.core.security import global_rate_limiter
from backend.schemas.company import CompanyUpsertRequest
from backend.schemas.user import CompanyUserCreate, CompanyUserUpdate
from backend.schemas.search import ProductItem, SearchRequest, SearchResponse
from backend.services.company_service import CompanyService
from backend.services.user_service import CompanyUserService, hash_password
from backend.services.index_service import IndexService
from backend.services import session_service, search_quality, configuration_history
from backend.services.portal_store import connection

PASSWORD = 'Fixture-password-42!'
ADMIN = {'x-company-admin-key': 'admin-alpha'}

@pytest.fixture
def portal(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'STATE_ROOT', tmp_path / 'state')
    monkeypatch.setattr(settings, 'OUT_ROOT', tmp_path / 'out')
    monkeypatch.setattr(settings, 'COMPANY_JOBS_DIR', tmp_path / 'jobs')
    monkeypatch.setattr(settings, 'SUPER_ADMIN_KEYS', {'fixture-operator'})
    monkeypatch.setattr(settings, 'GLOBAL_API_KEYS', {'fixture-search'})
    monkeypatch.setattr(settings, 'ALLOW_LOCAL_BOOTSTRAP', False)
    monkeypatch.setattr(settings, 'REQUIRE_API_KEY', True)
    monkeypatch.setattr(settings, 'IP_ALLOWLIST_ENABLED', False)
    monkeypatch.setattr(global_rate_limiter, 'enabled', False)
    from backend.routers.users import login_limiter, login_ip_limiter
    login_limiter._hits.clear(); login_ip_limiter._hits.clear()
    companies = CompanyService(str(tmp_path / 'companies.json'))
    for cid in ('alpha', 'beta'):
        companies.upsert_company(CompanyUpsertRequest(company_id=cid, company_name=cid, api_keys=[f'live-{cid}'], admin_keys=[f'admin-{cid}']))
    users = CompanyUserService(str(tmp_path / 'users'))
    indexes = IndexService(str(tmp_path / 'indexes'))
    for name in ('backend.services.company_service', 'backend.routers.companies', 'backend.routers.search', 'backend.routers.vendors', 'backend.routers.security'):
        monkeypatch.setattr(importlib.import_module(name), 'company_service', companies)
    for name in ('backend.services.user_service', 'backend.routers.users'):
        monkeypatch.setattr(importlib.import_module(name), 'company_user_service', users)
    for name in ('backend.services.index_service', 'backend.routers.vendors', 'backend.services.vendor_service'):
        monkeypatch.setattr(importlib.import_module(name), 'index_service', indexes)
    from backend.services.backup_service import backup_service
    monkeypatch.setattr(backup_service, 'root', tmp_path / 'backups')
    records = {}
    for role in ('owner', 'admin', 'catalog_editor', 'viewer'):
        records[role] = users.create_user('alpha', CompanyUserCreate(email=f'{role}@fixture.invalid', full_name=role, password=PASSWORD, role=role))
    return SimpleNamespace(client=TestClient(app), users=users, companies=companies, indexes=indexes, records=records)

def login(portal, role='admin'):
    result = portal.client.post('/v1/auth/company-login', json={'company_id': 'alpha', 'email': f'{role}@fixture.invalid', 'password': PASSWORD})
    assert result.status_code == 200, result.text
    return {'x-portal-csrf': result.json()['csrf']}

def test_real_login_cookie_persistence_and_tenant_scope(portal):
    csrf = login(portal)
    raw = portal.client.cookies.get(session_service.COOKIE)
    profile = portal.client.get('/v1/auth/session')
    assert profile.status_code == 200
    assert 'token' not in profile.json() and 'global' not in profile.json()
    with connection() as db:
        row = db.execute('SELECT * FROM sessions').fetchone()
        assert row['digest'] != raw and row['digest'] == session_service.digest(raw)
    second = TestClient(app)
    second.cookies.set(session_service.COOKIE, raw)
    assert second.get('/v1/auth/session').status_code == 200
    assert [r['company_id'] for r in second.get('/v1/admin/companies').json()['items']] == ['alpha']
    assert second.get('/v1/admin/companies/beta/users').status_code == 403
    assert second.get('/v1/admin/security').status_code == 403
    assert portal.client.get('/v1/admin/session/bootstrap').status_code == 403
    assert portal.client.post('/v1/admin/companies/alpha/generate-key?key_type=admin', headers=csrf).status_code == 403
    live_key = portal.client.post('/v1/admin/companies/alpha/generate-key', headers=csrf)
    assert live_key.status_code == 200 and 'admin_keys' not in live_key.json()
    assert portal.client.get('/v1/admin/companies/alpha/backups').status_code == 403

def test_cookie_flags_and_cross_site_login(portal):
    response = portal.client.post('/v1/auth/company-login', json={'company_id': 'alpha', 'email': 'admin@fixture.invalid', 'password': PASSWORD})
    cookie = response.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie and 'max-age=43200' in cookie
    assert response.headers['cache-control'] == 'no-store'
    response = portal.client.post('/v1/auth/company-login', headers={'origin': 'https://evil.invalid'}, json={'company_id': 'alpha', 'email': 'admin@fixture.invalid', 'password': PASSWORD})
    assert response.status_code == 403

def test_company_admin_can_add_index_and_team_without_global_keys(portal):
    csrf = login(portal)
    response = portal.client.post('/api/vendors', headers=csrf, json={'company_id': 'alpha', 'vendors': [{'name': 'Own catalog', 'start_urls': ['https://fixture.invalid/catalog']} ]})
    assert response.status_code == 200, response.text
    assert len(portal.indexes.get_indexes('alpha')) == 1
    assert portal.indexes.get_indexes('beta') == []
    created = portal.client.post('/v1/admin/companies/alpha/users', headers=csrf, json={'email': 'new@fixture.invalid', 'full_name': 'New teammate', 'password': PASSWORD, 'role': 'catalog_editor'})
    assert created.status_code == 200, created.text
    history = portal.client.get('/v1/admin/companies/alpha/history').json()['items']
    assert any('admin@fixture.invalid' in r['actor'] for r in history if r['domain'] == 'indexes')

def test_csrf_and_roles_cannot_be_overridden_by_stored_keys(portal, monkeypatch):
    csrf = login(portal, 'viewer')
    assert portal.client.get('/v1/admin/companies').status_code == 200
    for path in ('/api/vendors', '/v1/admin/companies/alpha/users', '/v1/admin/companies/alpha/backups', '/v1/admin/companies/alpha/history'):
        assert portal.client.get(path, headers={'x-super-admin-key': 'fixture-operator'}).status_code == 403
    from backend.routers.search import search_service
    monkeypatch.setattr(search_service, 'search', lambda req: SearchResponse())
    assert portal.client.post('/v1/company/alpha/recommend', json={'query': 'fixture'}).status_code == 403
    assert portal.client.post('/v1/company/alpha/recommend', headers=csrf, json={'query': 'fixture'}).status_code == 200
    assert portal.client.post('/v1/company/beta/recommend', headers=csrf, json={'query': 'fixture'}).status_code == 403
    assert portal.client.post('/v1/company/alpha/recommend', headers={**csrf, 'origin': 'https://evil.invalid'}, json={'query': 'fixture'}).status_code == 403

def test_editor_catalog_permission_and_no_user_or_restore_access(portal):
    csrf = login(portal, 'catalog_editor')
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': [{'name': 'editor', 'start_urls': ['https://fixture.invalid/']}]}).status_code == 200
    assert portal.client.get('/v1/admin/companies/alpha/search-quality').status_code == 200
    assert portal.client.get('/v1/admin/companies/alpha/users').status_code == 403
    assert portal.client.get('/v1/admin/companies/alpha/history').status_code == 403


def test_owner_backup_includes_only_own_history_without_portal_sessions(portal):
    from zipfile import ZipFile
    from backend.services.backup_service import backup_service
    csrf = login(portal, 'owner')
    search_quality.add_case('alpha', 'Own query', 'OWN-1')
    search_quality.add_case('beta', 'Other query', 'OTHER-1')
    response = portal.client.post('/v1/admin/companies/alpha/backups', headers=csrf, json={'mode': 'configuration'})
    assert response.status_code == 200, response.text
    with ZipFile(backup_service.resolve(response.json()['backup_id'], 'alpha')) as archive:
        data = json.loads(archive.read('state/portal_operations/alpha.json'))
        assert data['quality_cases'][0]['expected'] == 'OWN-1'
        assert 'sessions' not in data
        assert all(row['company_id'] == 'alpha' for rows in data.values() for row in rows)
        assert 'state/portal_operations/beta.json' not in archive.namelist()


def test_restore_company_schedule_features_and_ai_preserves_runtime_and_keys(portal, monkeypatch, tmp_path):
    from backend.services.ai_gateway import AiGatewayService
    from backend.schemas.ai import CompanyAiConfigSaveRequest
    gateway = AiGatewayService(str(tmp_path / 'ai'))
    monkeypatch.setattr('backend.services.ai_gateway.ai_gateway', gateway)
    login(portal)
    actions = [
        ('company', lambda: portal.companies.upsert_company(CompanyUpsertRequest(company_id='alpha', description='Changed'))),
        ('features', lambda: portal.companies.save_company_features('alpha', {'smart_ai_enabled': False})),
        ('schedule', lambda: portal.companies.save_company_crawl_schedule('alpha', {'time_of_day': '04:15'})),
        ('ai', lambda: gateway.save_company_ai_config('alpha', CompanyAiConfigSaveRequest(provider='openai', model='fixture-model', api_key='fixture-ai-key'))),
    ]
    for domain, change in actions:
        adapter = configuration_history.adapter(domain)
        before = configuration_history.snapshot(adapter, domain, 'alpha')
        change()
        row = next(r for r in configuration_history.history('alpha') if r['domain'] == domain)
        detail = configuration_history.detail('alpha', row['id'])
        assert 'fixture-ai-key' not in json.dumps(detail)
        configuration_history.restore('alpha', row['id'], 'before', detail['current_hash'])
        assert configuration_history.snapshot(adapter, domain, 'alpha') == before
        assert portal.companies.get_company_raw('alpha')['admin_keys'] == ['admin-alpha']

@pytest.mark.parametrize('change', ['expiry', 'logout', 'disabled', 'password', 'role'])
def test_session_revocation(portal, change):
    login(portal)
    token = portal.client.cookies.get(session_service.COOKIE)
    user = portal.records['admin']
    if change == 'expiry':
        with connection() as db: db.execute('UPDATE sessions SET expires=0')
    elif change == 'logout':
        assert portal.client.post('/v1/auth/logout', headers={'x-portal-client': '1'}).status_code == 200
        portal.client.cookies.set(session_service.COOKIE, token)
    elif change == 'disabled':
        portal.users.update_user('alpha', user.user_id, CompanyUserUpdate(active=False))
        portal.users.update_user('alpha', user.user_id, CompanyUserUpdate(active=True))
    elif change == 'password': portal.users.update_user('alpha', user.user_id, CompanyUserUpdate(password='Different-fixture-password'))
    else: portal.users.update_user('alpha', user.user_id, CompanyUserUpdate(role='viewer'))
    assert portal.client.get('/v1/auth/session').status_code == 401

def test_owner_protection_and_password_change(portal):
    csrf = login(portal)
    owner = portal.records['owner']
    assert portal.client.put(f'/v1/admin/companies/alpha/users/{owner.user_id}', headers=csrf, json={'role': 'viewer'}).status_code == 403
    csrf = login(portal, 'owner')
    assert portal.client.delete(f'/v1/admin/companies/alpha/users/{owner.user_id}', headers=csrf).status_code == 409
    assert portal.client.post('/v1/auth/password', headers=csrf, json={'current_password': PASSWORD, 'new_password': 'Changed-password-42!'}).status_code == 200
    assert portal.client.get('/v1/auth/session').status_code == 401
    assert portal.users.authenticate('alpha', 'owner@fixture.invalid', 'Changed-password-42!')

def test_legacy_password_hash_is_upgraded_without_reset(portal):
    user = portal.records['viewer']
    rows = portal.users._load_tenant_users('alpha')
    rows[user.user_id]['password_hash'], rows[user.user_id]['password_salt'] = hash_password(PASSWORD, iterations=100_000)
    rows[user.user_id].pop('password_iterations')
    portal.users._save_tenant_users('alpha')
    login(portal, 'viewer')
    assert portal.users._load_tenant_users('alpha')[user.user_id]['password_iterations'] == 600_000

def test_history_restores_urls_masks_credentials_and_detects_conflict(portal):
    csrf = login(portal)
    def save(url):
        response = portal.client.post('/api/vendors', headers=csrf, json={'vendors': [{'name': 'fixture', 'start_urls': [url], 'auth_config': {'password': 'fixture-secret'}}]})
        assert response.status_code == 200, response.text
    save('https://fixture.invalid/old?api_key=fixture-key')
    save('https://fixture.invalid/new')
    rows = portal.client.get('/v1/admin/companies/alpha/history').json()['items']
    record = next(r for r in rows if r['domain'] == 'indexes')
    path = f"/v1/admin/companies/alpha/history/{record['id']}"
    detail = portal.client.get(path).json()
    assert 'fixture-secret' not in json.dumps(detail) and 'fixture-key' not in json.dumps(detail)
    save('https://fixture.invalid/concurrent')
    assert portal.client.post(path + '/restore', headers=csrf, json={'target': 'before', 'expected_hash': detail['current_hash']}).status_code == 409
    detail = portal.client.get(path).json()
    restored = portal.client.post(path + '/restore', headers=csrf, json={'target': 'before', 'expected_hash': detail['current_hash']})
    assert restored.status_code == 200, restored.text
    assert portal.indexes.get_indexes('alpha')[0]['start_urls'] == ['https://fixture.invalid/old?api_key=fixture-key']
    assert portal.indexes.get_indexes('alpha')[0]['auth_config']['password'] == 'fixture-secret'
    assert restored.json()['items'][0]['restored_from'] == record['id']
    assert portal.client.get(path.replace('/alpha/', '/beta/')).status_code == 403

def test_failed_change_does_not_offer_a_successful_revision(portal):
    with pytest.raises(ValueError): portal.indexes.save_indexes('alpha', [{'name': 'bad', 'max_pages': 'invalid'}])
    row = next(r for r in configuration_history.history('alpha') if r['domain'] == 'indexes')
    assert row['state'] == 'failed'
    assert portal.indexes.get_indexes('alpha') == []

def test_search_outcomes_and_repeatable_expected_sku_evaluation(portal):
    from backend.services.telemetry import measure_search
    class Probe:
        hit = False
        @measure_search
        def search(self, req):
            if req.query == 'failure': raise ValueError('synthetic failure')
            products = [ProductItem(doc_id='one', vendor='fixture', product_name='Expected product', sku='SKU-42')] if self.hit else []
            return SearchResponse(results=products)
    probe = Probe()
    probe.search(SearchRequest(company_id='alpha', query='empty query'))
    with pytest.raises(ValueError): probe.search(SearchRequest(company_id='alpha', query='failure'))
    assert search_quality.summary('alpha')['empty'] == 1
    assert search_quality.summary('alpha')['errors'] == 1
    assert search_quality.summary('beta')['searches'] == 0
    search_quality.add_case('alpha', 'fixture query', 'SKU-42')
    assert search_quality.evaluate('alpha', probe.search)['hit_at_5'] == 0
    probe.hit = True
    report = search_quality.evaluate('alpha', probe.search)
    assert report['hit_at_5'] == 100 and report['change'] == 100 and report['top_1'] == 100
    assert search_quality.summary('alpha')['searches'] == 2
    search_quality.add_case('alpha', 'another query', 'SKU-42')
    assert search_quality.evaluate('alpha', probe.search)['change'] is None

def test_operations_reports_unavailable_database_without_fake_zero(portal, monkeypatch):
    from backend.core.database import db_manager
    monkeypatch.setattr(db_manager, 'get_connection', lambda: (_ for _ in ()).throw(RuntimeError('fixture unavailable')))
    login(portal, 'viewer')
    response = portal.client.get('/v1/admin/operations')
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['database_available'] is False
    assert [r['company_id'] for r in data['items']] == ['alpha']
    assert data['items'][0]['searchable_products'] is None
    assert any(a['action'] == 'refresh' for a in data['items'][0]['alerts'])


def test_glassix_connection_is_for_company_administrators_and_hides_secrets(portal):
    saved = portal.client.post('/v1/admin/companies/alpha/glassix-kb', headers=ADMIN, json={
        'enabled': True, 'workspace': 'alpha', 'api_key': 'fixture-key', 'api_secret': 'fixture-secret', 'user_name': 'api@fixture.invalid'})
    assert saved.status_code == 200, saved.text
    assert 'fixture-secret' not in saved.text and saved.json()['config']['has_api_secret']
    assert portal.client.get('/v1/admin/companies/beta/glassix-kb', headers=ADMIN).status_code == 403
    assert portal.client.post('/v1/admin/companies/alpha/glassix-kb', headers=ADMIN, json={'enabled': True, 'workspace': 'bad space'}).status_code == 400
    login(portal, 'catalog_editor')
    assert portal.client.get('/v1/admin/companies/alpha/glassix-kb').status_code == 403


def grant(portal, role, **access):
    portal.users.update_user('alpha', portal.records[role].user_id, CompanyUserUpdate(**access))


def test_session_reports_actions_and_owners_keep_full_access(portal):
    from backend.services.permissions import ACTIONS
    login(portal, 'viewer')
    assert portal.client.get('/v1/auth/session').json()['user']['actions'] == []
    login(portal, 'catalog_editor')
    user = portal.client.get('/v1/auth/session').json()['user']
    assert user['actions'] == list(ACTIONS) and user['sources'] is None
    grant(portal, 'owner', permissions=[], sources=['Somewhere'])
    owner = portal.users.get_user('alpha', portal.records['owner'].user_id)
    assert owner.actions == list(ACTIONS) and owner.sources is None


def test_unknown_permission_is_refused(portal):
    csrf = login(portal)
    editor = portal.records['catalog_editor']
    response = portal.client.put(f'/v1/admin/companies/alpha/users/{editor.user_id}', headers=csrf, json={'permissions': ['fly']})
    assert response.status_code == 422


def test_user_permissions_narrow_and_widen_the_role(portal):
    grant(portal, 'catalog_editor', permissions=['curate'])
    csrf = login(portal, 'catalog_editor')
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': [{'name': 'editor', 'start_urls': ['https://fixture.invalid/']}]}).status_code == 403
    assert portal.client.get('/v1/admin/companies/alpha/search-quality').status_code == 403
    grant(portal, 'viewer', permissions=['quality'])
    csrf = login(portal, 'viewer')
    assert portal.client.get('/v1/admin/companies/alpha/search-quality').status_code == 200
    assert portal.client.post('/v1/admin/companies/alpha/automation/held/publish', headers=csrf).status_code == 403
    # Back to the role's own actions.
    grant(portal, 'catalog_editor', permissions=None)
    csrf = login(portal, 'catalog_editor')
    assert portal.client.post('/v1/admin/companies/alpha/automation/held/discard', headers=csrf).status_code == 404


def test_sources_limit_what_an_editor_may_change(portal):
    portal.indexes.save_indexes('alpha', [{'name': 'Mine', 'start_urls': ['https://fixture.invalid/mine']},
                                          {'name': 'Theirs', 'start_urls': ['https://fixture.invalid/theirs']}])
    grant(portal, 'catalog_editor', sources=['Mine'])
    csrf = login(portal, 'catalog_editor')
    rows = portal.client.get('/api/vendors').json()['vendors']
    def edited(name):
        return [dict(row, max_pages=50) if row['name'] == name else row for row in rows]
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': edited('Mine')}).status_code == 200
    rows = portal.client.get('/api/vendors').json()['vendors']
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': edited('Theirs')}).status_code == 403
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': [r for r in rows if r['name'] == 'Mine']}).status_code == 403
    assert portal.indexes.get_indexes('alpha')[1]['max_pages'] != 50
    # Company-wide actions are out of reach of a user limited to some sources.
    assert portal.client.post('/v1/admin/companies/alpha/crawl-schedule/trigger', headers=csrf).status_code == 403
    assert portal.client.post('/v1/admin/companies/alpha/automation/held/publish', headers=csrf).status_code == 403
    assert portal.client.post('/api/run', headers=csrf, json={'vendors': ['Theirs']}).status_code == 403
    assert portal.client.post('/v1/admin/curation', headers=csrf, json={'kind': 'page', 'key': 'https://fixture.invalid/p', 'action': 'remove', 'vendor': 'Theirs'}).status_code == 403
    assert portal.client.post('/v1/admin/curation', headers=csrf, json={'kind': 'page', 'key': 'https://fixture.invalid/p', 'action': 'remove'}).status_code == 403
    assert portal.client.post('/v1/admin/uploads?index=Theirs&filename=a.csv', headers=csrf, content=b'a,b\n1,2\n').status_code == 403
    assert portal.client.post('/v1/admin/ai/calibrate', headers=csrf, json={'vendor_name': 'Theirs'}).status_code == 403


def test_crawl_inclusion_choices_preserve_tenant_source_and_csrf_permissions(portal):
    portal.indexes.save_indexes('alpha', [{'name': 'Mine', 'start_urls': ['https://fixture.invalid/mine']},
                                          {'name': 'Theirs', 'start_urls': ['https://fixture.invalid/theirs']}])
    grant(portal, 'catalog_editor', sources=['Mine'])
    csrf = login(portal, 'catalog_editor')
    body = {'content_types': ['pdf', 'presentations']}
    endpoint = '/v1/admin/media/crawl-scope?index='
    assert portal.client.put(endpoint + 'Mine', json=body).status_code == 403
    assert portal.client.put(endpoint + 'Theirs', headers=csrf, json=body).status_code == 403
    assert portal.client.put(endpoint + 'Mine&company_id=beta', headers=csrf, json=body).status_code == 403
    saved = portal.client.put(endpoint + 'Mine', headers=csrf, json=body)
    assert saved.status_code == 200, saved.text
    indexes = portal.indexes.get_indexes('alpha')
    assert indexes[0]['crawl_content_types'] == ['pdf', 'presentations']
    assert 'images' in indexes[1]['crawl_content_types']
    inventory = portal.client.get('/v1/media/companies/alpha').json()
    assert [r['name'] for r in inventory['sources']] == ['Mine']
    assert inventory['sources'][0]['crawl_content_types'] == ['pdf', 'presentations']


def test_source_credentials_are_write_only_and_masked_round_trip_preserves_them(portal):
    csrf = login(portal)
    row = {'name': 'protected', 'start_urls': ['https://fixture.invalid/#/'],
           'auth_config': {'enabled': True, 'username': 'fixture-user', 'password': 'private-fixture-password'}}
    response = portal.client.post('/api/vendors', headers=csrf, json={'vendors': [row]})
    assert response.status_code == 200, response.text
    assert 'private-fixture-password' not in response.text
    public = response.json()['vendors']
    assert public[0]['auth_config']['password_set']
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': public}).status_code == 200
    assert portal.indexes.get_indexes('alpha')[0]['auth_config']['password'] == 'private-fixture-password'
    from pipeline.config import build_vendor_configs
    from unittest.mock import patch
    with patch.dict('os.environ', {'CATALOG_VENDORS_FILE': str(portal.indexes.indexes_file('alpha'))}):
        runtime = build_vendor_configs()[0]
    assert runtime.auth_config['password'] == 'private-fixture-password'
    assert runtime.auth_config['username'] == 'fixture-user'
    health = portal.client.get('/v1/admin/companies/alpha/automation')
    assert 'private-fixture-password' not in health.text
    assert 'private-fixture-password' not in portal.client.get('/api/vendors').text
    public[0]['auth_config'] = None
    assert portal.client.post('/api/vendors', headers=csrf, json={'vendors': public}).status_code == 200
    assert not portal.indexes.get_indexes('alpha')[0].get('auth_config')


def test_source_browser_commands_preserve_csrf_tenant_and_named_source_scope(portal, tmp_path, monkeypatch):
    from pipeline.crawler import local_browser as bridge
    from backend.services import migration_transfer
    monkeypatch.setattr(migration_transfer, '_temporary_root', lambda company: str(tmp_path / 'transfers' / company))
    monkeypatch.setattr(migration_transfer, 'require_space', lambda *args: None)
    monkeypatch.setattr(bridge, 'root', lambda: tmp_path / 'browser')
    bridge.atomic(bridge.root() / 'heartbeat.json', {'at': __import__('time').time()})
    portal.indexes.save_indexes('alpha', [{'name': 'Mine', 'kind': 'content', 'start_urls': ['https://consist.wyze1.info/#/']},
                                          {'name': 'Theirs', 'start_urls': ['https://fixture.invalid/other']}])
    grant(portal, 'catalog_editor', sources=['Mine'], actions=['crawl'])
    csrf = login(portal, 'catalog_editor')
    endpoint = '/api/v1/source-browser/open?index='
    assert portal.client.post(endpoint + 'Mine').status_code == 403
    assert portal.client.post(endpoint + 'Theirs', headers=csrf).status_code == 403
    assert portal.client.post(endpoint + 'Mine&company_id=beta', headers=csrf).status_code == 403
    assert portal.client.get('/api/v1/source-browser/status?index=Theirs').status_code == 403
    assert portal.client.get('/api/v1/source-browser/export?index=Theirs').status_code == 403
    assert portal.client.get('/api/v1/source-browser/export?index=Mine&company_id=beta').status_code == 403
    exported = portal.client.get('/api/v1/source-browser/export?index=Mine')
    assert exported.status_code == 200
    assert exported.headers['cache-control'] == 'no-store'
    structure = {'root_url': 'https://consist.wyze1.info/#/', 'completed': True,
                 'nodes': [{'url': 'https://consist.wyze1.info/#/', 'title': 'Knowledge', 'kind': 'folder'}], 'edges': []}
    endpoint_structure = '/api/v1/source-browser/structure'
    assert portal.client.post(endpoint_structure + '?index=Mine', json=structure).status_code == 403
    assert portal.client.post(endpoint_structure + '?index=Theirs', headers=csrf, json=structure).status_code == 403
    assert portal.client.post(endpoint_structure + '?index=Mine&company_id=beta', headers=csrf, json=structure).status_code == 403
    assert portal.client.post(endpoint_structure + '?index=Mine', headers=csrf, json=structure).status_code == 200
    original = {'filename': 'fixture.pdf', 'size': 4, 'source_url': 'https://consist.wyze1.info/#/object/view/1'}
    files = '/api/v1/source-browser/files'
    assert portal.client.post(files + '?index=Mine', json=original).status_code == 403
    assert portal.client.post(files + '?index=Theirs', headers=csrf, json=original).status_code == 403
    assert portal.client.post(files + '?index=Mine&company_id=beta', headers=csrf, json=original).status_code == 403
    transfer = portal.client.post(files + '?index=Mine', headers=csrf, json=original)
    assert transfer.status_code == 200, transfer.text
    job = transfer.json()['id']
    endpoint_file = files + '/' + job
    assert portal.client.put(endpoint_file + '?index=Theirs&offset=0', headers=csrf, content=b'data').status_code == 403
    assert portal.client.put(endpoint_file + '?index=Mine&offset=0', content=b'data').status_code == 403
    assert portal.client.put(endpoint_file + '?index=Mine&offset=0', headers=csrf, content=b'data').status_code == 200
    assert portal.client.post(endpoint_file + '/finish?index=Theirs', headers=csrf).status_code == 403
    assert portal.client.delete(endpoint_file + '?index=Mine').status_code == 403
    assert portal.client.delete(endpoint_file + '?index=Mine', headers=csrf).status_code == 200
    opened = portal.client.post(endpoint + 'Mine', headers=csrf)
    assert opened.status_code == 200, opened.text
    jobs = list((bridge.root() / 'requests' / 'local').glob('*.json'))
    assert len(jobs) == 1
    assert json.loads(jobs[0].read_text())['spec']['company'] == 'alpha'
    assert portal.indexes.get_indexes('alpha')[0]['local_browser_enabled']
