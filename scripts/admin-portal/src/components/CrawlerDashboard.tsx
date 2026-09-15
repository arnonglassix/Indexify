import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { PageHeader } from './PageHeader';
import { ProductResultsTable } from './ProductResultsTable';
import { PageResultsTable } from './PageResultsTable';
import { CrawlStatus } from './CrawlStatus';
import { latestProgress, pagesDoneFromLog, progressUnit, readableLog, type CrawlProgress } from '../crawlProgress';

interface CrawlerDashboardProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    onOpenVendorSources: () => void;
    onOpenSmartAi?: () => void;
}

function text(v: unknown): string {
    return String(v ?? '').trim();
}

// The page and product lists are the heavy part of this screen. While a crawl runs
// they change all the time; otherwise only when someone acts on them, so between
// crawls they are refreshed this often instead of on every status poll.
const IDLE_LISTS_MS = 30_000;

/** The bar that is moving now: percentage of pages done out of done plus queued. */
function CrawlProgressBar({ progress, running, he }: { progress: CrawlProgress; running: boolean; he: boolean }) {
    const unit = progressUnit(progress, he);
    return (
        <div className="crawl-progress" data-testid="crawl-progress">
            <div className="crawl-progress-head">
                <strong><bdi>{progress.label}</bdi></strong>
                <strong><bdi>{progress.percent}%</bdi></strong>
            </div>
            <div
                className="crawl-progress-track"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={progress.percent}
                aria-label={progress.label}
            >
                <div className="crawl-progress-fill" style={{ width: `${progress.percent}%` }} />
            </div>
            <div className="meta" style={{ marginTop: 0 }}>
                <bdi>{progress.done} / {progress.total}</bdi> {unit}
                {' · '}{he ? 'זמן' : 'elapsed'} <bdi>{progress.elapsed}</bdi>
                {running && progress.remaining ? <>{' · '}{he ? 'נותר כ-' : 'about '}<bdi>{progress.remaining}</bdi>{he ? '' : ' left'}</> : null}
                {progress.rate ? <>{' · '}<bdi>{progress.rate}</bdi></> : null}
                {running ? <>{' · '}{he ? 'הסך מתעדכן לפי הקישורים שנמצאו' : 'total updates as links are found'}</> : null}
            </div>
        </div>
    );
}

function toLocalDate(epoch?: number): string {
    if (!epoch) return '-';
    try {
        return new Date(epoch * 1000).toLocaleString();
    } catch {
        return '-';
    }
}

export function CrawlerDashboard({ company, keys, onToast, onOpenVendorSources, onOpenSmartAi }: CrawlerDashboardProps) {
    const [vendors, setVendors] = useState<string[]>([]);
    const [selectedVendors, setSelectedVendors] = useState<string[]>([]);
    const [selectionTouched, setSelectionTouched] = useState(false);
    // Read through a ref so picking a vendor does not change loadVendors' identity.
    // It is a dependency of refreshAll, whose effect would otherwise re-run and
    // refire every crawler request on each selection change.
    const selectionTouchedRef = useRef(selectionTouched);
    selectionTouchedRef.current = selectionTouched;
    const [running, setRunning] = useState(false);
    const [pauseRequested, setPauseRequested] = useState(false);
    const [pid, setPid] = useState<number | undefined>(undefined);
    const [startedAt, setStartedAt] = useState<number | undefined>(undefined);
    const [exitCode, setExitCode] = useState<number | null | undefined>(undefined);
    const [logText, setLogText] = useState('');
    const [products, setProducts] = useState<api.CrawlerProductLiveRow[]>([]);
    const [pages, setPages] = useState<api.CrawledPageRow[]>([]);
    // Only a company that actually has a content source asks for pages. Polling for
    // them on a catalog-only company would be a wasted request every 2.5s.
    const hasContentSourceRef = useRef(false);
    // Which kinds this company actually has, so the screen shows the results that
    // belong to the work being done rather than an empty table of the other kind.
    const [sourceKinds, setSourceKinds] = useState({ catalog: false, content: false });
    const [totalPages, setTotalPages] = useState(0);
    const [totalProducts, setTotalProducts] = useState(0);
    const [mode, setMode] = useState<'crawl' | 'crawl-sync'>('crawl');
    const [maxPages, setMaxPages] = useState(1200);
    const [maxDepth, setMaxDepth] = useState(4);
    const [forcePlaywright, setForcePlaywright] = useState(false);
    const [syncToGlassix, setSyncToGlassix] = useState(false);
    const [busy, setBusy] = useState(false);
    const [query, setQuery] = useState('');
    const [productVendor, setProductVendor] = useState('all');

    const companyId = company.company_id;

    const loadVendors = useCallback(async () => {
        const data = await api.loadCrawlerVendors(keys, companyId);
        const nextVendors = (data.vendors || []).map((item) => text(item.name)).filter(Boolean);
        const definitions = data.vendors || [];
        const kinds = {
            catalog: definitions.some((item) => (item.kind || 'catalog') === 'catalog'),
            content: definitions.some((item) => item.kind === 'content'),
        };
        hasContentSourceRef.current = kinds.content;
        setSourceKinds(kinds);
        setVendors(nextVendors);
        setSelectedVendors((prev) => {
            if (!selectionTouchedRef.current) return nextVendors;
            const selectedMap = new Set(prev.map((item) => item.toLowerCase()));
            return nextVendors.filter((item) => selectedMap.has(item.toLowerCase()));
        });
    }, [keys, companyId]);

    useEffect(() => {
        setSelectionTouched(false);
        setSelectedVendors([]);
        setProductVendor('all');
        listsLoadedAt.current = 0;
    }, [companyId]);

    const listsLoadedAt = useRef(0);
    const runningRef = useRef(false);

    /** `reload === true` fetches the lists now; the polling hook passes an AbortSignal. */
    const refreshRuntime = useCallback(async (reload?: boolean | AbortSignal) => {
        const loadLists = reload === true || runningRef.current || Date.now() - listsLoadedAt.current > IDLE_LISTS_MS;
        const [state, logs, live, livePages] = await Promise.all([
            api.loadCrawlerRunState(keys, companyId),
            api.loadCrawlerLogs(keys, companyId, 220),
            loadLists ? api.loadCrawlerProducts(keys, companyId, api.ALL_PAGES) : null,
            // Every page, without its text: a manual crawl easily passes a few hundred
            // pages, and the text is fetched only for the page that is opened.
            loadLists && hasContentSourceRef.current
                ? api.loadCrawlerPages(keys, companyId, api.ALL_PAGES, { includeText: false }).catch(() => null)
                : null,
        ]);
        runningRef.current = Boolean(state.running);
        setRunning(Boolean(state.running));
        setPauseRequested(Boolean(state.pause_requested));
        setPid(state.pid);
        setStartedAt(state.started_at_epoch);
        setExitCode(state.exit_code);
        setLogText(text(logs.text));
        if (live) {
            listsLoadedAt.current = Date.now();
            setProducts(Array.isArray(live.products) ? live.products : []);
            setPages(livePages && Array.isArray(livePages.pages) ? livePages.pages : []);
            setTotalPages(Number(livePages?.total_pages || 0));
            setTotalProducts(Number(live.total_products || 0));
        }
    }, [keys, companyId]);

    const refreshAll = useCallback(async (toast = false) => {
        setBusy(true);
        try {
            await Promise.all([loadVendors(), refreshRuntime()]);
            if (toast) onToast(`Crawler refreshed for ${company.name}`, 'success');
        } catch (err) {
            onToast(`Crawler refresh failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    }, [company.name, loadVendors, onToast, refreshRuntime]);

    useEffect(() => {
        refreshAll(false);
    }, [refreshAll]);

    useVisiblePolling(refreshRuntime, running ? 2500 : 5000, false);

    const runPayload = useMemo(() => ({
        mode,
        out: './out_catalogs',
        vendors: selectedVendors.join(','),
        sync_to_glassix: syncToGlassix,
        max_pages: maxPages,
        max_depth: maxDepth,
        dashboard: true,
        ignore_robots: true,
        force_playwright: forcePlaywright,
        no_js_fallback: false,
        save_html_snapshots: false,
        company_id: companyId,
    }), [mode, selectedVendors, syncToGlassix, maxPages, maxDepth, forcePlaywright, companyId]);

    const startRun = async () => {
        setBusy(true);
        try {
            await api.startCrawlerRun(keys, companyId, runPayload);
            onToast(`Crawler started for ${company.name}`, 'success');
            await refreshRuntime();
        } catch (err) {
            onToast(`Start failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    };

    const pauseOrResume = async () => {
        setBusy(true);
        try {
            if (pauseRequested) {
                await api.resumeCrawlerRun(keys, companyId);
                onToast('Crawler resumed', 'success');
            } else {
                await api.pauseCrawlerRun(keys, companyId);
                onToast('Crawler paused', 'success');
            }
            await refreshRuntime();
        } catch (err) {
            onToast(`Pause/Resume failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    };

    const stopRun = async () => {
        setBusy(true);
        try {
            await api.stopCrawlerRun(keys, companyId, false);
            onToast('Crawler stop requested', 'info');
            await refreshRuntime();
        } catch (err) {
            onToast(`Stop failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    };

    // The operator's removals and edits: saved for good, then search is refreshed.
    const curate = async (request: api.CurationRequest) => {
        try {
            const result = await api.curateItem(keys, companyId, request);
            const done = {
                remove: lang === 'he' ? 'הוסר מהחיפוש' : 'Removed from search',
                restore: lang === 'he' ? 'שוחזר לחיפוש' : 'Restored to search',
                edit: lang === 'he' ? 'העריכה נשמרה' : 'Edit saved',
                revert: lang === 'he' ? 'העריכה בוטלה' : 'Edit reverted',
            }[request.action];
            if (result.deferred) onToast(`${done}. ${result.message || ''}`, 'info');
            else if (result.published === false) onToast(`${done}, ${lang === 'he' ? 'אך עדכון החיפוש נכשל' : 'but updating search failed'}: ${result.ingest?.error || ''}`, 'error');
            else onToast(done, 'success');
            await refreshRuntime(true);
        } catch (err) {
            onToast(err instanceof Error ? err.message : String(err), 'error');
            throw err;
        }
    };

    const curatePage = (row: api.CrawledPageRow, action: api.CurationAction, fields?: { title: string; markdown: string }) =>
        curate({ kind: 'page', key: row.data.url, action, fields, label: row.data.title, vendor: row.vendor });

    const curateProduct = (row: { vendor: string; data: Record<string, unknown> }, action: api.CurationAction, fields?: Record<string, string>) =>
        curate({ kind: 'product', key: api.productKey(row.data), action, fields, label: String(row.data.product_name || ''), vendor: row.vendor });

    const filteredProducts = useMemo(() => {
        const q = query.trim().toLowerCase();
        return products.filter((item) => {
            const vendor = text(item.vendor);
            if (productVendor !== 'all' && vendor !== productVendor) return false;
            if (!q) return true;
            const data = item.data || {};
            const merged = `${vendor} ${JSON.stringify(data)}`.toLowerCase();
            return merged.includes(q);
        });
    }, [products, query, productVendor]);

    const selectedVendorMap = useMemo(() => {
        return new Set(selectedVendors.map((item) => item.toLowerCase()));
    }, [selectedVendors]);

    const selectOnlyVendor = (vendorName: string) => {
        setSelectionTouched(true);
        setSelectedVendors([vendorName]);
        setProductVendor(vendorName);
    };

    const toggleVendor = (vendorName: string) => {
        setSelectionTouched(true);
        setSelectedVendors((prev) => {
            const key = vendorName.toLowerCase();
            const map = new Set(prev.map((item) => item.toLowerCase()));
            if (map.has(key)) map.delete(key);
            else map.add(key);
            return vendors.filter((item) => map.has(item.toLowerCase()));
        });
    };

    const selectAllVendors = () => {
        setSelectionTouched(true);
        setSelectedVendors(vendors);
    };

    const clearVendorSelection = () => {
        setSelectionTouched(true);
        setSelectedVendors([]);
    };

    const { t, lang, dir } = useI18n();
    const he = lang === 'he';
    const pagesDone = useMemo(() => pagesDoneFromLog(logText), [logText]);
    const shownLog = useMemo(() => readableLog(logText, he), [logText, he]);
    const progress = useMemo(() => latestProgress(logText), [logText]);
    const finished = !running && !!startedAt && exitCode === 0;
    // What the company's crawl sources are called: indexes collect products, knowledge
    // sources collect pages, and a company may keep either or both.
    const sourcesWord = sourceKinds.content && !sourceKinds.catalog
        ? (he ? 'מקורות ידע' : 'content sources')
        : sourceKinds.content && sourceKinds.catalog
            ? (he ? 'אינדקסים ומקורות ידע' : 'indexes and content sources')
            : (he ? 'אינדקסים' : 'indexes');
    const failedRun = !running && exitCode != null && exitCode !== 0;
    const savedSummary = [
        sourceKinds.content || totalPages > 0 ? `${totalPages} ${he ? 'דפים נשמרו' : 'pages saved'}` : '',
        sourceKinds.catalog || totalProducts > 0 ? `${totalProducts} ${he ? 'מוצרים' : 'products'}` : '',
    ].filter(Boolean).join(' · ');
    const runStatus = running
        ? `${he ? 'סוחב' : 'Crawling'}${pagesDone != null ? ` · ${pagesDone} ${he ? 'דפים עד כה' : 'pages so far'}` : ''}`
        : finished
            ? `${he ? 'הסתיים' : 'Finished'}${savedSummary ? ` · ${savedSummary}` : ''}`
            : failedRun
                ? `${he ? 'נכשל' : 'Failed'} (${he ? 'קוד' : 'exit'} ${exitCode})`
                : (he ? 'לא פעיל' : 'Idle');

    return (

        <div style={{ direction: dir }}>
            <PageHeader
                kicker={company.name}
                title={lang === 'he' ? 'סחיבה חיה' : 'Live crawl'}
                subtitle={lang === 'he'
                    ? 'הרצה, יומן, וטבלת מוצרים עם תמונות מוקטנות וכל שדות הקטלוג.'
                    : 'Run control, logs, and a product table with thumbnails and full catalog fields.'}
                actions={
                    <div className="inline" style={{ gap: 8 }}>
                        {onOpenSmartAi && (
                            <button className="btn" onClick={onOpenSmartAi}>
                                {lang === 'he' ? 'כיול AI' : 'AI calibrate'}
                            </button>
                        )}
                        <button className="btn ghost" onClick={() => refreshAll(true)} disabled={busy}>
                            {t.btnRefresh}
                        </button>
                    </div>
                }
            />

            <CrawlStatus companyId={companyId} keys={keys} />

            <div className="dashboard-toolbar">
                <div className="inline" style={{ gap: '8px' }}>
                    <span className="chip">{lang === 'he' ? 'חברה' : 'Company'}: {companyId}</span>
                    <span className="chip">{lang === 'he' ? `${sourcesWord} שנבחרו` : 'Selected'}: {selectedVendors.length}</span>
                    <span className="chip">{lang === 'he' ? 'מוצרים' : 'Products'}: {totalProducts}</span>
                    <span className={`chip ${running || finished ? 'ok' : ''}`} role="status" data-testid="crawl-run-status">{runStatus}</span>
                </div>
            </div>

            <div className="crawler-grid">
                <div className="card">
                    <div className="label">{lang === 'he' ? 'בקרת הרצה' : 'Run Control'}</div>
                    <div className="form-grid">
                        <div>
                            <div className="label">{lang === 'he' ? 'מצב סחיבה' : 'Mode'}</div>
                            <select className="select" value={mode} onChange={(e) => setMode(e.target.value as 'crawl' | 'crawl-sync')}>
                                <option value="crawl">crawl</option>
                                <option value="crawl-sync">crawl-sync</option>
                            </select>
                        </div>
                        <div>
                            <div className="label">{lang === 'he' ? 'מקסימום עמודים' : 'Max Pages'}</div>
                            <input className="input" type="number" min={1} max={5000} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value || 1200))} />
                        </div>
                        <div>
                            <div className="label">{lang === 'he' ? 'עומק מקסימלי' : 'Max Depth'}</div>
                            <input className="input" type="number" min={1} max={20} value={maxDepth} onChange={(e) => setMaxDepth(Number(e.target.value || 4))} />
                        </div>
                        <div className="inline" style={{ marginTop: 20 }}>
                            <input id="crawler-force-pw" className="check" type="checkbox" checked={forcePlaywright} onChange={(e) => setForcePlaywright(e.target.checked)} />
                            <label htmlFor="crawler-force-pw">{lang === 'he' ? 'דפדפן מלא (Playwright)' : 'Force Playwright'}</label>
                        </div>
                        <div className="inline" style={{ marginTop: 20 }}>
                            <input id="crawler-sync-glassix" className="check" type="checkbox" checked={syncToGlassix} onChange={(e) => setSyncToGlassix(e.target.checked)} />
                            <label htmlFor="crawler-sync-glassix">{lang === 'he' ? 'דחיפת KB ל-Glassix (אופציונלי, לא MCP)' : 'Optional Glassix KB push (not MCP)'}</label>
                        </div>
                    </div>
                    <div className="inline" style={{ marginTop: 12, gap: '8px' }}>
                        <button className="btn" onClick={startRun} disabled={busy || running || selectedVendors.length === 0}>
                            {busy ? '...' : (lang === 'he' ? 'הפעל זחלן' : 'Start')}
                        </button>
                        <button className="btn ghost" onClick={pauseOrResume} disabled={busy || !running}>
                            {pauseRequested ? (lang === 'he' ? 'המשך' : 'Resume') : (lang === 'he' ? 'השהה' : 'Pause')}
                        </button>
                        <button className="btn danger" onClick={stopRun} disabled={busy || !running}>
                            {lang === 'he' ? 'עצור' : 'Stop'}
                        </button>
                    </div>
                    <div className="meta">
                        PID: {pid ?? '-'} | {lang === 'he' ? 'התחיל:' : 'Started:'} {toLocalDate(startedAt)} | {lang === 'he' ? 'קוד סיום:' : 'Exit:'} {exitCode ?? '-'}
                    </div>
                </div>

                <div className="card">
                    <div className="label">{lang === 'he' ? 'ספקים עבור ריצה זו' : 'Brands For This Run'}</div>
                    <div className="inline" style={{ marginBottom: 10, gap: '6px' }}>
                        <button className="btn ghost btn-xs" onClick={selectAllVendors} disabled={busy || vendors.length === 0}>
                            {lang === 'he' ? 'בחר הכל' : 'Select all'}
                        </button>
                        <button className="btn ghost btn-xs" onClick={clearVendorSelection} disabled={busy || vendors.length === 0}>
                            {lang === 'he' ? 'נקה' : 'Clear'}
                        </button>
                        <button
                            className="btn ghost btn-xs"
                            onClick={() => {
                                onOpenVendorSources();
                                onToast('Edit start URLs in Vendor Sources', 'info');
                            }}
                        >
                            {lang === 'he' ? `ערוך ${sourcesWord}` : `Edit ${sourcesWord}`}
                        </button>
                        <span className="meta" style={{ marginTop: 0 }}>
                            {lang === 'he' ? `נבחרו ${selectedVendors.length} מתוך ${vendors.length}` : `Selected ${selectedVendors.length} / ${vendors.length}`}
                        </span>
                    </div>
                    <div className="crawler-vendors-list">
                        {vendors.length === 0 ? (
                            <span className="meta">{lang === 'he' ? 'אין ספקים מוגדרים עבור חברה זו' : 'No vendors for this company'}</span>
                        ) : vendors.map((name) => (
                            <label className={`crawler-vendor-item ${selectedVendorMap.has(name.toLowerCase()) ? 'active' : ''}`} key={name}>
                                <input
                                    className="check"
                                    type="checkbox"
                                    checked={selectedVendorMap.has(name.toLowerCase())}
                                    onChange={() => toggleVendor(name)}
                                />
                                <span style={{ fontWeight: selectedVendorMap.has(name.toLowerCase()) ? 700 : 400 }}>{name}</span>
                                <button
                                    type="button"
                                    className="btn ghost btn-xs"
                                    style={{ marginLeft: 'auto', padding: '1px 6px', fontSize: 10 }}
                                    onClick={(e) => {
                                        e.preventDefault();
                                        e.stopPropagation();
                                        selectOnlyVendor(name);
                                    }}
                                >
                                    {lang === 'he' ? 'רק זה' : 'Only'}
                                </button>
                            </label>
                        ))}
                    </div>
                </div>
            </div>

            <div className="card section">
                <div className="label">{lang === 'he' ? 'יומן ריצה (Run Logs)' : 'Run Logs'}</div>
                {progress ? <CrawlProgressBar progress={progress} running={running} he={he} /> : null}
                <pre className="crawler-logs">{shownLog || (lang === 'he' ? 'אין יומני ריצה כרגע.' : 'No logs yet.')}</pre>
            </div>

            {(sourceKinds.content || pages.length > 0) && (
                <div className="card section">
                    <div className="label">{lang === 'he' ? 'עמודים שנסחבו' : 'Captured pages'}</div>
                    <div className="meta">{lang === 'he'
                        ? `${pages.length} עמודים · ${pages.reduce((sum, row) => sum + (row.data.word_count || 0), 0).toLocaleString()} מילים${totalPages > pages.length ? ` · מתוך ${totalPages}` : ''}`
                        : `${pages.length} pages · ${pages.reduce((sum, row) => sum + (row.data.word_count || 0), 0).toLocaleString()} words${totalPages > pages.length ? ` of ${totalPages}` : ''}`}</div>
                    <PageResultsTable
                        rows={pages}
                        loadText={(row) => api.loadCrawlerPageText(keys, companyId, row.data.url, row.vendor)}
                        onCurate={curatePage}
                        emptyLabel={lang === 'he' ? 'אין עמודים עדיין. הפעילו סחיבה על מקור ידע.' : 'No pages yet. Run a crawl on a content source.'}
                    />
                </div>
            )}

            {(sourceKinds.catalog || products.length > 0 || !sourceKinds.content) && (
            <div className="card section">
                <div className="label">{lang === 'he' ? 'מוצרים שחולצו' : 'Extracted products'}</div>
                <div className="inline" style={{ marginBottom: 10 }}>
                    <select className="select" style={{ maxWidth: 220 }} value={productVendor} onChange={(e) => setProductVendor(e.target.value)}>
                        <option value="all">{lang === 'he' ? 'כל האינדקסים' : 'All indexes'}</option>
                        {vendors.map((name) => <option key={name} value={name}>{name}</option>)}
                    </select>
                    <input className="input" style={{ maxWidth: 360 }} value={query} onChange={(e) => setQuery(e.target.value)} placeholder={lang === 'he' ? 'סינון לפי שם, מק״ט, תיאור...' : 'Filter by name, SKU, description...'} />
                </div>
                <div className="meta">{lang === 'he' ? `מוצגים ${filteredProducts.length} מתוך ${products.length}` : `Showing ${filteredProducts.length} / ${products.length}`}</div>
                <ProductResultsTable
                    rows={filteredProducts.map((item) => ({ vendor: item.vendor, data: item.data || {} }))}
                    onCurate={curateProduct}
                    emptyLabel={lang === 'he' ? 'אין מוצרים עדיין. הפעילו סחיבה או בחרו אינדקס.' : 'No products yet. Start a crawl or pick an index.'}
                />
            </div>
            )}
        </div>
    );
}
