import { useCallback, useEffect, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import { useI18n } from '../i18n';
import * as portal from '../portalApi';
import { CompanyLearning } from './CompanyLearning';
import { displayDate } from '../formatting';
import { PageHeader } from './PageHeader';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { QualityScore } from './quality/QualityScore';
import { TryQuestion } from './quality/TryQuestion';
import { SuggestQuestions } from './quality/SuggestQuestions';
import { QualityCases } from './quality/QualityCases';
import { QualityResults } from './quality/QualityResults';
import './quality/quality.css';

const promptKey = (cid: string) => `indexify.quality.prompt.${cid}`;

function savedPrompt(cid: string): string {
    try { return localStorage.getItem(promptKey(cid)) || ''; } catch { return ''; }
}

export function SearchQuality({ keys, company }: { keys: ApiKeys; company: Company }) {
    const he = useI18n().lang === 'he';
    const cid = company.company_id;
    const [data, setData] = useState<portal.QualityReport | null>(null);
    const [job, setJob] = useState<portal.QualityJob | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [selected, setSelected] = useState<portal.QualityRun | null>(null);
    const [loadingRun, setLoadingRun] = useState(false);
    const [seed, setSeed] = useState<{ query: string; origin: portal.CaseOrigin; nonce: number } | null>(null);
    const [prompt, setPrompt] = useState(() => savedPrompt(cid));

    const refresh = useCallback(async () => {
        const next = await portal.loadQuality(keys, cid);
        setData(next);
        setJob(next.job ?? null);
        setSelected(current => current && current.id !== next.runs[0]?.id && next.runs.some(r => r.id === current.id) ? current : next.runs[0] ?? null);
    }, [keys, cid]);
    useEffect(() => { void refresh().catch(e => setError(String(e.message))); }, [refresh]);
    useEffect(() => { setPrompt(savedPrompt(cid)); }, [cid]);

    const running = job?.state === 'running';
    const poll = useCallback(async (signal: AbortSignal) => {
        if (!running) return;
        const next = (await portal.loadQualityJob(keys, cid, signal)).job;
        setJob(next);
        if (next?.state !== 'running') await refresh();
    }, [running, keys, cid, refresh]);
    useVisiblePolling(poll, 1500, false);

    async function action(work: () => Promise<unknown>) {
        setBusy(true); setError(''); setNotice('');
        try { await work(); await refresh(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
    }
    const agentPrompt = prompt.trim() || data?.ai?.default_prompt || '';
    const saved = async (message?: string) => { await refresh(); setNotice(message || ''); setError(''); };

    async function openRun(id: string) {
        const summary = data?.runs.find(r => r.id === id);
        if (!summary) return;
        if (summary.cases) { setSelected(summary); return; }
        setLoadingRun(true);
        try { setSelected((await portal.loadQualityRun(keys, cid, id)).run); }
        catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setLoadingRun(false); }
    }

    function keepPrompt(value: string) {
        setPrompt(value);
        try { localStorage.setItem(promptKey(cid), value); } catch { /* a remembered prompt is a convenience only */ }
    }

    const ai = data?.ai;
    const limit = data?.limit ?? 200;
    return <section className="operations-page"><PageHeader kicker={company.name} title={he ? 'איכות החיפוש ובדיקות QA' : 'Search quality and QA checks'} subtitle={he ? 'שאלות בדיקה נשאלות כמו לקוח, ומקבלות ציון באחוזים על מה שהחיפוש מצא ועל התשובה שה-AI נותן. הבדיקה אינה נספרת בחיפושי הלקוחות ואינה משנה את מה שהמערכת למדה.' : 'Test questions are asked like a customer and scored on what search finds and what the AI answers. Checks are not counted as customer searches and do not change what the system has learned.'} />
        {error && <p className="status-error" role="alert">{error}</p>}
        {notice && <p className="meta" role="status">{notice}</p>}
        {!data ? <p role="status">{he ? 'טוען מדדים…' : 'Loading metrics…'}</p> : <>
            <QualityScore he={he} report={data} job={job} busy={busy}
                onRun={withAi => void action(async () => setJob((await portal.startQualityRun(keys, cid, withAi, agentPrompt)).job))}
                onCancel={() => void action(async () => setJob((await portal.cancelQualityRun(keys, cid)).job))} />
            <div className="ops-summary"><span>{data.metrics.searches} {he ? 'חיפושים ב־7 ימים' : 'searches in 7 days'}</span><span>{data.metrics.empty} {he ? 'ללא תוצאה' : 'empty results'}</span><span>{data.metrics.errors} {he ? 'שגיאות' : 'errors'}</span><span>{he ? '95% מהחיפושים הסתיימו בתוך' : '95% of searches completed within'} {data.metrics.p95_ms ?? '—'} ms</span></div>
            <div className="ops-grid">
                <TryQuestion he={he} keys={keys} companyId={cid} seed={seed} aiAllowed={!!ai?.allowed} aiAvailable={!!ai?.available}
                    agentPrompt={agentPrompt} onSaved={saved} />
                <div className="card"><h2>{he ? 'חיפושים ללא תוצאה' : 'Empty queries'}</h2>
                    {data.metrics.empty_queries.length === 0 ? <p>{he ? 'לא נרשמו חיפושים ללא תוצאה בתקופה זו.' : 'No empty searches in this period.'}</p>
                        : <ul className="ops-alerts">{data.metrics.empty_queries.map(row => <li key={row.query}><span>{row.query} · {row.count}</span>
                            <button className="btn ghost btn-xs" onClick={() => setSeed({ query: row.query, origin: 'empty', nonce: Date.now() })}>{he ? 'בדוק ושפר' : 'Investigate'}</button></li>)}</ul>}
                </div>
            </div>
            <SuggestQuestions he={he} keys={keys} companyId={cid} useAi={!!ai?.allowed && !!ai?.available} room={limit - data.cases.length} onSaved={saved} />
            <QualityCases he={he} keys={keys} companyId={cid} cases={data.cases} limit={limit} latest={data.runs[0]} onChanged={saved} />
            {data.runs.length > 0 && <QualityResults he={he} runs={data.runs} run={selected} loading={loadingRun} onSelect={id => void openRun(id)} />}
            {data.content_checks && data.content_checks.length > 0 && (() => {
                const latest = data.content_checks[0];
                return <div className="card" data-testid="content-search-checks"><h2>{he ? 'בדיקה אוטומטית של כותרות אחרי כל עדכון' : 'Automatic title check after each update'}</h2>
                    <p className="meta">{he ? 'אחרי כל פרסום נשאלות עד 60 שאלות מתוך כותרות הדפים של החברה, ונבדק אם הדף הנכון מופיע בחמש התוצאות הראשונות. שאלות הבדיקה שלמעלה נבדקות אחרי כל פרסום גם הן.' : 'After each publish up to 60 page titles are asked as questions, checking that the right page is in the top five. The test questions above are checked after each publish too.'}</p>
                    {latest.dropped && <p className="status-error" role="alert">{he ? `איכות החיפוש ירדה: ${latest.hit}% לעומת ${latest.previous_hit}% בבדיקה הקודמת.` : `Search quality dropped: ${latest.hit}% against ${latest.previous_hit}% last time.`}</p>}
                    <div className="ops-summary"><span>{latest.hit}% {he ? 'נמצאו בחמש הראשונות' : 'found in top five'}</span><span>{latest.top1}% {he ? 'במקום הראשון' : 'ranked first'}</span><span>{latest.questions} {he ? 'שאלות' : 'questions'}</span><span>{displayDate(latest.at)}</span></div>
                    <div className="ops-table"><table><thead><tr><th>{he ? 'מועד' : 'Time'}</th><th>{he ? 'בחמש הראשונות' : 'Top five'}</th><th>{he ? 'במקום הראשון' : 'First'}</th><th>{he ? 'שאלות' : 'Questions'}</th></tr></thead>
                        <tbody>{data.content_checks.map(check => <tr key={check.at}><td>{displayDate(check.at)}</td><td>{check.hit}%{check.dropped ? (he ? ' (ירידה)' : ' (drop)') : ''}</td><td>{check.top1}%</td><td>{check.questions}</td></tr>)}</tbody></table></div>
                    {latest.misses.length > 0 && <details><summary>{he ? 'כותרות שלא נמצאו בבדיקה האחרונה' : 'Titles not found in the latest check'}</summary><ul>{latest.misses.map(miss => <li key={miss}>{miss}</li>)}</ul></details>}
                </div>;
            })()}
            <CompanyLearning companyId={cid} keys={keys} query={seed?.query || ''} />
            {ai?.allowed && <details className="card"><summary>{he ? 'הגדרות בדיקת תשובות AI' : 'AI answer check settings'}</summary>
                <label className="label">{he ? 'הנחיה לסוכן בזמן הבדיקה (כמו בסימולטור השיחה)' : 'Agent instruction during checks (as in the chat simulator)'}
                    <textarea className="input" rows={3} maxLength={3000} value={prompt || ai.default_prompt} onChange={e => keepPrompt(e.target.value)} /></label>
                <p className="qa-muted-note">{he ? 'נשמר בדפדפן הזה בלבד. בדיקה אוטומטית אחרי פרסום בודקת חיפוש בלבד ולכן אינה משתמשת במודל.' : 'Kept in this browser only. The automatic check after a publish measures search only and never calls the model.'}</p>
            </details>}
        </>}
    </section>;
}
