import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ApiKeys } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';

interface VendorSourcesProps {
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    companyId?: string;
}

interface EditorState {
    name: string;
    startUrls: string;
    allowedHosts: string;
    usePlaywright: boolean;
    maxPages: number;
    maxDepth: number;
}

function asLines(value: string): string[] {
    return String(value || '')
        .split(/\r?\n|,/g)
        .map((item) => item.trim())
        .filter(Boolean);
}

function toEditor(v: api.VendorDefinition | null): EditorState {
    return {
        name: String(v?.name || ''),
        startUrls: Array.isArray(v?.start_urls) ? v!.start_urls.join('\n') : '',
        allowedHosts: Array.isArray(v?.allowed_hosts) ? v!.allowed_hosts.join('\n') : '',
        usePlaywright: Boolean(v?.use_playwright),
        maxPages: Number(v?.max_pages || 1200),
        maxDepth: Number(v?.max_depth || 4),
    };
}

export function VendorSources({ keys, onToast, companyId }: VendorSourcesProps) {
    const [vendors, setVendors] = useState<api.VendorDefinition[]>([]);
    const [, setConfigPath] = useState('');
    const [selectedIndex, setSelectedIndex] = useState<number>(-1);
    const [editor, setEditor] = useState<EditorState>(toEditor(null));
    const [editorDirty, setEditorDirty] = useState(false);
    const [saving, setSaving] = useState(false);
    const [loading, setLoading] = useState(false);
    const [filter, setFilter] = useState('');

    const loadVendors = useCallback(async (toast = false) => {
        setLoading(true);
        try {
            const data = await api.loadVendorDefinitions(keys, companyId);
            setVendors(Array.isArray(data.vendors) ? data.vendors : []);
            setConfigPath(String(data.config_path || ''));
            setSelectedIndex((prev) => {
                if (prev >= 0 && prev < (data.vendors || []).length) return prev;
                return (data.vendors || []).length > 0 ? 0 : -1;
            });
            if (toast) onToast(`Loaded ${data.count} vendors`, 'success');
        } catch (err) {
            onToast(`Failed loading vendors: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setLoading(false);
        }
    }, [keys, onToast, companyId]);

    useEffect(() => {
        loadVendors(false);
    }, [loadVendors]);

    useEffect(() => {
        const current = selectedIndex >= 0 ? vendors[selectedIndex] : null;
        setEditor(toEditor(current || null));
        setEditorDirty(false);
    }, [selectedIndex, vendors]);

    const filtered = useMemo(() => {
        const q = filter.trim().toLowerCase();
        if (!q) return vendors.map((item, index) => ({ item, index }));
        return vendors
            .map((item, index) => ({ item, index }))
            .filter(({ item }) => {
                const text = `${item.name} ${(item.start_urls || []).join(' ')} ${(item.allowed_hosts || []).join(' ')}`.toLowerCase();
                return text.includes(q);
            });
    }, [vendors, filter]);

    const upsertSelected = () => {
        const cleanName = editor.name.trim();
        if (!cleanName) {
            onToast('Vendor name is required', 'error');
            return;
        }
        const startUrls = asLines(editor.startUrls);
        if (!startUrls.length) {
            onToast('At least one start URL is required', 'error');
            return;
        }
        const payload: api.VendorDefinition = {
            name: cleanName,
            start_urls: startUrls,
            allowed_hosts: asLines(editor.allowedHosts),
            use_playwright: Boolean(editor.usePlaywright),
            max_pages: Math.max(1, Number(editor.maxPages || 1200)),
            max_depth: Math.max(1, Number(editor.maxDepth || 4)),
        };
        setVendors((prev) => {
            const out = [...prev];
            if (selectedIndex >= 0 && selectedIndex < out.length) {
                out[selectedIndex] = payload;
                return out;
            }
            out.push(payload);
            setSelectedIndex(out.length - 1);
            return out;
        });
        setEditorDirty(false);
        onToast('Vendor updated locally. Click Save All.', 'info');
    };

    const addNew = () => {
        setSelectedIndex(-1);
        setEditor({
            name: '',
            startUrls: '',
            allowedHosts: '',
            usePlaywright: false,
            maxPages: 1200,
            maxDepth: 4,
        });
        setEditorDirty(false);
    };

    const removeSelected = () => {
        if (selectedIndex < 0 || selectedIndex >= vendors.length) return;
        const removed = vendors[selectedIndex];
        setVendors((prev) => prev.filter((_, idx) => idx !== selectedIndex));
        setSelectedIndex((prev) => {
            if (prev <= 0) return -1;
            return prev - 1;
        });
        setEditor(toEditor(null));
        setEditorDirty(false);
        onToast(`Removed ${removed.name}. Click Save All to persist.`, 'info');
    };

    const editVendor = (index: number) => {
        if (index < 0 || index >= vendors.length) return;
        setSelectedIndex(index);
        setEditor(toEditor(vendors[index]));
        setEditorDirty(false);
    };

    const saveAll = async () => {
        if (editorDirty) {
            onToast('You have unsaved editor changes. Click Apply To List first.', 'info');
            return;
        }

        setSaving(true);
        try {
            const payload = vendors.map((item) => ({
                name: String(item.name || '').trim(),
                start_urls: Array.isArray(item.start_urls) ? item.start_urls.map((v) => String(v || '').trim()).filter(Boolean) : [],
                allowed_hosts: Array.isArray(item.allowed_hosts) ? item.allowed_hosts.map((v) => String(v || '').trim()).filter(Boolean) : [],
                use_playwright: Boolean(item.use_playwright),
                max_pages: Math.max(1, Number(item.max_pages || 1200)),
                max_depth: Math.max(1, Number(item.max_depth || 4)),
            }));
            const result = await api.saveVendorDefinitions(keys, payload, companyId);
            setVendors(result.vendors || []);
            setConfigPath(String(result.config_path || ''));
            setEditorDirty(false);
            onToast(`Saved ${result.count} vendors`, 'success');
        } catch (err) {
            onToast(`Save failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
        } finally {
            setSaving(false);
        }
    };

    const { t, lang, dir } = useI18n();

    return (
        <div style={{ direction: dir }}>
            <div className="section-title">🧭 {lang === 'he' ? 'מקורות ספקים וזחלנים' : 'Vendor Sources'}</div>

            <div className="card">
                <div className="inline" style={{ justifyContent: 'space-between', width: '100%', flexWrap: 'wrap', gap: '10px' }}>
                    <div className="meta">
                        {lang === 'he'
                            ? 'ניהול נקודות כניסה לסחיבה (start_urls) ודומיינים מורשים.'
                            : 'Manage brand crawl entry points (start_urls) used by Crawler Dashboard.'}
                        {companyId ? <div>{lang === 'he' ? 'חברה פעילה:' : 'Scope:'} <code>{companyId}</code></div> : null}
                    </div>
                    <div className="inline" style={{ gap: '8px' }}>
                        <button className="btn ghost" onClick={() => loadVendors(true)} disabled={loading || saving}>
                            {t.btnRefresh}
                        </button>
                        <button className="btn" onClick={saveAll} disabled={saving || loading}>
                            {saving ? '...' : t.btnSave}
                        </button>
                    </div>
                </div>
            </div>

            <div className="form-grid section" style={{ gridTemplateColumns: '1.2fr 1fr' }}>
                <div className="card">
                    <div className="inline" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
                        <div className="label">{lang === 'he' ? 'רשימת ספקים' : 'Vendors'}</div>
                        <input
                            className="input"
                            style={{ maxWidth: 220 }}
                            placeholder={lang === 'he' ? 'סנן ספקים...' : 'Filter vendors...'}
                            value={filter}
                            onChange={(e) => setFilter(e.target.value)}
                        />
                    </div>
                    <div style={{ overflowX: 'auto', maxHeight: 520 }}>
                        <table>
                            <thead>
                                <tr>
                                    <th>{lang === 'he' ? 'שם ספק' : 'Name'}</th>
                                    <th>{lang === 'he' ? 'כתובות התחלה' : 'Start URLs'}</th>
                                    <th>{lang === 'he' ? 'דומיינים' : 'Hosts'}</th>
                                    <th>{lang === 'he' ? 'פעולות' : 'Actions'}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {filtered.length === 0 ? (
                                    <tr><td colSpan={4} style={{ textAlign: 'center', color: 'var(--muted)' }}>{lang === 'he' ? 'אין ספקים ברשימה' : 'No vendors'}</td></tr>
                                ) : filtered.map(({ item, index }) => (
                                    <tr
                                        key={`${item.name}-${index}`}
                                        className="clickable-row"
                                        onClick={() => setSelectedIndex(index)}
                                        style={{ background: selectedIndex === index ? 'var(--accent-pastel)' : undefined }}
                                    >
                                        <td>{item.name}</td>
                                        <td>{(item.start_urls || []).length}</td>
                                        <td>{(item.allowed_hosts || []).length}</td>
                                        <td>
                                            <button
                                                className="btn ghost btn-xs"
                                                type="button"
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    editVendor(index);
                                                }}
                                            >
                                                {t.btnEdit}
                                            </button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>

                <div className="card">
                    <div className="inline" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                        <div className="label">{lang === 'he' ? 'עריכת ספק' : 'Editor'}</div>
                        <div className="inline" style={{ gap: '6px' }}>
                            <button className="btn ghost btn-xs" onClick={() => editVendor(selectedIndex)} disabled={selectedIndex < 0}>
                                {t.btnEdit}
                            </button>
                            <button className="btn ghost btn-xs" onClick={addNew}>
                                {lang === 'he' ? '+ חדש' : '+ New'}
                            </button>
                            <button className="btn danger btn-xs" onClick={removeSelected} disabled={selectedIndex < 0}>
                                {t.btnDelete}
                            </button>
                        </div>
                    </div>

                    <div className="section">
                        <div className="label">{lang === 'he' ? 'שם הספק / מותג' : 'Vendor Name'}</div>
                        <input
                            className="input"
                            value={editor.name}
                            onChange={(e) => {
                                setEditor((p) => ({ ...p, name: e.target.value }));
                                setEditorDirty(true);
                            }}
                        />
                    </div>

                    <div className="section">
                        <div className="label">{lang === 'he' ? 'כתובות התחלה לסחיבה (אחת בכל שורה)' : 'Start URLs (one per line)'}</div>
                        <textarea
                            className="input"
                            style={{ minHeight: 120, resize: 'vertical', direction: 'ltr' }}
                            value={editor.startUrls}
                            onChange={(e) => {
                                setEditor((p) => ({ ...p, startUrls: e.target.value }));
                                setEditorDirty(true);
                            }}
                        />
                    </div>

                    <div className="section">
                        <div className="label">{lang === 'he' ? 'דומיינים מורשים (אחד בכל שורה)' : 'Allowed Hosts (one per line)'}</div>
                        <textarea
                            className="input"
                            style={{ minHeight: 80, resize: 'vertical', direction: 'ltr' }}
                            value={editor.allowedHosts}
                            onChange={(e) => {
                                setEditor((p) => ({ ...p, allowedHosts: e.target.value }));
                                setEditorDirty(true);
                            }}
                        />
                    </div>

                    <div className="form-grid section">
                        <div>
                            <div className="label">{lang === 'he' ? 'מקסימום עמודים' : 'Max Pages'}</div>
                            <input
                                className="input"
                                type="number"
                                min={1}
                                value={editor.maxPages}
                                onChange={(e) => {
                                    setEditor((p) => ({ ...p, maxPages: Number(e.target.value || 1200) }));
                                    setEditorDirty(true);
                                }}
                            />
                        </div>
                        <div>
                            <div className="label">{lang === 'he' ? 'עומק מקסימלי' : 'Max Depth'}</div>
                            <input
                                className="input"
                                type="number"
                                min={1}
                                value={editor.maxDepth}
                                onChange={(e) => {
                                    setEditor((p) => ({ ...p, maxDepth: Number(e.target.value || 4) }));
                                    setEditorDirty(true);
                                }}
                            />
                        </div>
                    </div>

                    <div className="inline section">
                        <input
                            id="vendor-use-playwright"
                            className="check"
                            type="checkbox"
                            checked={editor.usePlaywright}
                            onChange={(e) => {
                                setEditor((p) => ({ ...p, usePlaywright: e.target.checked }));
                                setEditorDirty(true);
                            }}
                        />
                        <label htmlFor="vendor-use-playwright" style={{ fontWeight: 700, color: 'var(--ink)' }}>
                            {lang === 'he' ? 'הפעל דפדפן מלא (Playwright)' : 'Use Playwright'}
                        </label>
                    </div>

                    <div className="inline section">
                        <button className="btn ghost" onClick={upsertSelected}>
                            {lang === 'he' ? 'החל לרשימה' : 'Apply To List'}
                        </button>
                    </div>
                </div>
            </div>
        </div>
    );
}

