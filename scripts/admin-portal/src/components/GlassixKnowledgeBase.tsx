import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { useVisiblePolling } from '../hooks/useVisiblePolling';

interface GlassixKnowledgeBaseProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

interface FormState {
    enabled: boolean;
    workspace: string;
    api_key: string;
    api_secret: string;
    user_name: string;
    lang: string;
    include_pages: boolean;
    auto_push: boolean;
}

const LANGUAGES = ['he-IL', 'en-US'];

function formFrom(config: api.GlassixKbConfig): FormState {
    return {
        enabled: config.enabled, workspace: config.workspace, api_key: '', api_secret: '', user_name: config.user_name,
        lang: config.lang || 'en-US', include_pages: config.include_pages, auto_push: config.auto_push,
    };
}

/** The company's Glassix knowledge base connection: switched on with one checkbox, which
 *  opens the settings, a connection test, the category of each source, and pushes. */
export function GlassixKnowledgeBase({ company, keys, onToast }: GlassixKnowledgeBaseProps) {
    const { lang, dir } = useI18n();
    const he = lang === 'he';
    const companyId = company.company_id;
    const [view, setView] = useState<api.GlassixKbView | null>(null);
    const [form, setForm] = useState<FormState | null>(null);
    const [mapping, setMapping] = useState<Record<string, string>>({});
    const [sources, setSources] = useState<string[]>([]);
    const [categories, setCategories] = useState<string[]>([]);
    const [busy, setBusy] = useState<'' | 'save' | 'test' | 'push' | 'import'>('');
    const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
    const [loadError, setLoadError] = useState('');

    const apply = (data: api.GlassixKbView) => {
        setView(data);
        setForm(formFrom(data.config));
        setMapping(data.config.category_map || {});
    };

    useEffect(() => {
        let cancelled = false;
        api.loadGlassixKb(keys, companyId)
            .then((data) => { if (!cancelled) { apply(data); setLoadError(''); } })
            .catch((err) => { if (!cancelled) setLoadError(err instanceof Error ? err.message : String(err)); });
        api.loadVendorDefinitions(keys, companyId)
            .then((data) => { if (!cancelled) setSources(((data.vendors || []) as { name?: string }[]).map((row) => String(row.name || '')).filter(Boolean)); })
            .catch(() => undefined);
        return () => { cancelled = true; };
    }, [keys, companyId]);

    // While a push runs, its progress is refreshed; the settings being typed are left alone.
    const running = view?.status.state === 'running';
    const refreshStatus = useCallback(async (signal: AbortSignal) => {
        if (!running) return;
        try {
            const data = await api.loadGlassixKb(keys, companyId);
            if (!signal.aborted) setView((previous) => (previous ? { ...previous, status: data.status } : data));
        } catch {
            // The next poll tries again.
        }
    }, [keys, companyId, running]);
    useVisiblePolling(refreshStatus, 4000);

    const rows = useMemo(() => [...new Set([...sources, ...Object.keys(mapping)])], [sources, mapping]);

    if (!form || !view) {
        return (
            <div className="card glassix-kb" style={{ direction: dir }}>
                <strong>Glassix API Knowledge Base</strong>
                {loadError ? <p role="alert" className="status-error">{loadError}</p> : <p className="meta" role="status">{he ? 'טוען הגדרות…' : 'Loading settings…'}</p>}
            </div>
        );
    }

    const settings = (): api.GlassixKbSettings => ({
        enabled: form.enabled,
        workspace: form.workspace.trim(),
        user_name: form.user_name.trim(),
        lang: form.lang.trim(),
        include_pages: form.include_pages,
        auto_push: form.auto_push,
        category_map: Object.fromEntries(Object.entries(mapping).map(([key, value]) => [key, value.trim()]).filter(([, value]) => value)),
        ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}),
        ...(form.api_secret.trim() ? { api_secret: form.api_secret.trim() } : {}),
    });

    const act = async (kind: typeof busy, action: () => Promise<void>) => {
        setBusy(kind);
        try {
            await action();
        } catch (err) {
            onToast(err instanceof Error ? err.message : String(err), 'error');
        } finally {
            setBusy('');
        }
    };

    const save = () => act('save', async () => {
        apply(await api.saveGlassixKb(keys, companyId, settings()));
        onToast(he ? 'הגדרות Glassix נשמרו' : 'Glassix settings saved', 'success');
    });

    // Unticking a connection that is on turns it off at once; ticking only opens the form.
    const toggle = (enabled: boolean) => {
        setForm({ ...form, enabled });
        if (!enabled && view.config.enabled) {
            void act('save', async () => {
                apply(await api.saveGlassixKb(keys, companyId, { enabled: false }));
                onToast(he ? 'הדחיפה ל-Glassix כובתה' : 'Glassix push turned off', 'info');
            });
        }
    };

    const importEnv = () => act('import', async () => {
        apply(await api.saveGlassixKb(keys, companyId, { import_env: true, enabled: form.enabled }));
        onToast(he ? 'הועתקו פרטי Glassix מהגדרות השרת' : 'Copied the server Glassix settings', 'success');
    });

    const test = () => act('test', async () => {
        setTestResult(null);
        const result = await api.testGlassixKb(keys, companyId, settings());
        if (result.ok) {
            setCategories(result.categories || []);
            setTestResult({ ok: true, message: he ? `החיבור הצליח. נמצאו ${(result.categories || []).length} קטגוריות ב-Glassix.` : `Connected. ${(result.categories || []).length} categories found in Glassix.` });
        } else {
            setTestResult({ ok: false, message: result.error || (he ? 'החיבור נכשל' : 'Connection failed') });
        }
    });

    const push = () => act('push', async () => {
        const data = await api.pushGlassixKb(keys, companyId);
        setView((previous) => (previous ? { ...previous, status: data.status } : data));
        onToast(data.started
            ? (he ? 'הדחיפה ל-Glassix התחילה' : 'Glassix push started')
            : (he ? 'דחיפה כבר רצה; היא תרוץ שוב מיד אחריה' : 'A push is already running; it runs again right after'), 'info');
    });

    const status = view.status;
    const stateLabel: Record<api.GlassixKbStatus['state'], string> = he
        ? { idle: 'טרם נדחף', running: 'דוחף עכשיו…', done: 'הושלם', done_with_errors: 'הושלם עם שגיאות', failed: 'נכשל' }
        : { idle: 'Not pushed yet', running: 'Pushing…', done: 'Done', done_with_errors: 'Done with errors', failed: 'Failed' };
    const saved = view.config;
    const canPush = saved.enabled && saved.has_api_key && saved.has_api_secret && !!saved.workspace && !!saved.user_name;
    const secretHint = (stored: boolean) => (stored ? (he ? 'שמור בשרת. השאירו ריק כדי לא לשנות' : 'Saved on the server. Leave blank to keep it') : '');

    return (
        <div className="card glassix-kb" style={{ direction: dir }} data-testid="glassix-kb">
            <label className="inline glassix-kb-toggle">
                <input type="checkbox" checked={form.enabled} disabled={busy !== ''} onChange={(e) => toggle(e.target.checked)} />
                <strong>Glassix API Knowledge Base</strong>
            </label>
            <p className="meta">{he
                ? 'דחיפת הקטלוג ומקורות הידע של החברה למאגר הידע של Glassix, כ-Snippets שהבוט והנציגים משתמשים בהם.'
                : "Pushes the company's catalog and content into the Glassix knowledge base, as snippets the bot and agents use."}</p>
            {loadError && <p role="alert" className="status-error">{loadError}</p>}

            {form.enabled && (
                <>
                    {view.env_available && !saved.has_api_key && (
                        <div className="inline glassix-kb-env">
                            <span className="meta">{he ? 'בשרת כבר מוגדרים פרטי Glassix (בקובץ ‎.env).' : 'The server already has Glassix settings (in .env).'}</span>
                            <button className="btn ghost btn-xs" disabled={busy !== ''} onClick={() => void importEnv()}>
                                {busy === 'import' ? '...' : (he ? 'העתק מהגדרות השרת' : 'Copy from server settings')}
                            </button>
                        </div>
                    )}
                    <div className="glassix-kb-grid">
                        <label>
                            <span className="label">Workspace <code>GLASSIX_WORKSPACE</code></span>
                            <input className="input" dir="ltr" value={form.workspace} placeholder="yourworkspace" onChange={(e) => setForm({ ...form, workspace: e.target.value })} />
                            <span className="meta" dir="ltr">https://{form.workspace.trim() || '<workspace>'}.glassix.com</span>
                        </label>
                        <label>
                            <span className="label">API Key <code>GLASSIX_API_KEY</code></span>
                            <input className="input" dir="ltr" type="password" autoComplete="off" value={form.api_key} placeholder={secretHint(saved.has_api_key)} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
                        </label>
                        <label>
                            <span className="label">API Secret <code>GLASSIX_API_SECRET</code></span>
                            <input className="input" dir="ltr" type="password" autoComplete="off" value={form.api_secret} placeholder={secretHint(saved.has_api_secret)} onChange={(e) => setForm({ ...form, api_secret: e.target.value })} />
                        </label>
                        <label>
                            <span className="label">User name <code>GLASSIX_USER_NAME</code></span>
                            <input className="input" dir="ltr" autoComplete="off" value={form.user_name} placeholder="api.user@company.com" onChange={(e) => setForm({ ...form, user_name: e.target.value })} />
                        </label>
                        <label>
                            <span className="label">{he ? 'שפה' : 'Language'} <code>GLASSIX_LANG</code></span>
                            <select className="select" dir="ltr" value={form.lang} onChange={(e) => setForm({ ...form, lang: e.target.value })}>
                                {[...new Set([...LANGUAGES, form.lang])].map((code) => <option key={code} value={code}>{code}</option>)}
                            </select>
                        </label>
                    </div>

                    <div className="section">
                        <div className="label">{he ? 'קטגוריה ב-Glassix לכל מקור' : 'Glassix category per source'} <code>GLASSIX_CATEGORY_MAP</code></div>
                        <p className="meta">{he
                            ? 'בלי מיפוי, מקור נדחף לקטגוריה בשם שלו. הקטגוריה חייבת להיות קיימת ב-Glassix; "בדוק חיבור" טוען את הרשימה להשלמה.'
                            : 'Without a mapping a source goes to the category named like it. The category must exist in Glassix; "Test connection" loads the list for completion.'}</p>
                        {rows.length === 0 ? (
                            <p className="meta">{he ? 'אין עדיין מקורות או אינדקסים בחברה.' : 'The company has no sources or indexes yet.'}</p>
                        ) : (
                            <div className="table-wrap">
                                <table>
                                    <thead><tr><th>{he ? 'מקור / אינדקס' : 'Source / index'}</th><th>{he ? 'קטגוריה ב-Glassix' : 'Glassix category'}</th></tr></thead>
                                    <tbody>
                                        {rows.map((name) => (
                                            <tr key={name}>
                                                <td><bdi>{name}</bdi></td>
                                                <td>
                                                    <input className="input" list="glassix-kb-categories" aria-label={he ? `קטגוריה עבור ${name}` : `Category for ${name}`}
                                                        value={mapping[name] ?? ''} placeholder={name}
                                                        onChange={(e) => setMapping({ ...mapping, [name]: e.target.value })} />
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                        <datalist id="glassix-kb-categories">{categories.map((name) => <option key={name} value={name} />)}</datalist>
                    </div>

                    <label className="inline">
                        <input type="checkbox" checked={form.include_pages} onChange={(e) => setForm({ ...form, include_pages: e.target.checked })} />
                        {he ? 'לדחוף גם דפי מידע ו-PDF, לא רק מוצרים' : 'Push content pages and PDFs too, not only products'}
                    </label>
                    <label className="inline">
                        <input type="checkbox" checked={form.auto_push} onChange={(e) => setForm({ ...form, auto_push: e.target.checked })} />
                        {he ? 'לדחוף אוטומטית אחרי כל פרסום לחיפוש' : 'Push automatically after every publish'}
                    </label>

                    <div className="inline glassix-kb-actions">
                        <button className="btn" disabled={busy !== ''} onClick={() => void save()}>{busy === 'save' ? '...' : (he ? 'שמור' : 'Save')}</button>
                        <button className="btn ghost" disabled={busy !== ''} onClick={() => void test()}>{busy === 'test' ? '...' : (he ? 'בדוק חיבור' : 'Test connection')}</button>
                        <button className="btn ghost" disabled={busy !== '' || !canPush || running}
                            title={canPush ? '' : (he ? 'שמרו הגדרות מלאות כדי לדחוף' : 'Save complete settings to push')}
                            onClick={() => void push()}>{busy === 'push' || running ? '...' : (he ? 'דחוף עכשיו' : 'Push now')}</button>
                    </div>
                    {testResult && <p role="status" className={testResult.ok ? 'status-ok' : 'status-error'}>{testResult.message}</p>}
                </>
            )}

            {status.state !== 'idle' && (
                <div className="section glassix-kb-status" role="status">
                    <div className="label">{he ? 'דחיפה אחרונה' : 'Last push'}: {stateLabel[status.state]}
                        {status.finished_at ? ` · ${new Date(status.finished_at * 1000).toLocaleString(he ? 'he-IL' : 'en-US')}` : ''}</div>
                    <div className="chip-row">
                        {([['created', 'נוצרו', 'Created'], ['updated', 'עודכנו', 'Updated'], ['skipped', 'ללא שינוי', 'Unchanged'], ['failed', 'נכשלו', 'Failed'], ['products', 'מוצרים', 'Products'], ['pages', 'דפים', 'Pages']] as const).map(([key, heLabel, enLabel]) => (
                            <span key={key} className="chip">{he ? heLabel : enLabel}: <bdi>{Number(status[key] || 0).toLocaleString()}</bdi></span>
                        ))}
                    </div>
                    {status.missing_categories?.length ? (
                        <p className="status-error">{he ? 'קטגוריות שלא נמצאו ב-Glassix (צרו אותן או מפו אחרת): ' : 'Categories not found in Glassix (create them or map differently): '}{status.missing_categories.join(', ')}</p>
                    ) : null}
                    {status.error ? <p className="status-error">{status.error}</p> : null}
                    {status.errors?.length ? <ul className="meta">{status.errors.slice(0, 5).map((line, index) => <li key={index}>{line}</li>)}</ul> : null}
                </div>
            )}
        </div>
    );
}
