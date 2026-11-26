"""Tenant-isolated, verified application archives. Cloud credentials stay on the host."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid
from datetime import datetime, timezone
from zipfile import ZipFile, ZIP_DEFLATED

from ..core.config import settings
from ..core.database import db_manager
from .catalog_storage import _company_id, active_company_dir, atomic_json
from .crawler_process import crawler_lease
from scripts.backup_runtime import verify


class BackupError(ValueError):
    pass


def _json(data):
    return json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')


class BackupService:
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get('BACKUP_ROOT') or settings.PROJECT_ROOT / 'runtime_backups' / 'companies')

    def _prepare(self):
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self, company_id='', mode='configuration', base_url=''):
        from .company_service import company_service
        from .index_service import index_service
        from .user_service import company_user_service
        from .ai_gateway import ai_gateway

        if mode not in {'configuration', 'data'}:
            raise BackupError('Invalid backup mode')
        cid = _company_id(company_id) if company_id else ''
        ids = [cid] if cid else sorted(row['company_id'] for row in company_service.list_companies())
        records = json.loads(_json([company_service.get_company_raw(_company_id(item)) for item in ids]))
        if not ids or any(row is None for row in records):
            raise BackupError('Company not found or no companies available')
        self._prepare()
        backup_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:12]
        output = self.root / f'{backup_id}.zip'
        temporary = output.with_suffix('.partial')
        files, observed, missing, restore_map = {}, {}, set(), {}
        manifest = dict(version=1, backup_id=backup_id, created_at=time.time(), company_ids=ids,
                        scope=cid or 'all', mode=mode, contains_secrets=True, database_included=False,
                        consistency='Files checked for changes; database repeatable-read snapshot.',
                        files=files)
        try:
            with crawler_lease(self.root / 'capture.lock'), ZipFile(temporary, 'x', ZIP_DEFLATED, allowZip64=True) as archive:
                def add(name, data):
                    archive.writestr(name, data)
                    files[name] = hashlib.sha256(data).hexdigest()

                def source(path, name, logical):
                    path = Path(path)
                    if not path.exists():
                        missing.add(path)
                        return
                    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
                        raise BackupError('Linked files cannot be backed up')
                    before = path.stat()
                    digest = hashlib.sha256()
                    with path.open('rb') as src, archive.open(name, 'w', force_zip64=True) as dst:
                        while chunk := src.read(1024 * 1024):
                            dst.write(chunk)
                            digest.update(chunk)
                    files[name] = digest.hexdigest()
                    observed[path] = (before.st_mtime_ns, before.st_size)
                    restore_map[name] = logical

                def tree(directory, prefix, logical, skip_temporary=False):
                    directory = Path(directory)
                    members = sorted(directory.rglob('*')) if directory.exists() else []
                    if skip_temporary:
                        members = [path for path in members if path.suffix != '.tmp']
                    for path in members:
                        if path.is_symlink():
                            raise BackupError('Linked files cannot be backed up')
                        if path.is_file():
                            relative = path.relative_to(directory).as_posix()
                            source(path, f'{prefix}/{relative}', f'{logical}/{relative}')
                    return {p for p in members if p.is_file()}

                add('state/retrieval_companies.json', _json(records))
                restore_map['state/retrieval_companies.json'] = 'COMPANIES_FILE (merge selected company records)'
                catalog_trees = []
                for tenant in ids:
                    from .portal_store import export_tenant
                    portal_name = f'state/portal_operations/{tenant}.json'
                    add(portal_name, _json(export_tenant(tenant)))
                    restore_map[portal_name] = 'Tenant search quality and configuration history; excludes browser sessions'
                    state_files = [
                        (settings.STATE_ROOT / 'media' / tenant / 'config.json', f'media/{tenant}/config.json', 'Media configuration'),
                        (index_service.indexes_file(tenant), f'company_indexes/{tenant}.json', 'COMPANY_INDEXES_DIR'),
                        (Path(ai_gateway.base_dir) / f'{tenant}_ai.json', f'companies_ai/{tenant}_ai.json', 'AI gateway base directory'),
                        (Path(company_user_service.base_dir) / f'{tenant}_users.json', f'companies_users/{tenant}_users.json', 'User service base directory'),
                    ]
                    for folder, suffix in [('companies_features', '_features'), ('company_schedules', '_schedule')]:
                        relative = f'{folder}/{tenant}{suffix}.json'
                        state_files.append((settings.STATE_ROOT / relative, relative, f'STATE_ROOT/{relative}'))
                    identity = hashlib.sha256(tenant.encode()).hexdigest()
                    relative = f'query_learning/{identity}.json'
                    state_files.append((settings.STATE_ROOT / relative, relative, f'STATE_ROOT/{relative}'))
                    # The Glassix connection, credentials included (backups are owner-only).
                    relative = f'glassix_kb/{tenant}/config.json'
                    state_files.append((settings.STATE_ROOT / relative, relative, f'STATE_ROOT/{relative}'))
                    # Preserve legacy user files as well; installations have used both names.
                    relative = f'company_users/{tenant}_users.json'
                    state_files.append((settings.STATE_ROOT / relative, relative, f'STATE_ROOT/{relative}'))
                    for path, relative, logical in state_files:
                        source(path, f'state/{relative}', logical)
                    tree(settings.STATE_ROOT / 'auth_sessions' / 'companies' / tenant,
                         f'state/auth_sessions/companies/{tenant}', f'STATE_ROOT/auth_sessions/companies/{tenant}')
                    for session_kind in ('sessions', 'byparr_sessions'):
                        tree(settings.STATE_ROOT / 'local_browser' / session_kind / tenant,
                             f'state/local_browser/{session_kind}/{tenant}', f'STATE_ROOT/local_browser/{session_kind}/{tenant}')
                    endpoints = company_service.get_company_endpoints(tenant, base_url)
                    # Curl snippets duplicate secrets; the raw record already preserves company keys.
                    add(f'companies/{tenant}/endpoints.json', _json({'company_id': tenant, 'endpoints': endpoints['endpoints']}))
                    if mode == 'data':
                        tree(settings.STATE_ROOT / 'presentations' / tenant,
                             f'state/presentations/{tenant}', f'STATE_ROOT/presentations/{tenant}', skip_temporary=True)
                        from .media_service import export_tenant as export_media
                        add(f'state/media/{tenant}/export.json', _json(export_media(tenant)))
                        restore_map[f'state/media/{tenant}/export.json'] = 'Media assets, queue and usage; import offline into tenant media.sqlite3; reset processing leases'
                        tree(settings.STATE_ROOT / 'media' / tenant / 'previews',
                             f'state/media/{tenant}/previews', f'STATE_ROOT/media/{tenant}/previews')
                        pointer = settings.OUT_ROOT / '_active' / f'{tenant}.json'
                        source(pointer, f'companies/{tenant}/original-active.json', 'Reference only; catalog materialized under companies/')
                        directory = active_company_dir(settings.OUT_ROOT, tenant)
                        members = tree(directory, f'out_catalogs/companies/{tenant}', f'OUT_ROOT/companies/{tenant}')
                        catalog_trees.append((directory, members))
                        # Uploaded files live outside the catalog runs; without them a
                        # restore would lose every page and product they produced.
                        tree(settings.STATE_ROOT / 'uploads' / tenant,
                             f'state/uploads/{tenant}', f'STATE_ROOT/uploads/{tenant}')
                        source(settings.COMPANY_JOBS_DIR / f'{tenant}.jsonl', f'state/company_jobs/{tenant}.jsonl', 'COMPANY_JOBS_DIR')
                        # Which Glassix snippets were already written, so a restore does not duplicate them.
                        relative = f'glassix_kb/{tenant}/sync_state.json'
                        source(settings.STATE_ROOT / relative, f'state/{relative}', f'STATE_ROOT/{relative}')
                if not cid:
                    for path, relative in [(settings.VENDORS_FILE, 'vendors.json'), (settings.AI_CONFIG_FILE, 'ai_config.json'),
                                           (settings.STATE_ROOT / 'learned_query_terms.json', 'learned_query_terms.json')]:
                        source(path, f'state/{relative}', f'Shared configuration: {relative}')
                    for session in (settings.STATE_ROOT / 'auth_sessions').glob('*_session.json'):
                        source(session, f'state/auth_sessions/{session.name}', f'STATE_ROOT/auth_sessions/{session.name}')
                if mode == 'data':
                    self._database(archive, files, ids)
                    manifest['database_included'] = True
                for path, stamp in observed.items():
                    stat = path.stat()
                    if stamp != (stat.st_mtime_ns, stat.st_size):
                        raise BackupError('Data changed during backup; retry when writers are idle')
                if any(path.exists() for path in missing) or records != [company_service.get_company_raw(item) for item in ids]:
                    raise BackupError('Configuration changed during backup; retry')
                for directory, members in catalog_trees:
                    if members != {p for p in directory.rglob('*') if p.is_file()}:
                        raise BackupError('Catalog changed during backup; retry')
                add('restore-map.json', _json(restore_map))
                add('RECOVERY.md', (settings.PROJECT_ROOT / 'docs/company-backups.md').read_bytes())
                archive.writestr('backup-manifest.json', _json(manifest))
            verify(temporary)
            os.replace(temporary, output)
            summary = {k: v for k, v in manifest.items() if k != 'files'}
            summary.update(size_bytes=output.stat().st_size, file_count=len(files), verified_at=time.time())
            atomic_json(output.with_suffix('.json'), summary)
            return summary
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def _database(self, archive, files, ids):
        try:
            with db_manager.get_connection() as conn, conn.transaction():
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                for table in ('companies', 'products'):
                    name = f'database/{table}.jsonl'
                    digest = hashlib.sha256()
                    with conn.cursor(name='backup_' + table) as cursor, archive.open(name, 'w', force_zip64=True) as dst:
                        # Fixed table names; scope is always a bound parameter. Include embeddings.
                        cursor.execute(f"SELECT (to_jsonb(t) - 'tsv_content')::text AS row FROM {table} t WHERE company_id = ANY(%s)", (ids,))
                        for row in cursor:
                            data = (row['row'] + '\n').encode('utf-8')
                            dst.write(data)
                            digest.update(data)
                    files[name] = digest.hexdigest()
        except Exception as exc:
            raise BackupError('Database backup failed; no complete archive was created. Check database availability or use configuration only.') from exc

    def history(self, company_id=''):
        self._prepare()
        items = []
        for path in sorted(self.root.glob('*.json'), reverse=True):
            if not re.fullmatch(r'\d{8}T\d{6}Z-[a-f0-9]{12}', path.stem):
                continue
            try:
                row = json.loads(path.read_text(encoding='utf-8'))
                if (not company_id or row['scope'] == company_id) and path.with_suffix('.zip').is_file():
                    items.append(row)
            except (ValueError, KeyError, OSError):
                continue
        return items[:100]

    def resolve(self, backup_id, company_id=''):
        if not re.fullmatch(r'\d{8}T\d{6}Z-[a-f0-9]{12}', backup_id):
            raise BackupError('Backup not found')
        path = self.root / f'{backup_id}.zip'
        meta = path.with_suffix('.json')
        if not path.is_file() or not meta.is_file() or path.is_symlink() or meta.is_symlink():
            raise BackupError('Backup not found')
        row = json.loads(meta.read_text(encoding='utf-8'))
        if company_id and row['scope'] != company_id:
            raise BackupError('Backup not found')
        return path

    def verify_backup(self, backup_id, company_id=''):
        path = self.resolve(backup_id, company_id)
        count = verify(path)
        summary = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
        summary['verified_at'] = time.time()
        atomic_json(path.with_suffix('.json'), summary)
        return {'ok': True, 'file_count': count}


backup_service = BackupService()
