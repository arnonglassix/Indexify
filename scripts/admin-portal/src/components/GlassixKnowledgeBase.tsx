import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { formatDateTime } from '../formatting';
import { useVisiblePolling } from '../hooks/useVisiblePolling';

interface GlassixKnowledgeBaseProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    onSaved?: () => void;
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

// Glassix takes a two-letter language code.
const LANGUAGES: [string, string][] = [['he', 'עברית'], ['en', 'English'], ['ar', 'العربية'], ['ru', 'Русский']];

function formFrom(config: api.GlassixKbConfig): FormState {
    return {
        enabled: config.enabled, workspace: config.workspace, api_key: '', api_secret: '', user_name: config.user_name,
        lang: config.lang || 'he', include_pages: config.include_pages, auto_push: config.auto_push,
    };
}

function cleanMapping(mapping: Record<string, string>): [string, string][] {
    return Object.entries(mapping).map(([key, value]): [string, string] => [key, value.trim()]).filter(([, value]) => value).sort();
}

const STAGES: Record<string, [string, string]> = {
    queued: ['מתחיל…', 'Starting…'],
    connecting: ['מתחבר ל-Glassix', 'Connecting to Glassix'],
    collecting: ['אוסף מוצרים ודפים מהחיפוש', 'Collecting products and pages from search'],
    pushing: ['שולח ל-Glassix', 'Sending to Glassix'],
    rate_limited: ['Glassix ביקש להאט, ממתין לדקה הבאה', 'Glassix asked to slow down; waiting for the next minute'],
};

/** The company's Glassix knowledge base connection: switched on with one checkbox, which
 *  opens the settings, a connection test, the category of each source, and pushes with
 *  their progress. */
export function GlassixKnowledgeBase({ company, keys, onToast, onSaved }: GlassixKnowledgeBaseProps) {
    const { lang, dir } = useI18n();
    const he = lang === 'he';
    const companyId = company.company_id;
    const [view, setView] = useState<api.GlassixKbView | null>(null);
    const [form, setForm] = useState<FormState | null>(null);
    const [mapping, setMapping] = useState<Record<string, string>>({});
    const [sources, setSources] = useState<string[]>([]);
    const [categories, setCategories] = useState<string[]>([]);
    const [categoriesLoaded, setCategoriesLoaded] = useState(false);
    const [selectedCategory, setSelectedCategory] = useState('');
    const [selectedSource, setSelectedSource] = useState('');
    const [busy, setBusy] = useState<'' | 'save' | 'test' | 'categories' | 'push' | 'import' | 'dismiss'>('');
    const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
    const [loadError, setLoadError] = useState('');
    // Set when a push is asked for, until its result arrives: the thread may not have
    // written its first progress yet when the request returns.
    const [awaitingSince, setAwaitingSince] = useState<number | null>(null);

    const apply = (data: api.GlassixKbView) => {
        setView(data);
        setForm(formFrom(data.config));
        setMapping(data.config.category_map || {});
    };

    useEffect(() => {
        let cancelled = false;
        setSources([]);
        setCategories([]);
        setCategoriesLoaded(false);
        setSelectedCategory('');
        setSelectedSource('');
        setTestResult(null);
        api.loadGlassixKb(keys, companyId)
            .then((data) => {
                if (cancelled) return;
                apply(data);
                setLoadError('');
                const saved = data.config;
                // A saved, complete connection loads its categories right away (read-only).
                if (saved.enabled && saved.has_api_key && saved.has_api_secret && saved.workspace && saved.user_name) {
                    api.testGlassixKb(keys, companyId, {})
                        .then((result) => {
                            if (cancelled) return;
                            if (result.ok) {
                                setCategories(result.categories || []);
                                setCategoriesLoaded(true);
                            }
                            else setTestResult({ ok: false, message: result.error || '' });
                        })
                        .catch(() => undefined);
                }
            })
            .catch((err) => { if (!cancelled) setLoadError(err instanceof Error ? err.message : String(err)); });
        api.loadVendorDefinitions(keys, companyId)
            .then((data) => { if (!cancelled) setSources(((data.vendors || []) as { name?: string }[]).map((row) => String(row.name || '')).filter(Boolean)); })
            .catch(() => undefined);
        return () => { cancelled = true; };
    }, [keys, companyId]);

    const running = view?.status.state === 'running';
    const watching = running || awaitingSince !== null;
    const refreshStatus = useCallback(async (signal: AbortSignal) => {
        if (!watching) return;
        const data = await api.loadGlassixKb(keys, companyId);
        if (signal.aborted) return;
        setView((previous) => (previous ? { ...previous, status: data.status } : data));
        const finished = data.status.state !== 'running' && (data.status.finished_at || 0) >= (awaitingSince || 0);
        if (awaitingSince !== null && (finished || Date.now() / 1000 - awaitingSince > 180)) setAwaitingSince(null);
    }, [keys, companyId, watching, awaitingSince]);
    useVisiblePolling(refreshStatus, 1500);

    const rows = useMemo(() => [...new Set([...sources, ...Object.keys(mapping)])], [sources, mapping]);

    if (!form || !view) {
        return (
            <div className="card glassix-kb" style={{ direction: dir }}>
                <strong>{he ? 'מאגר הידע של Glassix' : 'Glassix API Knowledge Base'}</strong>
                {loadError ? <p role="alert" className="status-error">{loadError}</p> : <p className="meta" role="status">{he ? 'טוען הגדרות…' : 'Loading settings…'}</p>}
            </div>
        );
    }

    const saved = view.config;
    const dirty = form.enabled !== saved.enabled || form.workspace.trim() !== saved.workspace || form.user_name.trim() !== saved.user_name
        || form.lang !== saved.lang || form.include_pages !== saved.include_pages || form.auto_push !== saved.auto_push
        || !!form.api_key.trim() || !!form.api_secret.trim()
        || JSON.stringify(cleanMapping(mapping)) !== JSON.stringify(cleanMapping(saved.category_map || {}));
    const complete = saved.enabled && saved.has_api_key && saved.has_api_secret && !!saved.workspace && !!saved.user_name;

    const settings = (): api.GlassixKbSettings => ({
        enabled: form.enabled,
        workspace: form.workspace.trim(),
        user_name: form.user_name.trim(),
        lang: form.lang.trim(),
        include_pages: form.include_pages,
        auto_push: form.auto_push,
        category_map: Object.fromEntries(cleanMapping(mapping)),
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
        onSaved?.();
        onToast(he ? 'הגדרות Glassix נשמרו' : 'Glassix settings saved', 'success');
    });

    // Unticking a connection that is on turns it off at once; ticking only opens the form.
    const toggle = (enabled: boolean) => {
        setForm({ ...form, enabled });
        if (!enabled && saved.enabled) {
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

    const test = (kind: 'test' | 'categories' = 'test') => act(kind, async () => {
        setTestResult(null);
        const result = await api.testGlassixKb(keys, companyId, settings());
        const who = result.user_name ? ` (${result.user_name} @ ${result.workspace})` : '';
        const unsaved = dirty ? (he ? ' שימו לב: נבדקו הערכים שבטופס, והם עדיין לא נשמרו.' : ' Note: the form values were tested and are not saved yet.') : '';
        if (result.ok) {
            setCategories(result.categories || []);
            setCategoriesLoaded(true);
            setTestResult({ ok: true, message: (he ? `החיבור הצליח${who}. נמצאו ${(result.categories || []).length} קטגוריות ב-Glassix.` : `Connected${who}. ${(result.categories || []).length} categories found in Glassix.`) + unsaved });
        } else {
            setCategories([]);
            setCategoriesLoaded(false);
            setTestResult({ ok: false, message: (result.error || (he ? 'החיבור נכשל' : 'Connection failed')) + unsaved });
        }
    });

    const push = () => act('push', async () => {
        setAwaitingSince(Math.floor(Date.now() / 1000) - 2);
        const data = await api.pushGlassixKb(keys, companyId);
        setView((previous) => (previous ? { ...previous, status: data.status } : data));
        if (!data.started) onToast(he ? 'דחיפה כבר רצה; היא תרוץ שוב מיד אחריה' : 'A push is already running; it runs again right after', 'info');
    });

    const dismiss = () => act('dismiss', async () => {
        const data = await api.dismissGlassixKbStatus(keys, companyId);
        setView((previous) => (previous ? { ...previous, status: data.status } : data));
    });

    const status = view.status;
    const secretHint = (stored: boolean) => (stored ? (he ? 'שמור בשרת. השאירו ריק כדי לא לשנות' : 'Saved on the server. Leave blank to keep it') : '');
    const effectiveCategory = (name: string) => (mapping[name] || '').trim() || name;
    const missingRows = categories.length ? rows.filter((name) => !categories.includes(effectiveCategory(name))) : [];
    const total = status.total || 0;
    const done = status.done || 0;
    const percent = total ? Math.min(100, Math.round((done * 100) / total)) : 0;
    const counts = ([
        ['created', 'נוצרו', 'Created'], ['updated', 'עודכנו', 'Updated'], ['skipped', 'ללא שינוי', 'Unchanged'],
        ['failed', 'נכשלו', 'Failed'], ['too_short', 'קצרים מדי', 'Too short'], ['products', 'מוצרים', 'Products'], ['pages', 'דפים', 'Pages'],
    ] as const).filter(([key]) => key !== 'too_short' || Number(status.too_short || 0) > 0);

    return (
        <div className="card glassix-kb" style={{ direction: dir }} data-testid="glassix-kb">
            <label className="inline glassix-kb-toggle">
                <input type="checkbox" checked={form.enabled} disabled={busy !== ''} onChange={(e) => toggle(e.target.checked)} />
                <strong>{he ? 'מאגר הידע של Glassix' : 'Glassix API Knowledge Base'}</strong>
            </label>
            <p className="meta">{he
                ? 'דחיפת הקטלוג ומקורות הידע של החברה למאגר הידע של Glassix, כ-Snippets שהבוט והנציגים משתמשים בהם.'
                : "Pushes the company's catalog and content into the Glassix knowledge base, as snippets the bot and agents use."}</p>
            {loadError && <p role="alert" className="status-error">{loadError}</p>}
            {complete && !dirty && (
                <p className="meta" dir="ltr">{saved.user_name} @ {saved.workspace}.glassix.com</p>
            )}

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
                            <input className="input" dir="ltr" autoComplete="off" value={form.user_name} placeholder="agent@company.com" onChange={(e) => setForm({ ...form, user_name: e.target.value })} />
                            <span className="meta">{he ? 'מייל של משתמש קיים במחלקה ב-Glassix.' : 'The email of an existing user in the Glassix department.'}</span>
                        </label>
                        <label>
                            <span className="label">{he ? 'שפת התוכן' : 'Content language'} <code>GLASSIX_LANG</code></span>
                            <select className="select" dir="ltr" value={form.lang} onChange={(e) => setForm({ ...form, lang: e.target.value })}>
                                {LANGUAGES.map(([code, label]) => <option key={code} value={code}>{code} · {label}</option>)}
                                {!LANGUAGES.some(([code]) => code === form.lang) && <option value={form.lang}>{form.lang}</option>}
                            </select>
                        </label>
                    </div>

                    <div className="section">
                        <div className="label">{he ? 'קטגוריה ב-Glassix לכל מקור' : 'Glassix category per source'} <code>GLASSIX_CATEGORY_MAP</code></div>
                        <p className="meta">{he
                            ? 'המערכת לא יוצרת קטגוריות: Glassix מאפשר ליצור אותן רק בממשק שלו. כל מקור נכנס לקטגוריה קיימת בשם שבחרתם, ובלי בחירה לקטגוריה בשם המקור.'
                            : 'Categories are not created here: Glassix creates them only in its own interface. Each source goes to the existing category you choose, or to one named like the source.'}</p>
                        <div className="inline" style={{ alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
                            <button className="btn ghost btn-xs" disabled={busy !== ''} onClick={() => void test('categories')}>
                                {busy === 'categories' ? '...' : (he ? 'משוך קטגוריות קיימות מ-Glassix' : 'Load existing Glassix categories')}
                            </button>
                            <span className="meta" role="status">{categoriesLoaded
                                ? (he ? `נטענו ${categories.length} קטגוריות קיימות` : `${categories.length} existing categories loaded`)
                                : (he ? 'משכו קטגוריות כדי לבחור שיוך למקור' : 'Load categories to assign a source')}</span>
                        </div>
                        {categoriesLoaded && categories.length > 0 && sources.length > 0 && (
                            <div className="glassix-kb-assign" role="group" aria-label={he ? 'שיוך מקור לקטגוריית Glassix' : 'Assign source to Glassix category'}>
                                <label>
                                    <span className="label">{he ? 'קטגוריה קיימת' : 'Existing category'}</span>
                                    <select className="input" aria-label={he ? 'בחרו קטגוריה קיימת' : 'Choose existing category'}
                                        value={selectedCategory} onChange={(event) => setSelectedCategory(event.target.value)}>
                                        <option value="">{he ? 'בחרו קטגוריה' : 'Choose a category'}</option>
                                        {categories.map((name) => <option key={name} value={name}>{name}</option>)}
                                    </select>
                                </label>
                                <label>
                                    <span className="label">{he ? 'מקור / אינדקס' : 'Source / index'}</span>
                                    <select className="input" aria-label={he ? 'בחרו מקור לשיוך' : 'Choose source to assign'}
                                        value={selectedSource} onChange={(event) => setSelectedSource(event.target.value)}>
                                        <option value="">{he ? 'בחרו מקור' : 'Choose a source'}</option>
                                        {sources.map((name) => <option key={name} value={name}>{name}</option>)}
                                    </select>
                                </label>
                                <button className="btn btn-xs" disabled={busy !== '' || !categories.includes(selectedCategory) || !sources.includes(selectedSource)}
                                    onClick={() => setMapping({ ...mapping, [selectedSource]: selectedCategory })}>
                                    {he ? 'שייך למקור' : 'Assign to source'}
                                </button>
                                <span className="meta">{he ? 'לאחר השיוך לחצו שמור. השמירה אינה מפרסמת ל-Glassix.'
                                    : 'After assigning, click Save. Saving does not publish to Glassix.'}</span>
                            </div>
                        )}
                        {categoriesLoaded && categories.length === 0 && (
                            <p className="meta">{he ? 'לא נמצאו קטגוריות. צרו קטגוריה בממשק Glassix ומשכו שוב.'
                                : 'No categories found. Create one in Glassix and load again.'}</p>
                        )}
                        {missingRows.length > 0 && (
                            <p className="status-error" role="alert">{he
                                ? `${missingRows.length} מקורות ממופים לקטגוריה שלא קיימת ב-Glassix. צרו אותה ב-Glassix או בחרו קטגוריה קיימת, אחרת הפריטים שלהם לא יישלחו.`
                                : `${missingRows.length} sources map to a category that does not exist in Glassix. Create it there or pick an existing one, or their items are not sent.`}</p>
                        )}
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
                                                    {missingRows.includes(name) && (
                                                        <div className="status-error meta">{he ? `"${effectiveCategory(name)}" לא קיימת ב-Glassix` : `"${effectiveCategory(name)}" does not exist in Glassix`}</div>
                                                    )}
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
                        <button className="btn ghost" disabled={busy !== '' || !complete || dirty || watching} onClick={() => void push()}>
                            {watching ? (he ? 'דוחף…' : 'Pushing…') : (he ? 'דחוף עכשיו' : 'Push now')}
                        </button>
                    </div>
                    {dirty && <p className="meta">{he ? 'יש שינויים שלא נשמרו. שמרו לפני דחיפה, כי הדחיפה משתמשת בהגדרות השמורות.' : 'There are unsaved changes. Save before pushing; a push uses the saved settings.'}</p>}
                    {testResult && <p role="status" className={testResult.ok ? 'status-ok' : 'status-error'}>{testResult.message}</p>}
                </>
            )}

            {watching && (
                <div className="section glassix-kb-progress" role="status" aria-live="polite" data-testid="glassix-kb-progress">
                    <div className="label">{he ? 'דחיפה ל-Glassix' : 'Pushing to Glassix'} · {(STAGES[status.stage || 'queued'] || STAGES.queued)[he ? 0 : 1]}</div>
                    <div className="glassix-kb-bar" role="progressbar" aria-valuemin={0} aria-valuemax={total || 100} aria-valuenow={total ? done : 0}
                        aria-label={he ? 'התקדמות הדחיפה' : 'Push progress'}>
                        <div className={`glassix-kb-bar-fill ${total ? '' : 'indeterminate'}`} style={total ? { width: `${percent}%` } : undefined} />
                    </div>
                    <div className="meta">{total
                        ? (he ? `${done.toLocaleString()} מתוך ${total.toLocaleString()} (${percent}%)` : `${done.toLocaleString()} of ${total.toLocaleString()} (${percent}%)`)
                        : (he ? 'מכין את הדחיפה…' : 'Preparing…')}</div>
                    {status.stage === 'rate_limited' && status.wait_until ? (
                        <div className="meta">{he
                            ? `ממשיך בעוד ${Math.max(0, Math.round(status.wait_until - Date.now() / 1000))} שניות`
                            : `Resuming in ${Math.max(0, Math.round(status.wait_until - Date.now() / 1000))} seconds`}</div>
                    ) : null}
                    {total > done && status.per_minute ? (
                        <div className="meta">{he
                            ? `Glassix מאפשר עד 60 בקשות בדקה, לכן נשלחים עד ${status.per_minute} פריטים בדקה. פריטים שלא השתנו מדולגים מיד. נותרו לכל היותר כ-${Math.ceil((total - done) / status.per_minute)} דקות.`
                            : `Glassix allows 60 requests a minute, so up to ${status.per_minute} items are sent per minute. Unchanged items are skipped at once. At most about ${Math.ceil((total - done) / status.per_minute)} minutes left.`}</div>
                    ) : null}
                    <div className="chip-row">
                        {counts.map(([key, heLabel, enLabel]) => (
                            <span key={key} className="chip">{he ? heLabel : enLabel}: <bdi>{Number(status[key] || 0).toLocaleString()}</bdi></span>
                        ))}
                    </div>
                </div>
            )}

            {!watching && !status.dismissed_at && status.state !== 'idle' && status.state !== 'running' && (
                <div className={`section glassix-kb-result ${status.state === 'done' ? 'ok' : 'bad'}`} role={status.state === 'failed' ? 'alert' : 'status'} data-testid="glassix-kb-result">
                    <div className="label">
                        {status.state === 'done' ? (he ? 'הדחיפה האחרונה הושלמה' : 'The last push completed')
                            : status.state === 'done_with_errors' ? (he ? 'הדחיפה האחרונה הושלמה עם שגיאות' : 'The last push completed with errors')
                                : (he ? 'הדחיפה האחרונה נכשלה, ולא נשלח כלום' : 'The last push failed; nothing was sent')}
                        {status.finished_at ? ` · ${formatDateTime(status.finished_at, lang)}` : ''}
                    </div>
                    <button type="button" className="btn ghost btn-xs" disabled={busy !== ''} onClick={() => void dismiss()}>{he ? 'הסר הודעה' : 'Dismiss message'}</button>
                    {status.error ? <p className="status-error">{status.error}</p> : null}
                    {status.state !== 'failed' && (
                        <div className="chip-row">
                            {counts.map(([key, heLabel, enLabel]) => (
                                <span key={key} className="chip">{he ? heLabel : enLabel}: <bdi>{Number(status[key] || 0).toLocaleString()}</bdi></span>
                            ))}
                        </div>
                    )}
                    {status.missing_categories?.length ? (
                        <p className="status-error">{he ? 'קטגוריות שלא נמצאו ב-Glassix (צרו אותן שם או מפו לקטגוריה קיימת): ' : 'Categories not found in Glassix (create them there or map to an existing one): '}{status.missing_categories.join(', ')}</p>
                    ) : null}
                    {status.errors?.length ? <ul className="meta">{status.errors.slice(0, 5).map((line, index) => <li key={index}>{line}</li>)}</ul> : null}
                </div>
            )}
        </div>
    );
}
