import { useCallback, useEffect, useRef, useState } from 'react';
import * as api from '../api';
import type { ApiKeys } from '../types';
import { useI18n } from '../i18n';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { Dialog } from './Dialog';
import { captureChromeArticle, isChromeKnowledgeSource } from '../chromeSource';
import { runChromeCrawl, type ChromeCrawlState } from '../chromeCrawl';
import { copyChromeOriginals } from '../chromeOriginals';
import { ChromeCrawlDetails } from './ChromeCrawlMonitor';
interface BrowserLoginSource { name: string; url: string }

interface ConnectionActions { embedded?: boolean; startRequest?: number; onRequestHandled?: () => void; onBusyChange?: (busy: boolean) => void }
function SourceConnection({ keys, companyId, source, embedded, startRequest = 0, onRequestHandled, onBusyChange }: { keys: ApiKeys; companyId: string; source: BrowserLoginSource } & ConnectionActions) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [status, setStatus] = useState<api.SourceBrowserStatus | null>(null);
    const [error, setError] = useState('');
    const [loadError, setLoadError] = useState('');
    const [busy, setBusy] = useState(false);
    const pending = useRef<{ action: string; at: number } | null>(null);
    const [dialog, setDialog] = useState(false);
    const sendix = source.url.startsWith('https://sendix.wyze1.info/');
    const [openingChrome, setOpeningChrome] = useState(false);
    const [chromeOpenError, setChromeOpenError] = useState('');
    const openRegularChrome = async () => {
        setDialog(true); setOpeningChrome(true); setChromeOpenError('');
        try { await api.openSendixInRegularChrome(); }
        catch (reason) { setChromeOpenError(reason instanceof Error ? reason.message : String(reason)); }
        finally { setOpeningChrome(false); }
    };
    const [captureResult, setCaptureResult] = useState('');
    const [assistance, setAssistance] = useState('');
    const crawlKey = `indexify:chrome-crawl:${companyId}:${source.name}:${source.url}`;
    const [crawl, setCrawl] = useState<ChromeCrawlState | null>(() => {
        try { return JSON.parse(localStorage.getItem(crawlKey) || 'null'); } catch { return null; }
    });
    const [crawlLimit, setCrawlLimit] = useState(20);
    const [limitTrial, setLimitTrial] = useState(false);
    const stopCrawl = useRef(false);
    const [exporting, setExporting] = useState(false);
    const exportKnowledge = async () => {
        setExporting(true); setError('');
        try { await api.exportSourceKnowledge(keys, companyId, source.name); }
        catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
        finally { setExporting(false); }
    };
    const assistanceError = crawl?.error || error;
    useEffect(() => {
        if (assistanceError && /כניסה|אימות|תוסף|התוסף/.test(assistanceError)) setAssistance(assistanceError);
    }, [assistanceError]);
    useEffect(() => () => { stopCrawl.current = true; onBusyChange?.(false); }, [onBusyChange]);
    const automate = useCallback(async (structureOnly = false) => {
        setBusy(true); setError(''); stopCrawl.current = false;
        try {
            await runChromeCrawl({key: crawlKey, url: source.url, sourceName: source.name, structureOnly, limit: limitTrial && !structureOnly ? crawlLimit : undefined, stopped: () => stopCrawl.current,
                saveStructure: structure => api.saveKnowledgeStructure(keys, companyId, source.name, structure),
                progress: setCrawl, save: async (capture, reportFile) => {
                    const originals = await copyChromeOriginals(capture, keys, companyId, source.name, reportFile, () => stopCrawl.current);
                    if (stopCrawl.current) throw new Error('הסחיבה הושהתה. הפריט נשמר להמשך.');
                    const result = await api.saveBrowserCapture(keys, companyId, source.name, capture);
                    if (result.upload.status !== 'ready') throw new Error('המאמר לא עובד בהצלחה; התור נשמר לבדיקה.');
                    return originals;
                }});
        } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
        finally { setBusy(false); }
    }, [keys, companyId, source.name, source.url, crawlKey, crawlLimit, limitTrial]);
    const handledRequest = useRef(0);
    useEffect(() => {
        if (startRequest && startRequest !== handledRequest.current) {
            handledRequest.current = startRequest;
            onRequestHandled?.();
            void automate();
        }
    }, [startRequest, onRequestHandled, automate]);
    useEffect(() => { onBusyChange?.(busy); }, [busy, onBusyChange]);
    const captureArticle = async () => {
        setBusy(true); setError(''); setCaptureResult('');
        try {
            const capture = await captureChromeArticle(source.url);
            const saved = await api.saveBrowserCapture(keys, companyId, source.name, capture);
            if (saved.upload.status !== 'ready') throw new Error(he ? 'המאמר נשמר אך עיבודו לא הושלם. בדקו בתוצאות המקור.' : 'Article processing is incomplete.');
            setCaptureResult(he ? 'הטקסט המוצג במאמר נאסף ונשמר בתוצאות המקור. אפשר לסקור אותו לפני פרסום לחיפוש.' : 'Visible article text saved for review before publication.');
        } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
        finally { setBusy(false); }
    };
    const refresh = useCallback(async () => {
        // Chrome reports its own queue; polling the unused server browser burns
        // the same local request budget as native-file chunks.
        if (isChromeKnowledgeSource(source.url)) return;
        try {
            const next = await api.loadSourceBrowser(keys, companyId, source.name);
            setStatus(next); setLoadError('');
            const waiting = pending.current;
            if (waiting && next.updated_at * 1000 >= waiting.at) {
                setBusy(false); pending.current = null;
                if (waiting.action === 'verify' && next.state !== 'verified') {
                    setError(he ? 'הגישה לתוכן עדיין לא אומתה. השלימו כניסה ופתחו מאמר בחלון המקור.' : 'Access is not verified yet. Sign in and open an article in the source window.');
                }
            } else if (waiting && Date.now() - waiting.at > 75000) {
                setBusy(false); pending.current = null;
                setError(he ? 'הדפדפן לא השיב בזמן. אפשר לפתוח את המקור שוב.' : 'The browser did not respond in time. Try opening the source again.');
            }
            if (next.state === 'awaiting_user' && next.prompt_id) {
                const key = `indexify:browser-prompt:${companyId}:${source.name}`;
                if (sessionStorage.getItem(key) !== next.prompt_id) {
                    sessionStorage.setItem(key, next.prompt_id); setDialog(true);
                }
            }
        } catch (reason) { setLoadError(reason instanceof Error ? reason.message : String(reason)); }
    }, [keys, companyId, source.name, source.url, he]);
    useVisiblePolling(refresh, 2500);
    const command = async (action: 'open' | 'verify' | 'close' | 'enable') => {
        setBusy(true); setError('');
        try {
            const at = Date.now();
            await api.commandSourceBrowser(keys, companyId, source.name, action);
            if (action === 'enable') setBusy(false);
            else pending.current = { action, at };
            if (action === 'open') setDialog(true);
            await refresh();
        } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); setBusy(false); }
    };
    const messages: Record<string, string> = he ? {
        not_opened: 'טרם נפתח חיבור מקומי למקור', awaiting_user: 'חלון המקור ממתין להשלמת כניסה ולפתיחת מאמר',
        verified: 'הגישה לתוכן אומתה והחיבור נשמר למקור זה', failed: 'פתיחת המקור נכשלה; אפשר לנסות שוב',
        closed: 'החלון נסגר; החיבור השמור נשמר למקור', expired: 'נדרש אימות מחדש לחיבור השמור',
        blocked: 'האימות האוטומטי נחסם. פרטים ביומן הסחיבה.',
    } : { not_opened: 'No local connection yet', awaiting_user: 'Complete sign-in and open an article',
        verified: 'Content access verified and connection saved for this source', failed: 'Source opening failed; retry',
        closed: 'Window closed; saved connection retained', expired: 'Saved connection needs verification', blocked: 'Automatic verification blocked; see run logs.' };
    const cooling = (status?.retry_after || 0) > 0;
    const reasons: Record<string, string> = he ? {
        configuration_error: 'האתר לא הצליח לטעון את ההגדרות שלו. הכניסה לחשבון עדיין לא אומתה.',
        credentials_missing: 'נדרשים שם משתמש וסיסמה בהגדרות המקור.',
        success_indicator_missing: 'סימן ההתחברות שהוגדר לא נמצא; הכניסה עדיין לא אומתה.',
        insufficient_content: 'הדף נטען, אך לא נמצא בו מספיק תוכן לאימות גישה.',
        backend_challenge: 'שירות התוכן של האתר עדיין דורש אימות אבטחה.',
        challenge: 'האתר דורש אימות אבטחה; הכניסה לחשבון עדיין לא אומתה.',
        request_expired: 'הבקשה הסתיימה ללא תוצאה בזמן שהוקצב.',
    } : {
        configuration_error: 'The site could not load its configuration. Sign-in is not verified.',
        credentials_missing: 'Save a username and password in source settings.',
        success_indicator_missing: 'The configured sign-in indicator was not found.',
        insufficient_content: 'The page loaded but readable content is not verified.',
        backend_challenge: 'The content service still requires security verification.',
        challenge: 'Security verification required; sign-in is not verified.',
        request_expired: 'The request did not finish within its time limit.',
    };
    messages.loading = he ? 'טוען את המקור ובודק גישה לתוכן…' : 'Loading source and checking content access…';
    const stages: Record<string, string> = he ? {
        loading_page: 'טוען את דף המקור', security_verification: 'בודק את אימות האבטחה של שירות התוכן',
        signing_in: 'שולח את פרטי הכניסה השמורים', checking_content: 'בודק שנמצא תוכן קריא',
    } : { loading_page: 'Loading source page', security_verification: 'Checking content service security verification',
        signing_in: 'Submitting saved credentials', checking_content: 'Checking readable content' };
    if (status?.engine === 'byparr') messages.awaiting_user = he ? 'הגישה לתוכן טרם אומתה' : 'Content access is not yet verified';
    const content = <>
        {isChromeKnowledgeSource(source.url) ? <div className="section">
            <p className="meta">{he ? 'חיבור Chrome: גרסה 0.5 אוספת מאמרים וצרופות מקוריות זמינות — תמונות, מסמכים וקובצי וידאו — ללא המרה לטקסט. ההתקדמות מוצגת בזמן ההעברה. קבצים חסומים, גדולים או מנגני זרימה מסומנים בדוח כחסרים. יש להשאיר את הפורטל פתוח; התור נשמר להמשך.' : 'Chrome connector 0.5 copies available original images, documents and video files with progress. Blocked, large and streamed files remain reported as missing. Keep the portal open.'}</p>
            <p className="meta">{he ? 'ברירת המחדל היא סחיבה אוטומטית עד סיום כל התור, כולל פריטים חדשים שמתגלים בדרך. יש להשאיר את הפורטל פתוח. חסימה, צורך בכניסה או תקלה עוצרים את הסחיבה ושומרים את התור.' : 'Runs until the discovered queue is exhausted, including newly discovered items. Keep the portal open; sign-in, blocking or errors pause the saved queue.'}</p>
            {!embedded ? <button className="btn" disabled={busy} onClick={() => void automate()}>{he ? (crawl?.queue.length ? 'המשך סחיבה אוטומטית ב־Chrome' : 'התחל סחיבה אוטומטית ב־Chrome') : 'Run automatic Chrome collection'}</button> : null}
            {busy && crawl?.state === 'running' ? <button className="btn ghost" onClick={() => { stopCrawl.current = true; }}>{he ? 'עצור לאחר הפריט הנוכחי' : 'Pause after current item'}</button> : null}
            {crawl ? <p role="status">{he ? `${crawl.state === 'completed' ? 'הסחיבה הסתיימה' : busy ? 'הסחיבה פועלת' : 'הסחיבה מושהית'} · ${crawl.saved} ${crawl.structureOnly ? 'מאמרים מופו למבנה' : 'מאמרים נשמרו'} · ${crawl.folders} דפי ניווט · ${crawl.queue.length} פריטים בתור` : `${crawl.saved} processed · ${crawl.queue.length} pending`}</p> : null}
            {crawl?.structureOnly && <p className="meta">{he ? 'עדכון מבנה בלבד: המאמרים והקבצים שכבר נשמרו נשמרים כפי שהם. השיוך לתיקיות יעודכן בחבילת הייצוא.' : 'Structure-only update preserves saved articles and originals.'}</p>}
            {crawl?.error ? <p role="alert" className="status-error">{crawl.error}</p> : null}
            {crawl ? <ChromeCrawlDetails state={crawl} /> : null}
            {crawl?.structure ? <p className="meta">{he ? `מבנה תיקיות מתועד: ${Math.max(0, crawl.structure.nodes.filter(node => node.kind === 'folder').length - 1)} תיקיות + שורש ייצוא · ${crawl.structure.edges.length} קשרי שיוך${crawl.structureIncomplete ? ' · נדרש סבב חדש להשלמת מבנה מריצה ישנה' : ''}` : 'Observed folder relationships are retained for migration.'}</p> : null}
            {crawl?.originalsSaved || crawl?.originalsFailed ? <p role="status">{he ? `${crawl.originalsSaved || 0} צרופות מקוריות נשמרו · ${crawl.originalsFailed || 0} צרופות לא הועתקו — פרטים בדוח הייצוא` : `${crawl.originalsSaved || 0} original files saved; ${crawl.originalsFailed || 0} not copied`}</p> : null}
            {crawl?.saved ? <>
                <button className="btn ghost" disabled={busy || exporting} onClick={() => void exportKnowledge()}>{he ? (exporting ? 'מכין חבילת מעבר…' : 'ייצוא הידע למערכת אחרת') : 'Export knowledge for migration'}</button>
                <p className="meta">{he ? 'הייצוא כולל את התוכן שנשמר ודוח חוסרים. קישור לסרטון או לקובץ אינו עותק שלו. מאמרים שנאספו לפני שדרוג התוסף כוללים טקסט בלבד; נדרש סבב איסוף נוסף לתמונות ולקישורים.' : 'Exports saved captures with a coverage report. References are not copied files. Older captures need another collection for resource discovery.'}</p>
            </> : null}
            <details><summary>{he ? 'אפשרויות מתקדמות' : 'Advanced options'}</summary>
            <button className="btn ghost" disabled={busy} onClick={() => void automate(true)}>{he ? 'עדכן מבנה תיקיות למיגרציה' : 'Update migration folder structure'}</button>
            {sendix && <button className="btn ghost" disabled={openingChrome} onClick={() => void openRegularChrome()}>{he ? 'פתח מקור ב־Chrome הרגיל' : 'Open source in regular Chrome'}</button>}
            <label className="inline"><input type="checkbox" disabled={busy} checked={limitTrial} onChange={event => setLimitTrial(event.target.checked)} />{he ? 'הגבלת פריטים לבדיקת ניסיון' : 'Limit items for a trial'}</label>
            {limitTrial && <label>{he ? 'מספר פריטים לבדיקת ניסיון' : 'Trial item count'}<input className="input" type="number" min={1} max={5000} disabled={busy} value={crawlLimit} onChange={event => setCrawlLimit(Math.max(1, Math.min(5000, Number(event.target.value) || 1)))} /></label>}
            <button className="btn" disabled={busy} onClick={() => void captureArticle()}>{he ? 'אסוף מאמר מהחלון המחובר' : 'Collect article from connected Chrome'}</button>
            </details>
            {captureResult ? <p role="status">{captureResult}</p> : null}
        </div> : null}
        {!isChromeKnowledgeSource(source.url) ? <>
        {!sendix ? <>
        {busy ? <p role="status">{he ? 'הבקשה נשלחה לדפדפן המקומי; ממתין לתוצאה…' : 'Waiting for the local browser…'}</p> : null}
        <p role="status">{status ? messages[status.state] || status.state : (he ? 'בודק שירות דפדפן מקומי…' : 'Checking local browser service…')}</p>
        {status?.state === 'loading' && stages[status.stage || ''] ? <p className="meta">{stages[status.stage!]}</p> : null}
        {status?.state === 'verified' && status.engine === 'byparr' ? <p className="meta">{status.authentication === 'confirmed'
            ? (he ? 'ההתחברות לחשבון אומתה.' : 'Account sign-in verified.')
            : (he ? 'נמצא תוכן קריא; אין עדיין אישור נפרד שהחשבון מחובר.' : 'Readable content found; account sign-in is not independently confirmed.')}</p> : null}
        {status?.reason && reasons[status.reason] ? <p className="meta">{reasons[status.reason]}</p> : null}
        {cooling ? <p role="status">{he ? `הניסיונות מושהים כדי למנוע בקשות חוזרות. נותרו ${Math.ceil(status!.retry_after! / 60)} דקות. אין ניסיון נוסף בזמן ההשהיה.` : `Attempts paused for ${Math.ceil(status!.retry_after! / 60)} more minutes to avoid repeated requests.`}</p> : null}
        {status ? <p className="meta">{status.byparr_available ? (he ? 'Byparr המקומי זמין לחיבור אוטומטי.' : 'Local Byparr is available for automatic connection.') : (he ? 'Byparr אינו זמין כרגע; אפשר להשתמש בחלון הידני כשהשירות המקומי פועל.' : 'Byparr is unavailable; manual browsing requires the local worker.')}</p> : null}
        <p className="meta">{he ? 'הסורק משתמש תחילה בחיבור אוטומטי או שמור. חלון ידני נפתח רק כשנדרשת עזרה, פעם אחת לכל בקשת אימות. בחלון המקור השלימו כניסה ופתחו מאמר; לאחר מכן לחצו בדוק ושמור חיבור.' : 'The crawler tries automatic or saved access first. Manual help opens once per verification request. Sign in, open an article, then verify and save.'}</p>
        </> : <p className="meta">{he ? 'פתחו את Sendix ב־Chrome הרגיל שבו אתם משתמשים. הכניסה לאתר נפרדת מחיבור הסורק האוטומטי; כלי הסורק נמצאים באפשרויות המתקדמות בחלון ההתחברות.' : 'Open Sendix in your normal Chrome. Website sign-in is separate from the advanced crawler connection.'}</p>}
        {!sendix && (error || loadError) ? <p className="status-error" role="alert">{error || loadError}</p> : null}
        <div className="toolbar section">
            {!sendix && (!status?.enabled ? <button className="btn" disabled={busy} onClick={() => void command('enable')}>{he ? 'הפעל חיבור אוטומטי בסחיבה' : 'Enable automatic crawl connection'}</button> : <span className="meta">{he ? 'חיבור אוטומטי בסחיבה מופעל למקור זה' : 'Automatic crawl connection enabled'}</span>)}
            {sendix ? <button className="btn" disabled={openingChrome} onClick={() => void openRegularChrome()}>{he ? 'פתח מקור ב־Chrome הרגיל' : 'Open source in regular Chrome'}</button>
                : <button className="btn" disabled={busy || cooling} onClick={() => void command('open')}>{he ? 'פתח מקור בדפדפן' : 'Open source in browser'}</button>}
            {!sendix && <><button className="btn ghost" disabled={busy || cooling || !status?.available || !(status.state === 'awaiting_user' || (status.state === 'verified' && status.engine !== 'byparr'))} onClick={() => void command('verify')}>{he ? 'בדוק ושמור חיבור' : 'Verify and save connection'}</button>
            <button className="btn ghost" disabled={busy || !status?.available} onClick={() => void command('close')}>{he ? 'סגור חלון מקור' : 'Close source window'}</button></>}
        </div>
        </> : error ? <p role="alert" className="status-error">{error}</p> : null}
    </>;
    return <>
        {content}
        {assistance ? <Dialog title={he ? 'נדרשת פעולה כדי להמשיך בסחיבה' : 'Action needed to continue'} onClose={() => setAssistance('')} maxWidth={660}>
            <p>{assistance}</p>
            <p>{he ? 'התור נשמר. השלימו את הפעולה ואז המשיכו מאותו מקום. אישורי דפדפן ואימות אנושי דורשים פעולה שלכם.' : 'Progress is saved. Complete the requested action, then resume.'}</p>
            {/תוסף|התוסף/.test(assistance) ? <>
                <p>{he ? 'ודאו שהתוסף Indexify Source Connector מופעל בכרום זה. לאחר רענון התוסף יש לרענן גם את הפורטל.' : 'Enable the connector in this Chrome and refresh the portal.'}</p>
                <button className="btn" onClick={() => window.location.reload()}>{he ? 'רענן פורטל וחבר מחדש' : 'Reconnect portal'}</button>
            </> : sendix ? <><button className="btn" disabled={openingChrome} onClick={() => { void api.openSendixInRegularChrome().catch(reason => setChromeOpenError(String(reason))); }}>{he ? 'פתח את האתר להשלמת כניסה ב־Chrome' : 'Open Chrome to sign in'}</button>{chromeOpenError && <p role="alert">{chromeOpenError}</p>}</> : <a className="btn" href={source.url} target="_blank" rel="noopener noreferrer">{he ? 'פתח את האתר להשלמת כניסה' : 'Open source to sign in'}</a>}
            <button className="btn" onClick={() => { setAssistance(''); void automate(); }}>{he ? 'השלמתי, המשך בסחיבה' : 'Done, resume'}</button>
        </Dialog> : null}
        {dialog ? <Dialog title={he ? `התחברות למקור: ${source.name}` : `Source sign-in: ${source.name}`} onClose={() => setDialog(false)} maxWidth={660}>
            {sendix ? <>
                <p>{he ? 'הכניסה נפתחת ב־Chrome הרגיל שלך, שבו האתר כבר נגיש, עם החיבור הקיים שלו.' : 'Sign in using your normal Chrome and its existing session.'}</p>
                <p className="meta">{he ? 'פתיחת הדפדפן אינה מאשרת שהסורק האוטומטי מחובר. הכניסה בדפדפן וחיבור הסורק נבדקים בנפרד.' : 'Opening Chrome does not verify automated crawler access.'}</p>
                <button className="btn" disabled={openingChrome} onClick={() => void openRegularChrome()}>{he ? (openingChrome ? 'פותח Chrome…' : 'פתח את Sendix ב־Chrome הרגיל') : 'Open Sendix in regular Chrome'}</button>
                {chromeOpenError && <><p role="alert">{chromeOpenError}</p><a href="https://sendix.wyze1.info/#/" target="_blank" rel="noopener noreferrer">{he ? 'פתח בלשונית הדפדפן הנוכחי' : 'Open in this browser'}</a></>}
                <details><summary>{he ? 'חיבור מתקדם של הסורק' : 'Advanced crawler connection'}</summary>
                    <p>{he ? 'חלון זה שייך לסורק ומשתמש בחיבור נפרד מה־Chrome הרגיל.' : 'The crawler uses a separate browser session.'}</p>
                    <button className="btn ghost" disabled={busy || cooling} onClick={() => void command('open')}>{he ? 'פתח את חלון הסורק הנפרד' : 'Open isolated crawler window'}</button>
                    {!status?.enabled && <button className="btn ghost" disabled={busy} onClick={() => void command('enable')}>{he ? 'הפעל חיבור אוטומטי בסחיבה' : 'Enable automatic connection'}</button>}
                    <button className="btn ghost" disabled={busy || cooling || !status?.available || !(status.state === 'awaiting_user' || (status.state === 'verified' && status.engine !== 'byparr'))} onClick={() => void command('verify')}>{he ? 'בדוק את חיבור הסורק' : 'Verify crawler connection'}</button>
                    <button className="btn ghost" disabled={busy || !status?.available} onClick={() => void command('close')}>{he ? 'סגור את חלון הסורק' : 'Close crawler window'}</button>
                </details>
            </> : content}
        </Dialog> : null}
    </>;
}

export function SourceBrowserControl({ keys, companyId, sources, ...actions }: { keys: ApiKeys; companyId: string; sources: BrowserLoginSource[] } & ConnectionActions) {
    const { lang } = useI18n();
    const [selected, setSelected] = useState('');
    const allowed = sources.filter(item => api.can('crawl', item.name));
    const source = allowed.find(item => item.name === selected) || allowed[0];
    if (!source) return null;
    return <div className="card section" data-testid="source-browser-control">
        <strong>{lang === 'he' ? 'חיבור דפדפן מקומי ושמור' : 'Saved local browser connection'}</strong>
        <label className="section">{lang === 'he' ? 'מקור הידע' : 'Knowledge source'}
            <select className="input" value={source.name} onChange={event => setSelected(event.target.value)}>
                {sources.filter(item => api.can('crawl', item.name)).map(item => <option key={item.name} value={item.name}>{item.name}</option>)}
            </select>
        </label>
        <SourceConnection key={companyId + source.name} keys={keys} companyId={companyId} source={source} {...actions} />
    </div>;
}
