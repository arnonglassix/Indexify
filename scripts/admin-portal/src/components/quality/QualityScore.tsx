import type { QualityJob, QualityReport, QualityRun } from '../../portalApi';
import { displayDate } from '../../formatting';
import { percent, runScore } from './format';

interface Props {
    he: boolean;
    report: QualityReport;
    job: QualityJob | null;
    busy: boolean;
    onRun: (withAi: boolean) => void;
    onCancel: () => void;
}

/** The headline: the latest score, how it was reached, and the two ways to check again. */
export function QualityScore({ he, report, job, busy, onRun, onCancel }: Props) {
    const latest: QualityRun | undefined = report.runs[0];
    const count = report.cases.length;
    const running = job?.state === 'running';
    const ai = report.ai;
    // The overall score's change when both runs have one; before scores existed, the top-five rate's.
    const change = latest ? latest.score_change ?? latest.change : null;
    return <div className="card" data-testid="quality-score">
        <div className="dashboard-toolbar"><h2>{he ? 'ציון בדיקות האיכות' : 'Quality score'}</h2>
            <div className="qa-actions">
                <button className="btn" disabled={busy || running || !count} onClick={() => onRun(false)}>{he ? 'הרץ בדיקה' : 'Run check'}</button>
                {ai?.allowed && <button className="btn ghost" disabled={busy || running || !count || !ai.available}
                    title={ai.available ? undefined : (he ? 'חברו מודל AI לחברה כדי לבדוק גם את התשובות' : 'Connect an AI model to check answers too')}
                    onClick={() => onRun(true)}>{he ? 'הרץ עם תשובות AI' : 'Run with AI answers'}</button>}
            </div>
        </div>
        {ai?.allowed && ai.available && count > 0 && <p className="qa-muted-note">{he
            ? `בדיקה עם AI שואלת כל שאלה כמו לקוח ומדרגת את התשובה: כ-${count * 2} קריאות למודל של החברה. בדיקה רגילה בודקת חיפוש בלבד ואינה עולה דבר.`
            : `A check with AI asks each question like a customer and grades the answer: about ${count * 2} calls to the company's model. A plain check measures search only and costs nothing.`}</p>}
        {!count && <p className="qa-muted-note">{he ? 'הוסיפו שאלות בדיקה — בחיפוש ניסיון למטה, בהצעות אוטומטיות או בייבוא קובץ.' : 'Add test questions — from a trial search below, from suggestions, or by importing a file.'}</p>}
        {running && <div className="qa-progress" role="status">
            <progress max={job.total || 1} value={job.done} aria-label={he ? 'התקדמות הבדיקה' : 'Check progress'} />
            <div className="qa-actions"><span>{he ? `בודק ${job.done} מתוך ${job.total} שאלות${job.with_ai ? ', כולל תשובות AI' : ''}…` : `Checking ${job.done} of ${job.total} questions${job.with_ai ? ', with AI answers' : ''}…`}</span>
                <button className="btn ghost btn-xs" onClick={onCancel}>{he ? 'עצור בדיקה' : 'Stop check'}</button></div>
        </div>}
        {job?.state === 'failed' && <p className="status-error" role="alert">{he ? 'הבדיקה נכשלה: ' : 'The check failed: '}{job.error}</p>}
        {job?.state === 'cancelled' && <p className="qa-muted-note" role="status">{he ? 'הבדיקה נעצרה ולא נשמרה.' : 'The check was stopped and not recorded.'}</p>}
        {latest && <>
            {latest.dropped && <p className="status-error" role="alert">{he
                ? `הציון ירד ל-${percent(latest.score)} לעומת ${percent(latest.previous_score)} בבדיקה הקודמת של אותן שאלות.`
                : `The score dropped to ${percent(latest.score)} from ${percent(latest.previous_score)} last time, on the same questions.`}</p>}
            <div className="qa-headline">
                <span className="qa-score">{percent(runScore(latest))}</span>
                <span className="qa-score-label">{he ? 'ציון כולל' : 'overall score'}</span>
                {latest.passed != null && <span>{he ? `${latest.passed} מתוך ${latest.count} שאלות עברו` : `${latest.passed} of ${latest.count} questions passed`}</span>}
            </div>
            <div className="ops-summary">
                <span>{percent(latest.hit_at_5)} {he ? 'נמצאו בחמש הראשונות' : 'found in top five'}</span>
                <span>{percent(latest.top_1)} {he ? 'במקום הראשון' : 'ranked first'}</span>
                {latest.with_ai && <span>{percent(latest.answer_source)} {he ? 'תשובות AI מהמקור הנכון' : 'AI answers from the right source'}</span>}
                {latest.with_ai && latest.answer_score != null && <span>{percent(latest.answer_score)} {he ? 'ציון תוכן התשובות' : 'answer content score'}</span>}
                <span>{change == null ? (he ? 'אין בדיקה קודמת עם אותן שאלות' : 'No previous run with the same questions')
                    : `${he ? 'שינוי מהבדיקה הקודמת:' : 'Change from previous:'} ${change > 0 ? '+' : ''}${change}%`}</span>
                <span>{displayDate(latest.at)} · {latest.trigger === 'publish' ? (he ? 'אוטומטית אחרי פרסום' : 'automatically after a publish') : (he ? 'הרצה ידנית' : 'run manually')}{latest.with_ai ? (he ? ' · כולל תשובות AI' : ' · with AI answers') : ''}</span>
            </div>
            <p className="qa-muted-note">{he
                ? `כל שאלה מקבלת ציון: 100 אם התשובה הצפויה במקום הראשון, 75 במקום 2-3, 50 במקום 4-5. בבדיקה עם AI נוספים גם המקור של התשובה ותוכנה. שאלה עוברת מ-${report.pass_score ?? 70}.`
                : `Each question scores 100 when the expected answer ranks first, 75 at 2-3 and 50 at 4-5. A check with AI also scores the answer's source and content. A question passes at ${report.pass_score ?? 70}.`}</p>
        </>}
    </div>;
}
