import { useEffect, useState } from 'react';
import type { ApiKeys } from '../../types';
import * as portal from '../../portalApi';
import { kindLabel } from './format';

interface Props {
    he: boolean;
    keys: ApiKeys;
    companyId: string;
    /** A question handed over from elsewhere on the screen, e.g. an empty search. */
    seed: { query: string; origin: portal.CaseOrigin; nonce: number } | null;
    aiAllowed: boolean;
    aiAvailable: boolean;
    agentPrompt: string;
    onSaved: (message: string) => Promise<void>;
}

/** Ask a question as a customer would, see what comes back, and keep the right answer as
 *  a test with one click; no catalog number has to be typed. */
export function TryQuestion({ he, keys, companyId, seed, aiAllowed, aiAvailable, agentPrompt, onSaved }: Props) {
    const [query, setQuery] = useState('');
    const [withAi, setWithAi] = useState(false);
    const [facts, setFacts] = useState('');
    const [manual, setManual] = useState('');
    const [preview, setPreview] = useState<portal.QualityPreview | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    async function search(text = query) {
        if (!text.trim()) return;
        setBusy(true); setError('');
        try { setPreview(await portal.previewQuestion(keys, companyId, text, withAi && aiAvailable, agentPrompt)); }
        catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setBusy(false); }
    }

    useEffect(() => {
        if (!seed) return;
        setQuery(seed.query); setFacts(''); setManual(''); setPreview(null);
        // Opening an empty search runs it at once; that is why it was opened.
        void (async () => {
            setBusy(true); setError('');
            try { setPreview(await portal.previewQuestion(keys, companyId, seed.query, false, agentPrompt)); }
            catch (e) { setError(e instanceof Error ? e.message : String(e)); }
            finally { setBusy(false); }
        })();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once per handed-over question
    }, [seed?.nonce]);

    async function keep(expected: string) {
        setBusy(true); setError('');
        const asked = preview?.query || query;
        // A question kept as it was handed over keeps where it came from; an edited one is the user's own.
        const origin = seed && asked.trim() === seed.query.trim() ? seed.origin : 'manual';
        try {
            await portal.addExample(keys, companyId, asked, expected, facts, origin);
            await onSaved(he ? 'השאלה נשמרה כבדיקה' : 'Saved as a test question');
            setManual('');
        } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setBusy(false); }
    }

    return <div className="card" data-testid="quality-try">
        <h2>{he ? 'נסו שאלה ושמרו אותה כבדיקה' : 'Try a question and keep it as a test'}</h2>
        <form className="qa-form" onSubmit={e => { e.preventDefault(); void search(); }}>
            <label className="label">{he ? 'מה הלקוח שואל?' : 'What does the customer ask?'}
                <input className="input" required maxLength={500} value={query} onChange={e => setQuery(e.target.value)} /></label>
            <label className="label">{he ? 'עובדות מפתח שהתשובה חייבת לכלול (לא חובה, אחת בכל שורה)' : 'Key facts the answer must contain (optional, one per line)'}
                <textarea className="input" rows={2} maxLength={2000} value={facts} onChange={e => setFacts(e.target.value)} /></label>
            {aiAllowed && <label className="qa-check"><input type="checkbox" checked={withAi && aiAvailable} disabled={!aiAvailable} onChange={e => setWithAi(e.target.checked)} />
                {aiAvailable ? (he ? 'הצג גם את התשובה שה-AI ייתן ללקוח' : 'Also show the answer the AI would give') : (he ? 'תשובת AI זמינה אחרי חיבור מודל לחברה' : 'AI answers need a connected model')}</label>}
            <div className="qa-actions"><button className="btn" disabled={busy || !query.trim()}>{busy ? (he ? 'מחפש…' : 'Searching…') : (he ? 'חפש' : 'Search')}</button></div>
        </form>
        {error && <p className="status-error" role="alert">{error}</p>}
        {preview && <>
            {preview.answer && <div><p className="qa-meta">{he ? 'תשובת ה-AI ללקוח:' : 'The AI would answer:'}</p>
                {preview.answer.mode === 'ai' ? <pre className="qa-reply">{preview.answer.reply}</pre>
                    : <p className="qa-muted-note">{he ? 'ה-AI לא ענה: ' : 'The AI did not answer: '}{preview.answer.reason || (he ? 'אין ראיה מתאימה' : 'no supporting evidence')}</p>}</div>}
            <p className="qa-meta">{he ? 'בחרו את התוצאה שהיא התשובה הנכונה:' : 'Pick the result that is the right answer:'}</p>
            {preview.results.length === 0 ? <p>{he ? 'החיפוש לא החזיר תוצאות.' : 'The search returned nothing.'}</p> :
                <ol className="qa-list">{preview.results.map(result => <li className="qa-item" key={`${result.rank}-${result.expected}`}>
                    <div className="qa-item-head"><span className="qa-question">{result.rank}. {result.name}</span><span className="chip">{kindLabel(result.doc_type, he)}</span></div>
                    {result.snippet && <span className="qa-meta">{result.snippet}</span>}
                    <span className="qa-meta">{result.identifier || result.url}</span>
                    <div className="qa-actions"><button className="btn ghost btn-xs" disabled={busy} onClick={() => void keep(result.expected)}>{he ? 'זו התשובה הנכונה' : 'This is the right answer'}</button></div>
                </li>)}</ol>}
            <details><summary>{he ? 'התשובה הנכונה לא ברשימה' : 'The right answer is not listed'}</summary>
                <form className="qa-form" onSubmit={e => { e.preventDefault(); void keep(manual); }}>
                    <label className="label">{he ? 'מק״ט או כתובת הדף שצריכים להופיע' : 'Catalog number or page address that should appear'}
                        <input className="input" required maxLength={1000} value={manual} onChange={e => setManual(e.target.value)} /></label>
                    <div className="qa-actions"><button className="btn ghost" disabled={busy || !manual.trim()}>{he ? 'שמור כבדיקה' : 'Save as a test'}</button></div>
                </form>
            </details>
        </>}
    </div>;
}
