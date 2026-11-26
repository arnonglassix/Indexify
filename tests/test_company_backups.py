import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.core.config import settings
from backend.schemas.company import CompanyUpsertRequest
from backend.services.company_service import CompanyService
from backend.services.backup_service import BackupService, BackupError
from backend.services.cloud_backup_service import CloudBackupService
from scripts.backup_runtime import restore, verify


@pytest.fixture
def backups(tmp_path, monkeypatch):
    from backend.services.index_service import IndexService
    from backend.services.user_service import CompanyUserService
    from backend.services.ai_gateway import AiGatewayService

    state = tmp_path / 'state'
    state.mkdir()
    for attr, path in [('STATE_ROOT', state), ('OUT_ROOT', tmp_path / 'out'), ('COMPANY_JOBS_DIR', state / 'jobs'),
                       ('VENDORS_FILE', state / 'vendors.json'), ('AI_CONFIG_FILE', state / 'ai.json')]:
        monkeypatch.setattr(settings, attr, path)
    companies = CompanyService(str(state / 'companies.json'))
    for cid in ['alpha', 'beta']:
        companies.upsert_company(CompanyUpsertRequest(company_id=cid, company_name=cid,
            api_keys=[f'fixture-live-{cid}'], admin_keys=[f'fixture-admin-{cid}']))
    indexes = IndexService(str(state / 'indexes'))
    indexes.save_indexes('alpha', [{'name': 'Shared', 'start_urls': ['https://alpha.invalid/catalog'],
                                  'auth_config': {'password': 'fixture-password'}, 'custom_selectors': {'title': 'h1'}}], sync_company=False)
    indexes.save_indexes('beta', [{'name': 'Shared', 'start_urls': ['https://beta.invalid/private']}], sync_company=False)
    monkeypatch.setattr('backend.services.company_service.company_service', companies)
    monkeypatch.setattr('backend.services.index_service.index_service', indexes)
    monkeypatch.setattr('backend.services.user_service.company_user_service', CompanyUserService(str(state / 'users')))
    monkeypatch.setattr('backend.services.ai_gateway.ai_gateway', AiGatewayService(str(state / 'ai')))
    monkeypatch.setattr(settings, 'SUPER_ADMIN_KEYS', {'fixture-operator'})
    monkeypatch.setattr(settings, 'GLOBAL_API_KEYS', set())
    svc = BackupService(tmp_path / 'backups')
    monkeypatch.setattr('backend.routers.backups.backup_service', svc)
    return svc


def test_configuration_roundtrip_preserves_urls_secrets_and_tenant_isolation(backups, tmp_path):
    learned = f'query_learning/{hashlib.sha256(b"alpha").hexdigest()}.json'
    for relative in ['companies_features/alpha_features.json', 'company_schedules/alpha_schedule.json',
                     'ai/alpha_ai.json', 'users/alpha_users.json', learned,
                     'auth_sessions/companies/alpha/shared_session.json']:
        path = settings.STATE_ROOT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"fixture":"preserved"}')
    other_session = settings.STATE_ROOT / 'auth_sessions/companies/beta/shared_session.json'
    other_session.parent.mkdir(parents=True)
    other_session.write_text('{"fixture":"other tenant"}')
    result = backups.create('alpha')
    path = backups.resolve(result['backup_id'], 'alpha')
    target = tmp_path / 'recovered'
    assert restore(path, target) == result['file_count']
    companies = json.loads((target / 'state/retrieval_companies.json').read_text())
    assert [row['company_id'] for row in companies] == ['alpha']
    assert companies[0]['admin_keys'] == ['fixture-admin-alpha']
    raw = (target / 'state/company_indexes/alpha.json').read_text()
    assert 'https://alpha.invalid/catalog' in raw and 'fixture-password' in raw
    assert not (target / 'state/company_indexes/beta.json').exists()
    for relative in ['companies_features/alpha_features.json', 'company_schedules/alpha_schedule.json',
                     'companies_ai/alpha_ai.json', 'companies_users/alpha_users.json', learned,
                     'auth_sessions/companies/alpha/shared_session.json']:
        assert json.loads((target / 'state' / relative).read_text()) == {'fixture': 'preserved'}
    assert not (target / 'state/auth_sessions/companies/beta').exists()
    assert backups.history('beta') == []
    with pytest.raises(BackupError, match='not found'):
        backups.resolve(result['backup_id'], 'beta')
    with pytest.raises(ValueError, match='empty'):
        restore(path, target)


def test_local_browser_sessions_are_backed_up_without_jobs_or_other_tenants(backups, tmp_path):
    for kind in ('sessions', 'byparr_sessions'):
        for cid in ('alpha', 'beta'):
            folder = settings.STATE_ROOT / 'local_browser' / kind / cid
            folder.mkdir(parents=True)
            (folder / 'fixture.json').write_text(json.dumps({'tenant': cid, 'cookie': 'fixture-private-cookie'}))
    jobs = settings.STATE_ROOT / 'local_browser' / 'requests' / 'local'
    jobs.mkdir(parents=True)
    (jobs / 'fixture.json').write_text('{"private":"command"}')
    result = backups.create('alpha')
    target = tmp_path / 'browser-session-restore'
    restore(backups.resolve(result['backup_id'], 'alpha'), target)
    for kind in ('sessions', 'byparr_sessions'):
        assert json.loads((target / 'state/local_browser' / kind / 'alpha/fixture.json').read_text())['tenant'] == 'alpha'
        assert not (target / 'state/local_browser' / kind / 'beta').exists()
    assert not (target / 'state/local_browser/requests').exists()


def test_data_archive_contains_active_catalog_and_database(backups, tmp_path, monkeypatch):
    directory = settings.OUT_ROOT / '_runs/version/companies/alpha/Vendor'
    directory.mkdir(parents=True)
    (directory / 'products.jsonl').write_text('{"sku":"published"}\n')
    active = settings.OUT_ROOT / '_active'
    active.mkdir()
    (active / 'alpha.json').write_text(json.dumps({'path': '_runs/version/companies/alpha'}))
    def database(archive, files, ids):
        assert ids == ['alpha']
        data = b'{"company_id":"alpha","sku":"db-only","embedding":"[0.1,0.2]"}\n'
        archive.writestr('database/products.jsonl', data)
        files['database/products.jsonl'] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(backups, '_database', database)
    from backend.services import media_service as media
    from backend.services.catalog_storage import atomic_json
    atomic_json(media.root('alpha') / 'config.json', {**media.DEFAULTS, 'api_key': 'fixture-media-key'})
    with media.database('alpha') as db:
        db.execute('INSERT INTO usage VALUES(?,?,?)', ('2026-09-16', 2, 12))
    preview = media.root('alpha') / 'previews'
    preview.mkdir(); (preview / 'fixture.jpg').write_bytes(b'fixture-preview')
    scratch = settings.STATE_ROOT / 'media_tmp' / 'alpha'
    scratch.mkdir(parents=True); (scratch / 'temporary.mp4').write_bytes(b'not-in-backup')
    presentation = settings.STATE_ROOT / 'presentations/alpha/deck/version'
    presentation.mkdir(parents=True)
    (presentation / 'render.pdf').write_bytes(b'fixture-slide-preview')
    (presentation / 'render.pdf.tmp').write_bytes(b'unfinished conversion')
    atomic_json(presentation.parent / 'state.json', {'active': {'slides': [{'notes': 'fixture speaker note'}]}})
    result = backups.create('alpha', 'data')
    assert result['database_included']
    with ZipFile(backups.resolve(result['backup_id'])) as archive:
        assert b'published' in archive.read('out_catalogs/companies/alpha/Vendor/products.jsonl')
        assert b'db-only' in archive.read('database/products.jsonl')
        assert b'fixture-media-key' in archive.read('state/media/alpha/config.json')
        assert archive.read('state/media/alpha/previews/fixture.jpg') == b'fixture-preview'
        assert not any('media_tmp' in name for name in archive.namelist())
        assert archive.read('state/presentations/alpha/deck/version/render.pdf') == b'fixture-slide-preview'
        assert not any(name.endswith('.tmp') for name in archive.namelist())
        assert b'fixture speaker note' in archive.read('state/presentations/alpha/deck/state.json')
        snapshot = json.loads(archive.read('state/media/alpha/export.json'))
        media.restore_export(snapshot, tmp_path / 'media-staging.sqlite3')
        assert snapshot['usage'][0]['images'] == 2
    restored = tmp_path / 'presentation-restore'
    restore(backups.resolve(result['backup_id']), restored)
    assert (restored / 'state/presentations/alpha/deck/version/render.pdf').is_file()


def test_database_failure_never_publishes_partial_backup(backups, monkeypatch):
    def unavailable(*args):
        raise BackupError('Database unavailable')
    monkeypatch.setattr(backups, '_database', unavailable)
    with pytest.raises(BackupError):
        backups.create('alpha', 'data')
    assert backups.history() == []
    assert not list(backups.root.glob('*.partial'))


def test_corrupt_archive_rejected_before_restore(backups, tmp_path):
    item = backups.create('alpha')
    path = backups.resolve(item['backup_id'])
    with ZipFile(path, 'a') as archive:
        archive.writestr('unlisted.txt', 'tampered')
    with pytest.raises(ValueError, match='manifest'):
        restore(path, tmp_path / 'target')
    assert not (tmp_path / 'target').exists()


def test_backup_routes_require_admin_and_enforce_scope(backups):
    client = TestClient(app)
    url = '/v1/admin/companies/alpha/backups'
    assert client.get(url).status_code == 401
    assert client.get(url, headers={'x-api-key': 'fixture-live-alpha'}).status_code == 403
    admin = {'x-company-admin-key': 'fixture-admin-alpha'}
    response = client.post(url, headers=admin, json={'mode': 'configuration'})
    assert response.status_code == 200, response.text
    bid = response.json()['backup_id']
    assert client.get(f'{url}/{bid}/download', headers=admin).status_code == 200
    assert client.get('/v1/admin/backups', headers=admin).status_code == 403
    assert client.get('/v1/admin/backups/cloud', headers=admin).status_code == 403
    assert client.get(url.replace('alpha', 'beta'), headers=admin).status_code == 403
    assert client.get(f'/v1/admin/companies/beta/backups/{bid}/download', headers={'x-company-admin-key': 'fixture-admin-beta'}).status_code == 400
    assert client.post(url, headers=admin, json={'mode': 'unknown'}).status_code == 422


def test_all_companies_backup_cannot_be_downloaded_by_company_admin(backups):
    result = backups.create()
    assert result['company_ids'] == ['alpha', 'beta']
    with pytest.raises(BackupError):
        backups.resolve(result['backup_id'], 'alpha')
    assert backups.history('alpha') == []


def test_schedule_persists_disabled_state_and_due_time(backups, monkeypatch):
    cloud = CloudBackupService(backups)
    monkeypatch.setattr(cloud, 'test_connection', lambda config: {'ok': True})
    config = dict(enabled=True, remote='fixture', folder='backups', interval_hours=24, mode='configuration')
    saved = cloud.save(config)
    assert cloud.due_at() == saved['schedule_started_at'] + 86400
    assert cloud.save(config)['schedule_started_at'] == saved['schedule_started_at']
    reloaded = CloudBackupService(backups)
    assert reloaded.config() == saved
    assert reloaded.due_at(status={'state': 'failed', 'finished_at': saved['schedule_started_at'] + 1}) == saved['schedule_started_at'] + 901
    cloud.save({**config, 'enabled': False})
    assert cloud.due_at() is None


def test_cloud_upload_verified_and_failure_retains_local_archive(backups, tmp_path, monkeypatch):
    cloud = CloudBackupService(backups)
    remote = {}
    def command(args, timeout=120):
        assert args[0] == 'copyto'
        if args[1].startswith('fixture:'):
            Path(args[2]).write_bytes(remote[args[1]])
        else:
            remote[args[2]] = Path(args[1]).read_bytes()
        return ''
    monkeypatch.setattr(cloud, '_command', command)
    config = dict(enabled=True, remote='fixture', folder='backups', interval_hours=24, mode='configuration')
    cloud.run(config)
    assert cloud.status()['state'] == 'success'
    previous_success = cloud.status()['last_success_at']
    assert any(name.endswith('.sha256') for name in remote)
    def failure(*args, **kwargs):
        raise BackupError('Fixture upload failure')
    monkeypatch.setattr(cloud, '_command', failure)
    cloud.run(config)
    assert cloud.status()['state'] == 'failed'
    assert cloud.status()['last_success_at'] == previous_success
    assert len(backups.history()) == 2
    assert verify(backups.resolve(cloud.status()['backup_id'])) > 0


def test_cloud_readback_mismatch_is_not_success(backups, monkeypatch):
    cloud = CloudBackupService(backups)
    def command(args, timeout=120):
        if args[1].startswith('fixture:'):
            Path(args[2]).write_bytes(b'corrupt download')
        return ''
    monkeypatch.setattr(cloud, '_command', command)
    cloud.run(dict(enabled=True, remote='fixture', folder='backups', interval_hours=24, mode='configuration'))
    assert cloud.status()['state'] == 'failed'
    assert not cloud.status()['last_success_at']
    assert 'verification failed' in cloud.status()['error']


def test_interrupted_run_recovers_and_scheduled_run_is_not_early(backups, monkeypatch):
    from backend.services.catalog_storage import atomic_json
    cloud = CloudBackupService(backups)
    atomic_json(backups.root / 'cloud-status.json', {'state': 'running', 'last_success_at': None})
    assert cloud.status()['state'] == 'failed'
    monkeypatch.setattr(cloud, 'test_connection', lambda config: {'ok': True})
    config = dict(enabled=True, remote='fixture', folder='backups', interval_hours=24, mode='configuration')
    cloud.save(config)
    runs = []
    monkeypatch.setattr(cloud, '_run', lambda config: runs.append(config))
    cloud.run(scheduled=True)
    assert not runs
    monkeypatch.setattr('backend.services.cloud_backup_service.time.time', lambda: cloud.config()['schedule_started_at'] + 90000)
    cloud.run(scheduled=True)
    assert len(runs) == 1


def test_source_changed_during_capture_is_rejected(backups, monkeypatch):
    path = settings.STATE_ROOT / 'companies_features/alpha_features.json'
    path.parent.mkdir(parents=True)
    path.write_text('{"enabled":true}')
    def changing_database(*args):
        path.write_text('{"enabled":false,"changed":true}')
    monkeypatch.setattr(backups, '_database', changing_database)
    with pytest.raises(BackupError, match='changed'):
        backups.create('alpha', 'data')
    assert backups.history() == []


def test_real_rclone_transport_with_isolated_local_remote(backups, tmp_path, monkeypatch):
    cloud = CloudBackupService(backups)
    try:
        cloud.executable()
    except BackupError:
        pytest.skip('Install rclone to exercise the actual transport')
    remote = tmp_path / 'remote'
    remote.mkdir()
    config_path = tmp_path / 'rclone.conf'
    config_path.write_text(f'[fixture]\ntype = alias\nremote = {remote.as_posix()}\n', encoding='utf-8')
    monkeypatch.setenv('RCLONE_CONFIG', str(config_path))
    config = dict(enabled=True, remote='fixture', folder='backups', interval_hours=24, mode='configuration')
    assert cloud.test_connection(config)['ok']
    cloud.run(config)
    assert cloud.status()['state'] == 'success', cloud.status()
    assert len(list((remote / 'backups').glob('*.zip'))) == 1
    assert not list((remote / 'backups').glob('connection-check-*'))


@pytest.mark.parametrize('remote,folder', [(':s3,secret=x:', 'folder'), ('--config', '../escape'), ('x', '/bad/../path'), ('C', 'a:b')])
def test_cloud_rejects_inline_credentials_and_path_arguments(backups, remote, folder):
    with pytest.raises(BackupError):
        CloudBackupService(backups).destination(dict(remote=remote, folder=folder, mode='data', interval_hours=24))
