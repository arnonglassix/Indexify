import { useCallback, useEffect, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import { useI18n } from '../i18n';
import * as portal from '../portalApi';
import { displayDate } from '../formatting';
import { PageHeader } from './PageHeader';

const fields: Record<string, string> = { company_name: 'שם החברה', name: 'שם', domain_type: 'תחום פעילות', description: 'תיאור', contact_email: 'דוא״ל קשר', start_urls: 'כתובות אינדקס', allowed_hosts: 'אתרים מורשים', enabled: 'פעיל', schedule_enabled: 'תזמון פעיל', time_of_day: 'שעת הפעלה', interval_hours: 'מרווח בשעות', max_pages: 'מספר דפים מרבי', max_depth: 'עומק סחיבה', provider: 'ספק AI', model: 'מודל AI', api_key: 'מפתח חיבור', auth_config: 'פרטי חיבור', vendors: 'אינדקסים', recipe: 'הגדרות חילוץ', use_playwright: 'טעינת דפים דינמיים', page: 'דפים', product: 'מוצרים', removed: 'הוסר מהחיפוש', fields: 'שדות שנערכו', label: 'כותרת', vendor: 'מקור', markdown: 'טקסט', title: 'כותרת', product_name: 'שם מוצר', price: 'מחיר', filename: 'קובץ', index_name: 'אינדקס / מקור ידע', index_kind: 'סוג', format: 'פורמט', size: 'גודל', status: 'מצב', rows: 'עמודים / מוצרים', uploaded_at: 'הועלה' };
function flatten(value: unknown, prefix = '', rows: Record<string, string> = {}) {
    if (Array.isArray(value) && value.every(v => typeof v !== 'object')) rows[prefix] = value.join('\n');
    else if (value && typeof value === 'object') Object.entries(value).forEach(([key, item]) => flatten(item, prefix ? `${prefix} / ${fields[key] || key}` : fields[key] || key, rows));
    else rows[prefix] = value == null ? '—' : value === true ? 'כן' : value === false ? 'לא' : value === '[hidden]' ? 'מוסתר' : String(value);
    return rows;
}
export function ConfigurationHistory({ keys, company }: { keys: ApiKeys; company: Company }) {
    const he = useI18n().lang === 'he';
    const [items, setItems] = useState<portal.Revision[]>([]);
    const [detail, setDetail] = useState<portal.RevisionDetail | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [target, setTarget] = useState<'before' | 'after'>('before');
    const [confirming, setConfirming] = useState(false);
    const [message, setMessage] = useState('');
    const refresh = useCallback(async () => { setItems((await portal.loadHistory(keys, company.company_id)).items); }, [keys, company.company_id]);
    useEffect(() => { void refresh().catch(e => setError(String(e.message))); }, [refresh]);
    const domains: Record<string, string> = he ? { media: 'פענוח מדיה ומכסות', company: 'פרטי חברה', indexes: 'אינדקסים וכתובות', schedule: 'תזמון סחיבה', features: 'יכולות החברה', ai: 'הגדרות AI', curation: 'הסרות ועריכות ידניות', uploads: 'קבצים שהועלו', glassix: 'חיבור Glassix Knowledge Base' } : { media: 'Media processing and quotas', company: 'Company details', indexes: 'Indexes and URLs', schedule: 'Crawl schedule', features: 'Company features', ai: 'AI settings', curation: 'Manual removals and edits', uploads: 'Uploaded files', glassix: 'Glassix knowledge base connection' };
    // The history keeps the list of uploaded files, not the files, so it cannot bring one back.
    const restorable = detail?.domain !== 'uploads';
    const left = flatten(confirming ? detail?.current : detail?.before);
    const right = flatten(confirming ? detail?.[target] : detail?.after);
    const changed = [...new Set([...Object.keys(left), ...Object.keys(right)])].filter(k => left[k] !== right[k]);
    return <section className="operations-page"><PageHeader kicker={company.name} title={he ? 'היסטוריית שינויים ושחזור' : 'Change history and restore'} subtitle={he ? 'כל שחזור נשמר כשינוי חדש. סיסמאות ומפתחות אינם מוצגים בהשוואה.' : 'Every restore is recorded as a new change. Passwords and keys stay hidden.'} />
        {error && <p role="alert" className="status-error">{error}</p>}{message && <p role="status">{message}</p>}
        <div className="ops-table card"><table><thead><tr><th>{he ? 'מועד' : 'Time'}</th><th>{he ? 'מה השתנה' : 'Settings'}</th><th>{he ? 'בוצע על ידי' : 'Changed by'}</th><th>{he ? 'פעולה' : 'Action'}</th></tr></thead><tbody>{items.map(row => <tr key={row.id}><td>{displayDate(row.at)}</td><td>{domains[row.domain]} {row.restored_from && (he ? '(שחזור)' : '(restore)')}</td><td>{row.actor === 'operator' ? (he ? 'מנהל המערכת המקומי' : 'Local operator') : row.actor === 'system' ? (he ? 'המערכת' : 'System') : row.actor}</td><td><button className="btn ghost btn-xs" disabled={busy || row.state !== 'complete'} onClick={async () => { setBusy(true); setError(''); setConfirming(false); try { setDetail(await portal.loadRevision(keys, company.company_id, row.id)); } catch (e) { setError(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); } }}>{he ? 'הצג והשווה' : 'Compare'}</button></td></tr>)}</tbody></table>{items.length === 0 && <p>{he ? 'שינויים חדשים יופיעו כאן לאחר שמירת הגדרות.' : 'New settings changes will appear here.'}</p>}</div>
        {detail && <div className="card"><h2>{confirming ? (he ? 'בדיקה לפני שחזור' : 'Review restore') : domains[detail.domain]}</h2><div className="ops-table"><table><thead><tr><th>{he ? 'הגדרה' : 'Setting'}</th><th>{confirming ? (he ? 'המצב הנוכחי' : 'Current') : (he ? 'לפני השינוי' : 'Before')}</th><th>{confirming ? (he ? 'לאחר השחזור' : 'After restore') : (he ? 'אחרי השינוי' : 'After')}</th></tr></thead><tbody>{changed.map(field => <tr key={field}><td>{field}</td><td className="ops-value">{left[field] || '—'}</td><td className="ops-value">{right[field] || '—'}</td></tr>)}</tbody></table>{changed.length === 0 && <p>{he ? 'אין הבדלים גלויים; ייתכן שהשינוי נוגע לפרטי חיבור מוסתרים.' : 'No visible differences; hidden connection settings may differ.'}</p>}</div>
            {!confirming ? (restorable ? <div className="inline"><button className="btn ghost" disabled={busy || detail.before == null} onClick={() => { setTarget('before'); setConfirming(true); }}>{he ? 'הכן שחזור למצב שלפני השינוי' : 'Prepare undo'}</button><button className="btn ghost" disabled={busy || detail.after == null} onClick={() => { setTarget('after'); setConfirming(true); }}>{he ? 'הכן שחזור לגרסה זו' : 'Prepare restore of this version'}</button></div> : <p className="meta">{he ? 'קובץ שנמחק חוזר רק בהעלאה מחדש; ההיסטוריה שומרת את רשימת הקבצים ולא את הקבצים עצמם.' : 'A deleted file comes back only by uploading it again; the history keeps the file list, not the files.'}</p>) : <><p>{he ? 'השחזור יעדכן רק את קבוצת ההגדרות שנבחרה. אם מישהו שינה אותה בינתיים, הפעולה תיעצר.' : 'Only this settings group will change. Concurrent changes will block the restore.'}</p><div className="inline"><button className="btn" disabled={busy} onClick={async () => { setBusy(true); setError(''); try { await portal.restoreRevision(keys, company.company_id, detail, target); await refresh(); setDetail(null); setConfirming(false); setMessage(he ? 'ההגדרות שוחזרו והשינוי תועד.' : 'Settings restored and recorded.'); } catch (e) { setError(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); } }}>{he ? 'אשר ובצע שחזור' : 'Confirm restore'}</button><button className="btn ghost" disabled={busy} onClick={() => setConfirming(false)}>{he ? 'ביטול' : 'Cancel'}</button></div></>}
        </div>}
    </section>;
}
