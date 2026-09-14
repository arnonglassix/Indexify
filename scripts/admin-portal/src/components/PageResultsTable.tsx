import { useMemo, useState } from 'react';
import { Icon } from './icons';
import { useI18n } from '../i18n';
import type { CrawledPageRow } from '../api';

interface PageResultsTableProps {
    rows: CrawledPageRow[];
    emptyLabel?: string;
}

/** Where a page's text came from. "embedded" means it was read from the site's own
 *  data payload rather than the rendered markup, which is worth showing: on those
 *  sites nothing usable is in the markup at all. */
function sourceLabel(source: string, he: boolean): string {
    if (source === 'embedded') return he ? 'נתוני האתר' : 'Site data';
    if (source === 'dom') return he ? 'תוכן הדף' : 'Page markup';
    if (source === 'pdf') return he ? 'מסמך PDF' : 'PDF document';
    return source || '—';
}

export function PageResultsTable({ rows, emptyLabel }: PageResultsTableProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [page, setPage] = useState(0);
    const [preview, setPreview] = useState<CrawledPageRow | null>(null);
    const pageSize = 50;
    const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const start = currentPage * pageSize;
    const visibleRows = useMemo(() => rows.slice(start, start + pageSize), [rows, start]);

    if (!rows.length) {
        return <div className="empty-state">{emptyLabel || (he ? 'לא נקלטו עמודים עדיין.' : 'No pages captured yet.')}</div>;
    }

    return (
        <>
            <div className="table-wrap">
                <table className="table">
                    <thead>
                        <tr>
                            <th>{he ? 'כותרת' : 'Title'}</th>
                            <th>{he ? 'מקור' : 'Source'}</th>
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
                                <tr key={item.url}>
                                    <td>
                                        <strong>{item.title || (he ? 'ללא כותרת' : 'Untitled')}</strong>
                                        <div className="meta">{row.vendor}</div>
                                    </td>
                                    <td><span className="pill">{sourceLabel(item.source, he)}</span></td>
                                    <td style={{ textAlign: 'center' }}>{item.word_count}</td>
                                    <td style={{ textAlign: 'center' }}>{item.tables || 0}</td>
                                    <td style={{ textAlign: 'center' }}>{item.images?.length || 0}</td>
                                    <td style={{ direction: 'ltr', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                        <a href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>
                                    </td>
                                    <td>
                                        <button className="btn ghost btn-xs" onClick={() => setPreview(row)}>
                                            {he ? 'הצג טקסט' : 'View text'}
                                        </button>
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>
            {pageCount > 1 && (
                <nav className="inline" aria-label={he ? 'עמודי תוכן' : 'Content pages'} style={{ justifyContent: 'space-between', marginTop: 12 }}>
                    <button className="btn ghost btn-xs" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>{he ? 'הקודם' : 'Previous'}</button>
                    <span role="status">{start + 1}–{Math.min(start + pageSize, rows.length)} {he ? 'מתוך' : 'of'} {rows.length}</span>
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
                        <pre className="json-pre" style={{ whiteSpace: 'pre-wrap', direction: preview.data.lang === 'he' ? 'rtl' : 'ltr' }}>
                            {preview.data.markdown}
                        </pre>
                    </div>
                </div>
            ) : null}
        </>
    );
}
