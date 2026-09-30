import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { useCallback, useState } from 'react';
import type { ApiKeys, AutomationStatus } from '../types';
import * as api from '../api';
import { errorMessage } from '../errors';
import { phaseLabel, serverMessage } from '../automation';
import { formatDateTime } from '../formatting';
import { useI18n } from '../i18n';

export function CrawlStatus({ companyId, keys }: { companyId: string; keys: ApiKeys }) {
    const { lang } = useI18n();
    const moment = (epoch: number | null | undefined) => formatDateTime(epoch, lang, { empty: lang === 'he' ? 'טרם התקבל' : 'Not yet available' });
    const [state, setState] = useState<AutomationStatus | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [updatedAt, setUpdatedAt] = useState<number>();
    const refresh = useCallback(async () => {
        try {
            const next = await api.loadCompanyAutomation(keys, companyId);
            setState(next);
            setUpdatedAt(Date.now() / 1000);
            setError('');
        } catch (failure) {
            setError(errorMessage(failure));
        }
    }, [companyId, keys]);

    useVisiblePolling(refresh, 5000);

    const current = state?.company_id === companyId ? state : null;
    const queued = current?.queue.position != null && current.queue.position > 0;
    const active = queued || current?.queue.position === 0 || !!current?.crawler_running;
    const phase = current?.phase || (queued ? 'queued' : current?.crawler_running ? 'crawling' : 'idle');
    const failed = !!current?.error || phase === 'interrupted' || phase === 'quality_failed';

    async function runAction(cancel: boolean) {
        setBusy(true);
        try {
            if (cancel) await api.cancelCompanyAutomation(keys, companyId);
            else await api.triggerCompanyCrawl(keys, companyId);
            await refresh();
        } catch (failure) {
            setError(errorMessage(failure));
        } finally {
            setBusy(false);
        }
    }

    return (
        <section className="automation-status" aria-label={lang === 'he' ? 'מצב הקטלוג' : 'Catalog status'}>
            <div className="dashboard-toolbar">
                <h2 className="label">{lang === 'he' ? 'מצב הקטלוג' : 'Catalog status'}</h2>
                <div className="inline">
                    <button className="btn ghost btn-xs" disabled={busy} onClick={() => { void refresh(); }}>{lang === 'he' ? 'רענן מצב' : 'Refresh status'}</button>
                    {current && (active ? (
                        <button className="btn danger btn-xs" disabled={busy || phase === 'stopping'} onClick={() => { void runAction(true); }}>{lang === 'he' ? 'בטל ריצה' : 'Cancel run'}</button>
                    ) : failed ? (
                        <button className="btn btn-xs" disabled={busy} onClick={() => { void runAction(false); }}>{lang === 'he' ? 'נסה שוב' : 'Retry crawl'}</button>
                    ) : null)}
                </div>
            </div>
            {error && <p className="status-error" role="alert">{lang === 'he' ? 'עדכון המצב נכשל: ' : 'Status update failed: '}{error}</p>}
            {current?.error && <p className="status-error" role="alert">{serverMessage(current.error, lang)}</p>}
            {!current ? <p role="status">{error ? (lang === 'he' ? 'מצב לא זמין' : 'Status unavailable') : (lang === 'he' ? 'טוען מצב...' : 'Loading status...')}</p> : (
                <dl className="automation-metrics">
                    <div><dt>{lang === 'he' ? 'שלב עבודה' : 'Work phase'}</dt><dd data-testid="work-phase">{phaseLabel(phase, lang)}{queued ? ` #${current.queue.position}` : ''}</dd></div>
                    <div><dt>{lang === 'he' ? 'מוצרים שנאספו' : 'Collected products'}</dt><dd data-testid="collected-count">{current.collected_products ?? 0}</dd><small>{moment(current.last_collected_at)}</small></div>
                    <div><dt>{lang === 'he' ? 'זמינים לחיפוש' : 'Searchable products'}</dt><dd data-testid="searchable-count">{current.searchable_products ?? 0}</dd><small>{moment(current.last_ingest_at)}</small></div>
                    <div><dt>{lang === 'he' ? 'קטלוג פעיל' : 'Active catalog'}</dt><dd>{current.catalog_available ? (lang === 'he' ? 'זמין' : 'Available') : (lang === 'he' ? 'טרם פורסם' : 'Not published')}</dd>{current.active_catalog_version && <small dir="ltr">{current.active_catalog_version}</small>}</div>
                </dl>
            )}
            {updatedAt && <p className="meta">{lang === 'he' ? 'עדכון מצב אחרון: ' : 'Last status update: '}{moment(updatedAt)}</p>}
        </section>
    );
}
