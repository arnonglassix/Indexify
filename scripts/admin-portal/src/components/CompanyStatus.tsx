import { useCallback, useMemo, useState } from 'react';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import type { ApiKeys, AutomationStatus, Company, CompanyIndex } from '../types';
import * as api from '../api';
import * as portal from '../portalApi';
import { Icon } from './icons';
import { PageHeader } from './PageHeader';
import { PublishHoldCard } from './PublishHoldCard';
import { CompanyCrawlScheduler } from './CompanyCrawlScheduler';
import { CrawlNowButton } from './CrawlNowButton';
import { useI18n } from '../i18n';
import { phaseLabel, eventLabel, serverMessage, CHANGE_LABELS } from '../automation';
import { formatDateTime } from '../formatting';

/** What an alert can send a person to. `held` and `refresh` are answered on this screen. */
export type StatusAction = 'indexes' | 'crawl' | 'backups' | 'quality';

interface CompanyStatusProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    onOpen: (action: StatusAction) => void;
}

function indexChipLabel(item: string | CompanyIndex): string {
    if (typeof item === 'string') return item;
    // Catalog coverage counts real part numbers, which a content source has none of.
    // Showing it there would read as 0% coverage, i.e. as a fault.
    const name = item.kind === 'content'
        ? (item.page_count ? `${item.name} · ${item.page_count}` : item.name)
        : (item.catalog_coverage_pct != null ? `${item.name} ${Math.round(item.catalog_coverage_pct)}%` : item.name);
    return item.last_run_status ? `${name} · ${item.last_run_status}` : name;
}

/** One screen for how a company is doing: what needs attention, what the crawl and the
 *  search hold, when it runs next, what the last update changed, and the schedule. */
export function CompanyStatus({ company, keys, onToast, onOpen }: CompanyStatusProps) {
    const { t, lang } = useI18n();
    const he = lang === 'he';
    const [automation, setAutomation] = useState<AutomationStatus | null>(null);
    const [report, setReport] = useState<portal.OperationCompany | null>(null);
    const [loadError, setLoadError] = useState('');
    const role = api.userRole();
    const when = useCallback((epoch: number | null | undefined, empty?: string) => formatDateTime(epoch, lang, { short: true, empty }), [lang]);

    const refreshAutomation = useCallback(async (signal?: AbortSignal) => {
        try {
            const data = await api.loadCompanyAutomation(keys, company.company_id);
            if (signal?.aborted) return;
            setAutomation(data);
            setLoadError('');
        } catch (error) {
            if (signal?.aborted) return;
            setLoadError(error instanceof Error ? error.message : String(error));
        }
    }, [company.company_id, keys]);
    const refreshReport = useCallback(async (signal?: AbortSignal) => {
        try {
            const data = await portal.loadOperations(keys, company.company_id, signal);
            if (!signal?.aborted) setReport(data.items[0] ?? null);
        } catch (error) {
            if (!signal?.aborted) setLoadError(error instanceof Error ? error.message : String(error));
        }
    }, [company.company_id, keys]);
    const refreshAll = useCallback(async () => { await Promise.all([refreshAutomation(), refreshReport()]); }, [refreshAutomation, refreshReport]);
    useVisiblePolling(refreshAutomation, 20_000);
    useVisiblePolling(refreshReport, 30_000);

    const queuePos = automation?.queue.position;
    const health = automation?.indexes;
    const coveragePct = automation?.quality?.catalog_coverage_pct ?? 0;
    const phase = automation?.phase || automation?.queue.running_phase;
    const collected = automation?.collected_products ?? automation?.quality?.products_total ?? 0;
    const searchable = automation?.searchable_products ?? 0;
    // The search database could not be asked: the count is a guess, and is said to be one.
    const unverified = report != null && report.searchable_products == null;
    const statusError = loadError || (automation?.error ? serverMessage(automation.error, lang) : '');
    const jobs = useMemo(() => [...(automation?.recent_jobs || [])]
        .sort((a, b) => Number(b.ts || 0) - Number(a.ts || 0)), [automation]);
    // The latest ingest that recorded what it did to the searchable data.
    const lastChange = useMemo(() => {
        const job = jobs.find((row) => row.event === 'ready' && row.changes && typeof row.changes === 'object');
        return job ? { at: typeof job.ts === 'number' ? job.ts : null, changes: job.changes as Record<string, number> } : null;
    }, [jobs]);

    const actionLabels: Record<StatusAction, string> = he
        ? { indexes: 'פתח אינדקסים', crawl: 'בדוק סחיבה', backups: 'פתח גיבויים', quality: 'בדוק איכות חיפוש' }
        : { indexes: 'Open indexes', crawl: 'Check crawl', backups: 'Open backups', quality: 'Search quality' };
    const canAct = (action: StatusAction) => action === 'backups' ? (!role || role === 'owner') : !role || role !== 'viewer';
    const alerts = (report?.alerts || []).filter((alert) => alert.action !== 'held' || !automation?.publish_hold);
    // Only an owner or administrator sets when the company is crawled; others see the result in the cards above.
    const canSchedule = !role || role === 'owner' || role === 'admin';

    return (
        <section className="company-status">
            <PageHeader
                kicker={company.name}
                title={t.statusTitle}
                subtitle={`${company.company_id} · ${t.statusSub}`}
                actions={
                    <div className="inline">
                        <button className="btn ghost" onClick={() => { void refreshAll(); }}>{t.statusRefresh}</button>
                        {api.can('crawl') && <CrawlNowButton keys={keys} companyId={company.company_id} onToast={onToast} onStarted={refreshAll} />}
                    </div>
                }
            />

            {statusError ? <p role="alert" className="status-error">{statusError}</p> : null}

            {alerts.length > 0 && (
                <ul className="ops-alerts card" aria-label={he ? 'דורש תשומת לב' : 'Needs attention'}>
                    {alerts.map((alert, index) => (
                        <li key={index}>
                            <span>{alert.message}</span>
                            {alert.action === 'refresh'
                                ? <button className="btn ghost btn-xs" onClick={() => { void refreshAll(); }}>{he ? 'נסה שוב' : 'Retry'}</button>
                                : (alert.action in actionLabels && canAct(alert.action as StatusAction)
                                    && <button className="btn ghost btn-xs" onClick={() => onOpen(alert.action as StatusAction)}>{actionLabels[alert.action as StatusAction]}</button>)}
                        </li>
                    ))}
                </ul>
            )}

            {automation?.publish_hold ? (
                <PublishHoldCard
                    hold={automation.publish_hold}
                    companyId={company.company_id}
                    keys={keys}
                    onToast={onToast}
                    onDone={refreshAll}
                    onCrawlAgain={refreshAll}
                />
            ) : null}

            <div className="kpi-train">
                <div className="card">
                    <div className="label kpi-label"><Icon name="clock" size={16} />{he ? 'שלב עבודה' : 'Work phase'}</div>
                    <div className="kpi-value">{phaseLabel(phase, lang)}</div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="package" size={16} />{he ? 'מוצרים' : 'Products'}</div>
                    <div className="kpi-pair">
                        <span>{he ? 'נאספו' : 'collected'}: <strong>{collected}</strong></span>
                        <span>{he ? 'לחיפוש' : 'searchable'}: <strong>{unverified ? (he ? 'לא ניתן לאמת' : 'Unverified') : searchable}</strong></span>
                    </div>
                    <div className="meta" dir="ltr">
                        {automation?.active_catalog_version
                            ? `${he ? 'גרסה פעילה' : 'active'} · ${String(automation.active_catalog_version).slice(0, 8)}`
                            : (he ? 'טרם פורסם קטלוג' : 'No catalog published yet')}
                    </div>
                    <div className="meta">{he ? 'נאסף: ' : 'Collected: '}{when(automation?.last_collected_at, he ? 'טרם התקבל' : 'Not yet available')}</div>
                    <div className="meta">{he ? 'נטען לחיפוש: ' : 'Search indexed: '}{when(automation?.last_ingest_at ?? report?.published_at, he ? 'טרם התקבל' : 'Not yet available')}</div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="chart" size={16} />{he ? 'כיסוי קטלוג' : 'Catalog coverage'}</div>
                    <div className="kpi-value">{Math.round(coveragePct)}%</div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="robot" size={16} />{he ? 'MCP מוכן' : 'MCP ready'}</div>
                    <div className="kpi-value">{when(automation?.mcp_ready_at, he ? 'לא מוכן' : 'Not ready')}</div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="clock" size={16} />{t.queuePosition}</div>
                    <div className="kpi-value">
                        {queuePos === 0 ? (he ? 'רץ עכשיו' : 'Running') : queuePos == null ? (he ? 'לא בתור' : 'Idle') : `#${queuePos}`}
                    </div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="calendar" size={16} />{t.nextRunLabel}</div>
                    <div className="kpi-value">{when(automation?.schedule?.next_run_at, he ? 'טרם נקבע' : 'Not scheduled')}</div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="refresh" size={16} />{t.lastRunLabel}</div>
                    <div className="kpi-value">{automation?.schedule?.last_run_status || 'idle'}</div>
                    <div className="meta">{when(automation?.schedule?.last_run_at, he ? 'טרם רץ' : 'Never')}</div>
                </div>
                <div className="card">
                    <div className="label kpi-label"><Icon name="check" size={16} />{t.indexesHealth}</div>
                    <div className="kpi-value">
                        {health ? `${health.enabled}/${health.total}` : (company.vendors || []).length} {he ? 'פעילים' : 'enabled'}
                    </div>
                    {health && health.failed > 0 && <div className="meta bad-text">{health.failed} {he ? 'נכשלו' : 'failed'}</div>}
                </div>
            </div>

            {report && (
                <dl className="ops-summary" aria-label={he ? 'חיפושים וגיבוי' : 'Searches and backups'}>
                    <div><dt>{he ? 'חיפושים בשבוע' : 'Searches this week'}</dt><dd>{report.search?.searches ?? '—'}</dd></div>
                    <div><dt>{he ? 'ללא תוצאה' : 'No results'}</dt><dd>{report.search?.empty_rate == null ? '—' : `${report.search.empty_rate}%`}</dd></div>
                    <div><dt>{he ? 'פרסום קטלוג אחרון' : 'Last publication'}</dt><dd>{when(report.published_at)}</dd></div>
                    <div><dt>{he ? 'גיבוי אחרון' : 'Last backup'}</dt>
                        <dd>{when(report.backup_at)}{report.backup_at ? ` · ${report.backup_verified ? (he ? 'מאומת' : 'verified') : (he ? 'טרם אומת' : 'unverified')}` : ''}</dd></div>
                </dl>
            )}

            {canSchedule && (
                <CompanyCrawlScheduler
                    companyId={company.company_id}
                    companyName={company.name}
                    keys={keys}
                    onToast={onToast}
                    onSaved={refreshAll}
                />
            )}

            <div className="card">
                <div className="label">{he ? 'אינדקסים' : 'Indexes'}</div>
                <div className="chip-row">
                    {(health?.indexes || company.vendors || []).map((item) => {
                        const name = typeof item === 'string' ? item : item.name;
                        const enabled = typeof item === 'string' ? true : item.enabled !== false;
                        return <span key={name} className="chip" style={{ opacity: enabled ? 1 : 0.5 }}>{indexChipLabel(item)}</span>;
                    })}
                </div>
            </div>

            {lastChange && (
                <div className="card" data-testid="last-update-changes">
                    <div className="label">{he ? 'מה השתנה בעדכון האחרון לחיפוש' : 'What the last search update changed'}</div>
                    {lastChange.at ? <div className="meta">{when(lastChange.at)}</div> : null}
                    <div className="chip-row">
                        {CHANGE_LABELS.map(([key, heLabel, enLabel]) => (
                            <span key={key} className={`chip ${key !== 'unchanged' && Number(lastChange.changes[key] || 0) > 0 ? 'ok' : ''}`}>
                                {he ? heLabel : enLabel}: <bdi>{Number(lastChange.changes[key] || 0).toLocaleString()}</bdi>
                            </span>
                        ))}
                    </div>
                </div>
            )}

            {jobs.length > 0 && (
                <div className="card">
                    <div className="label">{he ? 'יומן אוטומציה' : 'Automation log'}</div>
                    <ul className="automation-log">
                        {jobs.slice(0, 8).map((job, idx) => {
                            const event = String(job.event || job.status || 'event');
                            return (
                                <li key={`${event}-${idx}`}>
                                    <strong>{eventLabel(event, lang)}</strong>
                                    {typeof job.ts === 'number' ? ` · ${when(job.ts)}` : ''}
                                    {job.error ? <span className="status-error"> · {serverMessage(String(job.error), lang)}</span> : null}
                                </li>
                            );
                        })}
                    </ul>
                </div>
            )}
        </section>
    );
}
