import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ApiKeys, Company, CompanyIndex } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { Icon } from './icons';

import { FileUploadDialog } from './FileUploadDialog';
import { CrawlTypeChoices } from './CrawlTypeChoices';
import { CrawlNowButton } from './CrawlNowButton';
import { PageHeader } from './PageHeader';
import { CRAWL_TYPES } from '../crawlContentTypes';
import { Dialog } from './Dialog';
import { SourceLoginFields } from './SourceLoginFields';
import { SourceAccessHeader } from './SourceAccessHeader';
import { SourceRunFeedback } from './SourceRunFeedback';
import { SourceBrowserControl } from './SourceBrowserControl';
import { isChromeKnowledgeSource } from '../chromeSource';

const sourceRunStatusHe: Record<string, string> = { credentials_required: 'נדרשים פרטי כניסה', idle: 'ממתין', triggered_running: 'בסחיבה', running: 'בסחיבה', queued: 'בתור', success: 'הושלם', completed: 'הושלם', cancelled: 'בוטל', failed: 'נכשל', error: 'שגיאה', paused: 'מושהה' };

interface CompanyIndexesProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    onOpenLiveCrawl: () => void;
    /** Catalog indexes and content sources are two screens over one stored record,
     *  so scheduling, runs, backups and history stay shared. */
    kind?: 'catalog' | 'content';
}

interface EditorState {
    authConfig: CompanyIndex['auth_config'];
    accessHeader: CompanyIndex['access_header'];
    name: string;
    scope: 'single' | 'list' | 'section' | 'site';
    minWords: number;
    excludePatterns: string;
    startUrls: string;
    allowedHosts: string;
    usePlaywright: boolean;
    maxPages: number;
    maxDepth: number;
    enabled: boolean;
    politeMode: boolean;
    requestDelaySec: number;
    maxRequestsPerMinute: number;
    respectRobots: boolean;
    contentTypes: string[];
}

// Where polite mode starts; matches POLITE_DEFAULTS in pipeline/crawler/politeness.py.
const POLITE_DEFAULTS = { requestDelaySec: 4, maxRequestsPerMinute: 10, respectRobots: true };

function asLines(value: string): string[] {
    return String(value || '')
        .split(/\r?\n|,/g)
        .map((item) => item.trim())
        .filter(Boolean);
}

function toEditor(v: CompanyIndex | null, kind: 'catalog' | 'content' = 'catalog'): EditorState {
    return {
        authConfig: v?.auth_config ? { ...v.auth_config, password: '' } : null,
        accessHeader: v?.access_header ? { ...v.access_header, value: '' } : null,
        name: String(v?.name || ''),
        scope: (v?.scope || 'section') as EditorState['scope'],
        minWords: Number(v?.min_words ?? 25),
        excludePatterns: Array.isArray(v?.exclude_url_patterns) ? v!.exclude_url_patterns.join('\n') : '',
        startUrls: Array.isArray(v?.start_urls) ? v!.start_urls.join('\n') : '',
        allowedHosts: Array.isArray(v?.allowed_hosts) ? v!.allowed_hosts.join('\n') : '',
        usePlaywright: Boolean(v?.use_playwright),
        maxPages: Number(v?.max_pages || (kind === 'content' ? 200 : 1200)),
        maxDepth: Number(v?.max_depth || 4),
        enabled: v?.enabled !== false,
        politeMode: Boolean(v?.polite_mode),
        requestDelaySec: Number(v?.request_delay_sec || 0),
        maxRequestsPerMinute: Number(v?.max_requests_per_minute || 0),
        respectRobots: Boolean(v?.respect_robots),
        contentTypes: v?.crawl_content_types || [...CRAWL_TYPES],
    };
}

function slugFromUrl(url: string): string {
    try {
        const host = new URL(url).hostname.replace(/^www\./, '');
        return host.split('.')[0] || 'catalog';
    } catch {
        return 'catalog';
    }
}

export function CompanyIndexes({ company, keys, onToast, onOpenLiveCrawl, kind = 'catalog' }: CompanyIndexesProps) {
    const isContent = kind === 'content';
    const { t, lang, dir } = useI18n();
    const companyId = company.company_id;
    const [indexes, setIndexes] = useState<CompanyIndex[]>([]);
    const [templates, setTemplates] = useState<CompanyIndex[]>([]);
    const [selectedIndex, setSelectedIndex] = useState(-1);
    const [editor, setEditor] = useState<EditorState>(toEditor(null, kind));
    const [saving, setSaving] = useState(false);
    const [loading, setLoading] = useState(false);
    const [filter, setFilter] = useState('');
    const [wizardUrl, setWizardUrl] = useState('');
    const [wizardName, setWizardName] = useState('');
    const [templateName, setTemplateName] = useState('');
    const [probing, setProbing] = useState(false);
    const [recalibrating, setRecalibrating] = useState<number | null>(null);
    // The calibration dialog: which index, and what the operator says the crawl missed.
    const [calibrateTarget, setCalibrateTarget] = useState<{ name: string; url: string } | null>(null);
    const [calibrationPreview, setCalibrationPreview] = useState<api.CalibrationPreview | null>(null);
    // The index whose files dialog is open.
    const [uploadTarget, setUploadTarget] = useState<string | null>(null);
    const [noteText, setNoteText] = useState('');
    const [jsonInput, setJsonInput] = useState('');
    const [ingesting, setIngesting] = useState(false);
    const [loadError, setLoadError] = useState('');

    const loadIndexes = useCallback(async (toast = false) => {
        setLoading(true);
        try {
            const data = await api.loadVendorDefinitions(keys, companyId);
            const rows = (data.vendors || []) as CompanyIndex[];
            setIndexes(rows);
            setLoadError('');
            setSelectedIndex((prev) => {
                if (prev >= 0 && prev < rows.length) return prev;
                return rows.length > 0 ? 0 : -1;
            });
            if (toast) onToast(lang === 'he' ? `נטענו ${rows.length} ${isContent ? 'מקורות ידע' : 'אינדקסים'}` : `Loaded ${rows.length} ${isContent ? 'content sources' : 'indexes'}`, 'success');
        } catch (err) {
            setLoadError(err instanceof Error ? err.message : String(err));
            onToast(`Failed loading indexes: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setLoading(false);
        }
    }, [keys, onToast, companyId, lang, isContent]);

    useEffect(() => {
        loadIndexes(false);
        api.loadIndexTemplates(keys, companyId).then((res) => setTemplates(res.templates || [])).catch(() => undefined);
    }, [loadIndexes, keys, companyId]);

    useEffect(() => {
        const current = selectedIndex >= 0 ? indexes[selectedIndex] : null;
        setEditor(toEditor(current || null, kind));
    }, [selectedIndex, indexes, kind]);

    const filtered = useMemo(() => {
        const q = filter.trim().toLowerCase();
        return indexes
            .map((item, index) => ({ item, index }))
            .filter(({ item }) => ((item.kind || 'catalog') === kind))
            .filter(({ item }) => !q || `${item.name} ${(item.start_urls || []).join(' ')}`.toLowerCase().includes(q));
    }, [indexes, filter, kind]);

    const persist = async (next: CompanyIndex[], toastMsg?: string) => {
        setSaving(true);
        try {
            // Browser connection mode is changed by its own source control.
            // Preserve it if the editor was opened before that control was used.
            const current = await api.loadVendorDefinitions(keys, companyId);
            const modes = new Map((current.vendors || []).map(item => [item.name, item.local_browser_enabled]));
            const records = next.map(item => modes.has(item.name) ? { ...item, local_browser_enabled: modes.get(item.name) } : item);
            const saved = await api.saveVendorDefinitions(keys, records as api.VendorDefinition[], companyId);
            setIndexes((saved.vendors || next) as CompanyIndex[]);
            if (toastMsg) onToast(toastMsg, 'success');
            return true;
        } catch (err) {
            onToast(`Failed saving indexes: ${err instanceof Error ? err.message : String(err)}`, 'error');
            return false;
        } finally {
            setSaving(false);
        }
    };

    const saveEditor = async () => {
        if (!editor.name.trim()) {
            onToast(lang === 'he' ? (isContent ? 'חובה לתת שם למקור הידע' : 'חובה לתת שם לאינדקס') : (isContent ? 'Content source name is required' : 'Index name is required'), 'error');
            return;
        }
        const auth = editor.authConfig && editor.authConfig.enabled !== false && editor.authConfig.auth_mode !== 'none' ? editor.authConfig : null;
        if (auth && (!auth.username?.trim() || (!auth.password && !auth.password_set))) {
            onToast(lang === 'he' ? 'יש להזין שם משתמש וסיסמה למקור שדורש התחברות' : 'Enter a username and password for this source', 'error');
            return;
        }
        const row: CompanyIndex = {
            ...(selectedIndex >= 0 ? indexes[selectedIndex] : {}),
            name: editor.name.trim(),
            auth_config: auth ? { ...auth, login_url: auth.login_url?.trim() || asLines(editor.startUrls)[0] } : null,
            access_header: editor.accessHeader ? { name: editor.accessHeader.name?.trim(), value: editor.accessHeader.value?.trim() || '' } : null,
            start_urls: asLines(editor.startUrls),
            allowed_hosts: asLines(editor.allowedHosts),
            use_playwright: editor.usePlaywright,
            max_pages: editor.maxPages,
            max_depth: editor.maxDepth,
            enabled: editor.enabled,
            polite_mode: editor.politeMode,
            request_delay_sec: editor.requestDelaySec,
            max_requests_per_minute: editor.maxRequestsPerMinute,
            respect_robots: editor.respectRobots,
            crawl_content_types: editor.contentTypes,
            kind,
            ...(kind === 'content' ? {
                scope: editor.scope,
                min_words: editor.minWords,
                exclude_url_patterns: asLines(editor.excludePatterns),
            } : {}),
        };
        const next = [...indexes];
        if (selectedIndex >= 0) next[selectedIndex] = row;
        else next.push(row);
        if (await persist(next, lang === 'he' ? (isContent ? 'מקור הידע נשמר' : 'האינדקס נשמר') : (isContent ? 'Content source saved' : 'Index saved'))) {
            setSelectedIndex(selectedIndex >= 0 ? selectedIndex : next.length - 1);
        }
    };

    const addBlank = () => {
        setSelectedIndex(-1);
        setEditor(toEditor({ name: '', start_urls: [], allowed_hosts: [], enabled: true }, kind));
    };

    const removeSelected = async () => {
        if (selectedIndex < 0) return;
        const next = indexes.filter((_, i) => i !== selectedIndex);
        if (await persist(next, lang === 'he' ? (isContent ? 'מקור הידע נמחק' : 'האינדקס נמחק') : (isContent ? 'Content source removed' : 'Index removed'))) {
            setSelectedIndex(next.length ? 0 : -1);
        }
    };

    const toggleEnabled = async (index: number, enabled: boolean) => {
        const next = indexes.map((item, i) => (i === index ? { ...item, enabled } : item));
        await persist(next);
    };

    // What a content calibration decided, so saving it is not a silent change of scope.
    const calibrationNote = (recipe: api.SiteRecipeData): string => {
        const plan = recipe.content_plan;
        if (!plan) {
            return (recipe.stealth_settings as Record<string, unknown> | undefined)?.polite_mode
                ? (lang === 'he' ? ' · האתר מוגן, הופעל מצב נימוס' : ' · protected site, polite mode on')
                : '';
        }
        const blocked = plan.exclude_url_patterns.join(', ');
        const verified = plan.verified_discovery;
        const evaluation = plan.strategy_evaluation;
        const measures = evaluation?.candidates.map(item => `${item.method === 'http' ? 'קריאה רגילה' : 'ממשק מאמרים'}: ${item.coverage === null ? 'כיסוי טרם אומת' : `${Math.round(item.coverage * 100)}% מהפריטים הידועים`} · ${item.items_per_minute === null ? 'ללא מדידת קצב' : `${item.items_per_minute} פריטים לדקה`}`).join(' | ') || '';
        const route = (verified
            ? (lang === 'he'
                ? ` · אומת API ציבורי: ${verified.readable_articles} דפי טקסט מתוך ${verified.articles} מאמרים${verified.limited ? ' לפחות, הספירה חלקית' : ''}`
                : ` · public API verified: ${verified.readable_articles} text pages from ${verified.articles} articles${verified.limited ? ' at least, count incomplete' : ''}`)
            : '') + (evaluation ? ` · ${evaluation.reason} ${measures}` : '');
        return lang === 'he'
            ? ` · ${plan.sitemap_pages ? `${plan.sitemap_pages} דפים ב-sitemap` : 'אין sitemap'}${route} · ${plan.include_url_patterns.length ? `רק ${plan.include_url_patterns.join(', ')}` : 'כל האתר'}${blocked ? ` · נחסמו ${blocked}` : ''} · ${plan.use_playwright ? 'עם דפדפן' : 'בלי דפדפן'} · תקרה ${plan.max_pages}${plan.polite_mode ? ' · מצב נימוס (האתר מוגן)' : ''}`
            : ` · ${plan.sitemap_pages ? `${plan.sitemap_pages} sitemap pages` : 'no sitemap'}${route} · ${plan.include_url_patterns.length ? `only ${plan.include_url_patterns.join(', ')}` : 'whole site'}${blocked ? ` · excluded ${blocked}` : ''} · ${plan.use_playwright ? 'browser' : 'no browser'} · ceiling ${plan.max_pages}${plan.polite_mode ? ' · polite mode (protected site)' : ''}`;
    };

    // Per-row AI (re-)calibration: probe the index's start URL, generate a fresh
    // recipe, and save it to this index — without opening the editor.
    const recalibrateIndex = (idx: number) => {
        const item = indexes[idx];
        const url = ((item.start_urls || [])[0] || '').trim();
        if (!url) {
            onToast(lang === 'he' ? (isContent ? 'למקור הידע אין כתובת התחלה לכיול' : 'לאינדקס אין כתובת התחלה לכיול') : (isContent ? 'Content source has no start URL to calibrate' : 'Index has no start URL to calibrate'), 'error');
            return;
        }
        setRecalibrating(idx);
        setNoteText('');
        setCalibrationPreview(null);
        setCalibrateTarget({ name: item.name, url });
    };

    const noteStatusLabel = (status: string): string => {
        const he = lang === 'he';
        if (status === 'resolved') return he ? 'נפתרה' : 'Resolved';
        if (status === 'unresolved') return he ? 'לא נפתרה' : 'Not resolved';
        if (status === 'applied') return he ? 'הוחלה, תיבדק בסחיבה הבאה' : 'Applied, checked on the next crawl';
        return he ? 'פתוחה' : 'Open';
    };

    const previewStatusLabel = (preview: api.CalibrationPreview): string => {
        if (preview.status === 'captured') return lang === 'he' ? 'חולץ דף לדוגמה' : 'Sample page extracted';
        if (preview.reason === 'pages_disabled') return lang === 'he' ? 'איסוף דפי תוכן כבוי במקור הזה' : 'Page collection is disabled for this source';
        if (preview.status === 'blocked') return lang === 'he' ? 'האתר חסם את דף הניסיון' : 'The site blocked the sample page';
        if (preview.reason === 'below_text_threshold') return lang === 'he' ? 'לא נמצא בדף מספיק טקסט לסף שנקבע' : 'This page is below the text threshold';
        if (preview.reason === 'no_product_on_page') return lang === 'he' ? 'לא זוהה מוצר בדף הניסיון' : 'No product was identified on the sample page';
        return lang === 'he' ? 'לא ניתן לחלץ את דף הניסיון' : 'Could not extract the sample page';
    };

    const previewFieldLabel = (field: string): string => {
        const labels: Record<string, [string, string]> = {
            product_name: ['שם מוצר', 'Product name'], model: ['מודל', 'Model'],
            catalog_number: ['מספר קטלוגי', 'Catalog number'], sku: ['מק״ט', 'SKU'],
            brand: ['מותג', 'Brand'], price: ['מחיר', 'Price'],
            product_description: ['תיאור', 'Description'], source: ['מקור הטקסט', 'Text source'],
            media_count: ['פריטי מדיה בדף', 'Media items on page'],
        };
        return labels[field]?.[lang === 'he' ? 0 : 1] || field;
    };

    const closeCalibration = () => {
        if (probing) return;
        setCalibrateTarget(null);
        setRecalibrating(null);
        setCalibrationPreview(null);
    };

    // Calibrate from the site and, when given, from the operator's note; saved at once.
    const submitCalibration = async () => {
        if (!calibrateTarget) return;
        setProbing(true);
        setCalibrationPreview(null);
        try {
            const res = await api.calibrateIndex(keys, {
                vendor_name: calibrateTarget.name,
                url: calibrateTarget.url,
                kind,
                note: noteText.trim() || undefined,
                domain_type: company.domain_type,
                company_id: companyId,
            });
            const noteLine = res.note?.explanation ? ` · ${res.note.explanation}` : '';
            onToast((lang === 'he' ? `"${calibrateTarget.name}" כויל ונשמר` : `"${calibrateTarget.name}" calibrated and saved`) + calibrationNote(res.recipe) + noteLine, 'success');
            setCalibrationPreview(res.preview);
            await loadIndexes(false);
        } catch (err) {
            onToast(`${lang === 'he' ? 'כיול נכשל' : 'Calibration failed'}: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setProbing(false);
        }
    };

    const applyTemplate = (name: string) => {
        const tpl = templates.find((item) => item.name === name);
        if (!tpl) return;
        setEditor(toEditor({ ...tpl, enabled: true }, kind));
        setSelectedIndex(-1);
        setWizardName(tpl.name);
        if (tpl.start_urls?.[0]) setWizardUrl(tpl.start_urls[0]);
    };

    const runProbe = () => {
        const url = wizardUrl.trim();
        if (!url) {
            onToast(lang === 'he' ? 'הדבק כתובת אתר' : (isContent ? 'Paste the content source URL' : 'Paste a catalog URL'), 'error');
            return;
        }
        const name = (wizardName || slugFromUrl(url)).trim();
        setWizardName(name);
        setNoteText('');
        setCalibrateTarget({ name, url });
    };

    const ingestJson = async () => {
        setIngesting(true);
        try {
            const parsed = JSON.parse(jsonInput);
            const items = Array.isArray(parsed) ? parsed : [parsed];
            const res = await api.ingestCompanyCatalog(keys, companyId, items);
            onToast(res.message, 'success');
            setJsonInput('');
        } catch (err) {
            onToast(`Ingest failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setIngesting(false);
        }
    };

    return (
        <div style={{ direction: dir }}>
            <PageHeader
                kicker={company.name}
                title={isContent ? (lang === 'he' ? 'מקורות ידע לסחיבה' : 'Content sources to crawl') : t.indexesTitle}
                subtitle={isContent
                    ? (lang === 'he' ? 'מקורות הידע של החברה: אתרים, מרכזי עזרה ומסמכים. כל מקור ידע מבודד ללקוח זה בלבד.' : "The company's knowledge sources: sites, help centres and documents. Each is isolated to this client.")
                    : t.indexesSub}
            />
            {loadError && <div className="status-error" role="alert">{loadError} <button className="btn ghost btn-xs" onClick={() => { void loadIndexes(); }}>{lang === 'he' ? 'נסה שוב' : 'Retry'}</button></div>}
            {indexes.some((item) => (item.kind || 'catalog') === kind && item.auth_config?.enabled) ? <SourceRunFeedback key={companyId} keys={keys} companyId={companyId} /> : null}
            <SourceBrowserControl keys={keys} companyId={companyId} sources={indexes.filter(item => (item.kind || 'catalog') === kind).map(item => ({ name: item.name, url: item.auth_config?.login_url || item.start_urls?.[0] || '' }))} />

            {uploadTarget && (
                <FileUploadDialog
                    company={company}
                    keys={keys}
                    indexName={uploadTarget}
                    kind={kind}
                    onClose={() => setUploadTarget(null)}
                    onToast={onToast}
                />
            )}

            {calibrateTarget && (() => {
                const target = indexes.find((item) => item.name.toLowerCase() === calibrateTarget.name.toLowerCase());
                const previous = [...(target?.calibration_notes || [])].reverse().slice(0, 8);
                return (
                    <Dialog
                        title={lang === 'he' ? `כיול: ${calibrateTarget.name}` : `Calibrate: ${calibrateTarget.name}`}
                        onClose={closeCalibration} maxWidth={640} closeOnOutside={!probing} closeDisabled={probing}
                    >
                        <div className="meta" style={{ direction: 'ltr', marginBottom: 10 }}>{calibrateTarget.url}</div>
                        <label className="label" htmlFor="calibration-note">
                            {lang === 'he' ? 'מה לא נסחב כמו שצריך? (לא חובה)' : 'What did the crawl miss? (optional)'}
                        </label>
                        <textarea
                            id="calibration-note"
                            className="input"
                            rows={5}
                            maxLength={2000}
                            autoFocus
                            value={noteText}
                            onChange={(e) => setNoteText(e.target.value)}
                            placeholder={isContent
                                ? (lang === 'he' ? 'לדוגמה: שאלתי כמה עולה מנוי ולא קיבלתי תשובה. דפי הערוצים לא נסחבו.' : 'e.g. I asked what a subscription costs and got no answer. The channel pages are missing.')
                                : (lang === 'he' ? 'לדוגמה: חסרים מוצרים מ-/gloves. אין מק"ט בתוצאות.' : 'e.g. Products under /gloves are missing. Results have no SKU.')}
                        />
                        <p className="meta" style={{ marginTop: 6 }}>
                            {lang === 'he'
                                ? 'הכיול קורא את האתר, מנסה לחלץ דף אחד ומציג כאן את התוצאה. ההגדרות נשמרות; דף הניסיון אינו נשלח ל-Glassix. פרסום תוצאות סחיבה ל-Glassix נעשה רק כשהאפשרות מסומנת.'
                                : 'Calibration reads the site, extracts one sample page, and shows it here. Settings are saved; the sample is not sent to Glassix. Crawl results are published to Glassix only when that option is enabled.'}
                        </p>
                        {calibrationPreview && (
                            <div className="section" aria-live="polite" style={{ marginTop: 12 }}>
                                <div className="label">{lang === 'he' ? 'תוצאת סחיבה לדוגמה · דף אחד' : 'Sample crawl result · one page'}</div>
                                <div className={`chip ${calibrationPreview.status === 'captured' ? 'ok' : ''}`}>
                                    {previewStatusLabel(calibrationPreview)}
                                </div>
                                <div className="meta" dir="ltr" style={{ overflowWrap: 'anywhere', marginTop: 8 }}>{calibrationPreview.url}</div>
                                {calibrationPreview.title && <div className="product-name" style={{ marginTop: 8 }}>{calibrationPreview.title}</div>}
                                {calibrationPreview.kind === 'content' && calibrationPreview.status === 'captured' && (
                                    <div className="meta">{lang === 'he' ? `${calibrationPreview.word_count} מילים` : `${calibrationPreview.word_count} words`}</div>
                                )}
                                {Object.entries(calibrationPreview.fields).filter(([key]) => key !== 'product_description').map(([key, value]) => (
                                    <div key={key} className="meta" style={{ overflowWrap: 'anywhere' }}>
                                        <strong>{previewFieldLabel(key)}:</strong> {value}
                                    </div>
                                ))}
                                {calibrationPreview.excerpt && (
                                    <div dir="auto" style={{ marginTop: 10, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 240, overflowY: 'auto' }}>
                                        {calibrationPreview.excerpt}
                                    </div>
                                )}
                            </div>
                        )}
                        {previous.length > 0 && (
                            <div className="section">
                                <div className="label">{lang === 'he' ? 'הערות קודמות' : 'Previous notes'}</div>
                                <ul style={{ listStyle: 'none', padding: 0, margin: 0, maxHeight: 220, overflowY: 'auto' }}>
                                    {previous.map((note) => (
                                        <li key={note.id} style={{ padding: '8px 0', borderBottom: '1px solid var(--line)' }}>
                                            <span className={`chip ${note.status === 'resolved' ? 'ok' : ''}`}>{noteStatusLabel(note.status)}</span>{' '}
                                            <span>{note.text}</span>
                                            {note.explanation ? <div className="meta">{note.explanation}</div> : null}
                                            {note.result ? <div className="meta">{note.result}</div> : null}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                        <div className="inline" style={{ justifyContent: 'flex-end', gap: 8, marginTop: 12 }}>
                            <button className="btn ghost" onClick={closeCalibration} disabled={probing}>{lang === 'he' ? (calibrationPreview ? 'סגור' : 'ביטול') : (calibrationPreview ? 'Close' : 'Cancel')}</button>
                            <button className="btn" onClick={() => { void submitCalibration(); }} disabled={probing}>
                                {probing ? (lang === 'he' ? 'מכייל ובודק דף...' : 'Calibrating and testing a page...') : (lang === 'he' ? (calibrationPreview ? 'כייל שוב' : 'כייל ושמור') : (calibrationPreview ? 'Calibrate again' : 'Calibrate & save'))}
                            </button>
                        </div>
                    </Dialog>
                );
            })()}

            <div className="card">
                <div className="label">{isContent ? (lang === 'he' ? 'הוספת מקור ידע חכם' : 'Add a smart content source') : t.addIndexWizard}</div>
                <div className="form-grid">
                    <div>
                        <div className="label">{isContent ? (lang === 'he' ? 'כתובת אתר למקור הידע' : 'Content source website URL') : t.pasteUrlLabel}</div>
                        <input className="input" value={wizardUrl} onChange={(e) => setWizardUrl(e.target.value)} placeholder="https://" style={{ direction: 'ltr' }} />
                    </div>
                    <div>
                        <div className="label">{lang === 'he' ? (isContent ? 'שם מקור הידע' : 'שם האינדקס') : (isContent ? 'Content source name' : 'Index name')}</div>
                        <input className="input" value={wizardName} onChange={(e) => setWizardName(e.target.value)} placeholder="Brady" />
                    </div>
                    <div>
                        <div className="label">{t.templateLabel}</div>
                        <select className="input select" value={templateName} onChange={(e) => { setTemplateName(e.target.value); applyTemplate(e.target.value); }}>
                            <option value="">{lang === 'he' ? '— תבנית —' : '— template —'}</option>
                            {templates.map((tpl) => (
                                <option key={tpl.name} value={tpl.name}>{tpl.name}</option>
                            ))}
                        </select>
                    </div>
                    <div style={{ alignSelf: 'end' }}>
                        <button className="btn" onClick={runProbe} disabled={probing || !api.canAny('sources')}>{probing ? '...' : (lang === 'he' ? 'כייל ושמור' : 'Calibrate & save')}</button>
                    </div>
                </div>
            </div>

            <div className="form-grid indexes-grid">
                <div className="card" data-testid="source-list-card">
                    <div className="inline" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
                        <div className="label">{lang === 'he' ? (isContent ? 'מקורות הידע של החברה' : 'אינדקסי החברה') : (isContent ? 'Company content sources' : 'Company indexes')}</div>
                        <input className="input" style={{ maxWidth: 220 }} placeholder={lang === 'he' ? 'סינון...' : 'Filter...'} value={filter} onChange={(e) => setFilter(e.target.value)} />
                    </div>
                    <div className="index-table-wrap">
                        <table className="index-table">
                            <colgroup><col style={{ width: '22%' }} /><col style={{ width: '10%' }} /><col style={{ width: '14%' }} /><col style={{ width: '18%' }} /><col style={{ width: '18%' }} /><col style={{ width: '18%' }} /></colgroup>
                            <thead>
                                <tr>
                                    <th>{lang === 'he' ? 'שם' : 'Name'}</th>
                                    <th title={t.indexesEnabled}>{lang === 'he' ? 'פעיל' : 'Active'}</th>
                                    <th>{lang === 'he' ? 'כתובות' : 'URLs'}</th>
                                    <th>{lang === 'he' ? 'סטטוס' : 'Status'}</th>
                                    <th>{lang === 'he' ? 'כיול' : 'Calibrate'}</th>
                                    <th>{lang === 'he' ? 'קבצים' : 'Files'}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {filtered.length === 0 ? (
                                    <tr><td colSpan={6} style={{ textAlign: 'center', color: 'var(--muted)' }}>{lang === 'he' ? (isContent ? 'אין מקורות ידע עדיין' : 'אין אינדקסים עדיין') : (isContent ? 'No content sources yet' : 'No indexes yet')}</td></tr>
                                ) : filtered.map(({ item, index }) => (
                                    <tr key={`${item.name}-${index}`} className="clickable-row" onClick={() => setSelectedIndex(index)} style={{ background: selectedIndex === index ? 'var(--accent-pastel)' : undefined }}>
                                        <td>{item.name}</td>
                                        <td>
                                            <input
                                                type="checkbox"
                                                aria-label={`${t.indexesEnabled}: ${item.name}`}
                                                checked={item.enabled !== false}
                                                disabled={!api.can('sources', item.name)}
                                                onChange={(e) => { e.stopPropagation(); toggleEnabled(index, e.target.checked); }}
                                                onClick={(e) => e.stopPropagation()}
                                            />
                                        </td>
                                        <td>{(item.start_urls || []).length}</td>
                                        <td>{lang === 'he' ? (sourceRunStatusHe[item.last_run_status || 'idle'] || item.last_run_status?.replaceAll('_', ' ')) : (item.last_run_status || 'idle').replaceAll('_', ' ')}</td>
                                        <td>
                                            {api.can('sources', item.name) ? <button
                                                className="btn ghost btn-xs"
                                                disabled={recalibrating !== null}
                                                title={lang === 'he' ? 'כיול מחדש, עם הערה חופשית על מה שלא נסחב' : 'Re-calibrate, with a free-text note on what the crawl missed'}
                                                onClick={(e) => { e.stopPropagation(); recalibrateIndex(index); }}
                                            >{recalibrating === index ? '...' : (lang === 'he' ? 'כייל מחדש' : 'Re-calibrate')}</button> : null}
                                        </td>
                                        <td>
                                            {api.can('upload', item.name) && <button
                                                className="btn ghost btn-xs"
                                                title={isContent
                                                    ? (lang === 'he' ? 'הוספת PDF, Word, Excel או CSV למקור הידע' : 'Add PDF, Word, Excel or CSV files to this source')
                                                    : (lang === 'he' ? 'הוספת מוצרים מקובץ Excel או CSV' : 'Add products from an Excel or CSV file')}
                                                onClick={(e) => { e.stopPropagation(); setUploadTarget(item.name); }}
                                            >
                                                <Icon name="upload" size={13} />
                                                {lang === 'he' ? 'הוסף קבצים' : 'Add files'}
                                            </button>}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>

                <div className="card">
                    <div className="inline" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                        <div className="label">{lang === 'he' ? (isContent ? 'עריכת מקור ידע' : 'עריכת אינדקס') : (isContent ? 'Content source editor' : 'Index editor')}</div>
                        <div className="inline" style={{ gap: 6 }}>
                            <button className="btn ghost btn-xs" onClick={addBlank} disabled={!api.canAny('sources')}>{lang === 'he' ? '+ חדש' : '+ New'}</button>
                            <button className="btn danger btn-xs" onClick={removeSelected} disabled={selectedIndex < 0 || !api.can('sources', indexes[selectedIndex]?.name)}>{t.btnDelete}</button>
                        </div>
                    </div>
                    <div className="section">
                        <div className="label">{lang === 'he' ? 'שם' : 'Name'}</div>
                        <input className="input" aria-label={lang === 'he' ? (isContent ? 'שם מקור ידע לעריכה' : 'שם אינדקס לעריכה') : (isContent ? 'Content source name to edit' : 'Index name to edit')} value={editor.name} onChange={(e) => setEditor({ ...editor, name: e.target.value })} />
                    </div>
                    <div className="section">
                        <div className="label">{lang === 'he' ? 'כתובות התחלה' : 'Start URLs'}</div>
                        <textarea className="input" aria-label={lang === 'he' ? 'כתובות התחלה' : 'Start URLs'} rows={4} value={editor.startUrls} onChange={(e) => setEditor({ ...editor, startUrls: e.target.value })} style={{ direction: 'ltr' }} />
                    </div>
                    <div className="section">
                        <div className="label">{lang === 'he' ? 'אתרים מותרים' : 'Hosts'}</div>
                        <textarea className="input" aria-label={lang === 'he' ? 'אתרים מותרים' : 'Hosts'} rows={3} value={editor.allowedHosts} onChange={(e) => setEditor({ ...editor, allowedHosts: e.target.value })} style={{ direction: 'ltr' }} />
                    </div>
                    <SourceLoginFields value={editor.authConfig} onChange={authConfig => setEditor({ ...editor, authConfig })}
                        startUrl={asLines(editor.startUrls)[0] || ''} disabled={!api.can('sources', editor.name)} he={lang === 'he'} />
                    <SourceAccessHeader value={editor.accessHeader} onChange={accessHeader => setEditor({ ...editor, accessHeader })}
                        startUrl={asLines(editor.startUrls)[0] || ''} disabled={!api.can('sources', editor.name)} he={lang === 'he'} />
                    <fieldset className="access-fieldset section" disabled={!api.can('sources', editor.name)}>
                        <legend>{lang === 'he' ? 'מה לכלול בסחיבה' : 'What to include in the crawl'}</legend>
                        <CrawlTypeChoices value={editor.contentTypes} onChange={contentTypes => setEditor({ ...editor, contentTypes })} />
                        <p className="meta">{lang === 'he' ? 'נשמר עם הגדרות המקור וחל בסחיבות הבאות. פענוח חזותי דורש חיבור פעיל.' : 'Saved with this source for future crawls. Visual processing requires a working connection.'}</p>
                    </fieldset>
                    <div className="inline" style={{ marginTop: 10 }}>
                        <input type="checkbox" checked={editor.enabled} onChange={(e) => setEditor({ ...editor, enabled: e.target.checked })} id="idx-enabled" />
                        <label htmlFor="idx-enabled">{t.indexesNightly}</label>
                    </div>
                    <div className="inline" style={{ marginTop: 10 }}>
                        <input type="checkbox" checked={editor.usePlaywright} onChange={(e) => setEditor({ ...editor, usePlaywright: e.target.checked })} id="idx-pw" />
                        <label htmlFor="idx-pw">{lang === 'he' ? 'דפדפן מלא (Playwright)' : 'Full browser (Playwright)'}</label>
                    </div>
                    {isContent && <>
                        <div className="section">
                            <div className="label">{lang === 'he' ? 'היקף הסחיבה' : 'Crawl scope'}</div>
                            <select className="select" aria-label={lang === 'he' ? 'היקף הסחיבה' : 'Crawl scope'}
                                value={editor.scope}
                                onChange={(e) => setEditor({ ...editor, scope: e.target.value as EditorState['scope'] })}>
                                <option value="single">{lang === 'he' ? 'עמוד אחד בלבד' : 'A single page'}</option>
                                <option value="list">{lang === 'he' ? 'רק הכתובות שברשימה' : 'Only the listed addresses'}</option>
                                <option value="section">{lang === 'he' ? 'תת-אתר (מומלץ)' : 'Section of the site (recommended)'}</option>
                                <option value="site">{lang === 'he' ? 'אתר שלם' : 'The whole site'}</option>
                            </select>
                            <div className="meta">{isChromeKnowledgeSource(editor.startUrls.split('\n')[0].trim())
                                ? (lang === 'he' ? 'סחיבת Chrome מופעלת במסך סחיבה חיה וממשיכה עד סיום התור, ללא תקרת 200 פריטים. הגדרות ההיקף כאן שייכות לסורק השרת.' : 'Start Chrome collection from Live Crawl; it runs until the queue is exhausted without a 200-item cap. These scope settings apply to the server crawler.')
                                : editor.scope === 'site'
                                ? (lang === 'he'
                                    ? `סחיבת אתר שלם עוצרת אחרי ${editor.maxPages} עמודים. אתר גדול יכול להגיע לתקרה.`
                                    : `A whole-site crawl stops after ${editor.maxPages} pages. A large site can reach that ceiling.`)
                                : (lang === 'he'
                                    ? 'תת-אתר נשאר תחת הנתיב של כתובת הפתיחה.'
                                    : 'A section crawl stays under the start address path.')}</div>
                        </div>
                        <div className="section">
                            <div className="label">{lang === 'he' ? 'כתובות להחרגה (מכיל)' : 'Exclude addresses containing'}</div>
                            <textarea className="input" rows={2} value={editor.excludePatterns}
                                aria-label={lang === 'he' ? 'כתובות להחרגה' : 'Exclude addresses'}
                                onChange={(e) => setEditor({ ...editor, excludePatterns: e.target.value })}
                                style={{ direction: 'ltr' }} placeholder="/archive/" />
                        </div>
                        <div className="section">
                            <div className="label">{lang === 'he' ? 'מינימום מילים לעמוד' : 'Minimum words per page'}</div>
                            <input className="input" type="number" min={0} value={editor.minWords}
                                aria-label={lang === 'he' ? 'מינימום מילים לעמוד' : 'Minimum words per page'}
                                onChange={(e) => setEditor({ ...editor, minWords: Number(e.target.value) })} />
                            <div className="meta">{lang === 'he'
                                ? 'עמודים קצרים יותר נספרים אך לא נשמרים — לרוב דפי ניווט.'
                                : 'Shorter pages are counted but not stored; they are usually navigation.'}</div>
                        </div>
                    </>}
                    <div className="section">
                        <div className="inline" style={{ gap: 8 }}>
                            <input
                                type="checkbox"
                                id="idx-polite"
                                checked={editor.politeMode}
                                onChange={(e) => setEditor(e.target.checked
                                    ? {
                                        ...editor,
                                        politeMode: true,
                                        requestDelaySec: editor.requestDelaySec || POLITE_DEFAULTS.requestDelaySec,
                                        maxRequestsPerMinute: editor.maxRequestsPerMinute || POLITE_DEFAULTS.maxRequestsPerMinute,
                                        respectRobots: true,
                                    }
                                    : { ...editor, politeMode: false })}
                            />
                            <label htmlFor="idx-polite">{lang === 'he' ? 'מצב נימוס (לאתר מוגן, למשל Cloudflare)' : 'Polite mode (for protected sites, e.g. Cloudflare)'}</label>
                        </div>
                        {editor.politeMode && (
                            <div className="form-grid" style={{ marginTop: 8 }}>
                                <div>
                                    <div className="label">{lang === 'he' ? 'השהיה בין בקשות (שניות)' : 'Delay between requests (seconds)'}</div>
                                    <input className="input" type="number" min={0} max={120} step={0.5}
                                        aria-label={lang === 'he' ? 'השהיה בין בקשות' : 'Delay between requests'}
                                        value={editor.requestDelaySec}
                                        onChange={(e) => setEditor({ ...editor, requestDelaySec: Math.max(0, Math.min(120, Number(e.target.value) || 0)) })} />
                                </div>
                                <div>
                                    <div className="label">{lang === 'he' ? 'תקרת בקשות לדקה (0 = ללא)' : 'Requests per minute (0 = no ceiling)'}</div>
                                    <input className="input" type="number" min={0} max={600} step={1}
                                        aria-label={lang === 'he' ? 'תקרת בקשות לדקה' : 'Requests per minute'}
                                        value={editor.maxRequestsPerMinute}
                                        onChange={(e) => setEditor({ ...editor, maxRequestsPerMinute: Math.max(0, Math.min(600, Math.round(Number(e.target.value) || 0))) })} />
                                </div>
                                <div className="inline" style={{ gap: 8, alignSelf: 'end' }}>
                                    <input type="checkbox" id="idx-robots" checked={editor.respectRobots}
                                        onChange={(e) => setEditor({ ...editor, respectRobots: e.target.checked })} />
                                    <label htmlFor="idx-robots">{lang === 'he' ? 'לכבד את robots.txt' : 'Respect robots.txt'}</label>
                                </div>
                            </div>
                        )}
                        <div className="meta">{lang === 'he'
                            ? 'כשאתר מבקש להאט (429 או Cloudflare 1015) הסחיבה מאטה בכל מקרה, ואחרי חסימות חוזרות נעצרת ושומרת את מקומה בלי להחליף את הנתונים הקיימים.'
                            : 'When a site asks to slow down (429 or Cloudflare 1015) the crawl always backs off, and after repeated refusals it stops, keeps its place, and leaves the existing data in place.'}</div>
                    </div>
                    <div className="inline" style={{ marginTop: 14, gap: 8 }}>
                        <button className="btn" onClick={saveEditor} disabled={saving || loading || !(selectedIndex >= 0 ? api.can('sources', indexes[selectedIndex]?.name) : api.canAny('sources'))}>{saving ? '...' : t.btnSave}</button>
                        {kind !== 'content' && api.can('crawl') && <CrawlNowButton className="btn ghost" keys={keys} companyId={companyId} onToast={onToast} onStarted={onOpenLiveCrawl} disabled={saving || !indexes.some((item) => item.enabled !== false)} />}
                    </div>
                </div>
            </div>

            <div className="card">
                <div className="label">{t.optionDirectUploadTitle}</div>
                <p style={{ color: 'var(--muted)', fontSize: 13 }}>{t.optionDirectUploadDesc}</p>
                <textarea className="input" rows={4} value={jsonInput} onChange={(e) => setJsonInput(e.target.value)} placeholder={t.directUploadPlaceholder} style={{ direction: 'ltr', marginTop: 8 }} />
                <button className="btn" onClick={ingestJson} disabled={ingesting || !jsonInput.trim() || !api.can('publish')} style={{ marginTop: 12 }}>{ingesting ? '...' : t.optionDirectUploadBtn}</button>
            </div>
        </div>
    );
}
