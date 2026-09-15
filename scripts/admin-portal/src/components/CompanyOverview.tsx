import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { useCallback, useState, useMemo } from 'react';
import type { ApiKeys, AutomationStatus, Company, CompanyIndex } from '../types';
import { Icon } from './icons';
import { useI18n } from '../i18n';
import { CompanyCrawlScheduler } from './CompanyCrawlScheduler';
import * as api from '../api';
import { phaseLabel, formatTime } from '../automation';
import { PublishHoldCard } from './PublishHoldCard';

interface CompanyOverviewProps {
    company: Company;
    role: string;
    keys?: ApiKeys;
    onToast?: (msg: string, type: 'info' | 'success' | 'error') => void;
    onOpenIndexes?: () => void;
    onOpenCrawl?: () => void;
}

function formatEpoch(epoch?: number | null, lang: string = 'he') {
    if (!epoch) return lang === 'he' ? 'טרם נקבע' : 'Not scheduled';
    return new Date(epoch * 1000).toLocaleString(lang === 'he' ? 'he-IL' : 'en-US', {
        hour12: false,
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
    });
}

// [key in the ingest's `changes`, Hebrew, English]
const CHANGE_LABELS: [string, string, string][] = [
    ['added', 'נוספו', 'Added'],
    ['updated', 'עודכנו', 'Updated'],
    ['removed', 'הוסרו', 'Removed'],
    ['unchanged', 'ללא שינוי', 'Unchanged'],
    ['repeated_sections_dropped', 'כפילויות שסוננו', 'Duplicates filtered'],
];

// Automation job events in words; an event not listed here is shown as it is.
const EVENT_LABELS: Record<string, [string, string]> = {
    queued: ['נכנס לתור', 'Queued'],
    crawling: ['סחיבה התחילה', 'Crawl started'],
    finished: ['הסחיבה הסתיימה', 'Crawl finished'],
    ingesting: ['טוען לחיפוש', 'Loading into search'],
    ready: ['נכנס לחיפוש', 'In search'],
    ingest_failed: ['הטעינה לחיפוש נכשלה', 'Loading into search failed'],
    quality_failed: ['איכות הקטלוג נמוכה מדי', 'Catalog quality too low'],
    blocked: ['נחסם', 'Blocked'],
    interrupted: ['נקטע', 'Interrupted'],
    healing: ['תיקון אוטומטי', 'Self-healing'],
    heal_recrawl: ['סחיבה חוזרת אחרי תיקון', 'Re-crawl after healing'],
    watchdog_kill: ['סחיבה תקועה נעצרה', 'Stuck crawl stopped'],
    watchdog_retry_scheduled: ['נקבע ניסיון חוזר', 'Retry scheduled'],
    calibration_notes_checked: ['הערות הכיול נבדקו', 'Calibration notes checked'],
    search_quality_checked: ['איכות החיפוש נבדקה', 'Search quality checked'],
    search_quality_dropped: ['איכות החיפוש ירדה', 'Search quality dropped'],
    publish_held: ['הפרסום עוכב לאישור', 'Held for approval'],
    publish_approved: ['הפרסום אושר', 'Publish approved'],
    publish_discarded: ['הסחיבה נדחתה', 'Crawl discarded'],
};

function indexChipLabel(item: string | CompanyIndex): string {
    if (typeof item === 'string') return item;
    // Catalog coverage counts real part numbers, which a content source has none of.
    // Showing it there would read as 0% coverage, i.e. as a fault.
    const name = item.kind === 'content'
        ? (item.page_count ? `${item.name} · ${item.page_count}` : item.name)
        : (item.catalog_coverage_pct != null ? `${item.name} ${Math.round(item.catalog_coverage_pct)}%` : item.name);
    return item.last_run_status ? `${name} · ${item.last_run_status}` : name;
}

export function CompanyOverview({ company, role, keys, onToast, onOpenIndexes, onOpenCrawl }: CompanyOverviewProps) {
    const { t, lang, dir } = useI18n();
    const [automation, setAutomation] = useState<AutomationStatus | null>(null);
    const [crawling, setCrawling] = useState(false);
    const [loadError, setLoadError] = useState('');
    const emptyKeys = useMemo<ApiKeys>(() => keys || { apiKey: '', companyEndpointKey: '', superAdminKey: '', companyAdminKey: '' }, [keys]);

    const refreshAutomation = useCallback(async (signal: AbortSignal) => {
        try {
            const data = await api.loadCompanyAutomation(emptyKeys, company.company_id);
            if (signal.aborted) return;
            setAutomation(data);
            setLoadError('');
        } catch (error) {
            if (signal.aborted) return;
            setLoadError(error instanceof Error ? error.message : String(error));
        }
    }, [company.company_id, emptyKeys]);
    useVisiblePolling(refreshAutomation, 20_000);

    const queuePos = automation?.queue.position;
    const health = automation?.indexes;
    const coveragePct = automation?.quality?.catalog_coverage_pct ?? 0;
    const mcpReadyAt = automation?.mcp_ready_at;
    const phase = automation?.phase || automation?.queue.running_phase;
    const collected = automation?.collected_products ?? automation?.quality?.products_total ?? 0;
    const searchable = automation?.searchable_products ?? 0;
    const catalogVersion = automation?.active_catalog_version;
    const statusError = loadError || automation?.error;
    const jobs = useMemo(() => [...(automation?.recent_jobs || [])]
        .sort((a, b) => Number(b.ts || 0) - Number(a.ts || 0)), [automation]);
    // The latest ingest that recorded what it did to the searchable data.
    const lastChange = useMemo(() => {
        const job = jobs.find((row) => row.event === 'ready' && row.changes && typeof row.changes === 'object');
        return job ? { at: typeof job.ts === 'number' ? job.ts : null, changes: job.changes as Record<string, number> } : null;
    }, [jobs]);

    async function handleCrawlNow() {
        setCrawling(true);
        try {
            const res = await api.triggerCompanyCrawl(emptyKeys, company.company_id);
            onToast?.(res.message, 'success');
            const data = await api.loadCompanyAutomation(emptyKeys, company.company_id);
            setAutomation(data);
        } catch (err: unknown) {
            const message = err instanceof Error ? err.message : (lang === 'he' ? 'הפעלת סחיבה נכשלה' : 'Crawl trigger failed');
            onToast?.(message, 'error');
        } finally {
            setCrawling(false);
        }
    }

    return (
        <div style={{ direction: dir, padding: '10px 0' }}>
            <div className="section-title">
                {lang === 'he' ? `מרכז אוטומציה: ${company.name}` : `Automation: ${company.name}`}
            </div>
            <p style={{ color: 'var(--muted)', marginBottom: 16 }}>
                {company.company_id} · {t.role}: {role}
            </p>
            <div className="inline" style={{ gap: 8, marginBottom: 16 }}>
                {onOpenIndexes ? (
                    <button className="btn" onClick={onOpenIndexes}>
                        {lang === 'he' ? 'פתח אינדקסים' : 'Open indexes'}
                    </button>
                ) : null}
                {onOpenCrawl ? (
                    <button className="btn ghost" onClick={onOpenCrawl}>
                        {lang === 'he' ? 'סחיבה חיה' : 'Live crawl'}
                    </button>
                ) : null}
                <button className="btn" onClick={handleCrawlNow} disabled={crawling}>
                    {crawling
                        ? (lang === 'he' ? 'מפעיל סחיבה...' : 'Triggering...')
                        : (lang === 'he' ? 'סחוב עכשיו' : 'Crawl now')}
                </button>
            </div>

            {statusError ? (
                <p role="alert" className="status-error">{String(statusError)}</p>
            ) : null}

            {automation?.publish_hold ? (
                <PublishHoldCard
                    hold={automation.publish_hold}
                    companyId={company.company_id}
                    keys={emptyKeys}
                    onToast={onToast}
                    onDone={async () => setAutomation(await api.loadCompanyAutomation(emptyKeys, company.company_id))}
                    onCrawlAgain={handleCrawlNow}
                />
            ) : null}

            <div className="kpi-train">
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="clock" size={16} />{lang === 'he' ? 'שלב עבודה' : 'Work phase'}</div>
                    <div style={{ fontWeight: 700 }}>
                        {phaseLabel(phase, lang)}
                    </div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="package" size={16} />{lang === 'he' ? 'מוצרים' : 'Products'}</div>
                    <div style={{ fontSize: 12, fontWeight: 700, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        <span>{lang === 'he' ? 'נאספו' : 'collected'}: <strong style={{ fontSize: 18 }}>{collected}</strong></span>
                        <span>{lang === 'he' ? 'לחיפוש' : 'searchable'}: <strong style={{ fontSize: 18 }}>{searchable}</strong></span>
                    </div>
                    {catalogVersion ? (
                        <div style={{ fontSize: 12, color: 'var(--muted)' }} dir="ltr">
                            {lang === 'he' ? 'גרסה פעילה' : 'active'} · {String(catalogVersion).slice(0, 8)}
                        </div>
                    ) : (
                        <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                            {lang === 'he' ? 'טרם פורסם קטלוג' : 'No catalog published yet'}
                        </div>
                    )}
                    <div className="meta">{lang === 'he' ? 'נאסף: ' : 'Collected: '}{formatTime(automation?.last_collected_at, lang)}</div>
                    <div className="meta">{lang === 'he' ? 'נטען לחיפוש: ' : 'Search indexed: '}{formatTime(automation?.last_ingest_at, lang)}</div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="chart" size={16} />{lang === 'he' ? 'כיסוי קטלוג' : 'Catalog coverage'}</div>
                    <div style={{ fontSize: 18, fontWeight: 800 }}>{Math.round(coveragePct)}%</div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="robot" size={16} />{lang === 'he' ? 'MCP מוכן' : 'MCP ready'}</div>
                    <div style={{ fontWeight: 700 }}>
                        {mcpReadyAt
                            ? formatEpoch(mcpReadyAt, lang)
                            : (lang === 'he' ? 'לא מוכן' : 'Not ready')}
                    </div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="clock" size={16} />{t.queuePosition}</div>
                    <div style={{ fontSize: 18, fontWeight: 800 }}>
                        {queuePos === 0 ? (lang === 'he' ? 'רץ עכשיו' : 'Running') : queuePos == null ? (lang === 'he' ? 'לא בתור' : 'Idle') : `#${queuePos}`}
                    </div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="calendar" size={16} />{t.nextRunLabel}</div>
                    <div style={{ fontWeight: 700 }}>{formatEpoch(automation?.schedule?.next_run_at, lang)}</div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="refresh" size={16} />{t.lastRunLabel}</div>
                    <div style={{ fontWeight: 700 }}>{automation?.schedule?.last_run_status || 'idle'}</div>
                    <div style={{ fontSize: 12, color: 'var(--muted)' }}>{formatEpoch(automation?.schedule?.last_run_at, lang)}</div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                    <div className="label kpi-label"><Icon name="check" size={16} />{t.indexesHealth}</div>
                    <div style={{ fontWeight: 700 }}>
                        {health ? `${health.enabled}/${health.total}` : (company.vendors || []).length} {lang === 'he' ? 'פעילים' : 'enabled'}
                    </div>
                    {health && health.failed > 0 && (
                        <div style={{ color: 'var(--bad)', fontSize: 12 }}>{health.failed} {lang === 'he' ? 'נכשלו' : 'failed'}</div>
                    )}
                </div>
            </div>

            <CompanyCrawlScheduler
                companyId={company.company_id}
                companyName={company.name}
                keys={emptyKeys}
                onToast={onToast || (() => undefined)}
            />

            <div className="card">
                <div className="label">{lang === 'he' ? 'אינדקסים' : 'Indexes'}</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                    {(health?.indexes || company.vendors || []).map((item) => {
                        const name = typeof item === 'string' ? item : item.name;
                        const enabled = typeof item === 'string' ? true : item.enabled !== false;
                        return (
                            <span key={name} className="chip" style={{ opacity: enabled ? 1 : 0.5 }}>
                                {indexChipLabel(item)}
                            </span>
                        );
                    })}
                </div>
                {onOpenIndexes ? (
                    <button className="btn ghost btn-xs" style={{ marginTop: 10 }} onClick={onOpenIndexes}>
                        {lang === 'he' ? 'ניהול אינדקסים' : 'Manage indexes'}
                    </button>
                ) : null}
            </div>

            {lastChange && (
                <div className="card" data-testid="last-update-changes">
                    <div className="label">{lang === 'he' ? 'מה השתנה בעדכון האחרון לחיפוש' : 'What the last search update changed'}</div>
                    {lastChange.at ? <div className="meta">{formatEpoch(lastChange.at, lang)}</div> : null}
                    <div className="chip-row" style={{ marginTop: 8 }}>
                        {CHANGE_LABELS.map(([key, he, en]) => (
                            <span key={key} className={`chip ${key !== 'unchanged' && Number(lastChange.changes[key] || 0) > 0 ? 'ok' : ''}`}>
                                {lang === 'he' ? he : en}: <bdi>{Number(lastChange.changes[key] || 0).toLocaleString()}</bdi>
                            </span>
                        ))}
                    </div>
                </div>
            )}

            {jobs.length > 0 && (
                <div className="card">
                    <div className="label">{lang === 'he' ? 'יומן אוטומציה' : 'Automation log'}</div>
                    <ul style={{ margin: '8px 0 0', paddingInlineStart: 18, color: 'var(--ink)', fontSize: 13 }}>
                        {jobs.slice(0, 8).map((job, idx) => {
                            const event = String(job.event || job.status || 'event');
                            const label = EVENT_LABELS[event];
                            const when = typeof job.ts === 'number' ? formatEpoch(job.ts, lang) : '';
                            return (
                                <li key={`${event}-${idx}`}>
                                    <strong>{label ? (lang === 'he' ? label[0] : label[1]) : event}</strong>
                                    {when ? ` · ${when}` : ''}
                                    {job.error ? <span className="status-error"> · {String(job.error)}</span> : null}
                                </li>
                            );
                        })}
                    </ul>
                </div>
            )}
        </div>
    );
}
