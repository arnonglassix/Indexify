import { useCallback, useMemo, useState } from 'react';
import type { ApiKeys } from '../types';
import { useI18n } from '../i18n';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import * as portal from '../portalApi';
import * as api from '../api';
import { displayDate } from '../formatting';
import { PublishHoldCard } from './PublishHoldCard';

export function Operations({ keys, companyId, onOpen }: { keys: ApiKeys; companyId?: string; onOpen: (cid: string, action: string) => void }) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [report, setReport] = useState<portal.OperationReport | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [filter, setFilter] = useState('');
    const [attention, setAttention] = useState(false);
    const refresh = useCallback(async (signal?: AbortSignal) => {
        setBusy(true);
        try { const data = await portal.loadOperations(keys, companyId, signal); if (!signal?.aborted) { setReport(data); setError(''); } }
        catch (e) { if (!signal?.aborted) setError(String(e instanceof Error ? e.message : e)); }
        finally { if (!signal?.aborted) setBusy(false); }
    }, [keys, companyId]);
    useVisiblePolling(refresh, 30_000);
    // Recomputed on every keystroke and on every 30s poll render without this.
    const rows = useMemo(() => {
        const needle = filter.toLowerCase();
        return report?.items.filter(row => (!attention || row.status !== 'healthy')
            && `${row.name} ${row.company_id}`.toLowerCase().includes(needle)) || [];
    }, [report, attention, filter]);
    const labels: Record<string, string> = he ? { indexes: 'פתח אינדקסים', crawl: 'בדוק סחיבה', backups: 'פתח גיבויים', quality: 'בדוק איכות חיפוש', refresh: 'נסה שוב', held: 'בדוק ואשר' } : { indexes: 'Open indexes', crawl: 'Check crawl', backups: 'Open backups', quality: 'Search quality', refresh: 'Retry', held: 'Review' };
    const role = api.userRole();
    const phases: Record<string, string> = { idle: 'ממתין', queued: 'בתור', crawling: 'סוחב מידע', ingesting: 'טוען לחיפוש', publishing: 'מפרסם קטלוג', interrupted: 'הריצה נקטעה', completed: 'הושלם', publish_held: 'ממתין לאישור פרסום' };
    // A held crawl is reviewed on the company's own status screen, where its card is.
    const canAct = (action: string) => action === 'backups' ? (!role || role === 'owner') : action === 'held' ? !companyId : action === 'refresh' || !role || role !== 'viewer';
    return <section className="operations-page">
        <div className="dashboard-toolbar"><div><h1>{he ? 'מצב המערכת והחברות' : 'System and company status'}</h1><p className="meta">{he ? 'נתוני מצב אמיתיים, מתעדכנים כל חצי דקה כשהמסך פתוח.' : 'Live status, refreshed every 30 seconds while visible.'}</p></div><button className="btn" disabled={busy} onClick={() => void refresh()}>{busy ? '…' : he ? 'רענן מצב' : 'Refresh status'}</button></div>
        {error && <p role="alert" className="status-error">{error}</p>}
        {!report ? <p role="status">{he ? 'טוען מצב חברות…' : 'Loading company status…'}</p> : <>
            <div className="ops-summary"><span>{report.items.length} {he ? 'חברות' : 'companies'}</span><span>{report.items.filter(r => r.status !== 'healthy').length} {he ? 'דורשות תשומת לב' : 'need attention'}</span><span>{report.database_available ? (he ? 'מסד החיפוש זמין' : 'Search database available') : (he ? 'מסד החיפוש אינו זמין' : 'Search database unavailable')}</span><span>{he ? 'עודכן:' : 'Updated:'} {displayDate(report.at)}</span></div>
            <div className="dashboard-toolbar"><label>{he ? 'חיפוש חברה' : 'Find company'}<input className="input" value={filter} onChange={e => setFilter(e.target.value)} /></label><label className="inline"><input type="checkbox" checked={attention} onChange={e => setAttention(e.target.checked)} />{he ? 'רק חברות הדורשות טיפול' : 'Only companies needing attention'}</label></div>
            <div className="ops-grid">{rows.map(row => <article className={`card ops-company ${row.status}`} key={row.company_id}>
                <div className="dashboard-toolbar"><h2>{row.name}</h2><span className="chip">{row.status === 'healthy' ? (he ? 'תקין' : 'Healthy') : row.status === 'unavailable' ? (he ? 'המידע אינו זמין' : 'Unavailable') : (he ? 'דורש בדיקה' : 'Needs attention')}</span></div>
                <dl className="ops-metrics"><div><dt>{he ? 'מוצרים בחיפוש' : 'Searchable products'}</dt><dd>{row.searchable_products == null ? (he ? 'לא ניתן לאמת' : 'Unverified') : row.searchable_products.toLocaleString()}</dd></div><div><dt>{he ? 'אינדקסים' : 'Indexes'}</dt><dd>{row.index_count ?? '—'}</dd></div><div><dt>{he ? 'חיפושים בשבוע' : 'Searches this week'}</dt><dd>{row.search?.searches ?? '—'}</dd></div><div><dt>{he ? 'ללא תוצאה' : 'No results'}</dt><dd>{row.search?.empty_rate == null ? '—' : `${row.search.empty_rate}%`}</dd></div></dl>
                <p>{he ? 'מצב עבודה נוכחי:' : 'Current work:'} {(he && phases[row.phase || '']) || row.phase || '—'}</p>
                <p>{he ? 'פרסום קטלוג אחרון:' : 'Last publication:'} {displayDate(row.published_at)}</p><p>{he ? 'סחיבה אחרונה:' : 'Last crawl:'} {displayDate(row.last_crawl_at)} · {row.last_crawl_status || '—'}</p><p>{he ? 'סחיבה הבאה:' : 'Next crawl:'} {displayDate(row.next_crawl_at)}</p><p>{he ? 'גיבוי אחרון:' : 'Last backup:'} {displayDate(row.backup_at)} {row.backup_at && (row.backup_verified ? (he ? '(מאומת)' : '(verified)') : (he ? '(טרם אומת)' : '(unverified)'))}</p>
                {companyId && row.publish_hold ? <PublishHoldCard hold={row.publish_hold} companyId={row.company_id} keys={keys} onDone={() => refresh()} /> : null}
                {row.alerts.length > 0 && <ul className="ops-alerts">{row.alerts.map((alert, index) => <li key={index}><span>{alert.message}</span>{canAct(alert.action) && <button className="btn ghost btn-xs" onClick={() => alert.action === 'refresh' ? void refresh() : onOpen(row.company_id, alert.action)}>{labels[alert.action]}</button>}</li>)}</ul>}
                <button className="btn ghost" onClick={() => onOpen(row.company_id, 'search')}>{he ? 'פתח חיפוש בחברה' : 'Open company search'}</button>
            </article>)}</div>
            {rows.length === 0 && <p role="status">{he ? 'אין חברות המתאימות לסינון.' : 'No companies match these filters.'}</p>}
        </>}
    </section>;
}
