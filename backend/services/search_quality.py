"""Tenant search outcomes and repeatable expected-product evaluations."""
from contextvars import ContextVar
import json
import math
import re
import time
import uuid
from .portal_store import connection

evaluating = ContextVar('search_quality_evaluating', default=False)
PRUNE_EVERY = 50

def clean_query(query):
    text = str(query or '').strip()[:500]
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[email]', text)
    text = re.sub(r'(?i)(?:hc_(?:live|admin)_|sk-|tok_)[\w-]+', '[credential]', text)
    text = re.sub(r'(?i)(password|token|api[_-]?key)\s*[:=]\s*\S+', r'\1=[hidden]', text)
    return text

def has_letters(query):
    """A query that lost its text in transit ("??? ??????") carries no letters. It is
    not a customer search, so it must not be counted or offered for investigation."""
    return bool(re.search(r'[^\W\d_]', str(query or '')))

def record(req, count, latency, failed):
    cid = str(getattr(req, 'company_id', '') or '').strip().lower()
    query = clean_query(getattr(req, 'query', None) or getattr(req, 'q', ''))
    if not cid or not query or not has_letters(query) or evaluating.get(): return
    with connection() as db:
        inserted = db.execute('INSERT INTO search_events(company_id,at,query,count,latency,failed) VALUES (?,?,?,?,?,?)',
                              (cid, time.time(), query, count, latency, int(failed))).lastrowid
        # Trimming scans up to 10,000 rows, so it runs on one insert in PRUNE_EVERY;
        # the log may exceed its bound by that many rows at most.
        if inserted % PRUNE_EVERY == 0:
            db.execute('DELETE FROM search_events WHERE company_id=? AND (at<? OR id NOT IN (SELECT id FROM search_events WHERE company_id=? ORDER BY id DESC LIMIT 10000))',
                       (cid, time.time() - 90 * 86400, cid))

def summary(cid, days=7):
    with connection() as db:
        rows = db.execute('SELECT query,count,latency,failed,at FROM search_events WHERE company_id=? AND at>=? ORDER BY at DESC',
                          (cid, time.time() - days * 86400)).fetchall()
    rows = [row for row in rows if has_letters(row['query'])]
    empty, errors = {}, 0
    for row in rows:
        errors += row['failed']
        if row['count'] == 0 and not row['failed']:
            entry = empty.setdefault(row['query'], {'query': row['query'], 'count': 0, 'last_at': row['at']})
            entry['count'] += 1
    latency = sorted(r['latency'] for r in rows)
    total, zeros = len(rows), sum(item['count'] for item in empty.values())
    return {'days': days, 'searches': total, 'errors': errors, 'empty': zeros,
            'empty_rate': round(100 * zeros / total, 1) if total else None,
            'p95_ms': round(latency[math.ceil(len(latency)*.95)-1], 1) if latency else None,
            'empty_queries': sorted(empty.values(), key=lambda r: r['count'], reverse=True)[:30]}

def cases(cid):
    with connection() as db:
        return [dict(row) for row in db.execute('SELECT * FROM quality_cases WHERE company_id=? ORDER BY created', (cid,))]

def add_case(cid, query, expected):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT count(*) FROM quality_cases WHERE company_id=?', (cid,)).fetchone()[0] >= 50:
            raise ValueError('Maximum 50 search examples per company')
        db.execute('INSERT OR IGNORE INTO quality_cases VALUES (?,?,?,?,?)',
                   (uuid.uuid4().hex, cid, clean_query(query), expected.strip(), time.time()))
    return cases(cid)

def delete_case(cid, case_id):
    with connection() as db:
        db.execute('DELETE FROM quality_cases WHERE company_id=? AND id=?', (cid, case_id))

def runs(cid):
    with connection() as db:
        return [json.loads(r['report']) for r in db.execute('SELECT report FROM quality_runs WHERE company_id=? ORDER BY at DESC LIMIT 10', (cid,))]

def evaluate(cid, search=None):
    from ..schemas.search import SearchRequest
    if search is None:
        from .search_service import search_service
        search = search_service.search
    examples = cases(cid)
    if not examples: raise ValueError('Add at least one expected-product example first')
    result = []
    canonical = lambda s: re.sub(r'[^\w]', '', str(s or '')).casefold()
    token = evaluating.set(True)
    try:
        for case in examples:
            start = time.perf_counter()
            rank, failed, matches = None, False, []
            try:
                response = search(SearchRequest(query=case['query'], company_id=cid, limit=5))
                for index, product in enumerate(response.results[:5], start=1):
                    identifiers = [getattr(product, key, '') for key in ('catalog_number', 'sku', 'mpn', 'doc_id')]
                    matches.append({'name': product.product_name, 'identifier': next((v for v in identifiers if v), '')})
                    if rank is None and canonical(case['expected']) in {canonical(v) for v in identifiers if v}:
                        rank = index
            except Exception:
                failed = True
            result.append({**case, 'rank': rank, 'failed': failed, 'results': matches,
                           'latency_ms': round((time.perf_counter()-start)*1000, 1)})
    finally: evaluating.reset(token)
    count = len(result)
    previous = runs(cid)
    score = round(100 * sum(r['rank'] is not None for r in result) / count, 1)
    comparable = bool(previous and {(r['query'], r['expected']) for r in previous[0]['cases']} == {(r['query'], r['expected']) for r in result})
    report = {'id': uuid.uuid4().hex, 'company_id': cid, 'at': time.time(), 'count': count,
              'hit_at_5': score, 'top_1': round(100 * sum(r['rank'] == 1 for r in result)/count, 1),
              'mrr': round(sum(1/r['rank'] if r['rank'] else 0 for r in result)/count, 3),
              'errors': sum(r['failed'] for r in result), 'cases': result,
              'comparable': comparable, 'change': round(score - previous[0]['hit_at_5'], 1) if comparable else None}
    with connection() as db:
        db.execute('INSERT INTO quality_runs VALUES (?,?,?,?)', (report['id'], cid, report['at'], json.dumps(report)))
        db.execute('DELETE FROM quality_runs WHERE company_id=? AND id NOT IN (SELECT id FROM quality_runs WHERE company_id=? ORDER BY at DESC LIMIT 30)', (cid, cid))
    return report
