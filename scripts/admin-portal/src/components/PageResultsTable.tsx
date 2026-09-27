import { useMemo, useState, type ReactNode } from 'react';
import { Icon } from './icons';
import { useI18n } from '../i18n';
import type { CrawledPageRow, CurationAction } from '../api';
import { buildPageList, documentKey, isPdfRow, sectionNumber, type PageDocument, type PageSort } from '../pageGroups';

interface PageResultsTableProps {
    rows: CrawledPageRow[];
    attachments?: Record<string, { status: string; sourceUrl?: string; content: ReactNode }>;
    emptyLabel?: string;
    /** Fetches a page's Markdown when the list was loaded without it. */
    loadText?: (row: CrawledPageRow) => Promise<CrawledPageRow>;
    /** Removes, restores, edits or reverts a page. Without it the table is read-only. */
    onCurate?: (row: CrawledPageRow, action: CurationAction, fields?: { title: string; markdown: string }) => Promise<void>;
}

type SourceFilter = 'all' | 'site' | 'pdf' | 'image' | 'video' | 'presentation' | 'files' | 'removed';

function isRemoved(row: CrawledPageRow): boolean {
    return row.data.curation?.state === 'removed';
}

/** Where a page's text came from. "embedded" means it was read from the site's own
 *  data payload rather than the rendered markup, which is worth showing: on those
 *  sites nothing usable is in the markup at all. */
function sourceLabel(row: CrawledPageRow, he: boolean): string {
    if (isPdfRow(row)) return 'PDF';
    const source = row.data.source;
    if (source === 'image') return he ? 'תמונה' : 'Image';
    if (source === 'video') return he ? 'סרטון' : 'Video';
    if (source === 'presentation') return he ? 'מצגת' : 'Presentation';
    if (source === 'upload') return he ? 'קובץ' : 'File';
    if (source === 'embedded') return he ? 'נתוני האתר' : 'Site data';
    if (source === 'dom') return he ? 'תוכן הדף' : 'Page markup';
    return source || '—';
}

function formatDate(epoch: number | null | undefined, he: boolean): string {
    if (!epoch) return '';
    try {
        return new Date(epoch * 1000).toLocaleString(he ? 'he-IL' : undefined);
    } catch {
        return '';
    }
}

function statusLabel(status: string | undefined, he: boolean): string {
    if (status === 'new') return he ? 'חדש' : 'New';
    if (status === 'updated') return he ? 'עודכן' : 'Updated';
    return he ? 'ללא שינוי' : 'Unchanged';
}

/** Whether the last crawl changed the page, with the dates behind it on hover. */
function ChangeCell({ row, he }: { row: CrawledPageRow; he: boolean }) {
    const { crawl_status: status, changed_at: changedAt, crawled_at: crawledAt } = row.data;
    if (!status) {
        return <span className="meta" title={he ? 'נסחב לפני שנרשם מצב עדכון' : 'Captured before changes were recorded'}>—</span>;
    }
    const changed = formatDate(changedAt, he);
    const crawled = formatDate(crawledAt, he);
    const title = [
        changed ? `${he ? 'שינוי אחרון בתוכן' : 'Content last changed'}: ${changed}` : '',
        crawled ? `${he ? 'נסחב' : 'Crawled'}: ${crawled}` : '',
    ].filter(Boolean).join('\n');
    return <span className={`pill ${status === 'unchanged' ? '' : 'ok'}`} title={title || undefined}>{statusLabel(status, he)}</span>;
}

/** The operator's own decision about the page, which outlasts re-crawls. */
function CurationBadge({ row, he }: { row: CrawledPageRow; he: boolean }) {
    const mark = row.data.curation;
    if (!mark) return null;
    return mark.state === 'removed'
        ? <span className="pill danger-pill">{he ? 'הוסר מהחיפוש' : 'Removed from search'}</span>
        : <span className="pill">{he ? 'נערך ידנית' : 'Edited by hand'}</span>;
}

function sectionLabel(row: CrawledPageRow, he: boolean): string {
    const url = row.data.url || '';
    const number = sectionNumber(url);
    if (!number) return '';
    if (url.includes('#page=')) return he ? `עמוד ${number}` : `Page ${number}`;
    if (url.includes('#sheet-')) return he ? `גיליון ${number}` : `Sheet ${number}`;
    return he ? `חלק ${number}` : `Part ${number}`;
}

export function PageResultsTable({ rows, attachments = {}, emptyLabel, loadText, onCurate }: PageResultsTableProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [page, setPage] = useState(0);
    const [filter, setFilter] = useState<SourceFilter>('all');
    const [query, setQuery] = useState('');
    const [sort, setSort] = useState<PageSort>('source');
    const [expanded, setExpanded] = useState<Set<string>>(new Set());
    const [preview, setPreview] = useState<CrawledPageRow | null>(null);
    const [previewError, setPreviewError] = useState('');
    const [editing, setEditing] = useState<{ title: string; markdown: string } | null>(null);
    const [working, setWorking] = useState<string | null>(null);
    const pageSize = 50;

    const pdfRows = useMemo(() => rows.filter(isPdfRow), [rows]);
    const pdfFiles = useMemo(() => new Set(pdfRows.map(documentKey)).size, [pdfRows]);
    const removedCount = useMemo(() => rows.filter(isRemoved).length, [rows]);
    const filteredRows = useMemo(() => {
        if (filter === 'pdf') return pdfRows;
        if (filter === 'site') return rows.filter((row) => !isPdfRow(row) && !['image', 'video', 'presentation', 'upload'].includes(row.data.source));
        if (filter === 'files') return rows.filter((row) => !isPdfRow(row) && row.data.source === 'upload');
        if (['image', 'video', 'presentation'].includes(filter)) return rows.filter(row => row.data.source === filter);
        if (filter === 'removed') return rows.filter(isRemoved);
        return rows;
    }, [rows, pdfRows, filter]);
    const items = useMemo(() => buildPageList(filteredRows, { query, sort, locale: he ? 'he' : 'en' }), [filteredRows, query, sort, he]);
    const pageCount = Math.max(1, Math.ceil(items.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const start = currentPage * pageSize;
    const visibleItems = useMemo(() => items.slice(start, start + pageSize), [items, start]);

    const openPreview = async (row: CrawledPageRow) => {
        setPreviewError('');
        setEditing(null);
        setPreview(row);
        if (attachments[row.data.url] || row.data.markdown != null || !loadText) return;
        try {
            const full = await loadText(row);
            // Ignore a response for a page the operator has since closed or replaced.
            setPreview((current) => (current?.data.url === row.data.url ? full : current));
        } catch (err) {
            setPreviewError(err instanceof Error ? err.message : String(err));
        }
    };

    /** True when the change was saved. A failure is already reported by the caller,
     *  and leaves an open editor as it was so nothing typed is lost. */
    const run = async (row: CrawledPageRow, action: CurationAction, fields?: { title: string; markdown: string }): Promise<boolean> => {
        if (!onCurate) return false;
        if (action === 'remove' && !window.confirm(he
            ? `להסיר את "${row.data.title || row.data.url}" מהחיפוש? הדף יישאר מחוץ לחיפוש גם בסחיבות הבאות, עד שתשחזרו אותו.`
            : `Remove "${row.data.title || row.data.url}" from search? It stays out through later crawls until restored.`)) return false;
        setWorking(`${row.data.url}|${action}`);
        try {
            await onCurate(row, action, fields);
            if (action === 'edit' || action === 'revert') {
                setEditing(null);
                setPreview(null);
            }
            return true;
        } catch {
            return false;
        } finally {
            setWorking(null);
        }
    };

    const chooseFilter = (next: SourceFilter) => {
        setFilter(next);
        setPage(0);
    };

    const toggle = (key: string) => setExpanded((current) => {
        const next = new Set(current);
        if (next.has(key)) next.delete(key); else next.add(key);
        return next;
    });

    if (!rows.length) {
        return <div className="empty-state">{emptyLabel || (he ? 'לא נקלטו עמודים עדיין.' : 'No pages captured yet.')}</div>;
    }

    const filters: { key: SourceFilter; label: string; count: string }[] = [
        { key: 'all', label: he ? 'הכל' : 'All', count: String(rows.length) },
        { key: 'site', label: he ? 'דפי אתר' : 'Site pages', count: String(rows.filter(row => !isPdfRow(row) && !['image', 'video', 'presentation', 'upload'].includes(row.data.source)).length) },
        { key: 'pdf', label: 'PDF', count: he ? `${pdfFiles} קבצים, ${pdfRows.length} חלקים` : `${pdfFiles} files, ${pdfRows.length} parts` },
        ...(['files', 'image', 'video', 'presentation'] as const).map((key) => ({ key,
            label: ({ files: he ? 'מסמכים' : 'Documents', image: he ? 'תמונות' : 'Images', video: he ? 'סרטונים' : 'Videos', presentation: he ? 'מצגות' : 'Presentations' })[key],
            count: String(rows.filter(row => key === 'files' ? row.data.source === 'upload' && !isPdfRow(row) : row.data.source === key).length) })),
        ...(removedCount ? [{ key: 'removed' as const, label: he ? 'הוסרו' : 'Removed', count: String(removedCount) }] : []),
    ];

    const renderPage = (row: CrawledPageRow, nested: boolean) => {
        const item = row.data;
        const attachment = attachments[item.url];
        const address = attachment?.sourceUrl || item.url;
        const removed = isRemoved(row);
        const section = nested ? sectionLabel(row, he) : '';
        return (
            <tr key={`${row.vendor}|${item.url}`} className={nested ? 'page-child-row' : undefined} style={removed ? { opacity: 0.6 } : undefined}>
                <td>
                    <strong>{section ? `${section} · ` : ''}{item.title || (he ? 'ללא כותרת' : 'Untitled')}</strong>
                    <div className="meta">{row.vendor} <CurationBadge row={row} he={he} /></div>
                </td>
                <td><span className="pill">{sourceLabel(row, he)}</span></td>
                <td>{attachment ? <span className="pill">{attachment.status}</span> : <ChangeCell row={row} he={he} />}</td>
                <td style={{ textAlign: 'center' }}>{item.word_count}</td>
                <td style={{ textAlign: 'center' }}>{item.tables || 0}</td>
                <td style={{ textAlign: 'center' }}>{item.images?.length || 0}</td>
                <td style={{ direction: 'ltr', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {/* An uploaded file has no web address to open; its name says where it came from. */}
                    {!/^https?:\/\//.test(address)
                        ? <bdi title={attachment ? undefined : item.url}>{item.source_file || item.title || item.url}</bdi>
                        : <a href={address} target="_blank" rel="noopener noreferrer">{address}</a>}
                </td>
                <td>
                    <div className="inline" style={{ gap: 6, flexWrap: 'nowrap' }}>
                        <button className="btn ghost btn-xs" onClick={() => openPreview(row)}>
                            {attachment ? (he ? 'צפייה בפרטים' : 'View details') : onCurate ? (he ? 'צפייה ועריכה' : 'View & edit') : (he ? 'הצג טקסט' : 'View text')}
                        </button>
                        {onCurate && !attachment && (removed ? (
                            <button className="btn ghost btn-xs" disabled={working !== null} onClick={() => { void run(row, 'restore'); }}>
                                {he ? 'שחזר' : 'Restore'}
                            </button>
                        ) : (
                            <button
                                className="btn ghost btn-xs"
                                disabled={working !== null}
                                aria-label={he ? `הסר מהחיפוש: ${item.title || item.url}` : `Remove from search: ${item.title || item.url}`}
                                title={he ? 'הסר מהחיפוש' : 'Remove from search'}
                                onClick={() => { void run(row, 'remove'); }}
                            >
                                <Icon name="trash" size={14} />
                            </button>
                        ))}
                    </div>
                </td>
            </tr>
        );
    };

    const renderDocument = (doc: PageDocument) => {
        const open = expanded.has(doc.key) || Boolean(query.trim());
        const parts = doc.rows.length;
        return [
            <tr key={`doc|${doc.key}`} className="page-group-row">
                <td>
                    <button
                        type="button"
                        className="page-group-toggle"
                        aria-expanded={open}
                        aria-label={open ? (he ? `סגור את ${doc.name}` : `Collapse ${doc.name}`) : (he ? `פתח את ${doc.name}` : `Expand ${doc.name}`)}
                        onClick={() => toggle(doc.key)}
                    >
                        <span className={`page-group-chevron ${open ? 'open' : ''}`} aria-hidden="true">›</span>
                        <Icon name="file" size={15} />
                        <strong><bdi>{doc.name}</bdi></strong>
                    </button>
                    <div className="meta">
                        {doc.vendor} · {he ? `${parts} חלקים` : `${parts} parts`}
                        {doc.removed ? <> · <span className="pill danger-pill">{he ? `${doc.removed} הוסרו` : `${doc.removed} removed`}</span></> : null}
                    </div>
                </td>
                <td><span className="pill">{doc.kind === 'pdf' ? 'PDF' : (he ? 'קובץ' : 'File')}</span></td>
                <td>{doc.status ? <span className={`pill ${doc.status === 'unchanged' ? '' : 'ok'}`}>{statusLabel(doc.status, he)}</span> : <span className="meta">—</span>}</td>
                <td style={{ textAlign: 'center' }}>{doc.words.toLocaleString()}</td>
                <td style={{ textAlign: 'center' }}>{doc.tables}</td>
                <td style={{ textAlign: 'center' }}>{doc.images}</td>
                <td style={{ direction: 'ltr', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {doc.key.startsWith('upload://')
                        ? <bdi title={doc.key}>{doc.name}</bdi>
                        : <a href={doc.key} target="_blank" rel="noopener noreferrer">{doc.key}</a>}
                </td>
                <td>
                    <button className="btn ghost btn-xs" onClick={() => toggle(doc.key)}>
                        {open ? (he ? 'סגור' : 'Close') : (he ? `הצג ${parts} חלקים` : `Show ${parts} parts`)}
                    </button>
                </td>
            </tr>,
            ...(open ? doc.rows.map((row) => renderPage(row, true)) : []),
        ];
    };

    return (
        <>
            <div className="inline" style={{ gap: 8, marginBottom: 10, justifyContent: 'space-between', flexWrap: 'wrap' }}>
                <div className="inline" role="group" aria-label={he ? 'סינון לפי מקור' : 'Filter by source'} style={{ gap: 6 }}>
                    {filters.map((item) => (
                        <button
                            key={item.key}
                            type="button"
                            className={`btn btn-xs ${filter === item.key ? '' : 'ghost'}`}
                            aria-pressed={filter === item.key}
                            onClick={() => chooseFilter(item.key)}
                        >
                            {item.label} (<bdi>{item.count}</bdi>)
                        </button>
                    ))}
                </div>
                <div className="inline" style={{ gap: 8 }}>
                    <input
                        className="input"
                        style={{ maxWidth: 240 }}
                        type="search"
                        aria-label={he ? 'חיפוש עמוד או קובץ' : 'Find a page or file'}
                        placeholder={he ? 'חיפוש לפי כותרת, קובץ או כתובת...' : 'Find by title, file or address...'}
                        value={query}
                        onChange={(e) => { setQuery(e.target.value); setPage(0); }}
                    />
                    <select className="select" style={{ maxWidth: 220 }} aria-label={he ? 'מיון' : 'Sort'} value={sort}
                            onChange={(e) => { setSort(e.target.value as PageSort); setPage(0); }}>
                        <option value="source">{he ? 'לפי מקור וכותרת' : 'By source and title'}</option>
                        <option value="changed">{he ? 'חדשים ועודכנו קודם' : 'New and updated first'}</option>
                        <option value="words">{he ? 'הכי ארוכים קודם' : 'Longest first'}</option>
                    </select>
                </div>
            </div>
            {!items.length ? (
                <div className="empty-state">{query.trim() ? (he ? 'לא נמצאו עמודים שמתאימים לחיפוש.' : 'No pages match.') : (he ? 'אין עמודים מהסוג הזה.' : 'No pages of this kind.')}</div>
            ) : (
                <div className="table-wrap">
                    <table className="table">
                        <thead>
                            <tr>
                                <th>{he ? 'כותרת' : 'Title'}</th>
                                <th>{he ? 'מקור' : 'Source'}</th>
                                <th>{he ? 'מצב' : 'Status'}</th>
                                <th style={{ textAlign: 'center' }}>{he ? 'מילים' : 'Words'}</th>
                                <th style={{ textAlign: 'center' }}>{he ? 'טבלאות' : 'Tables'}</th>
                                <th style={{ textAlign: 'center' }}>{he ? 'תמונות' : 'Images'}</th>
                                <th>{he ? 'כתובת' : 'Address'}</th>
                                <th />
                            </tr>
                        </thead>
                        <tbody>
                            {visibleItems.flatMap((item) => (item.type === 'document' ? renderDocument(item.doc) : [renderPage(item.row, false)]))}
                        </tbody>
                    </table>
                </div>
            )}
            {pageCount > 1 && (
                <nav className="inline" aria-label={he ? 'עמודי תוכן' : 'Content pages'} style={{ justifyContent: 'space-between', marginTop: 12 }}>
                    <button className="btn ghost btn-xs" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>{he ? 'הקודם' : 'Previous'}</button>
                    <span role="status">{start + 1}–{Math.min(start + pageSize, items.length)} {he ? 'מתוך' : 'of'} {items.length}</span>
                    <button className="btn ghost btn-xs" disabled={currentPage === pageCount - 1} onClick={() => setPage(currentPage + 1)}>{he ? 'הבא' : 'Next'}</button>
                </nav>
            )}
            {preview ? (
                <div className="modal-overlay" onClick={() => { if (!editing) setPreview(null); }}>
                    <div className="modal modal-wide" role="dialog" aria-modal="true" aria-label={preview.data.title || preview.data.url} onClick={(e) => e.stopPropagation()}>
                        <div className="modal-header">
                            <h2>{preview.data.title || preview.data.url}</h2>
                            <button className="modal-close" onClick={() => setPreview(null)} aria-label={he ? 'סגירה' : 'Close'}><Icon name="close" size={15} /></button>
                        </div>
                        <div className="meta" style={{ direction: 'ltr', marginBottom: 8 }}>
                            {attachments[preview.data.url] ? null : preview.data.url.startsWith('upload://')
                                ? <bdi>{preview.data.source_file || preview.data.url}</bdi>
                                : <a href={preview.data.url} target="_blank" rel="noopener noreferrer">{preview.data.url}</a>}
                        </div>
                        {preview.data.curation && <div style={{ marginBottom: 8 }}><CurationBadge row={preview} he={he} /></div>}
                        {attachments[preview.data.url] ? attachments[preview.data.url].content : previewError ? (
                            <div className="empty-state" role="alert">{he ? 'טעינת הטקסט נכשלה: ' : 'Could not load the text: '}{previewError}</div>
                        ) : preview.data.markdown == null ? (
                            <div className="meta" role="status">{he ? 'טוען טקסט...' : 'Loading text...'}</div>
                        ) : editing ? (
                            <div>
                                <label className="label" htmlFor="page-edit-title">{he ? 'כותרת' : 'Title'}</label>
                                <input
                                    id="page-edit-title"
                                    className="input"
                                    value={editing.title}
                                    onChange={(e) => setEditing({ ...editing, title: e.target.value })}
                                />
                                <label className="label" htmlFor="page-edit-text" style={{ marginTop: 10 }}>
                                    {he ? 'טקסט (Markdown) - זה מה שהחיפוש והעוזר יקראו' : 'Text (Markdown) - what search and the assistant read'}
                                </label>
                                <textarea
                                    id="page-edit-text"
                                    className="input"
                                    rows={16}
                                    style={{ width: '100%', fontFamily: 'inherit', direction: preview.data.lang === 'he' ? 'rtl' : 'ltr' }}
                                    value={editing.markdown}
                                    onChange={(e) => setEditing({ ...editing, markdown: e.target.value })}
                                />
                                <div className="inline" style={{ gap: 8, marginTop: 10 }}>
                                    <button
                                        className="btn"
                                        disabled={working !== null || !editing.markdown.trim()}
                                        onClick={() => { void run(preview, 'edit', editing); }}
                                    >
                                        {working ? '...' : (he ? 'שמור עריכה' : 'Save edit')}
                                    </button>
                                    <button className="btn ghost" disabled={working !== null} onClick={() => setEditing(null)}>{he ? 'ביטול' : 'Cancel'}</button>
                                </div>
                                <div className="meta" style={{ marginTop: 6 }}>
                                    {he ? 'העריכה נשמרת גם כשהאתר ייסחב שוב, עד שתבטלו אותה.' : 'The edit is kept through later crawls until reverted.'}
                                </div>
                            </div>
                        ) : (
                            <>
                                {onCurate && (
                                    <div className="inline" style={{ gap: 8, marginBottom: 10 }}>
                                        <button className="btn btn-xs" onClick={() => setEditing({ title: preview.data.title || '', markdown: preview.data.markdown || '' })}>
                                            <span className="inline" style={{ gap: 4 }}><Icon name="edit" size={13} />{he ? 'ערוך' : 'Edit'}</span>
                                        </button>
                                        {preview.data.curation?.edited_fields?.length ? (
                                            <button className="btn ghost btn-xs" disabled={working !== null} onClick={() => { void run(preview, 'revert'); }}>
                                                {he ? 'בטל עריכה (חזרה לגרסה שנסחבה)' : 'Revert to the crawled version'}
                                            </button>
                                        ) : null}
                                        {isRemoved(preview) ? (
                                            <button className="btn ghost btn-xs" disabled={working !== null} onClick={() => { void run(preview, 'restore'); }}>{he ? 'שחזר לחיפוש' : 'Restore to search'}</button>
                                        ) : (
                                            <button className="btn danger btn-xs" disabled={working !== null} onClick={() => { void run(preview, 'remove').then((saved) => { if (saved) setPreview(null); }); }}>{he ? 'הסר מהחיפוש' : 'Remove from search'}</button>
                                        )}
                                    </div>
                                )}
                                {/* The stored Markdown verbatim: this is exactly what search indexes
                                    and what an assistant quotes back, so it is what needs checking. */}
                                <pre className="json-pre" style={{ whiteSpace: 'pre-wrap', direction: preview.data.lang === 'he' ? 'rtl' : 'ltr' }}>
                                    {preview.data.markdown}
                                </pre>
                            </>
                        )}
                    </div>
                </div>
            ) : null}
        </>
    );
}
