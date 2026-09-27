import { useCallback, useEffect, useState } from 'react';
import type { ApiKeys, MediaCitation } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';

type Segment = { original_text: string; visual_description: string; hebrew_text: string; uncertainties: string; start_seconds?: number; end_seconds?: number };
export type Asset = { id: string; kind: string; status: string; error: string; thumbnail_url?: string; refs: MediaCitation[]; result?: { segments: Segment[] } };
type MediaConfig = { model: string; daily_images: number; daily_video_minutes: number; verified: boolean; has_key: boolean };
type CrawlSummary = { pages_crawled: number; downloads: number; downloads_completed?: number; downloads_failed?: number; fetch_failures: number; finish_reason: string };
export type Deck = { id: string; index: string; title: string; status: string; error: string; slides: (MediaCitation & { notes: string; text: string; preview_ready: boolean })[] };
export type Inventory = { items: Asset[]; presentations?: Deck[]; sources?: { name: string; storage_name?: string; kind: string; media_enabled: boolean; crawl_content_types: string[]; crawl_summary?: CrawlSummary }[]; config: MediaConfig; usage: { images: number; seconds: number } };

export function MediaCitationLink({ citation, keys, companyId, label: customLabel }: { citation: MediaCitation; keys: ApiKeys; companyId: string; label?: string }) {
    const { lang } = useI18n();
    const [error, setError] = useState('');
    const [opened, setOpened] = useState('');
    const [busy, setBusy] = useState(false);
    useEffect(() => () => { if (opened) URL.revokeObjectURL(opened.split('#')[0]); }, [opened]);
    const label = `${citation.slide_number && citation.kind !== 'video' ? (lang === 'he' ? 'צפייה בשקופית' : 'View slide') : citation.kind === 'video' ? (lang === 'he' ? 'צפייה בסרטון' : 'Watch video') : (lang === 'he' ? 'צפייה בתמונה' : 'View image')}${citation.slide_number ? ` ${citation.slide_number}` : ''}${citation.content_part === 'speaker_notes' ? (lang === 'he' ? ' · הערות מרצה' : ' · Speaker notes') : ''}${citation.start_seconds != null ? ` · ${Math.floor(citation.start_seconds / 60)}:${String(Math.floor(citation.start_seconds % 60)).padStart(2, '0')}` : ''}${citation.page ? ` · ${lang === 'he' ? 'עמוד' : 'Page'} ${citation.page}` : ''}`;
    if (!citation.requires_auth && /^https?:\/\//.test(citation.url)) return <a href={citation.url} target="_blank" rel="noopener noreferrer">{customLabel || label}</a>;
    return <div>
        <button className="btn ghost btn-xs" disabled={busy} onClick={async () => {
            setBusy(true); setError('');
            try { setOpened(await api.mediaBlob(keys, companyId, citation.url)); }
            catch (e) { setError(String(e instanceof Error ? e.message : e)); }
            finally { setBusy(false); }
        }}>{busy ? '…' : customLabel || label}</button>
        {error && <span role="alert">{error}</span>}
        {opened && (citation.kind === 'video' ? <video src={opened} controls preload="metadata" style={{ width: '100%', maxHeight: 360 }} /> : <img src={opened} alt={citation.title || label} style={{ maxWidth: '100%', maxHeight: 400 }} />)}
    </div>;
}

export function MediaProcessingSettings({ companyId, index, enabled, keys, onChanged }: {
    companyId: string; index: string; enabled: boolean; keys: ApiKeys; onChanged: () => void;
}) {
    const { lang, dir } = useI18n();
    const he = lang === 'he';
    const [data, setData] = useState<Inventory | null>(null);
    const [configuration, setConfiguration] = useState<MediaConfig | null>(null);
    const [key, setKey] = useState('');
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [active, setActive] = useState(enabled);
    const [testing, setTesting] = useState(false);
    const [testFailed, setTestFailed] = useState(false);
    const admin = !api.isUserSession() || ['owner', 'admin'].includes(api.userRole() || '');
    const load = useCallback(async () => {
        const result = await api.mediaRequest<Inventory>(keys, companyId, `/v1/media/companies/${encodeURIComponent(companyId)}?index=${encodeURIComponent(index)}`);
        setData(result);
        setConfiguration(previous => previous || result.config);
    }, [keys, companyId, index]);
    useEffect(() => {
        const refresh = () => { void load().catch(e => setError(String(e.message || e))); };
        refresh(); const timer = window.setInterval(refresh, 10000);
        return () => window.clearInterval(timer);
    }, [load]);
    const run = async (operation: () => Promise<unknown>) => {
        setBusy(true); setError('');
        try { await operation(); await load(); }
        catch (e) { setError(String(e instanceof Error ? e.message : e)); }
        finally { setBusy(false); }
    };
    const endpoint = (path: string) => `/v1/admin/media/${path}${path.includes('?') ? '&' : '?'}company_id=${encodeURIComponent(companyId)}`;
    const dirty = !!(configuration && data && (key || configuration.model !== data.config.model ||
        configuration.daily_images !== data.config.daily_images || configuration.daily_video_minutes !== data.config.daily_video_minutes));
    return <section className="media-knowledge" dir={dir} aria-label={he ? 'פענוח חזותי בסחיבה' : 'Visual processing during crawl'}>
        {error && <div className="status-error" role="alert">{error}</div>}
        {data && <>
            <p>{he ? 'שימוש יומי (UTC)' : 'Daily usage (UTC)'}: {data.usage.images}/{data.config.daily_images} {he ? 'תמונות' : 'images'} · {Math.ceil(data.usage.seconds / 60)}/{data.config.daily_video_minutes} {he ? 'דקות סרטון' : 'video minutes'}</p>
            {api.can('sources', index) && <label className="inline"><input type="checkbox" checked={active} disabled={busy || (!active && !data.config.verified)} onChange={e => {
                const next = e.target.checked;
                setActive(next);
                void run(async () => {
                    try { await api.mediaRequest(keys, companyId, endpoint(`index?index=${encodeURIComponent(index)}`), 'PUT', { enabled: next }); onChanged(); }
                    catch (e) { setActive(!next); throw e; }
                });
            }} />{he ? 'הבנת תמונות וסרטונים באינדקס זה' : 'Understand images and videos in this index'}</label>}
            <div aria-live="polite">
                <p>{testing
                    ? (he ? 'בודק פענוח של תמונה וסרטון קצר ב־Gemini. הבדיקה עשויה להימשך כמה דקות.' : 'Testing an image and a short video with Gemini. This may take a few minutes.')
                    : data.config.verified
                        ? (he ? 'החיבור מאומת. ניתן להפעיל את הפענוח במקור זה.' : 'Connection verified. You can enable processing for this source.')
                        : (he ? 'כדי לאפשר את הסימון, יש לבדוק קודם פענוח תמונה וסרטון עם Gemini.' : 'First test image and video processing with Gemini to unlock this checkbox.')}</p>
                {admin ? <>
                    <button className="btn" disabled={busy || dirty || !data.config.has_key} onClick={() => void run(async () => {
                        setTesting(true); setTestFailed(false);
                        try { await api.mediaRequest(keys, companyId, endpoint('test'), 'POST'); }
                        catch (e) { setTestFailed(true); throw e; }
                        finally { setTesting(false); }
                    })}>{testing ? (he ? 'בודק חיבור ופענוח…' : 'Testing connection…') : (he ? 'בדוק חיבור ופענוח' : 'Test connection and extraction')}</button>
                    {dirty && <p>{he ? 'יש לשמור את השינויים בהגדרות לפני בדיקת החיבור.' : 'Save your settings changes before testing the connection.'}</p>}
                    {!data.config.has_key && <p>{he ? 'חסר מפתח Gemini. הוסף ושמור מפתח בהגדרות הפענוח למטה.' : 'A Gemini key is missing. Add and save a key in the settings below.'}</p>}
                </> : !data.config.verified && <p>{he ? 'מנהל החברה צריך לבצע את בדיקת החיבור כדי לאפשר הפעלה.' : 'A company administrator must run the connection test to allow activation.'}</p>}
                {testFailed && <p>{he ? 'בדיקת החיבור לא הושלמה. אפשר לנסות שוב; כשל בבדיקה אינו מפעיל פענוח.' : 'The connection test did not complete. You can retry; a failed test does not enable processing.'}</p>}
            </div>
            {admin && configuration && <details><summary>{he ? 'הגדרות פענוח ומכסה לחברה' : 'Company processing and quota settings'}</summary>
                <p>{he ? 'התוכן יישלח ל־Gemini לפענוח. הורדות מהאתר זמניות; העלאות ידניות נשמרות.' : 'Content is sent to Gemini. Web downloads are temporary; uploaded files are retained.'}</p>
                <fieldset className="media-settings" disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
                    <label>{he ? 'מודל' : 'Model'}<input className="input" value={configuration.model} onChange={e => setConfiguration({ ...configuration, model: e.target.value })} /></label>
                    <label>{he ? 'תמונות ביום' : 'Images per day'}<input className="input" type="number" min={1} max={10000} value={configuration.daily_images} onChange={e => setConfiguration({ ...configuration, daily_images: Number(e.target.value) })} /></label>
                    <label>{he ? 'דקות וידאו ביום' : 'Video minutes per day'}<input className="input" type="number" min={1} max={1440} value={configuration.daily_video_minutes} onChange={e => setConfiguration({ ...configuration, daily_video_minutes: Number(e.target.value) })} /></label>
                    <label>{he ? 'מפתח Gemini חלופי (ריק שומר את הקיים)' : 'Alternative Gemini key (blank keeps existing)'}<input className="input" type="password" autoComplete="new-password" value={key} onChange={e => setKey(e.target.value)} /></label>
                </fieldset>
                <button className="btn" disabled={busy} onClick={() => void run(async () => {
                    await api.mediaRequest(keys, companyId, endpoint('config'), 'PUT', { model: configuration.model, daily_images: configuration.daily_images, daily_video_minutes: configuration.daily_video_minutes, api_key: key }); setKey('');
                })}>{he ? 'שמור הגדרות' : 'Save settings'}</button>
            </details>}
        </>}
    </section>;
}
