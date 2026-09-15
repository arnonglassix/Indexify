import { useCallback, useEffect, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import { useI18n } from '../i18n';
import * as portal from '../portalApi';
import { CompanyLearning } from './CompanyLearning';
import { displayDate } from '../formatting';

export function SearchQuality({ keys, company }: { keys: ApiKeys; company: Company }) {
    const he = useI18n().lang === 'he';
    const cid = company.company_id;
    const [data, setData] = useState<portal.QualityReport | null>(null);
    const [query, setQuery] = useState('');
    const [expected, setExpected] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [selectedRun, setSelectedRun] = useState('');
    const refresh = useCallback(async () => { const next = await portal.loadQuality(keys, cid); setData(next); }, [keys, cid]);
    useEffect(() => { void refresh().catch(e => setError(String(e.message))); }, [refresh]);
    async function action(work: () => Promise<unknown>) {
        setBusy(true); setError('');
        try { await work(); await refresh(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
    }
    const run = data?.runs.find(r => r.id === selectedRun) || data?.runs[0];
    return <section className="operations-page"><h1>{he ? 'איכות החיפוש' : 'Search quality'} · {company.name}</h1><p className="meta">{he ? 'זהו חיפושים שלא מצאו תוצאה, הגדירו מוצר צפוי ובדקו שהשינויים משפרים את החיפוש.' : 'Review empty searches, define expected products and measure improvements.'}</p>
        {error && <p className="status-error" role="alert">{error}</p>}
        {!data ? <p role="status">{he ? 'טוען מדדים…' : 'Loading metrics…'}</p> : <>
            <div className="ops-summary"><span>{data.metrics.searches} {he ? 'חיפושים ב־7 ימים' : 'searches in 7 days'}</span><span>{data.metrics.empty} {he ? 'ללא תוצאה' : 'empty results'}</span><span>{data.metrics.errors} {he ? 'שגיאות' : 'errors'}</span><span>{he ? '95% מהחיפושים הסתיימו בתוך' : '95% of searches completed within'} {data.metrics.p95_ms ?? '—'} ms</span></div>
            <div className="ops-grid"><div className="card"><h2>{he ? 'חיפושים ללא תוצאה' : 'Empty queries'}</h2>{data.metrics.empty_queries.length === 0 ? <p>{he ? 'לא נרשמו חיפושים ללא תוצאה בתקופה זו.' : 'No empty searches in this period.'}</p> : <ul className="ops-alerts">{data.metrics.empty_queries.map(row => <li key={row.query}><span>{row.query} · {row.count}</span><button className="btn ghost btn-xs" onClick={() => setQuery(row.query)}>{he ? 'בדוק ושפר' : 'Investigate'}</button></li>)}</ul>}</div>
            <div className="card"><h2>{he ? 'הוספת דוגמת בדיקה' : 'Add a test example'}</h2><form onSubmit={e => { e.preventDefault(); void action(async () => { await portal.addExample(keys, cid, query, expected); setExpected(''); }); }}><label className="label">{he ? 'מה הלקוח מחפש?' : 'Customer query'}<input className="input" required maxLength={500} value={query} onChange={e => setQuery(e.target.value)} /></label><label className="label">{he ? 'מק״ט המוצר שצריך להופיע' : 'Expected product SKU'}<input className="input" required maxLength={200} value={expected} onChange={e => setExpected(e.target.value)} /></label><button className="btn" disabled={busy}>{he ? 'שמור דוגמה' : 'Save example'}</button></form></div></div>
            {data.content_checks && data.content_checks.length > 0 && (() => {
                const latest = data.content_checks[0];
                return <div className="card" data-testid="content-search-checks"><h2>{he ? 'בדיקה אוטומטית אחרי כל עדכון' : 'Automatic check after each update'}</h2>
                    <p className="meta">{he ? 'אחרי כל פרסום נשאלות עד 60 שאלות מתוך כותרות הדפים של החברה, ונבדק אם הדף הנכון מופיע בחמש התוצאות הראשונות.' : 'After each publish up to 60 page titles are asked as questions, checking that the right page is in the top five.'}</p>
                    {latest.dropped && <p className="status-error" role="alert">{he ? `איכות החיפוש ירדה: ${latest.hit}% לעומת ${latest.previous_hit}% בבדיקה הקודמת.` : `Search quality dropped: ${latest.hit}% against ${latest.previous_hit}% last time.`}</p>}
                    <div className="ops-summary"><span>{latest.hit}% {he ? 'נמצאו בחמש הראשונות' : 'found in top five'}</span><span>{latest.top1}% {he ? 'במקום הראשון' : 'ranked first'}</span><span>{latest.questions} {he ? 'שאלות' : 'questions'}</span><span>{displayDate(latest.at)}</span></div>
                    <div className="ops-table"><table><thead><tr><th>{he ? 'מועד' : 'Time'}</th><th>{he ? 'בחמש הראשונות' : 'Top five'}</th><th>{he ? 'במקום הראשון' : 'First'}</th><th>{he ? 'שאלות' : 'Questions'}</th></tr></thead>
                        <tbody>{data.content_checks.map(check => <tr key={check.at}><td>{displayDate(check.at)}</td><td>{check.hit}%{check.dropped ? (he ? ' (ירידה)' : ' (drop)') : ''}</td><td>{check.top1}%</td><td>{check.questions}</td></tr>)}</tbody></table></div>
                    {latest.misses.length > 0 && <details><summary>{he ? 'כותרות שלא נמצאו בבדיקה האחרונה' : 'Titles not found in the latest check'}</summary><ul>{latest.misses.map(miss => <li key={miss}>{miss}</li>)}</ul></details>}
                </div>;
            })()}
            <CompanyLearning companyId={cid} keys={keys} query={query} />
            <div className="card"><div className="dashboard-toolbar"><h2>{he ? 'דוגמאות לבדיקת דיוק' : 'Accuracy test examples'} ({data.cases.length}/50)</h2><button className="btn" disabled={busy || !data.cases.length} onClick={() => void action(async () => { await portal.evaluateQuality(keys, cid); setSelectedRun(''); })}>{busy ? (he ? 'בודק…' : 'Checking…') : (he ? 'הרץ בדיקת איכות' : 'Run quality evaluation')}</button></div><p className="meta">{he ? 'הבדיקה מחפשת את המק״ט בחמש התוצאות הראשונות, בלי לשנות את המודל או לערבב את הבדיקה במדדי הלקוחות.' : 'Checks the top five results without changing learned terms or customer metrics.'}</p><div className="ops-table"><table><thead><tr><th>{he ? 'חיפוש' : 'Query'}</th><th>{he ? 'מק״ט צפוי' : 'Expected SKU'}</th><th>{he ? 'פעולה' : 'Action'}</th></tr></thead><tbody>{data.cases.map(row => <tr key={row.id}><td>{row.query}</td><td>{row.expected}</td><td><button className="btn ghost btn-xs" disabled={busy} onClick={() => void action(() => portal.deleteExample(keys, cid, row.id))}>{he ? 'הסר דוגמה' : 'Remove example'}</button></td></tr>)}</tbody></table></div></div>
            {run && <div className="card"><div className="dashboard-toolbar"><h2>{he ? 'תוצאות הבדיקה' : 'Evaluation results'}</h2><label>{he ? 'בדיקה להצגה' : 'Evaluation'}<select className="select" value={run.id} onChange={e => setSelectedRun(e.target.value)}>{data.runs.map(r => <option key={r.id} value={r.id}>{displayDate(r.at)}</option>)}</select></label></div><div className="ops-summary"><span>{run.hit_at_5}% {he ? 'נמצאו בחמש הראשונות' : 'found in top five'}</span><span>{run.top_1}% {he ? 'במקום הראשון' : 'ranked first'}</span><span>{run.errors} {he ? 'כשלים' : 'errors'}</span><span>{run.change == null ? (he ? 'אין בדיקה קודמת עם אותן דוגמאות' : 'No previous run with the same examples') : `${he ? 'שינוי מהבדיקה הקודמת:' : 'Change from previous:'} ${run.change > 0 ? '+' : ''}${run.change}%`}</span></div><div className="ops-table"><table><thead><tr><th>{he ? 'חיפוש' : 'Query'}</th><th>{he ? 'מק״ט צפוי' : 'Expected SKU'}</th><th>{he ? 'תוצאה' : 'Outcome'}</th><th>{he ? 'המוצרים שהוחזרו' : 'Returned products'}</th></tr></thead><tbody>{run.cases.map(c => <tr key={c.id}><td>{c.query}</td><td>{c.expected}</td><td>{c.failed ? (he ? 'החיפוש נכשל' : 'Search failed') : c.rank ? `${he ? 'מקום' : 'Rank'} ${c.rank}` : (he ? 'לא נמצא' : 'Not found')}</td><td>{c.results.map(r => `${r.name} (${r.identifier})`).join(' · ') || '—'}</td></tr>)}</tbody></table></div></div>}
        </>}
    </section>;
}
