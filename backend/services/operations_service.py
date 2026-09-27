"""A cheap cross-company view: one DB count query, no catalog rescans or AI calls."""
import time
from ..core.config import settings
from ..core.database import db_manager
from . import crawl_drift
from .catalog_storage import active_manifest, publication_pending
from .search_quality import latest_run, summary

def overview(company_id=''):
    from .company_service import company_service
    from .automation_service import automation_service
    from .index_service import index_service
    from .backup_service import backup_service
    companies = company_service.list_companies()
    if company_id: companies = [c for c in companies if c['company_id'] == company_id]
    ids = [c['company_id'] for c in companies]
    counts, database_ok = {}, False
    try:
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT company_id,count(*) AS n FROM products WHERE company_id = ANY(%s) GROUP BY company_id', (ids,))
                for row in cur.fetchall():
                    counts[row['company_id'] if isinstance(row, dict) else row[0]] = int(row['n'] if isinstance(row, dict) else row[1])
        database_ok = True
    except Exception: pass
    queue = automation_service.queue_snapshot()
    backups, backup_available = [], True
    try: backups = backup_service.history()
    except Exception: backup_available = False
    items = []
    for company in companies:
        cid, alerts = company['company_id'], []
        try:
            schedule = company_service.get_company_crawl_schedule(cid)
            manifest = active_manifest(settings.OUT_ROOT, cid)
            indexes = index_service.get_indexes(cid)
            phase = queue['running_phase'] if queue['running_company_id'] == cid else ('queued' if cid in queue['pending'] else 'idle')
            if cid in queue['interrupted']: phase = 'interrupted'
            if publication_pending(settings.OUT_ROOT, cid): phase = 'publishing'
            latest = next((b for b in backups if cid in b.get('company_ids', [])), None)
            metrics = summary(cid)
            if not database_ok: alerts.append({'message': 'מסד החיפוש אינו זמין כרגע', 'action': 'refresh'})
            if not indexes: alerts.append({'message': 'לא הוגדרו אינדקסים', 'action': 'indexes'})
            if phase == 'interrupted' or schedule.get('last_run_status') in {'error', 'failed', 'crawl_failed', 'ingest_failed'}:
                alerts.append({'message': 'הסחיבה האחרונה דורשת טיפול', 'action': 'crawl'})
            hold = crawl_drift.public_hold(cid)
            if hold:
                alerts.append({'message': 'הסחיבה האחרונה החזירה הרבה פחות מהגרסה שבחיפוש, והפרסום ממתין לאישור', 'action': 'held'})
            published_at = manifest.get('published_at') or schedule.get('last_ingest_at')
            if not published_at or time.time() - published_at > 7*86400:
                alerts.append({'message': 'הקטלוג טרם פורסם או לא עודכן בשבוע האחרון', 'action': 'crawl'})
            if not backup_available or not latest or not latest.get('verified_at'):
                alerts.append({'message': 'אין גיבוי מאומת זמין', 'action': 'backups'})
            if metrics['searches'] >= 5 and (metrics['empty_rate'] or 0) >= 30:
                alerts.append({'message': 'חיפושים רבים מסתיימים ללא תוצאה', 'action': 'quality'})
            check = latest_run(cid)
            if check and check.get('dropped'):
                alerts.append({'message': f"ציון בדיקות האיכות ירד ל-{check['score']}% (היה {check['previous_score']}%)",
                               'action': 'quality'})
            items.append({'company_id': cid, 'name': company['name'], 'active': company.get('active', True),
                          'status': 'attention' if alerts else 'healthy', 'phase': phase,
                          'searchable_products': counts.get(cid, 0) if database_ok else None,
                          'published_products': manifest.get('products'), 'published_at': published_at,
                          'last_crawl_at': schedule.get('last_run_at'), 'next_crawl_at': schedule.get('next_run_at'),
                          'last_crawl_status': schedule.get('last_run_status'), 'index_count': len(indexes),
                          'backup_at': latest.get('created_at') if latest else None,
                          'backup_verified': bool(latest and latest.get('verified_at')),
                          'search': metrics, 'alerts': alerts, 'publish_hold': hold})
        except Exception:
            items.append({'company_id': cid, 'name': company['name'], 'status': 'unavailable',
                          'alerts': [{'message': 'נתוני החברה אינם זמינים כרגע', 'action': 'refresh'}]})
    return {'ok': True, 'at': time.time(), 'database_available': database_ok, 'items': items}
