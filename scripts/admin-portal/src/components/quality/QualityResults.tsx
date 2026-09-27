import { useState } from 'react';
import type { EvaluatedCase, QualityRun } from '../../portalApi';
import { displayDate } from '../../formatting';
import { percent, runScore } from './format';

interface Props {
    he: boolean;
    runs: QualityRun[];
    run: QualityRun | null;
    loading: boolean;
    onSelect: (id: string) => void;
}

function outcome(item: EvaluatedCase, he: boolean) {
    if (item.failed) return he ? 'החיפוש נכשל' : 'Search failed';
    return item.rank ? (he ? `נמצא במקום ${item.rank}` : `Found at rank ${item.rank}`) : (he ? 'לא נמצא בחמש הראשונות' : 'Not in the top five');
}

/** One check, question by question: what search found, what the AI answered, and why a
 *  question lost points. */
export function QualityResults({ he, runs, run, loading, onSelect }: Props) {
    const [failuresOnly, setFailuresOnly] = useState(false);
    const cases = run?.cases ?? [];
    const failed = (item: EvaluatedCase) => !(item.passed ?? item.rank != null);
    const shown = failuresOnly ? cases.filter(failed) : cases;
    return <div className="card" data-testid="quality-results">
        <div className="dashboard-toolbar"><h2>{he ? 'תוצאות הבדיקה' : 'Check results'}</h2>
            <div className="qa-actions">
                <label className="qa-check">{he ? 'בדיקה להצגה' : 'Check'}
                    <select className="select" value={run?.id || ''} onChange={e => onSelect(e.target.value)}>{runs.map(r =>
                        <option key={r.id} value={r.id}>{displayDate(r.at)} · {percent(runScore(r))}{r.with_ai ? (he ? ' · עם AI' : ' · with AI') : ''}{r.trigger === 'publish' ? (he ? ' · אחרי פרסום' : ' · after publish') : ''}</option>)}</select></label>
                <label className="qa-check"><input type="checkbox" checked={failuresOnly} onChange={e => setFailuresOnly(e.target.checked)} />{he ? 'רק שאלות שנכשלו' : 'Failures only'}</label>
            </div>
        </div>
        {loading ? <p role="status">{he ? 'טוען את הבדיקה…' : 'Loading the check…'}</p> : !shown.length ? <p>{failuresOnly ? (he ? 'אין שאלות שנכשלו בבדיקה הזו.' : 'No failures in this check.') : (he ? 'אין תוצאות להצגה.' : 'No results.')}</p> :
            <ul className="qa-list">{shown.map(item => {
                const answer = item.ai_answer;
                return <li className="qa-item" key={item.id}>
                    <div className="qa-item-head"><span className="qa-question">{item.query}</span>
                        <span className={failed(item) ? 'qa-fail' : 'qa-pass'}>{failed(item) ? (he ? 'נכשל' : 'Failed') : (he ? 'עבר' : 'Passed')}{item.score != null ? ` · ${item.score}` : ''}</span></div>
                    <span className="qa-meta">{outcome(item, he)} · {he ? 'צפוי: ' : 'Expected: '}{item.expected}</span>
                    {answer && answer.status === 'answered' && <>
                        <span className="qa-meta">{answer.source_ok ? (he ? 'ה-AI ענה מהמקור הנכון' : 'The AI answered from the right source') : (he ? 'ה-AI ענה ממקור אחר' : 'The AI answered from another source')}
                            {answer.facts_total ? (he ? ` · ${answer.facts_found} מתוך ${answer.facts_total} עובדות מפתח` : ` · ${answer.facts_found} of ${answer.facts_total} key facts`) : ''}
                            {answer.judge_score != null ? (he ? ` · ציון המדרג ${answer.judge_score}` : ` · grader ${answer.judge_score}`) : ''}</span>
                        {answer.reason && <span className="qa-meta">{answer.reason}</span>}
                        {!!answer.missing_facts?.length && <span className="qa-meta">{he ? 'חסר בתשובה: ' : 'Missing: '}{answer.missing_facts.join(' · ')}</span>}
                        <details><summary>{he ? 'תשובת ה-AI' : 'The AI answer'}</summary><pre className="qa-reply">{answer.reply}</pre></details>
                    </>}
                    {answer?.status === 'clarified' && <span className="qa-meta">{he ? 'ה-AI ביקש הבהרה: ' : 'The AI asked back: '}{answer.reply}</span>}
                    {answer?.status === 'unavailable' && <span className="qa-meta">{he ? 'תשובת AI לא התקבלה' : 'No AI answer'}{answer.reason ? `: ${answer.reason}` : ''}</span>}
                    {item.results.length > 0 && <details><summary>{he ? 'מה החיפוש החזיר' : 'What search returned'}</summary>
                        <ol className="qa-list">{item.results.map((r, i) => <li key={i} className="qa-meta">{r.name}{r.identifier ? ` (${r.identifier})` : ''}</li>)}</ol></details>}
                </li>;
            })}</ul>}
    </div>;
}
