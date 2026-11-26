"""Versioned tenant settings. Changes and restores share the same write lock."""
from contextvars import ContextVar
from collections import defaultdict
from functools import wraps
import hashlib
import json
import re
import threading
import time
import uuid
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from .portal_store import connection

actor_context = ContextVar('configuration_actor', default='system')
restore_context = ContextVar('configuration_restore', default=None)
_locks = defaultdict(threading.RLock)
RUNTIME = {'updated_at', 'created_at', 'last_run_at', 'last_run_status', 'next_run_at',
           'mcp_ready_at', 'last_ingest_at', 'last_collected_at', 'collected_products',
           'product_count', 'catalog_coverage_pct', 'catalog_missing', 'needs_recrawl', 'has_custom_key'}
COMPANY_FIELDS = {'company_name', 'name', 'domain_type', 'description', 'contact_email', 'vendors', 'metadata', 'data_types'}
SENSITIVE = re.compile(r'password|secret|token|api.?key|admin.?key|authorization|cookie|auth_config|access_header', re.I)

def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))

def fingerprint(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()

def redact(value):
    if isinstance(value, dict):
        return {k: ('[hidden]' if SENSITIVE.search(k) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str) and value.startswith(('https://', 'http://')):
        try:
            url = urlsplit(value)
            return urlunsplit((url.scheme, url.netloc.split('@')[-1], url.path,
                              urlencode([(k, '[hidden]' if SENSITIVE.search(k) else v) for k, v in parse_qsl(url.query, keep_blank_values=True)]), ''))
        except ValueError:
            return '[invalid URL]'
    return value

def snapshot(service, domain, cid):
    # Manual changes to the searchable data: what was removed or edited by hand, and
    # which files were uploaded. Their services expose the snapshot themselves.
    if domain in {'curation', 'uploads'}:
        return service.snapshot(cid)
    if domain == 'company':
        row = service.get_company_raw(cid)
        return {k: v for k, v in row.items() if k in COMPANY_FIELDS} if row else None
    if domain == 'indexes':
        return [{k: v for k, v in row.items() if k not in RUNTIME} for row in service.get_indexes(cid)]
    if domain == 'schedule':
        row = service.get_company_crawl_schedule(cid)
    elif domain == 'features':
        row = service.get_company_features(cid)
    elif domain in {'glassix', 'media'}:
        row = service.get_config(cid)
    else:
        row = service.get_company_ai_config(cid).model_dump(mode='json')
    return {k: v for k, v in row.items() if k not in RUNTIME}

def tracked(domain):
    def decorate(method):
        @wraps(method)
        def write(self, *args, **kwargs):
            first = args[0] if args else kwargs.get('payload' if domain == 'company' else 'company_id')
            cid = str(first.company_id if domain == 'company' else first).strip().lower()
            with _locks[(cid, domain)]:
                before = snapshot(self, domain, cid)
                revision = uuid.uuid4().hex
                with connection() as db:
                    db.execute('INSERT INTO revisions VALUES (?,?,?,?,?,?,NULL,?,?)',
                               (revision, cid, domain, time.time(), actor_context.get(), dump(before), 'pending', restore_context.get()))
                try:
                    result = method(self, *args, **kwargs)
                    after = snapshot(self, domain, cid)
                    with connection() as db:
                        if before == after:
                            db.execute('DELETE FROM revisions WHERE id=?', (revision,))
                        else:
                            db.execute("UPDATE revisions SET after_json=?,state='complete' WHERE id=?", (dump(after), revision))
                    return result
                except Exception:
                    with connection() as db:
                        db.execute("UPDATE revisions SET state='failed' WHERE id=?", (revision,))
                    raise
        return write
    return decorate

def adapter(domain):
    from .company_service import company_service
    from .index_service import index_service
    from .ai_gateway import ai_gateway
    if domain == 'indexes': return index_service
    if domain == 'ai': return ai_gateway
    if domain == 'glassix':
        from .glassix_kb import glassix_kb
        return glassix_kb
    if domain == 'media':
        from .media_service import media_settings
        return media_settings
    if domain == 'curation':
        from .curation_service import curation_history
        return curation_history
    if domain == 'uploads':
        from .upload_service import upload_history
        return upload_history
    if domain in {'company', 'schedule', 'features'}: return company_service
    raise ValueError('Unknown configuration type')

def history(cid, limit=100):
    with connection() as db:
        rows = db.execute('SELECT id,domain,at,actor,state,restored_from FROM revisions WHERE company_id=? ORDER BY at DESC LIMIT ?', (cid, limit)).fetchall()
    return [dict(row) for row in rows]

def revision(cid, revision_id):
    with connection() as db:
        row = db.execute('SELECT * FROM revisions WHERE id=? AND company_id=?', (revision_id, cid)).fetchone()
    if not row: raise KeyError('Revision not found')
    return dict(row)

def detail(cid, revision_id):
    row = revision(cid, revision_id)
    current = snapshot(adapter(row['domain']), row['domain'], cid)
    before, after = json.loads(row.pop('before_json')), json.loads(row.pop('after_json') or 'null')
    return {**row, 'before': redact(before), 'after': redact(after), 'current': redact(current),
            'current_hash': fingerprint(current)}

def restore(cid, revision_id, target, expected_hash):
    row = revision(cid, revision_id)
    if target not in {'before', 'after'} or row['state'] != 'complete':
        raise ValueError('This revision cannot be restored')
    if row['domain'] == 'uploads':
        # The history keeps the file list, not the files; a file comes back by uploading it.
        raise ValueError('Uploaded files cannot be restored from history; upload the file again')
    value = json.loads(row[target + '_json'] or 'null')
    if value is None: raise ValueError('Restoring a deleted or nonexistent company is not supported')
    domain, service = row['domain'], adapter(row['domain'])
    with _locks[(cid, domain)]:
        if fingerprint(snapshot(service, domain, cid)) != expected_hash:
            raise RuntimeError('Settings changed after preview. Refresh and compare again.')
        token = restore_context.set(revision_id)
        try:
            if domain == 'company':
                from ..schemas.company import CompanyUpsertRequest
                current = service.get_company_raw(cid)
                if not current: raise ValueError('Company no longer exists')
                service.upsert_company(CompanyUpsertRequest(**{**current, **value, 'company_id': cid}))
            elif domain == 'indexes':
                runtime = {r['name']: {k: v for k, v in r.items() if k in RUNTIME} for r in service.get_indexes(cid)}
                service.save_indexes(cid, [{**v, **runtime.get(v['name'], {})} for v in value])
            elif domain == 'schedule': service.save_company_crawl_schedule(cid, value)
            elif domain == 'curation': service.replace(cid, value)
            # The stored revision holds the key and secret, so they come back exactly.
            elif domain in {'glassix', 'media'}: service.save_config(cid, value, keep_secrets=False)
            elif domain == 'features':
                # Features are booleans; supply explicit false for flags introduced later.
                current = service.get_company_features(cid)
                service.save_company_features(cid, {**{k: False for k in current}, **value})
            else:
                from ..schemas.ai import CompanyAiConfigSaveRequest
                service.save_company_ai_config(cid, CompanyAiConfigSaveRequest(**value))
        finally: restore_context.reset(token)
    return {'ok': True, 'items': history(cid)}
