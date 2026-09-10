import { useState, useMemo } from 'react';
import { Icon } from './icons';
import { extractProductFields, formatPrice } from '../productDisplay';
import { ProductThumb } from './ProductThumb';
import { useI18n } from '../i18n';

export interface ProductTableRow {
    vendor: string;
    data: Record<string, unknown>;
    score?: number;
    matched?: string[];
}

interface ProductResultsTableProps {
    rows: ProductTableRow[];
    showScore?: boolean;
    emptyLabel?: string;
}

function IdCell({ label, value }: { label: string; value: string }) {
    if (!value) return null;
    return (
        <div className="id-line">
            <span className="id-key">{label}</span>
            <code>{value}</code>
        </div>
    );
}

export function ProductResultsTable({ rows, showScore = false, emptyLabel }: ProductResultsTableProps) {
    const { lang } = useI18n();
    const [rawPreview, setRawPreview] = useState<{ title: string; data: Record<string, unknown> } | null>(null);
    const [page, setPage] = useState(0);
    const pageSize = 50;
    const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const start = currentPage * pageSize;
    const visibleRows = useMemo(() => rows.slice(start, start + pageSize).map(item => ({ item, fields: extractProductFields(item.data) })), [rows, start]);
    const he = lang === 'he';

    return (
        <>
            <div className="table-scroll">
                <table className="product-table">
                    <thead>
                        <tr>
                            <th>#</th>                            {showScore ? <th>{he ? 'ציון' : 'Score'}</th> : null}
                            <th>{he ? 'אינדקס' : 'Index'}</th>
                            <th>{he ? 'מוצר' : 'Product'}</th>
                            <th>{he ? 'מספר קטלוגי' : 'Catalog no.'}</th>
                            <th>{he ? 'מזהים' : 'IDs'}</th>
                            <th>{he ? 'מחיר וזמינות' : 'Price'}</th>
                            <th>{he ? 'תיאור ומפרט' : 'Description'}</th>
                            <th>URL</th>
                            <th>JSON</th>
                            <th>{he ? 'תמונה' : 'Image'}</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows.length === 0 ? (
                            <tr>
                                <td colSpan={showScore ? 11 : 10} className="table-empty">
                                    {emptyLabel || (he ? 'אין מוצרים להצגה.' : 'No products.')}
                                </td>
                            </tr>
                        ) : visibleRows.map(({ item, fields }, offset) => {
                            const index = start + offset;
                            const title = fields.productName || `${item.vendor} #${index + 1}`;
                            return (
                                <tr key={`${item.vendor}-${fields.url || fields.sku || index}`}>
                                    <td className="num-cell">{index + 1}</td>
                                    {showScore ? <td>{item.score ?? '—'}</td> : null}
                                    <td className="index-cell"><span className="chip">{item.vendor || '—'}</span></td>
                                    <td>
                                        <div className="product-name">{fields.productName || '—'}</div>
                                        <div className="product-meta">
                                            {[fields.brand, fields.model].filter(Boolean).join(' · ') || (he ? 'ללא מותג' : 'No brand')}
                                        </div>
                                        {fields.breadcrumbs ? <div className="product-crumbs">{fields.breadcrumbs}</div> : null}
                                    </td>
                                    <td>
                                        <code className="catalog-code">{fields.catalogNumber || '—'}</code>
                                    </td>
                                    <td>
                                        <IdCell label="SKU" value={fields.sku} />
                                        <IdCell label="MPN" value={fields.mpn} />
                                        <IdCell label="GTIN" value={fields.gtin} />
                                        <IdCell label={he ? 'קוד ספר' : 'Book'} value={fields.bookCode} />
                                        {!fields.catalogNumber && !fields.sku && !fields.mpn && !fields.gtin && !fields.bookCode ? '—' : null}
                                    </td>
                                    <td>
                                        <div className="product-name">{formatPrice(fields.price, fields.currency) || '—'}</div>
                                        <div className="product-meta">{fields.availability || (he ? 'זמינות לא צוינה' : 'Availability n/a')}</div>
                                    </td>
                                    <td>
                                        <div className="clamp-2">{fields.description || '—'}</div>
                                        {fields.features ? <div className="product-meta clamp-2">{fields.features}</div> : null}
                                        {fields.specs ? <div className="product-crumbs clamp-2">{fields.specs}</div> : null}
                                        {item.matched?.length ? (
                                            <div className="chip-row">
                                                {item.matched.map((field) => <span key={field} className="chip">{field}</span>)}
                                            </div>
                                        ) : null}
                                    </td>
                                    <td className="url-cell">
                                        {fields.url ? (
                                            <a href={fields.url} target="_blank" rel="noopener noreferrer">{fields.url}</a>
                                        ) : '—'}
                                    </td>
                                    <td>
                                        <button
                                            className="btn ghost btn-xs"
                                            onClick={() => setRawPreview({ title, data: item.data })}
                                        >
                                            JSON
                                        </button>
                                    </td>
                                    <td>
                                        <ProductThumb urls={fields.images} alt={title} />
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>
            {pageCount > 1 && (
                <nav className="inline" aria-label={he ? 'עמודי מוצרים' : 'Product pages'} style={{ justifyContent: 'space-between', marginTop: 12 }}>
                    <button className="btn ghost btn-xs" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>{he ? 'הקודם' : 'Previous'}</button>
                    <span role="status">{start + 1}–{Math.min(start + pageSize, rows.length)} {he ? 'מתוך' : 'of'} {rows.length}</span>
                    <button className="btn ghost btn-xs" disabled={currentPage === pageCount - 1} onClick={() => setPage(currentPage + 1)}>{he ? 'הבא' : 'Next'}</button>
                </nav>
            )}
            {rawPreview ? (
                <div className="modal-overlay" onClick={() => setRawPreview(null)}>
                    <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
                        <div className="modal-header">
                            <h2>{rawPreview.title}</h2>
                            <button className="modal-close" onClick={() => setRawPreview(null)}><Icon name="close" size={15} /></button>
                        </div>
                        <pre className="json-pre">{JSON.stringify(rawPreview.data, null, 2)}</pre>
                    </div>
                </div>
            ) : null}
        </>
    );
}
