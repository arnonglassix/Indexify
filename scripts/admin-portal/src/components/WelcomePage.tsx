import { useState, useEffect, useMemo, useCallback, type ReactNode } from 'react';
import type { ApiKeys, Company, TabId } from '../types';
import * as portal from '../portalApi';
import { useI18n } from '../i18n';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { companyStatusLabel } from '../automation';
import { formatDateTime } from '../formatting';
import { PageHeader } from './PageHeader';

interface WelcomePageProps {
    companies: Company[];
    keys: ApiKeys;
    accessRequired: boolean;
    loadError: string;
    onRefresh: () => void;
    onOpenWorkspace: (id: string, tab?: TabId) => void;
    onNavigate: (tab: TabId) => void;
    /** Opens a company's settings (the company studio) rather than its workspace. */
    onEditCompany?: (id: string) => void;
    loading: boolean;
    /** Shown instead of the company list until the portal has access (see SignInPanel). */
    accessPanel?: ReactNode;
}

const STATUS_CHIP: Record<string, string> = { healthy: 'ok', attention: 'warn', unavailable: 'bad' };
// Tags shown on a card's single line; the rest are counted in a last tag.
const MAX_TAGS = 3;

/** Every company on one screen: how each is doing, and the way into its workspace. */
export function WelcomePage({ companies, keys, onRefresh, onOpenWorkspace, onNavigate, onEditCompany, loading, accessRequired, loadError, accessPanel }: WelcomePageProps) {
    const { t, lang } = useI18n();
    const he = lang === 'he';
    const [filter, setFilter] = useState('');
    const [attentionOnly, setAttentionOnly] = useState(false);
    const [report, setReport] = useState<portal.OperationReport | null>(null);

    useEffect(() => {
        onRefresh();
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    // How each company is doing. Without administrator access this is not available and the
    // cards simply show no status; the list itself does not depend on it.
    const refreshReport = useCallback(async (signal?: AbortSignal) => {
        if (accessRequired) return;
        try {
            const data = await portal.loadOperations(keys, undefined, signal);
            if (!signal?.aborted) setReport(data);
        } catch {
            if (!signal?.aborted) setReport(null);
        }
    }, [keys, accessRequired]);
    useVisiblePolling(refreshReport, 30_000);

    const status = useMemo(() => new Map((report?.items || []).map((row) => [row.company_id, row])), [report]);
    const needAttention = useMemo(() => (report?.items || []).filter((row) => row.status !== 'healthy').length, [report]);

    const filtered = useMemo(() => {
        const needle = filter.toLowerCase();
        return companies.filter((c) =>
            (!attentionOnly || (status.get(c.company_id) && status.get(c.company_id)?.status !== 'healthy'))
            && (!needle || `${c.company_id} ${c.name} ${(c.vendors || []).join('')}`.toLowerCase().includes(needle)));
    }, [companies, filter, attentionOnly, status]);

    return (
        <div className="home-page">
            <PageHeader
                title={t.welcomeTitle}
                subtitle={t.welcomeSub}
                actions={!accessRequired ? (
                    <button className="btn ghost" onClick={() => onNavigate('manageCompanies')}>{t.welcomeCreateFirstBtn}</button>
                ) : undefined}
            />

            {!accessRequired && (
                <>
                    <div className="ops-summary" role="status">
                        <span>{companies.length} {he ? 'חברות' : 'companies'}</span>
                        {report && <span>{needAttention} {he ? 'דורשות תשומת לב' : 'need attention'}</span>}
                        {report && <span>{report.database_available ? (he ? 'מסד החיפוש זמין' : 'Search database available') : (he ? 'מסד החיפוש אינו זמין' : 'Search database unavailable')}</span>}
                        {report && <span>{he ? 'עודכן:' : 'Updated:'} {formatDateTime(report.at, lang)}</span>}
                    </div>
                    <div className="home-tools">
                        <input
                            className="input"
                            aria-label={t.welcomeSearchPlaceholder}
                            placeholder={t.welcomeSearchPlaceholder}
                            value={filter}
                            onChange={(e) => setFilter(e.target.value)}
                        />
                        {report && (
                            <label className="inline">
                                <input className="check" type="checkbox" checked={attentionOnly} onChange={(e) => setAttentionOnly(e.target.checked)} />
                                {he ? 'רק חברות הדורשות טיפול' : 'Only companies needing attention'}
                            </label>
                        )}
                        <button className="btn" onClick={onRefresh} disabled={loading}>{loading ? '…' : t.btnRefresh}</button>
                    </div>
                </>
            )}

            {accessRequired ? (
                accessPanel
            ) : loadError ? (
                <div className="card" role="alert">
                    <h3>{he ? 'לא ניתן לטעון את החברות' : 'Unable to load companies'}</h3>
                    <p>{loadError}</p>
                </div>
            ) : loading && companies.length === 0 ? (
                <div className="empty-state" role="status">{he ? 'טוען חברות…' : 'Loading companies…'}</div>
            ) : filtered.length === 0 ? (
                <div className="card empty-state">
                    <h3>{companies.length === 0 ? t.welcomeNoCompanies : (he ? 'לא נמצאו תוצאות' : 'No results found')}</h3>
                    <p className="meta">
                        {companies.length === 0
                            ? t.welcomeNoCompaniesDesc
                            : (he ? 'אין חברות התואמות לסינון.' : 'No companies match these filters.')}
                    </p>
                    {companies.length === 0 && (
                        <button className="btn" onClick={() => onNavigate('manageCompanies')}>{t.welcomeCreateFirstBtn}</button>
                    )}
                </div>
            ) : (
                <div className="company-grid">
                    {filtered.map((c) => {
                        const row = status.get(c.company_id);
                        return (
                            <article key={c.company_id} className="card company-card">
                                <div className="company-card-head">
                                    <div>
                                        <h3>{c.name || c.company_id}</h3>
                                        <code>{c.company_id}</code>
                                    </div>
                                    <div className="company-card-state">
                                        {row && <span className={`chip ${STATUS_CHIP[row.status] || ''}`}>{companyStatusLabel(row.status, lang)}</span>}
                                        {c.active === false && <span className="chip">{t.inactive}</span>}
                                    </div>
                                </div>
                                <div className="chip-row one-line">
                                    {(c.vendors || []).length > 0
                                        ? <>
                                            {(c.vendors || []).slice(0, MAX_TAGS).map((v) => <span key={v} className="chip">{v}</span>)}
                                            {(c.vendors || []).length > MAX_TAGS && (
                                                <span className="chip" title={(c.vendors || []).slice(MAX_TAGS).join(', ')}>+{(c.vendors || []).length - MAX_TAGS}</span>
                                            )}
                                        </>
                                        : <span className="meta">{t.welcomeNoVendors}</span>}
                                </div>
                                {row && (
                                    <p className="meta company-card-facts">
                                        {row.searchable_products == null
                                            ? (he ? 'מוצרים בחיפוש: לא ניתן לאמת' : 'Searchable products: unverified')
                                            : `${he ? 'מוצרים בחיפוש' : 'Searchable products'}: ${row.searchable_products.toLocaleString()}`}
                                        {' · '}{he ? 'סחיבה אחרונה' : 'Last crawl'}: {formatDateTime(row.last_crawl_at, lang, { short: true })}
                                    </p>
                                )}
                                {row && row.alerts.length > 0 && (
                                    <ul className="company-card-alerts">
                                        {row.alerts.slice(0, 2).map((alert, index) => <li key={index}>{alert.message}</li>)}
                                        {row.alerts.length > 2 && <li>{he ? `ועוד ${row.alerts.length - 2}` : `and ${row.alerts.length - 2} more`}</li>}
                                    </ul>
                                )}
                                <div className="company-card-foot">
                                    {onEditCompany
                                        ? <button className="btn btn-xs ghost" onClick={() => onEditCompany(c.company_id)}>{he ? 'הגדרות' : 'Settings'}</button>
                                        : <span className="meta">API: {c.api_keys_count || 0}</span>}
                                    <button className="btn btn-xs" onClick={() => onOpenWorkspace(c.company_id)}>{t.welcomeOpenWorkspaceBtn}</button>
                                </div>
                            </article>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
