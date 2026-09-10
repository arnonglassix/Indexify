import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ApiKeys, Company, CompanyIndex } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';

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
}

function asLines(value: string): string[] {
    return String(value || '')
        .split(/\r?\n|,/g)
        .map((item) => item.trim())
        .filter(Boolean);
}

function toEditor(v: CompanyIndex | null, kind: 'catalog' | 'content' = 'catalog'): EditorState {
    return {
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
    const [jsonInput, setJsonInput] = useState('');
    const [ingesting, setIngesting] = useState(false);
    const [triggering, setTriggering] = useState(false);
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
            if (toast) onToast(lang === 'he' ? `נטענו ${rows.length} אינדקסים` : `Loaded ${rows.length} indexes`, 'success');
        } catch (err) {
            setLoadError(err instanceof Error ? err.message : String(err));
            onToast(`Failed loading indexes: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setLoading(false);
        }
    }, [keys, onToast, companyId, lang]);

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
            const saved = await api.saveVendorDefinitions(keys, next as api.VendorDefinition[], companyId);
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
            onToast(lang === 'he' ? 'חובה לתת שם לאינדקס' : 'Index name is required', 'error');
            return;
        }
        const row: CompanyIndex = {
            ...(selectedIndex >= 0 ? indexes[selectedIndex] : {}),
            name: editor.name.trim(),
            start_urls: asLines(editor.startUrls),
            allowed_hosts: asLines(editor.allowedHosts),
            use_playwright: editor.usePlaywright,
            max_pages: editor.maxPages,
            max_depth: editor.maxDepth,
            enabled: editor.enabled,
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
        if (await persist(next, lang === 'he' ? 'האינדקס נשמר' : 'Index saved')) {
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
        if (await persist(next, lang === 'he' ? 'האינדקס נמחק' : 'Index removed')) {
            setSelectedIndex(next.length ? 0 : -1);
        }
    };

    const toggleEnabled = async (index: number, enabled: boolean) => {
        const next = indexes.map((item, i) => (i === index ? { ...item, enabled } : item));
        await persist(next);
    };

    // Per-row AI (re-)calibration: probe the index's start URL, generate a fresh
    // recipe, and save it to this index — without opening the editor.
    const recalibrateIndex = async (idx: number) => {
        const item = indexes[idx];
        const url = ((item.start_urls || [])[0] || '').trim();
        if (!url) {
            onToast(lang === 'he' ? 'לאינדקס אין כתובת התחלה לכיול' : 'Index has no start URL to calibrate', 'error');
            return;
        }
        setRecalibrating(idx);
        try {
            const res = await api.preCrawlProbeSite(keys, { url, vendor_name: item.name, domain_type: company.domain_type, company_id: companyId });
            await api.applySiteRecipe(keys, { vendor_name: item.name, target_url: url, recipe: res.recipe, company_id: companyId });
            onToast(lang === 'he' ? `האינדקס "${item.name}" כויל מחדש ונשמר` : `Index "${item.name}" re-calibrated`, 'success');
            await loadIndexes(false);
        } catch (err) {
            onToast(`${lang === 'he' ? 'כיול נכשל' : 'Calibration failed'}: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setRecalibrating(null);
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

    const runProbe = async () => {
        const url = wizardUrl.trim();
        if (!url) {
            onToast(lang === 'he' ? 'הדבק כתובת אתר' : 'Paste a catalog URL', 'error');
            return;
        }
        const name = (wizardName || slugFromUrl(url)).trim();
        setProbing(true);
        try {
            const res = await api.preCrawlProbeSite(keys, {
                url,
                vendor_name: name,
                domain_type: company.domain_type,
                company_id: companyId,
            });
            const recipe = res.recipe;
            await api.applySiteRecipe(keys, {
                vendor_name: name,
                target_url: url,
                recipe,
                company_id: companyId,
            });
            onToast(lang === 'he' ? `האינדקס "${name}" כויל ונשמר` : `Index "${name}" calibrated and saved`, 'success');
            setWizardName(name);
            await loadIndexes(false);
        } catch (err) {
            onToast(`Probe failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setProbing(false);
        }
    };

    const crawlNow = async () => {
        setTriggering(true);
        try {
            const res = await api.triggerCompanyCrawl(keys, companyId);
            onToast(res.message, 'success');
            onOpenLiveCrawl();
        } catch (err) {
            onToast(`Trigger failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setTriggering(false);
        }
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
            <div className="section-title">{t.indexesTitle}</div>
            <p style={{ color: 'var(--muted)', marginBottom: 16 }}>{t.indexesSub}</p>
            {loadError && <div className="status-error" role="alert">{loadError} <button className="btn ghost btn-xs" onClick={() => { void loadIndexes(); }}>{lang === 'he' ? 'נסה שוב' : 'Retry'}</button></div>}

            <div className="card">
                <div className="label">{t.addIndexWizard}</div>
                <div className="form-grid">
                    <div>
                        <div className="label">{t.pasteUrlLabel}</div>
                        <input className="input" value={wizardUrl} onChange={(e) => setWizardUrl(e.target.value)} placeholder="https://" style={{ direction: 'ltr' }} />
                    </div>
                    <div>
                        <div className="label">{lang === 'he' ? 'שם האינדקס' : 'Index name'}</div>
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
                        <button className="btn" onClick={runProbe} disabled={probing}>{probing ? '...' : (lang === 'he' ? 'כייל ושמור' : 'Calibrate & save')}</button>
                    </div>
                </div>
            </div>

            <div className="form-grid indexes-grid">
                <div className="card">
                    <div className="inline" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
                        <div className="label">{lang === 'he' ? 'אינדקסי החברה' : 'Company indexes'}</div>
                        <input className="input" style={{ maxWidth: 220 }} placeholder={lang === 'he' ? 'סינון...' : 'Filter...'} value={filter} onChange={(e) => setFilter(e.target.value)} />
                    </div>
                    <div style={{ overflowX: 'auto', maxHeight: 520 }}>
                        <table>
                            <thead>
                                <tr>
                                    <th>{lang === 'he' ? 'שם' : 'Name'}</th>
                                    <th>{t.indexesEnabled}</th>
                                    <th>{lang === 'he' ? 'כתובות' : 'URLs'}</th>
                                    <th>{lang === 'he' ? 'סטטוס' : 'Status'}</th>
                                    <th>{lang === 'he' ? 'כיול' : 'Calibrate'}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {filtered.length === 0 ? (
                                    <tr><td colSpan={5} style={{ textAlign: 'center', color: 'var(--muted)' }}>{lang === 'he' ? 'אין אינדקסים עדיין' : 'No indexes yet'}</td></tr>
                                ) : filtered.map(({ item, index }) => (
                                    <tr key={`${item.name}-${index}`} className="clickable-row" onClick={() => setSelectedIndex(index)} style={{ background: selectedIndex === index ? 'var(--accent-pastel)' : undefined }}>
                                        <td>{item.name}</td>
                                        <td>
                                            <input
                                                type="checkbox"
                                                checked={item.enabled !== false}
                                                onChange={(e) => { e.stopPropagation(); toggleEnabled(index, e.target.checked); }}
                                                onClick={(e) => e.stopPropagation()}
                                            />
                                        </td>
                                        <td>{(item.start_urls || []).length}</td>
                                        <td>{item.last_run_status || 'idle'}</td>
                                        <td>
                                            <button
                                                className="btn ghost btn-xs"
                                                style={{ whiteSpace: 'nowrap' }}
                                                disabled={recalibrating !== null}
                                                title={lang === 'he' ? 'כיול AI מחדש של האינדקס לפי כתובת ההתחלה' : 'Re-run AI calibration for this index'}
                                                onClick={(e) => { e.stopPropagation(); void recalibrateIndex(index); }}
                                            >{recalibrating === index ? '...' : (lang === 'he' ? 'כייל מחדש' : 'Re-calibrate')}</button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>

                <div className="card">
                    <div className="inline" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                        <div className="label">{lang === 'he' ? 'עריכת אינדקס' : 'Index editor'}</div>
                        <div className="inline" style={{ gap: 6 }}>
                            <button className="btn ghost btn-xs" onClick={addBlank}>{lang === 'he' ? '+ חדש' : '+ New'}</button>
                            <button className="btn danger btn-xs" onClick={removeSelected} disabled={selectedIndex < 0}>{t.btnDelete}</button>
                        </div>
                    </div>
                    <div className="section">
                        <div className="label">{lang === 'he' ? 'שם' : 'Name'}</div>
                        <input className="input" aria-label={lang === 'he' ? 'שם אינדקס לעריכה' : 'Index name to edit'} value={editor.name} onChange={(e) => setEditor({ ...editor, name: e.target.value })} />
                    </div>
                    <div className="section">
                        <div className="label">Start URLs</div>
                        <textarea className="input" aria-label="Start URLs" rows={4} value={editor.startUrls} onChange={(e) => setEditor({ ...editor, startUrls: e.target.value })} style={{ direction: 'ltr' }} />
                    </div>
                    <div className="section">
                        <div className="label">Hosts</div>
                        <textarea className="input" aria-label="Hosts" rows={3} value={editor.allowedHosts} onChange={(e) => setEditor({ ...editor, allowedHosts: e.target.value })} style={{ direction: 'ltr' }} />
                    </div>
                    <div className="inline" style={{ marginTop: 10 }}>
                        <input type="checkbox" checked={editor.enabled} onChange={(e) => setEditor({ ...editor, enabled: e.target.checked })} id="idx-enabled" />
                        <label htmlFor="idx-enabled">{t.indexesNightly}</label>
                    </div>
                    <div className="inline" style={{ marginTop: 10 }}>
                        <input type="checkbox" checked={editor.usePlaywright} onChange={(e) => setEditor({ ...editor, usePlaywright: e.target.checked })} id="idx-pw" />
                        <label htmlFor="idx-pw">Playwright</label>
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
                            <div className="meta">{editor.scope === 'site'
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
                    <div className="inline" style={{ marginTop: 14, gap: 8 }}>
                        <button className="btn" onClick={saveEditor} disabled={saving || loading}>{saving ? '...' : t.btnSave}</button>
                        <button className="btn ghost" onClick={crawlNow} disabled={triggering || saving || !indexes.some((item) => item.enabled !== false)}>{triggering ? '...' : t.indexesCrawlNow}</button>
                    </div>
                </div>
            </div>

            <div className="card">
                <div className="label">{t.optionDirectUploadTitle}</div>
                <p style={{ color: 'var(--muted)', fontSize: 13 }}>{t.optionDirectUploadDesc}</p>
                <textarea className="input" rows={4} value={jsonInput} onChange={(e) => setJsonInput(e.target.value)} placeholder={t.directUploadPlaceholder} style={{ direction: 'ltr', marginTop: 8 }} />
                <button className="btn" onClick={ingestJson} disabled={ingesting || !jsonInput.trim()} style={{ marginTop: 12 }}>{ingesting ? '...' : t.optionDirectUploadBtn}</button>
            </div>
        </div>
    );
}
