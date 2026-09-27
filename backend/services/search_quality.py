"""Tenant search outcomes, and the quality checks that score search and AI answers."""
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

# ── Quality checks: saved questions, each with the answer it must find ─────────
#
# A check asks every saved question the way a customer would and scores it:
#   search   100 when the expected result ranks first, 75 at 2-3, 50 at 4-5, else 0;
#   source   (with AI) 100 when the AI's reply is built from the expected result;
#   content  (with AI and key facts) the share of key facts the reply contains, or the
#            AI grader's 0-100 when it can grade.
# A question's score is the mean of the parts measured; it passes at PASS_SCORE.

MAX_CASES = 200
PASS_SCORE = 70
DROP_ALERT_POINTS = 10.0
RANK_SCORE = {1: 100, 2: 75, 3: 75, 4: 50, 5: 50}
ORIGINS = {'manual', 'suggested', 'imported', 'titles', 'empty'}


class Cancelled(Exception):
    """A running check was stopped before it finished; nothing is recorded."""


def identity(value):
    """How an expected answer is compared with a result: case, punctuation and the
    scheme or www of an address do not matter."""
    text = str(value or '').strip().casefold()
    text = re.sub(r'^https?://(www\.)?', '', text)
    return re.sub(r'[^\w]', '', text)


_NIQQUD = re.compile(r'[֑-ׇ]')


def plain_text(text):
    """Text compared for key facts: no niqqud, case or punctuation."""
    text = _NIQQUD.sub('', str(text or '')).casefold()
    return ' '.join(re.sub(r'[\W_]+', ' ', text).split())


def split_facts(answer):
    """Key facts, one per line (or separated by " | " in a single spreadsheet cell)."""
    parts = re.split(r'\n|\s\|\s', str(answer or ''))
    return [part.strip(' \t-•*')[:300] for part in parts if part.strip(' \t-•*')][:10]


def cases(cid):
    with connection() as db:
        return [dict(row) for row in db.execute(
            'SELECT id,query,expected,answer,origin,created FROM quality_cases WHERE company_id=? ORDER BY created', (cid,))]


def _validated(query, expected, answer, origin):
    query, expected = clean_query(query), str(expected or '').strip()[:1000]
    if not query or not has_letters(query) or not expected:
        raise ValueError('A question and its expected answer are required')
    return query, expected, '\n'.join(split_facts(answer)), origin if origin in ORIGINS else 'manual'


def add_cases(cid, rows, origin='manual'):
    """Saves (question, expected, key facts) rows; returns how many were new. A row
    already saved, or beyond MAX_CASES, is skipped rather than failing the batch."""
    added = skipped = 0
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        count = db.execute('SELECT count(*) FROM quality_cases WHERE company_id=?', (cid,)).fetchone()[0]
        for query, expected, answer in rows:
            if count >= MAX_CASES:
                skipped += 1
                continue
            try:
                values = _validated(query, expected, answer, origin)
            except ValueError:
                skipped += 1
                continue
            inserted = db.execute('INSERT OR IGNORE INTO quality_cases(id,company_id,query,expected,created,answer,origin) '
                                  'VALUES (?,?,?,?,?,?,?)', (uuid.uuid4().hex, cid, values[0], values[1], time.time(),
                                                             values[2], values[3])).rowcount
            added += inserted
            skipped += 1 - inserted
            count += inserted
    return {'added': added, 'skipped': skipped}


def add_case(cid, query, expected, answer='', origin='manual'):
    if len(cases(cid)) >= MAX_CASES:
        raise ValueError(f'Maximum {MAX_CASES} test questions per company')
    values = _validated(query, expected, answer, origin)
    add_cases(cid, [values[:3]], values[3])
    return cases(cid)


def update_case(cid, case_id, query, expected, answer=''):
    values = _validated(query, expected, answer, 'manual')
    with connection() as db:
        changed = db.execute('UPDATE quality_cases SET query=?,expected=?,answer=? WHERE company_id=? AND id=?',
                             (values[0], values[1], values[2], cid, case_id)).rowcount
    if not changed:
        raise KeyError(case_id)
    return cases(cid)


def delete_case(cid, case_id):
    with connection() as db:
        db.execute('DELETE FROM quality_cases WHERE company_id=? AND id=?', (cid, case_id))


def parse_import(text):
    """Rows of question, expected answer and optional key facts from CSV or TSV text
    (the format evaluate_search.py --questions reads). A header row, blank lines and
    lines starting with # are skipped."""
    import csv
    import io

    lines = [line for line in str(text or '').lstrip('﻿').splitlines()
             if line.strip() and not line.lstrip().startswith('#')]
    if not lines:
        return []
    delimiter = '\t' if '\t' in lines[0] else ','
    rows = []
    for cells in csv.reader(io.StringIO('\n'.join(lines)), delimiter=delimiter):
        cells = [cell.strip() for cell in cells]
        if len(cells) < 2 or not cells[0] or not cells[1]:
            continue
        if not rows and cells[0].casefold() in {'question', 'query', 'שאלה'}:
            continue
        rows.append((cells[0], cells[1], cells[2] if len(cells) > 2 else ''))
    return rows


def import_text(cid, text):
    rows = parse_import(text)
    if not rows:
        raise ValueError('No question and expected answer pairs were found in the file')
    return {**add_cases(cid, rows, 'imported'), 'rows': len(rows)}


def _result_identities(item):
    values = [getattr(item, key, '') for key in ('catalog_number', 'sku', 'mpn', 'doc_id', 'url')]
    return {identity(value) for value in values if value}


def _expected_value(item):
    """What a result is saved as when it is picked as the right answer: a page by its
    address, a product by its catalog number."""
    if getattr(item, 'doc_type', 'product') in {'page', 'media'}:
        return item.url or item.doc_id
    return item.catalog_number or item.sku or item.url or item.doc_id


def _grade_answer(cid, case, reply, judge):
    text = str(reply.get('reply') or '').strip()
    if reply.get('mode') != 'ai' or not text:
        return {'status': 'unavailable', 'reply': '', 'reason': str(reply.get('reason') or '')[:200]}
    want = identity(case['expected'])
    source_ok = bool(want) and want in identity(text)
    if not source_ok and text.endswith(('?', '؟')):
        return {'status': 'clarified', 'reply': text[:1500], 'reason': ''}
    facts = split_facts(case.get('answer'))
    graded = {'status': 'answered', 'reply': text[:1500], 'source_ok': source_ok, 'facts_total': len(facts)}
    if facts:
        plain = plain_text(text)
        found = [fact for fact in facts if plain_text(fact) and plain_text(fact) in plain]
        graded.update(facts_found=len(found), missing_facts=[fact for fact in facts if fact not in found][:5],
                      content_score=round(100 * len(found) / len(facts)))
        verdict = judge(cid, case['query'], facts, text) if judge else None
        if verdict:
            graded.update(judge_score=verdict['score'], reason=verdict['reason'], content_score=verdict['score'])
    return graded


def _evaluate_case(cid, case, search, with_ai, agent_prompt, answerer, judge):
    from ..schemas.search import SearchRequest

    start = time.perf_counter()
    rank, failed, matches = None, False, []
    want = identity(case['expected'])
    try:
        response = search(SearchRequest(query=case['query'], company_id=cid, limit=5))
        for index, item in enumerate(response.results[:5], start=1):
            identifiers = [getattr(item, key, '') for key in ('catalog_number', 'sku', 'mpn', 'doc_id')]
            matches.append({'name': item.product_name, 'identifier': next((v for v in identifiers if v), ''),
                            'url': getattr(item, 'url', '') or ''})
            if rank is None and want and want in _result_identities(item):
                rank = index
    except Exception:
        failed = True
    parts = [RANK_SCORE.get(rank, 0)]
    answer = None
    if with_ai:
        try:
            reply = answerer(cid, case['query'], agent_prompt) or {}
        except Exception:
            reply = {'mode': 'unavailable'}
        answer = _grade_answer(cid, case, reply, judge)
        if answer['status'] == 'answered':
            parts.append(100 if answer['source_ok'] else 0)
            if answer.get('content_score') is not None:
                parts.append(answer['content_score'])
    score = 0 if failed else round(sum(parts) / len(parts))
    return {**case, 'rank': rank, 'failed': failed, 'results': matches, 'score': score,
            'passed': not failed and score >= PASS_SCORE, 'ai_answer': answer,
            'latency_ms': round((time.perf_counter() - start) * 1000, 1)}


def _reports(cid, limit):
    with connection() as db:
        return [json.loads(r['report']) for r in db.execute(
            'SELECT report FROM quality_runs WHERE company_id=? ORDER BY at DESC LIMIT ?', (cid, limit))]


def _summary(report):
    return {key: value for key, value in report.items() if key != 'cases'}


def runs(cid):
    """The latest check in full and the nine before it without their questions; a
    check is opened in full with run()."""
    reports = _reports(cid, 10)
    return reports[:1] + [_summary(report) for report in reports[1:]]


def run(cid, run_id):
    with connection() as db:
        row = db.execute('SELECT report FROM quality_runs WHERE company_id=? AND id=?', (cid, run_id)).fetchone()
    if not row:
        raise KeyError(run_id)
    return json.loads(row['report'])


def latest_run(cid):
    reports = _reports(cid, 1)
    return _summary(reports[0]) if reports else None


def evaluate(cid, search=None, *, with_ai=False, agent_prompt='', answerer=None, judge=None,
             progress=None, cancelled=None, trigger='manual'):
    if search is None:
        from .search_service import search_service
        search = search_service.search
    if with_ai:
        from . import quality_ai
        answerer = answerer or quality_ai.agent_answer
        judge = judge or quality_ai.judge_answer
        agent_prompt = agent_prompt or quality_ai.DEFAULT_AGENT_PROMPT
    examples = cases(cid)
    if not examples:
        raise ValueError('Add at least one test question first')
    result = []
    token = evaluating.set(True)
    try:
        for index, case in enumerate(examples, start=1):
            if cancelled and cancelled():
                raise Cancelled()
            result.append(_evaluate_case(cid, case, search, with_ai, agent_prompt, answerer, judge))
            if progress:
                progress(index, len(examples))
    finally:
        evaluating.reset(token)
    report = _report(cid, result, with_ai=with_ai, trigger=trigger)
    with connection() as db:
        db.execute('INSERT INTO quality_runs VALUES (?,?,?,?)', (report['id'], cid, report['at'], json.dumps(report, ensure_ascii=False)))
        db.execute('DELETE FROM quality_runs WHERE company_id=? AND id NOT IN (SELECT id FROM quality_runs WHERE company_id=? ORDER BY at DESC LIMIT 30)', (cid, cid))
    return report


def _report(cid, result, *, with_ai, trigger):
    count = len(result)
    keys = {(r['query'], r['expected']) for r in result}
    # Compared with the latest check of the same kind over the same questions.
    previous = next((r for r in _reports(cid, 30) if bool(r.get('with_ai')) == with_ai), None)
    comparable = bool(previous and {(r['query'], r['expected']) for r in previous['cases']} == keys)
    hit = round(100 * sum(r['rank'] is not None for r in result) / count, 1)
    score = round(sum(r['score'] for r in result) / count, 1)
    answers = [r['ai_answer'] for r in result if r.get('ai_answer')]
    answered = [a for a in answers if a['status'] == 'answered']
    content = [a['content_score'] for a in answered if a.get('content_score') is not None]
    report = {'id': uuid.uuid4().hex, 'company_id': cid, 'at': time.time(), 'count': count,
              'hit_at_5': hit, 'top_1': round(100 * sum(r['rank'] == 1 for r in result) / count, 1),
              'mrr': round(sum(1 / r['rank'] if r['rank'] else 0 for r in result) / count, 3),
              'errors': sum(r['failed'] for r in result), 'cases': result,
              'score': score, 'passed': sum(r['passed'] for r in result), 'with_ai': with_ai, 'trigger': trigger,
              'answer_source': round(100 * sum(a['source_ok'] for a in answered) / len(answered), 1) if answered else None,
              'answer_score': round(sum(content) / len(content), 1) if content else None,
              'clarified': sum(a['status'] == 'clarified' for a in answers),
              'ai_unavailable': sum(a['status'] == 'unavailable' for a in answers),
              'comparable': comparable,
              'change': round(hit - previous['hit_at_5'], 1) if comparable else None}
    if comparable and previous.get('score') is not None:
        report['previous_score'] = previous['score']
        report['score_change'] = round(score - previous['score'], 1)
        report['dropped'] = previous['score'] - score > DROP_ALERT_POINTS
    return report


def preview(cid, query, *, with_ai=False, agent_prompt='', search=None, answerer=None):
    """What a customer asking this would get, without it counting as their search."""
    from ..schemas.search import SearchRequest

    if search is None:
        from .search_service import search_service
        search = search_service.search
    query = clean_query(query)
    if not query:
        raise ValueError('A question is required')
    token = evaluating.set(True)
    try:
        response = search(SearchRequest(query=query, company_id=cid, limit=10))
        results = [{'rank': index, 'name': item.product_name, 'doc_type': getattr(item, 'doc_type', 'product') or 'product',
                    'url': item.url or '', 'identifier': item.catalog_number or item.sku or '',
                    'snippet': str(item.snippet or item.description or '')[:300], 'expected': _expected_value(item)}
                   for index, item in enumerate(response.results[:10], start=1)]
        answer = None
        if with_ai:
            from . import quality_ai
            try:
                reply = (answerer or quality_ai.agent_answer)(cid, query, agent_prompt or quality_ai.DEFAULT_AGENT_PROMPT) or {}
            except Exception:
                reply = {'mode': 'unavailable'}
            answer = {'mode': reply.get('mode') or 'unavailable', 'reply': str(reply.get('reply') or '')[:1500],
                      'reason': str(reply.get('reason') or '')[:200]}
    finally:
        evaluating.reset(token)
    return {'query': query, 'results': results, 'answer': answer}
