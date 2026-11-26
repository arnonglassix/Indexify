import { useCallback, useState } from 'react';
import * as api from '../api';
import type { ApiKeys } from '../types';
import { latestAuthentication, latestProgress } from '../crawlProgress';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { useI18n } from '../i18n';

/** Read-only feedback for the company's current/last attempt, beside its sources. */
export function SourceRunFeedback({ keys, companyId }: { keys: ApiKeys; companyId: string }) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [run, setRun] = useState({ running: false, log: '', error: '' });
    const refresh = useCallback(async () => {
        try {
            const [state, logs] = await Promise.all([
                api.loadCrawlerRunState(keys, companyId), api.loadCrawlerLogs(keys, companyId, 220),
            ]);
            setRun({ running: Boolean(state.running), log: logs.text || '', error: '' });
        } catch {
            setRun((previous) => ({ ...previous, error: he ? 'לא ניתן לעדכן את מצב ההתחברות כרגע.' : 'Unable to refresh source sign-in status.' }));
        }
    }, [keys, companyId, he]);
    useVisiblePolling(refresh, run.running ? 2500 : 5000);
    const auth = latestAuthentication(run.log, he);
    const progress = latestProgress(run.log);
    const pending = auth && ['connecting', 'submitting', 'automatic_browser', 'manual_required'].includes(auth.state);
    return <div className="card section" role="status" data-testid="source-run-feedback">
        <strong>{he ? 'מצב ההתחברות והסחיבה' : 'Source sign-in and crawl status'}</strong>
        <div>{run.error || auth?.message || (he ? 'טרם התקבל אימות כניסה למקור בניסיון הנוכחי.' : 'Source sign-in has not been verified for this attempt.')}</div>
        {pending && !run.running ? <div>{he ? 'הניסיון הסתיים ללא אימות כניסה.' : 'The attempt ended without verified sign-in.'}</div> : null}
        {run.running && !progress ? <div>{he ? 'מכין את הסחיבה; אחוזים יופיעו עם סריקת הדפים.' : 'Preparing the crawl; percentages appear when scanning pages.'}</div> : null}
        {progress && !pending && auth?.state !== 'blocked' && auth?.state !== 'failed' ? <div><bdi>{progress.percent}% · {progress.done}/{progress.total}</bdi> {he ? 'דפים · אומדן לפי התור שהתגלה' : 'pages · estimate based on discovered queue'}</div> : null}
    </div>;
}
