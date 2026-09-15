import { useState, useMemo } from 'react';
import { Icon } from './icons';
import { extractProductFields, formatPrice } from '../productDisplay';
import { ProductThumb } from './ProductThumb';
import { useI18n } from '../i18n';
import type { CurationAction, CurationMark } from '../api';

export interface ProductTableRow {
    vendor: string;
    data: Record<string, unknown>;
    score?: number;
    matched?: string[];
}

export type ProductEditFields = Record<string, string>;

interface ProductResultsTableProps {
    rows: ProductTableRow[];
    showScore?: boolean;
    emptyLabel?: string;
    /** Removes, restores, edits or reverts a product. Without it the table is read-only. */
    onCurate?: (row: ProductTableRow, action: CurationAction, fields?: ProductEditFields) => Promise<void>;
}

// The fields an operator may correct; matches curation_service.EDITABLE["product"].
const EDIT_FIELDS: { key: string; he: string; en: string; long?: boolean }[] = [
    { key: 'product_name', he: 'שם מוצר', en: 'Product name' },
    { key: 'sku', he: 'מק"ט', en: 'SKU' },
    { key: 'catalog_number', he: 'מספר קטלוגי', en: 'Catalog number' },
    { key: 'price', he: 'מחיר', en: 'Price' },
    { key: 'price_currency', he: 'מטבע', en: 'Currency' },
    { key: 'availability', he: 'זמינות', en: 'Availability' },
    { key: 'category', he: 'קטגוריה', en: 'Category' },
    { key: 'brand', he: 'מותג / יצרן', en: 'Brand' },
    { key: 'url', he: 'קישור למוצר', en: 'Product URL' },
    { key: 'image_url', he: 'קישור לתמונה', en: 'Image URL' },
    { key: 'description', he: 'תיאור', en: 'Description', long: true },
];

function IdCell({ label, value }: { label: string; value: string }) {
    if (!value) return null;
    return (
        <div className="id-line">
            <span className="id-key">{label}</span>
            <code>{value}</code>
        </div>
    );
}

function curationOf(row: ProductTableRow): CurationMark | undefined {
    return row.data.curation as CurationMark | undefined;
}

export function ProductResultsTable({ rows, showScore = false, emptyLabel, onCurate }: ProductResultsTableProps) {
    const { lang } = useI18n();
    const [rawPreview, setRawPreview] = useState<{ title: string; data: Record<string, unknown> } | null>(null);
    const [editing, setEditing] = useState<{ row: ProductTableRow; fields: ProductEditFields } | null>(null);
    const [working, setWorking] = useState(false);
    const [page, setPage] = useState(0);
    const pageSize = 50;
    const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const start = currentPage * pageSize;
    const visibleRows = useMemo(() => rows.slice(start, start + pageSize).map(item => ({ item, fields: extractProductFields(item.data) })), [rows, start]);
    const he = lang === 'he';
    const columns = (showScore ? 11 : 10) + (onCurate ? 1 : 0);

    const startEdit = (row: ProductTableRow) => {
        const fields: ProductEditFields = {};
        EDIT_FIELDS.forEach(({ key }) => {
            const value = key === 'description' ? (row.data.description ?? row.data.product_description) : row.data[key];
            fields[key] = value == null ? '' : String(value);
        });
        setEditing({ row, fields });
    };

    const run = async (row: ProductTableRow, action: CurationAction, fields?: ProductEditFields) => {
        if (!onCurate) return;
        const name = String(row.data.product_name || row.data.title || row.data.url || '');
        if (action === 'remove' && !window.confirm(he
            ? `להסיר את "${name}" מהחיפוש? המוצר יישאר מחוץ לחיפוש גם בסחיבות הבאות, עד שתשחזרו אותו.`
            : `Remove "${name}" from search? It stays out through later crawls until restored.`)) return;
        setWorking(true);
        try {
            await onCurate(row, action, fields);
            if (action === 'edit') setEditing(null);
        } catch {
            // Reported by the caller; an open editor stays as it was so nothing typed is lost.
        } finally {
            setWorking(false);
        }
    };

    const saveEdit = () => {
        if (!editing) return;
        // Only what actually changed is sent, so an untouched field keeps following the site.
        const changed: ProductEditFields = {};
        EDIT_FIELDS.forEach(({ key }) => {
            const original = key === 'description' ? (editing.row.data.description ?? editing.row.data.product_description) : editing.row.data[key];
            if ((original == null ? '' : String(original)) !== editing.fields[key]) changed[key] = editing.fields[key];
        });
        if (!Object.keys(changed).length) {
            setEditing(null);
            return;
        }
        void run(editing.row, 'edit', changed);
    };

    return (
        <>
            <div className="table-scroll">
                <table className="product-table">
                    <thead>
                        <tr>
                            <th>#</th>                            {showScore ? <th>{he ? 'ציון' : 'Score'}</th> : null}
                            <th>{he ? 'אינדקס' : 'Index'}</th>
                            <th>{he ? 'מוצר' : 'Product'}</th>
                            <th>{he ? 'מספר קטלוגי' : 'Catalog no.'}</th>
                            <th>{he ? 'מזהים' : 'IDs'}</th>
                            <th>{he ? 'מחיר וזמינות' : 'Price'}</th>
                            <th>{he ? 'תיאור ומפרט' : 'Description'}</th>
                            <th>URL</th>
                            <th>JSON</th>
                            <th>{he ? 'תמונה' : 'Image'}</th>
                            {onCurate ? <th>{he ? 'פעולות' : 'Actions'}</th> : null}
                        </tr>
                    </thead>
                    <tbody>
                        {rows.length === 0 ? (
                            <tr>
                                <td colSpan={columns} className="table-empty">
                                    {emptyLabel || (he ? 'אין מוצרים להצגה.' : 'No products.')}
                                </td>
                            </tr>
                        ) : visibleRows.map(({ item, fields }, offset) => {
                            const index = start + offset;
                            const title = fields.productName || `${item.vendor} #${index + 1}`;
                            const mark = curationOf(item);
                            const removed = mark?.state === 'removed';
                            return (
                                <tr key={`${item.vendor}-${fields.url || fields.sku || index}`} style={removed ? { opacity: 0.6 } : undefined}>
                                    <td className="num-cell">{index + 1}</td>
                                    {showScore ? <td>{item.score ?? '—'}</td> : null}
                                    <td className="index-cell"><span className="chip">{item.vendor || '—'}</span></td>
                                    <td>
                                        <div className="product-name">{fields.productName || '—'}</div>
                                        <div className="product-meta">
                                            {[fields.brand, fields.model].filter(Boolean).join(' · ') || (he ? 'ללא מותג' : 'No brand')}
                                        </div>
                                        {fields.breadcrumbs ? <div className="product-crumbs">{fields.breadcrumbs}</div> : null}
                                        {mark ? (
                                            <span className={`pill ${removed ? 'danger-pill' : ''}`}>
                                                {removed ? (he ? 'הוסר מהחיפוש' : 'Removed from search') : (he ? 'נערך ידנית' : 'Edited by hand')}
                                            </span>
                                        ) : null}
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
                                    {onCurate ? (
                                        <td>
                                            <div className="inline" style={{ gap: 6, flexWrap: 'nowrap' }}>
                                                <button className="btn ghost btn-xs" disabled={working} aria-label={he ? `ערוך ${title}` : `Edit ${title}`} title={he ? 'ערוך' : 'Edit'} onClick={() => startEdit(item)}>
                                                    <Icon name="edit" size={14} />
                                                </button>
                                                {mark?.edited_fields?.length ? (
                                                    <button className="btn ghost btn-xs" disabled={working} onClick={() => { void run(item, 'revert'); }}>{he ? 'בטל עריכה' : 'Revert'}</button>
                                                ) : null}
                                                {removed ? (
                                                    <button className="btn ghost btn-xs" disabled={working} onClick={() => { void run(item, 'restore'); }}>{he ? 'שחזר' : 'Restore'}</button>
                                                ) : (
                                                    <button className="btn ghost btn-xs" disabled={working} aria-label={he ? `הסר מהחיפוש: ${title}` : `Remove from search: ${title}`} title={he ? 'הסר מהחיפוש' : 'Remove from search'} onClick={() => { void run(item, 'remove'); }}>
                                                        <Icon name="trash" size={14} />
                                                    </button>
                                                )}
                                            </div>
                                        </td>
                                    ) : null}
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
            {editing ? (
                <div className="modal-overlay">
                    <div className="modal modal-wide" role="dialog" aria-modal="true" aria-labelledby="product-edit-title" onClick={(e) => e.stopPropagation()}>
                        <div className="modal-header">
                            <h2 id="product-edit-title">{he ? 'עריכת מוצר' : 'Edit product'}</h2>
                            <button className="modal-close" onClick={() => setEditing(null)} aria-label={he ? 'סגירה' : 'Close'}><Icon name="close" size={15} /></button>
                        </div>
                        <div className="form-grid">
                            {EDIT_FIELDS.map((field) => (
                                <div key={field.key} style={field.long ? { gridColumn: '1 / -1' } : undefined}>
                                    <label className="label" htmlFor={`product-edit-${field.key}`}>{he ? field.he : field.en}</label>
                                    {field.long ? (
                                        <textarea
                                            id={`product-edit-${field.key}`}
                                            className="input"
                                            rows={5}
                                            style={{ width: '100%', fontFamily: 'inherit' }}
                                            value={editing.fields[field.key]}
                                            onChange={(e) => setEditing({ ...editing, fields: { ...editing.fields, [field.key]: e.target.value } })}
                                        />
                                    ) : (
                                        <input
                                            id={`product-edit-${field.key}`}
                                            className="input"
                                            inputMode={field.key === 'price' ? 'decimal' : undefined}
                                            value={editing.fields[field.key]}
                                            onChange={(e) => setEditing({ ...editing, fields: { ...editing.fields, [field.key]: e.target.value } })}
                                        />
                                    )}
                                </div>
                            ))}
                        </div>
                        <div className="inline" style={{ gap: 8, marginTop: 12 }}>
                            <button className="btn" disabled={working || !editing.fields.product_name.trim()} onClick={saveEdit}>
                                {working ? '...' : (he ? 'שמור עריכה' : 'Save edit')}
                            </button>
                            <button className="btn ghost" disabled={working} onClick={() => setEditing(null)}>{he ? 'ביטול' : 'Cancel'}</button>
                        </div>
                        <div className="meta" style={{ marginTop: 6 }}>
                            {he ? 'רק השדות ששיניתם נשמרים, והם נשארים גם כשהאתר ייסחב שוב, עד שתבטלו את העריכה.' : 'Only the fields you changed are saved; they are kept through later crawls until reverted.'}
                        </div>
                    </div>
                </div>
            ) : null}
        </>
    );
}
