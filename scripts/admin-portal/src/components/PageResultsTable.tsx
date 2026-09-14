import { useMemo, useState } from 'react';
import { Icon } from './icons';
import { useI18n } from '../i18n';
import type { CrawledPageRow } from '../api';

interface PageResultsTableProps {
    rows: CrawledPageRow[];
    emptyLabel?: string;
    /** Fetches a page's Markdown when the list was loaded without it. */
    loadText?: (row: CrawledPageRow) => Promise<CrawledPageRow>;
}

type SourceFilter = 'all' | 'site' | 'pdf';

/** A PDF document, whether the server marked it or only its address says so. */
function isPdf(row: CrawledPageRow): boolean {
    return Boolean(row.data.is_pdf) || row.data.source === 'pdf' || /\.pdf(?:$|[?#])/i.test(row.data.url || '');
}

/** Where a page's text came from. "embedded" means it was read from the site's own
 *  data payload rather than the rendered markup, which is worth showing: on those
 *  sites nothing usable is in the markup at all. */
function sourceLabel(row: CrawledPageRow, he: boolean): string {
    if (isPdf(row)) return 'PDF';
    const source = row.data.source;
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

export function PageResultsTable({ rows, emptyLabel, loadText }: PageResultsTableProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [page, setPage] = useState(0);
    const [filter, setFilter] = useState<SourceFilter>('all');
    const [preview, setPreview] = useState<CrawledPageRow | null>(null);
    const [previewError, setPreviewError] = useState('');
    const pageSize = 50;

    const pdfCount = useMemo(() => rows.filter(isPdf).length, [rows]);
    const filteredRows = useMemo(() => {
        if (filter === 'pdf') return rows.filter(isPdf);
        if (filter === 'site') return rows.filter((row) => !isPdf(row));
        return rows;
    }, [rows, filter]);
    const pageCount = Math.max(1, Math.ceil(filteredRows.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const start = currentPage * pageSize;
    const visibleRows = useMemo(() => filteredRows.slice(start, start + pageSize), [filteredRows, start]);

    const openPreview = async (row: CrawledPageRow) => {
        setPreviewError('');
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
                                return (
                                    <tr key={`${row.vendor}|${item.url}`}>
                                        <td>
                                            <strong>{item.title || (he ? 'ללא כותרת' : 'Untitled')}</strong>
                                            <div className="meta">{row.vendor}</div>
                                        </td>
                                        <td><span className="pill">{sourceLabel(row, he)}</span></td>
                                        <td><ChangeCell row={row} he={he} /></td>
                                        <td style={{ textAlign: 'center' }}>{item.word_count}</td>
                                        <td style={{ textAlign: 'center' }}>{item.tables || 0}</td>
                                        <td style={{ textAlign: 'center' }}>{item.images?.length || 0}</td>
                                        <td style={{ direction: 'ltr', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                            <a href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>
                                        </td>
                                        <td>
                                            <button className="btn ghost btn-xs" onClick={() => openPreview(row)}>
                                                {he ? 'הצג טקסט' : 'View text'}
                                            </button>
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
                <div className="modal-overlay" onClick={() => setPreview(null)}>
                    <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
                        <div className="modal-header">
                            <h2>{preview.data.title || preview.data.url}</h2>
                            <button className="modal-close" onClick={() => setPreview(null)}><Icon name="close" size={15} /></button>
                        </div>
                        <div className="meta" style={{ direction: 'ltr', marginBottom: 8 }}>
                            <a href={preview.data.url} target="_blank" rel="noopener noreferrer">{preview.data.url}</a>
                        </div>
                        {/* The stored Markdown verbatim: this is exactly what search indexes
                            and what an assistant quotes back, so it is what needs checking. */}
                        {previewError ? (
                            <div className="empty-state" role="alert">{he ? 'טעינת הטקסט נכשלה: ' : 'Could not load the text: '}{previewError}</div>
                        ) : preview.data.markdown == null ? (
                            <div className="meta" role="status">{he ? 'טוען טקסט...' : 'Loading text...'}</div>
                        ) : (
                            <pre className="json-pre" style={{ whiteSpace: 'pre-wrap', direction: preview.data.lang === 'he' ? 'rtl' : 'ltr' }}>
                                {preview.data.markdown}
                            </pre>
                        )}
                    </div>
                </div>
            ) : null}
        </>
    );
}
