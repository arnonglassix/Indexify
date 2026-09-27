import { useRef, useState } from 'react';
import type { ApiKeys } from '../../types';
import * as portal from '../../portalApi';
import { downloadCases, isAddress, originLabel } from './format';

interface Props {
    he: boolean;
    keys: ApiKeys;
    companyId: string;
    cases: portal.QualityCase[];
    limit: number;
    latest?: portal.QualityRun;
    onChanged: (message?: string) => Promise<void>;
}

/** The saved questions: each with its expected answer, its key facts and how it did last. */
export function QualityCases({ he, keys, companyId, cases, limit, latest, onChanged }: Props) {
    const [editing, setEditing] = useState<portal.QualityCase | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const file = useRef<HTMLInputElement | null>(null);
    const lastResult = new Map((latest?.cases ?? []).map(c => [c.id, c]));

    async function act(work: () => Promise<string | undefined>) {
        setBusy(true); setError('');
        try { await onChanged(await work()); }
        catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setBusy(false); }
    }

    async function importFile(selected: File | undefined) {
        if (!selected) return;
        await act(async () => {
            const result = await portal.importExamples(keys, companyId, await selected.text());
            return he ? `יובאו ${result.added} שאלות${result.skipped ? `, ${result.skipped} דולגו (קיימות או חסרות)` : ''}`
                : `Imported ${result.added}${result.skipped ? `, skipped ${result.skipped} (existing or incomplete)` : ''}`;
        });
        if (file.current) file.current.value = '';
    }

    return <div className="card" data-testid="quality-cases">
        <div className="dashboard-toolbar"><h2>{he ? 'שאלות הבדיקה' : 'Test questions'} ({cases.length}/{limit})</h2>
            <div className="qa-actions">
                <label className="btn ghost">{he ? 'ייבוא מקובץ' : 'Import file'}
                    <input ref={file} type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values" hidden disabled={busy}
                        onChange={e => void importFile(e.target.files?.[0])} /></label>
                <button className="btn ghost" disabled={!cases.length} onClick={() => downloadCases(cases, companyId, he)}>{he ? 'ייצוא ל-Excel' : 'Export to Excel'}</button>
            </div>
        </div>
        <p className="qa-muted-note">{he ? 'קובץ ייבוא: CSV או TSV עם העמודות שאלה, תשובה צפויה (מק״ט או כתובת דף) ועובדות מפתח (לא חובה, מופרדות ב-|).' : 'Import a CSV or TSV with question, expected answer (catalog number or page address) and optional key facts separated by |.'}</p>
        {error && <p className="status-error" role="alert">{error}</p>}
        {!cases.length ? <p>{he ? 'עוד אין שאלות בדיקה.' : 'No test questions yet.'}</p> :
            <ul className="qa-list">{cases.map(item => {
                const result = lastResult.get(item.id);
                // A run from before scores existed passed a question when it found the answer at all.
                const passed = result ? (result.passed ?? result.rank != null) : null;
                if (editing?.id === item.id) return <li className="qa-item" key={item.id}>
                    <form className="qa-form" onSubmit={e => { e.preventDefault(); void act(async () => { await portal.updateExample(keys, companyId, item.id, editing.query, editing.expected, editing.answer || ''); setEditing(null); return undefined; }); }}>
                        <label className="label">{he ? 'שאלה' : 'Question'}<input className="input" required maxLength={500} value={editing.query} onChange={e => setEditing({ ...editing, query: e.target.value })} /></label>
                        <label className="label">{he ? 'תשובה צפויה (מק״ט או כתובת)' : 'Expected answer (catalog number or address)'}<input className="input" required maxLength={1000} value={editing.expected} onChange={e => setEditing({ ...editing, expected: e.target.value })} /></label>
                        <label className="label">{he ? 'עובדות מפתח (אחת בכל שורה)' : 'Key facts (one per line)'}<textarea className="input" rows={2} maxLength={2000} value={editing.answer || ''} onChange={e => setEditing({ ...editing, answer: e.target.value })} /></label>
                        <div className="qa-actions"><button className="btn" disabled={busy}>{he ? 'שמור' : 'Save'}</button><button type="button" className="btn ghost" onClick={() => setEditing(null)}>{he ? 'ביטול' : 'Cancel'}</button></div>
                    </form>
                </li>;
                return <li className="qa-item" key={item.id}>
                    <div className="qa-item-head"><span className="qa-question">{item.query}</span>
                        {result && <span className={passed ? 'qa-pass' : 'qa-fail'}>{passed ? (he ? 'עבר' : 'Passed') : (he ? 'נכשל' : 'Failed')}{result.score != null ? ` · ${result.score}` : ''}</span>}</div>
                    <span className="qa-meta">{he ? 'תשובה צפויה: ' : 'Expected: '}{isAddress(item.expected) ? <a href={item.expected} target="_blank" rel="noreferrer noopener">{item.expected}</a> : item.expected}</span>
                    {item.answer && <span className="qa-meta">{he ? 'עובדות מפתח: ' : 'Key facts: '}{item.answer.split('\n').join(' · ')}</span>}
                    <div className="qa-actions"><span className="chip">{originLabel(item.origin, he)}</span>
                        <button className="btn ghost btn-xs" disabled={busy} onClick={() => setEditing({ ...item })}>{he ? 'ערוך' : 'Edit'}</button>
                        <button className="btn ghost btn-xs" disabled={busy} onClick={() => void act(async () => { await portal.deleteExample(keys, companyId, item.id); return undefined; })}>{he ? 'הסר' : 'Remove'}</button></div>
                </li>;
            })}</ul>}
    </div>;
}
