import { useMemo, useState } from 'react';
import { Icon } from './icons';
import { useI18n } from '../i18n';
import type { CrawledPageRow, CurationAction } from '../api';

interface PageResultsTableProps {
    rows: CrawledPageRow[];
    emptyLabel?: string;
    /** Fetches a page's Markdown when the list was loaded without it. */
    loadText?: (row: CrawledPageRow) => Promise<CrawledPageRow>;
    /** Removes, restores, edits or reverts a page. Without it the table is read-only. */
    onCurate?: (row: CrawledPageRow, action: CurationAction, fields?: { title: string; markdown: string }) => Promise<void>;
}

type SourceFilter = 'all' | 'site' | 'pdf' | 'removed';

/** A PDF document, whether the server marked it or only its address says so. */
function isPdf(row: CrawledPageRow): boolean {
    return Boolean(row.data.is_pdf) || row.data.source === 'pdf' || /\.pdf(?:$|[?#])/i.test(row.data.url || '');
}

function isRemoved(row: CrawledPageRow): boolean {
    return row.data.curation?.state === 'removed';
}

/** Where a page's text came from. "embedded" means it was read from the site's own
 *  data payload rather than the rendered markup, which is worth showing: on those
 *  sites nothing usable is in the markup at all. */
function sourceLabel(row: CrawledPageRow, he: boolean): string {
    if (isPdf(row)) return 'PDF';
    const source = row.data.source;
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

/** Whether the last crawl changed the page, with the dates behind it on hover. */
function ChangeCell({ row, he }: { row: CrawledPageRow; he: boolean }) {
    const { crawl_status: status, changed_at: changedAt, crawled_at: crawledAt } = row.data;
    if (!status) {
        return <span className="meta" title={he ? 'נסחב לפני שנרשם מצב עדכון' : 'Captured before changes were recorded'}>—</span>;
    }
    const label = status === 'new'
        ? (he ? 'חדש' : 'New')
        : status === 'updated'
            ? (he ? 'עודכן' : 'Updated')
            : (he ? 'ללא שינוי' : 'Unchanged');
    const changed = formatDate(changedAt, he);
    const crawled = formatDate(crawledAt, he);
    const title = [
        changed ? `${he ? 'שינוי אחרון בתוכן' : 'Content last changed'}: ${changed}` : '',
        crawled ? `${he ? 'נסחב' : 'Crawled'}: ${crawled}` : '',
    ].filter(Boolean).join('\n');
    return <span className={`pill ${status === 'unchanged' ? '' : 'ok'}`} title={title || undefined}>{label}</span>;
}

/** The operator's own decision about the page, which outlasts re-crawls. */
function CurationBadge({ row, he }: { row: CrawledPageRow; he: boolean }) {
    const mark = row.data.curation;
    if (!mark) return null;
    return mark.state === 'removed'
        ? <span className="pill danger-pill">{he ? 'הוסר מהחיפוש' : 'Removed from search'}</span>
        : <span className="pill">{he ? 'נערך ידנית' : 'Edited by hand'}</span>;
}

export function PageResultsTable({ rows, emptyLabel, loadText, onCurate }: PageResultsTableProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [page, setPage] = useState(0);
    const [filter, setFilter] = useState<SourceFilter>('all');
    const [preview, setPreview] = useState<CrawledPageRow | null>(null);
    const [previewError, setPreviewError] = useState('');
    const [editing, setEditing] = useState<{ title: string; markdown: string } | null>(null);
    const [working, setWorking] = useState<string | null>(null);
    const pageSize = 50;

    const pdfCount = useMemo(() => rows.filter(isPdf).length, [rows]);
    const removedCount = useMemo(() => rows.filter(isRemoved).length, [rows]);
    const filteredRows = useMemo(() => {
        if (filter === 'pdf') return rows.filter(isPdf);
        if (filter === 'site') return rows.filter((row) => !isPdf(row));
        if (filter === 'removed') return rows.filter(isRemoved);
        return rows;
    }, [rows, filter]);
    const pageCount = Math.max(1, Math.ceil(filteredRows.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const start = currentPage * pageSize;
    const visibleRows = useMemo(() => filteredRows.slice(start, start + pageSize), [filteredRows, start]);

    const openPreview = async (row: CrawledPageRow) => {
        setPreviewError('');
        setEditing(null);
        setPreview(row);
        if (row.data.markdown != null || !loadText) return;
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

    if (!rows.length) {
        return <div className="empty-state">{emptyLabel || (he ? 'לא נקלטו עמודים עדיין.' : 'No pages captured yet.')}</div>;
    }

    const filters: { key: SourceFilter; label: string; count: number }[] = [
        { key: 'all', label: he ? 'הכל' : 'All', count: rows.length },
        { key: 'site', label: he ? 'דפי אתר' : 'Site pages', count: rows.length - pdfCount },
        { key: 'pdf', label: 'PDF', count: pdfCount },
        ...(removedCount ? [{ key: 'removed' as const, label: he ? 'הוסרו' : 'Removed', count: removedCount }] : []),
    ];

    return (
        <>
            <div className="inline" role="group" aria-label={he ? 'סינון לפי מקור' : 'Filter by source'} style={{ gap: 6, marginBottom: 10 }}>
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
            {!filteredRows.length ? (
                <div className="empty-state">{he ? 'אין עמודים מהסוג הזה.' : 'No pages of this kind.'}</div>
            ) : (
                <div className="table-wrap">
                    <table className="table">
                        <thead>
                            <tr>
                                <th>{he ? 'כותרת' : 'Title'}</th>
                                <th>{he ? 'מקור' : 'Source'}</th>
                                <th>{he ? 'בסחיבה האחרונה' : 'Last crawl'}</th>
                                <th style={{ textAlign: 'center' }}>{he ? 'מילים' : 'Words'}</th>
                                <th style={{ textAlign: 'center' }}>{he ? 'טבלאות' : 'Tables'}</th>
                                <th style={{ textAlign: 'center' }}>{he ? 'תמונות' : 'Images'}</th>
                                <th>{he ? 'כתובת' : 'Address'}</th>
                                <th />
                            </tr>
                        </thead>
                        <tbody>
                            {visibleRows.map((row) => {
                                const item = row.data;
                                const removed = isRemoved(row);
                                return (
                                    <tr key={`${row.vendor}|${item.url}`} style={removed ? { opacity: 0.6 } : undefined}>
                                        <td>
                                            <strong>{item.title || (he ? 'ללא כותרת' : 'Untitled')}</strong>
                                            <div className="meta">{row.vendor} <CurationBadge row={row} he={he} /></div>
                                        </td>
                                        <td><span className="pill">{sourceLabel(row, he)}</span></td>
                                        <td><ChangeCell row={row} he={he} /></td>
                                        <td style={{ textAlign: 'center' }}>{item.word_count}</td>
                                        <td style={{ textAlign: 'center' }}>{item.tables || 0}</td>
                                        <td style={{ textAlign: 'center' }}>{item.images?.length || 0}</td>
                                        <td style={{ direction: 'ltr', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                            {/* An uploaded file has no web address to open; its name says where it came from. */}
                                            {item.url.startsWith('upload://')
                                                ? <bdi title={item.url}>{item.source_file || item.url}</bdi>
                                                : <a href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>}
                                        </td>
                                        <td>
                                            <div className="inline" style={{ gap: 6, flexWrap: 'nowrap' }}>
                                                <button className="btn ghost btn-xs" onClick={() => openPreview(row)}>
                                                    {onCurate ? (he ? 'צפייה ועריכה' : 'View & edit') : (he ? 'הצג טקסט' : 'View text')}
                                                </button>
                                                {onCurate && (removed ? (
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
                            })}
                        </tbody>
                    </table>
                </div>
            )}
            {pageCount > 1 && (
                <nav className="inline" aria-label={he ? 'עמודי תוכן' : 'Content pages'} style={{ justifyContent: 'space-between', marginTop: 12 }}>
                    <button className="btn ghost btn-xs" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>{he ? 'הקודם' : 'Previous'}</button>
                    <span role="status">{start + 1}–{Math.min(start + pageSize, filteredRows.length)} {he ? 'מתוך' : 'of'} {filteredRows.length}</span>
                    <button className="btn ghost btn-xs" disabled={currentPage === pageCount - 1} onClick={() => setPage(currentPage + 1)}>{he ? 'הבא' : 'Next'}</button>
                </nav>
            )}
            {preview ? (
                <div className="modal-overlay" onClick={() => { if (!editing) setPreview(null); }}>
                    <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
                        <div className="modal-header">
                            <h2>{preview.data.title || preview.data.url}</h2>
                            <button className="modal-close" onClick={() => setPreview(null)} aria-label={he ? 'סגירה' : 'Close'}><Icon name="close" size={15} /></button>
                        </div>
                        <div className="meta" style={{ direction: 'ltr', marginBottom: 8 }}>
                            {preview.data.url.startsWith('upload://')
                                ? <bdi>{preview.data.source_file || preview.data.url}</bdi>
                                : <a href={preview.data.url} target="_blank" rel="noopener noreferrer">{preview.data.url}</a>}
                        </div>
                        {preview.data.curation && <div style={{ marginBottom: 8 }}><CurationBadge row={preview} he={he} /></div>}
                        {previewError ? (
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
