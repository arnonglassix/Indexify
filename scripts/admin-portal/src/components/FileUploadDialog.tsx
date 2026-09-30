import { useCallback, useEffect, useRef, useState } from 'react';
import type { DragEvent, KeyboardEvent } from 'react';
import type { ApiKeys, Company } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { formatDateTime } from '../formatting';
import { Icon } from './icons';

interface FileUploadDialogProps {
    company: Company;
    keys: ApiKeys;
    indexName: string;
    kind: 'catalog' | 'content';
    onClose: () => void;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

type ItemState = 'waiting' | 'uploading' | 'converting' | 'done' | 'needs_mapping' | 'error';

interface QueueItem {
    id: string;
    file: File;
    state: ItemState;
    progress: number;
    message: string;
    upload?: api.UploadMeta;
}

interface MappingStep {
    upload: api.UploadMeta;
    preview: api.UploadPreview;
    mapping: Record<string, string>;
}

const EXTENSIONS: Record<'catalog' | 'content', string[]> = {
    content: ['.pdf', '.docx', '.xlsx', '.csv', '.pptx', '.ppsx', '.ppt', '.odp', '.jpg', '.jpeg', '.png', '.webp', '.mp4', '.webm', '.mov'],
    catalog: ['.xlsx', '.csv', '.pptx', '.ppsx', '.ppt', '.odp', '.jpg', '.jpeg', '.png', '.webp', '.mp4', '.webm', '.mov'],
};
const PARALLEL_UPLOADS = 2;

function formatSize(bytes: number): string {
    if (bytes >= 1_000_000) return `${(bytes / 1_000_000).toFixed(1)} MB`;
    return `${Math.max(1, Math.round(bytes / 1000))} KB`;
}

function extensionOf(name: string): string {
    const dot = name.lastIndexOf('.');
    return dot >= 0 ? name.slice(dot).toLowerCase() : '';
}

export function FileUploadDialog({ company, keys, indexName, kind, onClose, onToast }: FileUploadDialogProps) {
    const { lang, dir } = useI18n();
    const he = lang === 'he';
    const companyId = company.company_id;
    const inputRef = useRef<HTMLInputElement>(null);
    const [items, setItems] = useState<QueueItem[]>([]);
    const [existing, setExisting] = useState<api.UploadMeta[]>([]);
    const [productId, setProductId] = useState('');
    const [dragging, setDragging] = useState(false);
    const [mappingStep, setMappingStep] = useState<MappingStep | null>(null);
    const [mappingError, setMappingError] = useState('');
    const [applying, setApplying] = useState(false);
    const [publishing, setPublishing] = useState(false);
    // Set when something became ready and search has not been refreshed for it yet.
    const [needsPublish, setNeedsPublish] = useState(false);
    const accepted = EXTENSIONS[kind];

    const statusLabel = (state: ItemState | api.UploadStatus): string => ({
        waiting: he ? 'ממתין' : 'Waiting',
        uploading: he ? 'מעלה' : 'Uploading',
        converting: he ? 'ממיר' : 'Converting',
        processing: he ? 'ממיר' : 'Converting',
        done: he ? 'נוסף' : 'Added',
        ready: he ? 'נוסף' : 'Added',
        needs_mapping: he ? 'ממתין למיפוי עמודות' : 'Needs column mapping',
        error: he ? 'שגיאה' : 'Error',
        failed: he ? 'נכשל' : 'Failed',
    })[state];

    const refreshExisting = useCallback(async () => {
        try {
            const data = await api.listUploads(keys, companyId, indexName);
            setExisting(data.items || []);
        } catch {
            // The list is a convenience; the upload itself reports its own errors.
        }
    }, [keys, companyId, indexName]);

    useEffect(() => { void refreshExisting(); }, [refreshExisting]);

    useEffect(() => {
        const onKey = (event: globalThis.KeyboardEvent) => {
            if (event.key === 'Escape' && !mappingStep) onClose();
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose, mappingStep]);

    const update = (id: string, patch: Partial<QueueItem>) => {
        setItems((current) => current.map((item) => (item.id === id ? { ...item, ...patch } : item)));
    };

    const addFiles = (files: FileList | File[] | null) => {
        if (!files) return;
        const next: QueueItem[] = Array.from(files).map((file, position) => {
            const id = `${Date.now()}-${position}-${file.name}`;
            if (!accepted.includes(extensionOf(file.name))) {
                return { id, file, state: 'error', progress: 0, message: he
                    ? `סוג לא נתמך כאן. אפשר: ${accepted.join(', ')}`
                    : `Not supported here. Allowed: ${accepted.join(', ')}` };
            }
            if (file.size > (['.mp4', '.webm', '.mov'].includes(extensionOf(file.name)) ? 250_000_000 : ['.jpg', '.jpeg', '.png', '.webp'].includes(extensionOf(file.name)) ? 20_000_000 : api.MAX_UPLOAD_BYTES)) {
                return { id, file, state: 'error', progress: 0, message: he ? 'הקובץ חורג מהמגבלה: תמונה 20MB, סרטון 250MB, מסמך 50MB' : 'Limit: image 20MB, video 250MB, document 50MB' };
            }
            return { id, file, state: 'waiting', progress: 0, message: '' };
        });
        setItems((current) => [...current, ...next]);
    };

    const startUpload = useCallback(async (item: QueueItem) => {
        update(item.id, { state: 'uploading', progress: 0 });
        try {
            const result = await api.uploadFile(keys, companyId, indexName, item.file, (fraction) => {
                // Once the bytes are sent the server is converting the file.
                update(item.id, fraction >= 1 ? { progress: 1, state: 'converting' } : { progress: fraction });
            }, productId);
            const { upload, preview } = result;
            if (upload.status === 'failed') {
                update(item.id, { state: 'error', progress: 1, upload, message: upload.error || '' });
            } else if (upload.status === 'needs_mapping' && preview) {
                update(item.id, { state: 'needs_mapping', progress: 1, upload, message: '' });
                setMappingStep((current) => current ?? { upload, preview, mapping: { ...preview.mapping } });
            } else {
                const mediaOnly = Boolean(upload.media_kind || upload.media_only || upload.presentation);
                const summary = upload.presentation
                    ? (he ? 'המצגת נשמרה · הטקסט והערות המרצה יעובדו ברקע' : 'Presentation saved · text and speaker notes will be processed in the background')
                    : mediaOnly
                    ? (he ? 'נשמר · הפענוח יתחיל לאחר הפעלת הבנת תמונות וסרטונים באינדקס' : 'Saved · processing starts when media understanding is enabled for this index')
                    : upload.index_kind === 'content'
                    ? (he ? `${upload.rows} עמודים` : `${upload.rows} pages`)
                    : (he ? `${upload.rows} מוצרים` : `${upload.rows} products`);
                update(item.id, { state: 'done', progress: 1, upload, message: upload.replaced ? `${summary} · ${he ? 'הוחלף' : 'replaced'}` : summary });
                if (!mediaOnly) setNeedsPublish(true);
                else void refreshExisting();
            }
        } catch (err) {
            update(item.id, { state: 'error', message: err instanceof Error ? err.message : String(err) });
        }
    }, [keys, companyId, indexName, he, productId, refreshExisting]);

    // Runs the queue: at most PARALLEL_UPLOADS files are sent at once.
    useEffect(() => {
        const active = items.filter((item) => item.state === 'uploading' || item.state === 'converting').length;
        const waiting = items.filter((item) => item.state === 'waiting').slice(0, Math.max(0, PARALLEL_UPLOADS - active));
        waiting.forEach((item) => { void startUpload(item); });
    }, [items, startUpload]);

    const busy = items.some((item) => ['waiting', 'uploading', 'converting'].includes(item.state));

    // Search is refreshed once, after the whole batch, instead of once per file.
    useEffect(() => {
        if (!needsPublish || busy || mappingStep || publishing) return;
        setNeedsPublish(false);
        setPublishing(true);
        void (async () => {
            try {
                const result = await api.publishUploads(keys, companyId);
                if (result.deferred) onToast(result.message || (he ? 'יתווסף בסיום הסחיבה' : 'Will be added when the crawl ends'), 'info');
                else if (result.published) onToast(he ? 'הקבצים נוספו לחיפוש' : 'Files added to search', 'success');
                else onToast((he ? 'הקבצים נשמרו, אך העדכון לחיפוש נכשל: ' : 'Files saved, but updating search failed: ') + (result.ingest?.error || ''), 'error');
            } catch (err) {
                onToast(err instanceof Error ? err.message : String(err), 'error');
            } finally {
                setPublishing(false);
                void refreshExisting();
            }
        })();
    }, [needsPublish, busy, mappingStep, publishing, keys, companyId, he, onToast, refreshExisting]);

    const openMapping = async (upload: api.UploadMeta) => {
        try {
            const data = await api.loadUploadPreview(keys, companyId, upload.file_id);
            setMappingError('');
            setMappingStep({ upload: data.upload, preview: data.preview, mapping: { ...data.preview.mapping } });
        } catch (err) {
            onToast(err instanceof Error ? err.message : String(err), 'error');
        }
    };

    const nextPendingMapping = async (doneFileId: string) => {
        const pending = items.find((item) => item.state === 'needs_mapping' && item.upload && item.upload.file_id !== doneFileId);
        if (pending?.upload) await openMapping(pending.upload);
        else setMappingStep(null);
    };

    const confirmMapping = async () => {
        if (!mappingStep) return;
        setApplying(true);
        setMappingError('');
        try {
            const { upload } = await api.applyUploadMapping(keys, companyId, mappingStep.upload.file_id, mappingStep.mapping);
            setItems((current) => current.map((item) => (item.upload?.file_id === upload.file_id
                ? { ...item, state: 'done', upload, message: he ? `${upload.rows} מוצרים` : `${upload.rows} products` }
                : item)));
            setNeedsPublish(true);
            await nextPendingMapping(upload.file_id);
            void refreshExisting();
        } catch (err) {
            setMappingError(err instanceof Error ? err.message : String(err));
        } finally {
            setApplying(false);
        }
    };

    const removeUpload = async (upload: api.UploadMeta) => {
        const question = he
            ? `למחוק את "${upload.filename}"? העמודים או המוצרים שנוצרו ממנו יוסרו מהחיפוש.`
            : `Delete "${upload.filename}"? The pages or products made from it leave search.`;
        if (!window.confirm(question)) return;
        try {
            const result = await api.deleteUpload(keys, companyId, upload.file_id);
            onToast(result.deferred ? (result.message || '') : (he ? 'הקובץ נמחק' : 'File deleted'), result.deferred ? 'info' : 'success');
        } catch (err) {
            onToast(err instanceof Error ? err.message : String(err), 'error');
        } finally {
            void refreshExisting();
        }
    };

    const onDrop = (event: DragEvent<HTMLDivElement>) => {
        event.preventDefault();
        setDragging(false);
        addFiles(event.dataTransfer.files);
    };

    const onDropKey = (event: KeyboardEvent<HTMLDivElement>) => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            inputRef.current?.click();
        }
    };

    const sampleValues = (column: number): string => {
        if (!mappingStep) return '';
        return mappingStep.preview.sample.map((row) => row[column]).filter(Boolean).slice(0, 3).join(' · ');
    };

    return (
        <div className="modal-overlay" onClick={() => { if (!mappingStep && !busy) onClose(); }}>
            <div
                className="modal modal-wide"
                role="dialog"
                aria-modal="true"
                aria-labelledby="upload-title"
                style={{ direction: dir }}
                onClick={(event) => event.stopPropagation()}
            >
                <div className="modal-header">
                    <h2 id="upload-title">{he ? `הוספת קבצים: ${indexName}` : `Add files: ${indexName}`}</h2>
                    <button className="modal-close" onClick={onClose} aria-label={he ? 'סגירה' : 'Close'}><Icon name="close" size={15} /></button>
                </div>

                {mappingStep ? (
                    <div>
                        <div className="meta" style={{ marginBottom: 10 }}>
                            {he
                                ? `"${mappingStep.upload.filename}" · ${mappingStep.preview.rows} שורות. בדקו שכל עמודה משויכת לשדה הנכון, ואז הוסיפו לאינדקס.`
                                : `"${mappingStep.upload.filename}" · ${mappingStep.preview.rows} rows. Check each column's field, then add to the index.`}
                        </div>
                        <div className="table-wrap" style={{ maxHeight: 360 }}>
                            <table className="table">
                                <thead>
                                    <tr>
                                        <th>{he ? 'עמודה בקובץ' : 'Column in file'}</th>
                                        <th>{he ? 'שדה במוצר' : 'Product field'}</th>
                                        <th>{he ? 'דוגמאות' : 'Examples'}</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {mappingStep.preview.columns.map((column, position) => (
                                        <tr key={column}>
                                            <td><strong><bdi>{column}</bdi></strong></td>
                                            <td>
                                                <select
                                                    className="select"
                                                    aria-label={he ? `שדה עבור ${column}` : `Field for ${column}`}
                                                    value={mappingStep.mapping[column] || 'specs'}
                                                    onChange={(event) => setMappingStep({
                                                        ...mappingStep,
                                                        mapping: { ...mappingStep.mapping, [column]: event.target.value },
                                                    })}
                                                >
                                                    {mappingStep.preview.fields.map((field) => (
                                                        <option key={field.key} value={field.key}>{field.label}</option>
                                                    ))}
                                                </select>
                                            </td>
                                            <td className="meta"><bdi>{sampleValues(position)}</bdi></td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                        {mappingError && <div className="status-error" role="alert" style={{ marginTop: 8 }}>{mappingError}</div>}
                        <div className="inline" style={{ gap: 8, marginTop: 12 }}>
                            <button className="btn" onClick={confirmMapping} disabled={applying}>
                                {applying ? '...' : (he ? 'הוסף לאינדקס' : 'Add to index')}
                            </button>
                            <button className="btn ghost" onClick={() => { void nextPendingMapping(mappingStep.upload.file_id); }} disabled={applying}>
                                {he ? 'אחר כך' : 'Later'}
                            </button>
                        </div>
                    </div>
                ) : (
                    <>
                        <div
                            className={`upload-drop ${dragging ? 'active' : ''}`}
                            role="button"
                            tabIndex={0}
                            aria-label={he ? 'גררו קבצים לכאן או לחצו לבחירה' : 'Drop files here or click to choose'}
                            onClick={() => inputRef.current?.click()}
                            onKeyDown={onDropKey}
                            onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
                            onDragEnter={(event) => { event.preventDefault(); setDragging(true); }}
                            onDragLeave={() => setDragging(false)}
                            onDrop={onDrop}
                        >
                            <Icon name="upload" size={28} />
                            <strong>{he ? 'גררו קבצים לכאן, או לחצו לבחירה' : 'Drop files here, or click to choose'}</strong>
                            <span className="meta">
                                {kind === 'content'
                                    ? (he ? 'PDF, Word (DOCX), Excel (XLSX), CSV · אפשר כמה קבצים יחד · עד 50MB לקובץ' : 'PDF, Word (DOCX), Excel (XLSX), CSV · several at once · up to 50MB each')
                                    : (he ? 'Excel (XLSX) או CSV · שורה = מוצר · אפשר כמה קבצים יחד' : 'Excel (XLSX) or CSV · one row per product · several at once')}
                            </span>
                            <label>{he ? 'שיוך מדיה למוצר (מזהה או מק״ט, רשות)' : 'Media product identifier or SKU (optional)'}<input className="input" value={productId} disabled={busy} onChange={e => setProductId(e.target.value)} /></label>
                    <input
                                ref={inputRef}
                                type="file"
                                multiple
                                accept={accepted.join(',')}
                                hidden
                                onChange={(event) => { addFiles(event.target.files); event.target.value = ''; }}
                            />
                        </div>

                        {items.length > 0 && (
                            <ul className="upload-list" aria-label={he ? 'קבצים בהעלאה' : 'Files being uploaded'}>
                                {items.map((item) => (
                                    <li key={item.id} className={`upload-item ${item.state}`}>
                                        <Icon name="file" size={16} />
                                        <div className="upload-item-body">
                                            <div className="upload-item-head">
                                                <bdi className="upload-item-name">{item.file.name}</bdi>
                                                <span className="meta">{formatSize(item.file.size)}</span>
                                            </div>
                                            {(item.state === 'uploading' || item.state === 'converting') && (
                                                <div
                                                    className="crawl-progress-track"
                                                    role="progressbar"
                                                    aria-valuemin={0}
                                                    aria-valuemax={100}
                                                    aria-valuenow={Math.round(item.progress * 100)}
                                                    aria-label={item.file.name}
                                                >
                                                    <div className="crawl-progress-fill" style={{ width: `${Math.round(item.progress * 100)}%` }} />
                                                </div>
                                            )}
                                            <div className={item.state === 'error' ? 'status-error' : 'meta'} role={item.state === 'error' ? 'alert' : undefined}>
                                                {statusLabel(item.state)}
                                                {item.state === 'uploading' ? ` · ${Math.round(item.progress * 100)}%` : ''}
                                                {item.message ? ` · ${item.message}` : ''}
                                            </div>
                                        </div>
                                        {item.state === 'needs_mapping' && item.upload && (
                                            <button className="btn btn-xs" onClick={() => { void openMapping(item.upload!); }}>
                                                {he ? 'מיפוי עמודות' : 'Map columns'}
                                            </button>
                                        )}
                                    </li>
                                ))}
                            </ul>
                        )}
                        {publishing && <div className="meta" role="status">{he ? 'מעדכן את החיפוש...' : 'Updating search...'}</div>}

                        <div className="label" style={{ marginTop: 16 }}>{he ? 'קבצים שכבר הועלו לכאן' : 'Files already uploaded here'}</div>
                        {existing.length === 0 ? (
                            <div className="meta">{he ? 'עדיין לא הועלו קבצים.' : 'No files uploaded yet.'}</div>
                        ) : (
                            <div className="table-wrap" style={{ maxHeight: 260 }}>
                                <table className="table">
                                    <thead>
                                        <tr>
                                            <th>{he ? 'קובץ' : 'File'}</th>
                                            <th>{he ? 'מצב' : 'Status'}</th>
                                            <th style={{ textAlign: 'center' }}>{kind === 'content' ? (he ? 'עמודים' : 'Pages') : (he ? 'מוצרים' : 'Products')}</th>
                                            <th>{he ? 'הועלה' : 'Uploaded'}</th>
                                            <th />
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {existing.map((upload) => (
                                            <tr key={upload.file_id}>
                                                <td>
                                                    <bdi>{upload.filename}</bdi>
                                                    <div className="meta">{upload.format.toUpperCase()} · {formatSize(upload.size)}</div>
                                                </td>
                                                <td>
                                                    <span className={`pill ${upload.status === 'ready' ? 'ok' : ''}`}>{statusLabel(upload.status)}</span>
                                                    {upload.error ? <div className="status-error">{upload.error}</div> : null}
                                                </td>
                                                <td style={{ textAlign: 'center' }}>{upload.rows}</td>
                                                <td className="meta">{formatDateTime(upload.uploaded_at, he ? 'he' : 'en')}</td>
                                                <td>
                                                    <div className="inline" style={{ gap: 6, justifyContent: 'flex-end' }}>
                                                        {upload.status === 'needs_mapping' && (
                                                            <button className="btn btn-xs" onClick={() => { void openMapping(upload); }}>{he ? 'מיפוי' : 'Map'}</button>
                                                        )}
                                                        <button className="btn ghost btn-xs" aria-label={he ? `מחק ${upload.filename}` : `Delete ${upload.filename}`} onClick={() => { void removeUpload(upload); }}>
                                                            <Icon name="trash" size={14} />
                                                        </button>
                                                    </div>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </>
                )}
            </div>
        </div>
    );
}
