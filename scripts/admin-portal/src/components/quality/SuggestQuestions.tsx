import { useState } from 'react';
import type { ApiKeys } from '../../types';
import * as portal from '../../portalApi';
import { kindLabel } from './format';

interface Props {
    he: boolean;
    keys: ApiKeys;
    companyId: string;
    useAi: boolean;
    room: number;
    onSaved: (message: string) => Promise<void>;
}

type Draft = portal.Suggestion & { keep: boolean };

/** Test questions proposed from the company's own pages and products. Nothing is saved
 *  until a person has read them. */
export function SuggestQuestions({ he, keys, companyId, useAi, room, onSaved }: Props) {
    const [drafts, setDrafts] = useState<Draft[] | null>(null);
    const [source, setSource] = useState<'ai' | 'titles' | 'none'>('none');
    const [count, setCount] = useState(10);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const chosen = drafts?.filter(d => d.keep && d.query.trim()) ?? [];

    async function propose() {
        setBusy(true); setError('');
        try {
            const result = await portal.suggestQuestions(keys, companyId, count, useAi);
            setDrafts(result.suggestions.map(s => ({ ...s, keep: true })));
            setSource(result.source);
        } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setBusy(false); }
    }

    async function save() {
        setBusy(true); setError('');
        try {
            for (const draft of chosen.slice(0, room)) {
                await portal.addExample(keys, companyId, draft.query, draft.expected, draft.answer, draft.origin);
            }
            setDrafts(null);
            await onSaved(he ? `${Math.min(chosen.length, room)} שאלות נוספו לבדיקות` : `${Math.min(chosen.length, room)} questions added`);
        } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setBusy(false); }
    }

    const update = (index: number, change: Partial<Draft>) => setDrafts(list => list && list.map((d, i) => i === index ? { ...d, ...change } : d));

    return <div className="card" data-testid="quality-suggest">
        <div className="dashboard-toolbar"><h2>{he ? 'הצעת שאלות בדיקה' : 'Suggested test questions'}</h2>
            <div className="qa-actions">
                <label className="qa-check">{he ? 'כמה' : 'How many'}
                    <select className="select" value={count} onChange={e => setCount(Number(e.target.value))}>{[5, 10, 20].map(n => <option key={n} value={n}>{n}</option>)}</select></label>
                <button className="btn ghost" disabled={busy || room <= 0} onClick={() => void propose()}>{busy && !drafts ? (he ? 'מכין הצעות…' : 'Preparing…') : (he ? 'הצע שאלות' : 'Suggest questions')}</button>
            </div>
        </div>
        <p className="qa-muted-note">{useAi
            ? (he ? 'ה-AI קורא דפים ומוצרים מגוונים מהקטלוג, כותב לכל אחד שאלת לקוח טבעית ומצרף עובדות מפתח שמופיעות בו מילה במילה.' : 'The AI reads a spread of pages and products and writes a natural customer question for each, with key facts quoted from it.')
            : (he ? 'בלי מודל AI מחובר, ההצעות נלקחות מכותרות הדפים והמוצרים.' : 'Without a connected AI model, suggestions are taken from page and product titles.')}</p>
        {error && <p className="status-error" role="alert">{error}</p>}
        {drafts && drafts.length === 0 && <p>{he ? 'לא נמצאו דפים או מוצרים שעוד אין להם בדיקה.' : 'Every page and product sampled already has a test.'}</p>}
        {drafts && drafts.length > 0 && <>
            {source === 'titles' && useAi && <p className="qa-muted-note">{he ? 'המודל לא החזיר שאלות הפעם, ולכן ההצעות הן הכותרות עצמן.' : 'The model returned no questions this time, so these are the titles.'}</p>}
            <ul className="qa-list">{drafts.map((draft, index) => <li className="qa-item" key={draft.expected}>
                <label className="qa-check"><input type="checkbox" checked={draft.keep} onChange={e => update(index, { keep: e.target.checked })} />{he ? 'להוסיף' : 'Add'}</label>
                <input className="input" aria-label={he ? 'שאלת הבדיקה' : 'Test question'} maxLength={500} value={draft.query} onChange={e => update(index, { query: e.target.value })} />
                <span className="qa-meta"><span className="chip">{kindLabel(draft.doc_type, he)}</span> {draft.title}</span>
                {draft.answer && <span className="qa-meta">{he ? 'עובדות מפתח: ' : 'Key facts: '}{draft.answer.split('\n').join(' · ')}</span>}
            </li>)}</ul>
            <div className="qa-actions">
                <button className="btn" disabled={busy || !chosen.length || room <= 0} onClick={() => void save()}>{he ? `הוסף ${Math.min(chosen.length, room)} שנבחרו` : `Add ${Math.min(chosen.length, room)} selected`}</button>
                <button className="btn ghost" disabled={busy} onClick={() => setDrafts(null)}>{he ? 'בטל' : 'Discard'}</button>
            </div>
        </>}
    </div>;
}
