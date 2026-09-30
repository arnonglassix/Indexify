import { useCallback, useRef, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { formatDateTime } from '../formatting';
import { PageHeader } from './PageHeader';

export function Backups({ keys, company }: { keys: ApiKeys; company?: Company }) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const cid = company?.company_id;
    const [items, setItems] = useState<api.BackupSummary[]>([]);
    const [mode, setMode] = useState<api.BackupMode>('configuration');
    const [cloud, setCloud] = useState<api.CloudBackupState | null>(null);
    const [config, setConfig] = useState<api.CloudBackupConfig | null>(null);
    const dirty = useRef(false);
    const [busy, setBusy] = useState(false);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [message, setMessage] = useState('');
    const date = (value?: number | null) => formatDateTime(value, lang, { empty: he ? 'טרם בוצע' : 'Never' });
    const refresh = useCallback(async () => {
        const history = await api.listBackups(keys, cid);
        setItems(history.items);
        if (!cid) {
            const next = await api.loadCloudBackup(keys);
            setCloud(next);
            if (!dirty.current) setConfig(next.config);
        }
    }, [keys, cid]);
    const poll = useCallback(async (signal: AbortSignal) => {
        try { await refresh(); }
        catch (e) { if (!signal.aborted) setError(e instanceof Error ? e.message : String(e)); }
        finally { if (!signal.aborted) setLoading(false); }
    }, [refresh]);
    useVisiblePolling(poll, 15_000);
    async function perform(action: () => Promise<unknown>, success: string) {
        setBusy(true); setError(''); setMessage('');
        try { await action(); setMessage(success); await refresh(); }
        catch (e) { setError(e instanceof Error ? e.message : String(e)); }
        finally { setBusy(false); }
    }
    const modeName = (value: api.BackupMode) => value === 'data' ? (he ? 'הגדרות ונתונים' : 'Configuration & data') : (he ? 'הגדרות בלבד' : 'Configuration only');
    function edit(change: Partial<api.CloudBackupConfig>) {
        dirty.current = true;
        setConfig(current => current ? { ...current, ...change } : current);
    }
    return <div className="backups-page">
        <PageHeader
            kicker={company?.name || (he ? 'כל החברות' : 'All companies')}
            title={he ? 'גיבויים' : 'Backups'}
            subtitle={he ? 'שמור עותק של החברות, כתובות האינדקסים, כללי הסריקה, תזמונים, AI, משתמשים והרשאות.' : 'Preserve companies, index URLs, crawl rules, schedules, AI, users and permissions.'}
        />
        {error && <p role="alert" className="status-error">{error}</p>}
        {message && <p role="status">{message}</p>}
        <section className="card" aria-label={he ? 'יצירת גיבוי' : 'Create backup'}>
            <h3>{he ? 'גיבוי לפי דרישה' : 'On-demand backup'}</h3>
            <p>{he ? 'הגדרות ונתונים כוללים גם קטלוג פעיל, מסמכים ונתוני מסד הנתונים. גיבוי זה דורש חיבור למסד הנתונים.' : 'Configuration & data also includes the active catalog, documents and database rows. This requires database access.'}</p>
            <p className="meta">{he ? 'הקובץ כולל מפתחות גישה ופרטי חיבור של החברות. יש לשמור אותו במקום פרטי. קובץ ZIP מקומי אינו מוצפן.' : 'Archives contain company access keys and connection credentials. Keep them private. Local ZIP files are not encrypted.'}</p>
            <div className="backup-controls">
                <label>{he ? 'תכולת הגיבוי' : 'Backup content'}<select value={mode} onChange={e => setMode(e.target.value as api.BackupMode)} disabled={busy}>
                    <option value="configuration">{modeName('configuration')}</option><option value="data">{modeName('data')}</option>
                </select></label>
                <button className="btn" disabled={busy || loading} onClick={() => void perform(() => api.createBackup(keys, mode, cid), he ? 'הגיבוי נוצר ונבדק. ניתן להוריד אותו מההיסטוריה.' : 'Backup created and verified. Download it from history.')}>
                    {busy ? (he ? 'מבצע…' : 'Working…') : (he ? 'צור גיבוי' : 'Create backup')}
                </button>
            </div>
        </section>
        {!cid && config && cloud && <section className="card" aria-label={he ? 'גיבוי אוטומטי לענן' : 'Automatic cloud backup'}>
            <h3>{he ? 'גיבוי אוטומטי לענן' : 'Automatic cloud backup'}</h3>
            <p>{he ? 'גיבוי של כל החברות ל־S3, Google Drive או OneDrive דרך חיבור שמוגדר בשרת. האוטומציה פועלת כשהשרת פעיל; ריצה שהוחמצה תושלם לאחר חזרתו.' : 'Back up all companies to S3, Google Drive or OneDrive through a host-configured connection. Runs while the server is active and catches up after restart.'}</p>
            {cloud.connection_error && <p role="status">{he ? 'נדרש חיבור ענן בשרת באמצעות rclone. לאחר התקנה וחיבור לחשבון, היעד יופיע ברשימה.' : 'Connect your cloud account using rclone on the backend host. The remote will then appear here.'}</p>}
            <div className="backup-fields">
                <label>{he ? 'חיבור ענן' : 'Cloud connection'}<select value={config.remote} disabled={busy} onChange={e => edit({ remote: e.target.value })}>
                    <option value="">{he ? 'בחר חיבור' : 'Choose a connection'}</option>
                    {cloud.remotes.map(remote => <option key={remote} value={remote}>{remote}</option>)}
                </select></label>
                <label>{he ? 'תיקייה בענן' : 'Cloud folder'}<input dir="ltr" value={config.folder} disabled={busy} onChange={e => edit({ folder: e.target.value })} /></label>
                <label>{he ? 'תדירות' : 'Frequency'}<select value={config.interval_hours} disabled={busy} onChange={e => edit({ interval_hours: Number(e.target.value) })}>
                    {[1, 6, 12, 24, 168].map(hours => <option key={hours} value={hours}>{he ? `כל ${hours} שעות` : `Every ${hours} hours`}</option>)}
                </select></label>
                <label>{he ? 'תכולה בענן' : 'Cloud content'}<select value={config.mode} disabled={busy} onChange={e => edit({ mode: e.target.value as api.BackupMode })}>
                    <option value="configuration">{modeName('configuration')}</option><option value="data">{modeName('data')}</option>
                </select></label>
            </div>
            <label className="backup-toggle"><input type="checkbox" checked={config.enabled} disabled={busy} onChange={e => edit({ enabled: e.target.checked })} />{he ? 'הפעל גיבוי אוטומטי' : 'Enable automatic backup'}</label>
            <p className="meta">{he ? 'להצפנה לפני העלאה, בחר חיבור rclone crypt. שמור את סיסמת השחזור בנפרד. העלאה נחשבת מוצלחת רק לאחר הורדה חוזרת ובדיקת תקינות.' : 'For encryption before upload, use an rclone crypt connection. Keep the recovery password separately. Uploads are marked successful only after read-back verification.'}</p>
            <div className="backup-controls">
                <button className="btn ghost" disabled={busy || !config.remote} onClick={() => void perform(() => api.testCloudBackup(keys, config), he ? 'כתיבה וקריאה לענן נבדקו בהצלחה' : 'Cloud write and read access verified.')}>{he ? 'בדוק חיבור' : 'Test connection'}</button>
                <button className="btn" disabled={busy} onClick={() => void perform(async () => { await api.saveCloudBackup(keys, config); dirty.current = false; }, he ? 'הגדרות הענן נשמרו' : 'Cloud settings saved')}>{he ? 'שמור תזמון' : 'Save schedule'}</button>
                <button className="btn ghost" disabled={busy || dirty.current || !cloud.config.remote || cloud.status.state === 'running'} onClick={() => void perform(() => api.runCloudBackup(keys), he ? 'גיבוי הענן התחיל. המצב יתעדכן אוטומטית.' : 'Cloud backup started. Status updates automatically.')}>{he ? 'גבה לענן עכשיו' : 'Back up to cloud now'}</button>
            </div>
            <div className="backup-status" aria-live="polite">
                <p>{he ? 'מצב' : 'Status'}: {({ never: he ? 'טרם הופעל' : 'Not run', running: he ? 'מגבה ומאמת' : 'Backing up and verifying', success: he ? 'הועלה ואומת' : 'Uploaded and verified', failed: he ? 'נכשל — ינסה שוב בעוד 15 דקות אם התזמון פעיל' : 'Failed — retries in 15 minutes when enabled' } as Record<string, string>)[cloud.status.state] || cloud.status.state}</p>
                <p>{he ? 'הצלחה אחרונה' : 'Last success'}: {date(cloud.status.last_success_at)}</p>
                <p>{he ? 'גיבוי הבא' : 'Next backup'}: {cloud.next_run_at ? date(cloud.next_run_at) : (he ? 'התזמון כבוי' : 'Schedule disabled')}</p>
                {cloud.status.error && <p role="alert" className="status-error">{cloud.status.error}</p>}
            </div>
        </section>}
        <section className="card" aria-label={he ? 'היסטוריית גיבויים' : 'Backup history'}>
            <h3>{he ? 'היסטוריית גיבויים' : 'Backup history'}</h3>
            <button className="btn ghost" disabled={busy} onClick={() => void perform(refresh, '')}>{he ? 'רענן גיבויים' : 'Refresh backups'}</button>
            {loading ? <p>{he ? 'טוען…' : 'Loading…'}</p> : !items.length && !error ? <p>{he ? 'אין עדיין גיבויים שמורים' : 'No saved backups yet'}</p> : null}
            <div className="backup-list">{items.map(item => <article className="backup-item" key={item.backup_id}>
                <strong>{date(item.created_at)} · {modeName(item.mode)}</strong>
                <p className="meta">{item.company_ids.join(', ')} · {(item.size_bytes / 1024 / 1024).toFixed(2)} MB · {item.file_count} {he ? 'קבצים' : 'files'}</p>
                <p className="meta">{he ? 'מסד נתונים' : 'Database'}: {item.database_included ? (he ? 'כלול' : 'Included') : (he ? 'לא כלול' : 'Not included')} · {he ? 'נבדק' : 'Verified'}: {date(item.verified_at)}</p>
                <div className="backup-controls">
                    <button className="btn" disabled={busy} onClick={() => void perform(() => api.downloadBackup(keys, item.backup_id, cid), '')}>{he ? 'הורד ZIP' : 'Download ZIP'}</button>
                    <button className="btn ghost" disabled={busy} onClick={() => void perform(() => api.verifyBackup(keys, item.backup_id, cid), he ? 'כל הקבצים בגיבוי תקינים' : 'All archived files verified')}>{he ? 'בדוק תקינות' : 'Verify integrity'}</button>
                </div>
            </article>)}</div>
        </section>
        <section className="card"><h3>{he ? 'שחזור מגיבוי' : 'Recovery'}</h3><p>{he ? 'כל גיבוי כולל הוראות שחזור ומפת קבצים. כלי השחזור מחלץ לתיקייה ריקה ובודק תקינות לפני שימוש. השחזור למערכת הפעילה מתבצע לאחר בדיקה, לפי ההוראות המצורפות.' : 'Every archive contains recovery instructions and a file map. The recovery tool verifies and extracts into an empty directory. Restore into the live application only after reviewing the included instructions.'}</p></section>
    </div>;
}
