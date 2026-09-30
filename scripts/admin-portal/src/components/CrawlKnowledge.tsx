import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { ApiKeys } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { useVisiblePolling } from '../hooks/useVisiblePolling';
import { knowledgePollMs } from '../listRefresh';
import { PageResultsTable } from './PageResultsTable';
import { CrawlTypeChoices } from './CrawlTypeChoices';
import { MediaCitationLink, MediaProcessingSettings, type Inventory, type Asset, type Deck } from './MediaKnowledge';

export function CrawlKnowledge({ companyId, keys, pages, loadText, onCurate, children, selectedSources, onDirtyChange, onSaved, crawling }: {
    companyId: string; keys: ApiKeys; pages: api.CrawledPageRow[];
    /** A crawl is running and adding to the content. */
    crawling: boolean;
    children?: ReactNode;
    selectedSources: string[];
    onDirtyChange: (dirty: boolean) => void;
    onSaved: () => void;
    loadText: (row: api.CrawledPageRow) => Promise<api.CrawledPageRow>;
    onCurate: (row: api.CrawledPageRow, action: api.CurationAction, fields?: { title: string; markdown: string }) => Promise<void>;
}) {
    const { lang } = useI18n(); const he = lang === 'he';
    const [data, setData] = useState<Inventory | null>(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [sourceFilter, setSourceFilter] = useState('');
    const [drafts, setDrafts] = useState<Record<string, string[]>>({});
    useEffect(() => { onDirtyChange(Object.keys(drafts).length > 0); }, [drafts, onDirtyChange]);
    const [visualSource, setVisualSource] = useState('');
    const load = useCallback(async (signal?: AbortSignal) => {
        try {
            const result = await api.mediaRequest<Inventory>(keys, companyId, `/v1/media/companies/${encodeURIComponent(companyId)}`);
            if (!signal?.aborted) { setData(result); setError(''); }
        } catch (e) { if (!signal?.aborted) setError(String(e instanceof Error ? e.message : e)); }
    }, [companyId, keys]);
    useVisiblePolling(load, knowledgePollMs(crawling, [...(data?.items || []).map(item => item.status), ...(data?.presentations || []).map(deck => deck.status)]));
    const run = async (path: string, body?: unknown, method = 'POST') => {
        setBusy(true); setError('');
        try { await api.mediaRequest(keys, companyId, `${path}${path.includes('?') ? '&' : '?'}company_id=${encodeURIComponent(companyId)}`, method, body); await load(); return true; }
        catch (e) { setError(String(e instanceof Error ? e.message : e)); return false; }
        finally { setBusy(false); }
    };
    const status = (value: string) => ({ pending: he ? 'ממתין לפענוח' : 'Queued', processing: he ? 'מפענח' : 'Processing', ready: he ? 'מוכן' : 'Ready',
        failed: he ? 'הרענון נכשל' : 'Refresh failed', waiting_renderer: he ? 'ממתין להמרת שקופיות' : 'Awaiting slide conversion',
        quota: he ? 'ממתין למכסה' : 'Waiting for quota', disabled: he ? 'נאסף · הפענוח כבוי' : 'Collected · processing off', excluded: he ? 'הוחרג' : 'Excluded', unsupported: he ? 'מקור לא נתמך' : 'Unsupported source' }[value] || value);
    const assetContent = (asset: Asset, vendor: string) => <>
        <p>{status(asset.status)}</p>{asset.error && <p role="status">{asset.error}</p>}
        {asset.thumbnail_url && asset.refs[0] && <MediaCitationLink keys={keys} companyId={companyId} label={he ? 'תצוגה מקדימה' : 'Preview'} citation={{ ...asset.refs[0], kind: 'image', url: asset.thumbnail_url, requires_auth: true }} />}
        {asset.status === 'failed' && asset.result && <p>{he ? 'מוצגת הגרסה התקינה האחרונה.' : 'Showing the last successful version.'}</p>}
        {asset.refs.filter(ref => ref.index === vendor || !ref.index).map((ref, n) => <div key={n}>
            {ref.source_url.startsWith('http') && <a href={ref.source_url} target="_blank" rel="noopener noreferrer">{he ? 'דף המקור' : 'Source page'}</a>}
            <MediaCitationLink citation={ref} keys={keys} companyId={companyId} />
            {ref.link_url && ref.link_url !== ref.url && <a href={ref.link_url} target="_blank" rel="noopener noreferrer">{he ? 'הקישור המצורף למקור' : 'Attached source hyperlink'}</a>}
        </div>)}
        {asset.result?.segments.map((segment, n) => <article key={n}>
            <h4>{he ? 'המידע שחולץ' : 'Extracted knowledge'}</h4>
            <p style={{ whiteSpace: 'pre-wrap' }}>{segment.hebrew_text || segment.visual_description}</p>
            {segment.original_text && <blockquote dir="auto">{segment.original_text}</blockquote>}
            {segment.uncertainties && <p>{he ? 'אי־ודאות: ' : 'Uncertainty: '}{segment.uncertainties}</p>}
            {segment.start_seconds != null && asset.refs[0] && <MediaCitationLink keys={keys} companyId={companyId} citation={{ ...asset.refs[0], start_seconds: segment.start_seconds,
                url: asset.refs[0].url + (asset.refs[0].url.includes('youtube.com') ? '&t=' : '#t=') + Math.floor(segment.start_seconds) }} />}
        </article>)}
        {api.can('curate', vendor) && <div className="inline">
            <button className="btn ghost" disabled={busy} onClick={() => void run(`/v1/admin/media/${asset.id}/action`, { operation: 'retry' })}>{he ? 'פענח מחדש' : 'Retry'}</button>
            <button className="btn ghost" disabled={busy || asset.status === 'excluded'} onClick={() => void run(`/v1/admin/media/${asset.id}/action`, { operation: 'exclude' })}>{he ? 'החרג' : 'Exclude'}</button>
        </div>}
    </>;
    const deckContent = (deck: Deck) => <>
        <p>{status(deck.status)}</p>{deck.error && <p role="status">{deck.error}</p>}
        {api.can('curate', deck.index) && <button className="btn ghost" disabled={busy} onClick={() => void run(`/v1/admin/presentations/${deck.id}/retry`)}>{he ? 'נסה שוב להכין את המצגת' : 'Retry presentation preparation'}</button>}
        {deck.slides.map(slide => <article key={slide.slide_id}><h3>{he ? 'שקופית' : 'Slide'} {slide.slide_number}</h3>
            <p style={{ whiteSpace: 'pre-wrap' }}>{slide.text}</p>{slide.notes && <><strong>{he ? 'הערות מרצה' : 'Speaker notes'}</strong><p>{slide.notes}</p></>}
            {slide.preview_ready ? <MediaCitationLink citation={slide} keys={keys} companyId={companyId} /> : <p>{he ? 'התצוגה המקדימה ממתינה להמרה' : 'Preview awaiting conversion'}</p>}
            {data?.items.filter(item => item.refs.some(ref => ref.presentation_id === deck.id && ref.slide_id === slide.slide_id)).map(item => <section key={item.id}>{assetContent({ ...item, refs: item.refs.filter(ref => ref.presentation_id === deck.id && ref.slide_id === slide.slide_id) }, deck.index)}</section>)}
        </article>)}
    </>;
    const rows = [...pages.filter(p => !['presentation_pending', 'media'].includes(p.data.source))];
    const attachments: Record<string, { status: string; sourceUrl?: string; content: ReactNode }> = {};
    const add = (id: string, vendor: string, title: string, kind: string, text: string, state: string, sourceUrl: string, content: ReactNode) => {
        rows.push({ vendor, data: { url: id, title, source: kind, markdown: text, word_count: text.split(/\s+/).filter(Boolean).length, tables: 0, lang: 'he', content_hash: id, source_file: title } });
        attachments[id] = { status: status(state), sourceUrl, content };
    };
    for (const deck of data?.presentations || []) add(`presentation:${deck.id}`, deck.index, deck.title, 'presentation', deck.slides.map(s => s.text + '\n' + s.notes).join('\n'), deck.status, deck.slides[0]?.source_url || '', deckContent(deck));
    for (const item of data?.items || []) {
        const refs = item.refs.filter(ref => !ref.presentation_id);
        for (const vendor of new Set(refs.map(ref => ref.index || ''))) {
            const ref = refs.find(ref => (ref.index || '') === vendor)!;
            const title = (ref.title || (he ? 'מקור שנאסף' : 'Captured source')) + (ref.page ? ` · ${he ? 'עמוד' : 'Page'} ${ref.page}` : '');
            add(`media:${item.id}:${vendor}`, vendor, title, item.kind, item.result?.segments.map(s => s.hebrew_text || s.original_text).join('\n') || '', item.status, ref.source_url, assetContent({ ...item, refs: refs.filter(r => (r.index || '') === vendor) }, vendor));
        }
    }
    const sourceLabels = useMemo(() => new Map((data?.sources || []).flatMap(s => [[s.name.toLowerCase(), s.name], [(s.storage_name || s.name).toLowerCase(), s.name]])), [data]);
    const sourceNames = useMemo(() => Array.from(new Set([...pages.map(p => sourceLabels.get(p.vendor.toLowerCase()) || p.vendor), ...(data?.sources || []).map(s => s.name)])).sort(), [pages, data, sourceLabels]);
    return <>
        {error && <p role="alert">{error}</p>}
        <details className="card section crawl-inclusion"><summary><span className="label">2 · </span>{he ? 'מה לכלול בסחיבה' : 'What to include in the crawl'}</summary>
            <p>{he ? 'הבחירה נשמרת לכל מקור וחלה בסחיבות הבאות. קבצים שהועלו ידנית נשארים זמינים. באינדקס מוצרים איסוף המוצרים ממשיך כרגיל.' : 'Choices apply to future crawls of each source. Manual uploads remain available. Product extraction continues in catalog indexes.'}</p>
            <p className="meta">{he ? 'גם בבחירת PDF בלבד הסורק עובר בדפי האתר כדי למצוא קישורים. הוא אוסף קבצים הנגישים מהכתובות שהוגדרו, במסגרת גבולות הסחיבה; מספר הדפים שנסרקו אינו מספר קובצי ה־PDF.' : 'PDF-only crawls still visit web pages to discover links. Files must be reachable from the configured starting URLs within crawl limits; visited pages are not a PDF file count.'}</p>
            {(data?.sources || []).filter(source => selectedSources.some(name => name.toLowerCase() === source.name.toLowerCase()) || drafts[source.name]).map(source => <fieldset className="access-fieldset" key={source.name} disabled={busy || !api.can('sources', source.name)}><legend>{source.name}</legend>
                <CrawlTypeChoices value={drafts[source.name] || source.crawl_content_types} onChange={v => setDrafts(current => {
                    const next = { ...current }; if (v.length === source.crawl_content_types.length && v.every(kind => source.crawl_content_types.includes(kind))) delete next[source.name]; else next[source.name] = v; return next;
                })} />
                <button className="btn btn-xs" disabled={!drafts[source.name]} onClick={async () => {
                    if (await run(`/v1/admin/media/crawl-scope?index=${encodeURIComponent(source.name)}`, { content_types: drafts[source.name] }, 'PUT')) { setDrafts(current => { const next = { ...current }; delete next[source.name]; return next; }); onSaved(); }
                }}>{he ? 'שמור בחירה' : 'Save choices'}</button>
                <details onToggle={e => setVisualSource(e.currentTarget.open ? source.name : '')}><summary>{he ? 'פענוח חזותי וחיבור Gemini' : 'Visual processing and Gemini connection'}</summary>
                    {visualSource === source.name && <MediaProcessingSettings companyId={companyId} index={source.name} enabled={source.media_enabled} keys={keys} onChanged={() => { void load(); }} />}
                </details>
            </fieldset>)}
            {selectedSources.length === 0 && Object.keys(drafts).length === 0 && <p className="meta">{he ? 'בחרו מקור למעלה כדי לקבוע מה לאסוף ממנו.' : 'Choose a source above to set what to collect.'}</p>}
        </details>
        {children}
        <section className="card section" aria-label={he ? 'תוכן שנאסף בסחיבה' : 'Captured crawl content'}>
        <h2>{he ? 'תוכן שנאסף בסחיבה' : 'Captured crawl content'}</h2>
        <p>{he ? 'דפי תוכן, מסמכים ומדיה לפי האינדקס או מקור הידע שממנו הגיעו. פענוח ברקע מתעדכן כאן גם אחרי שהסחיבה הסתיימה.' : 'Pages, documents and media grouped by their originating source. Background processing updates here after the crawl completes.'}</p>
        <label className="inline" style={{ margin: '16px 0' }}>{he ? 'אינדקס או מקור ידע' : 'Index or knowledge source'}
            <select className="select" value={sourceFilter} onChange={e => setSourceFilter(e.target.value)}><option value="">{he ? 'כל המקורות' : 'All sources'}</option>{sourceNames.map(name => <option key={name}>{name}</option>)}</select>
        </label>
        {(data?.sources || []).filter(s => s.crawl_summary && (!sourceFilter || s.name === sourceFilter)).map(s => {
            const summary = s.crawl_summary!;
            const incomplete = summary.fetch_failures > 0 || (summary.downloads_failed || 0) > 0 || ['rate_limited', 'page_budget', 'stopped'].includes(summary.finish_reason);
            return <p className="meta" role="status" key={s.name}>
                <strong>{s.name}</strong>: {summary.pages_crawled} {he ? 'דפים נבדקו' : 'pages checked'} · {summary.downloads} {he ? 'קישורי קבצים נמצאו' : 'file links found'}
                {summary.downloads_completed != null && <> · {summary.downloads_completed} {he ? 'קבצים הורדו' : 'files downloaded'}</>}
                {(summary.downloads_failed || 0) > 0 && <> · {summary.downloads_failed} {he ? 'הורדות נכשלו' : 'downloads failed'}</>}
                {summary.fetch_failures > 0 && <> · {summary.fetch_failures} {he ? 'דפים לא היו נגישים' : 'pages inaccessible'}</>}
                {incomplete && <><br />{he ? 'האיסוף אינו מלא. ' : 'Collection is incomplete. '}{summary.finish_reason === 'stopped' ? (he ? 'הסחיבה נעצרה; מוצגות התוצאות שפורסמו קודם.' : 'The crawl stopped; previously published results are shown.') : summary.finish_reason === 'page_budget' ? (he ? 'הסחיבה הגיעה למגבלת הדפים.' : 'The page limit was reached.') : (he ? 'בדקו את נגישות המקור ואת גבולות הסחיבה.' : 'Check source access and crawl limits.')}</>}
            </p>;
        })}
        <PageResultsTable rows={rows.filter(row => !sourceFilter || (sourceLabels.get(row.vendor.toLowerCase()) || row.vendor) === sourceFilter)} attachments={attachments} loadText={loadText} onCurate={onCurate}
            emptyLabel={he ? 'התוכן שייאסף יופיע כאן, עם המקור ומצב העיבוד.' : 'Collected content will appear here with its source and processing status.'} />
    </section></>;
}
