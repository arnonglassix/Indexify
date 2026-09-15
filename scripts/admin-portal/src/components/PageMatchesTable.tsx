import { useState, type ReactNode } from 'react';
import { useI18n } from '../i18n';
import { plainText } from '../searchResultGroups';
import { Icon } from './icons';
import { PageEditDialog, type PageText } from './PageEditDialog';

export interface PagePassage {
    text: string;
    score?: number;
}

/** One content page in search results, with every passage of it the search matched. */
export interface PageTableRow {
    url: string;
    title: string;
    vendor: string;
    score?: number;
    passages: PagePassage[];
}

interface PageMatchesTableProps {
    rows: PageTableRow[];
    query?: string;
    showScore?: boolean;
    /** Removes or edits a page from here. Without it the table is read-only. */
    onCurate?: (row: PageTableRow, action: 'remove' | 'edit', fields?: { title: string; markdown: string }) => Promise<void>;
    /** Fetches a page's full text for editing. */
    loadText?: (row: PageTableRow) => Promise<PageText>;
}

const VISIBLE_PASSAGES = 2;

function escapeRegExp(value: string): string {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** Mark the query's words inside a passage, so the reader sees why it matched. */
function highlight(text: string, query: string): ReactNode {
    const terms = query.split(/\s+/).map((term) => term.trim()).filter((term) => term.length >= 2);
    if (!terms.length) return text;
    const pattern = new RegExp(`(${terms.map(escapeRegExp).join('|')})`, 'gi');
    return text.split(pattern).map((part, index) => (index % 2 === 1 ? <mark key={index}>{part}</mark> : part));
}

function hostOf(url: string): string {
    try {
        return new URL(url).host;
    } catch {
        return '';
    }
}

export function PageMatchesTable({ rows, query = '', showScore = false, onCurate, loadText }: PageMatchesTableProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [expanded, setExpanded] = useState<Set<string>>(new Set());
    const [editing, setEditing] = useState<PageTableRow | null>(null);
    const [working, setWorking] = useState(false);

    const remove = async (row: PageTableRow) => {
        if (!onCurate || !window.confirm(he
            ? `להסיר את "${row.title || row.url}" מהחיפוש? הדף יישאר מחוץ לחיפוש גם בסחיבות הבאות, עד שתשחזרו אותו.`
            : `Remove "${row.title || row.url}" from search? It stays out through later crawls until restored.`)) return;
        setWorking(true);
        try {
            await onCurate(row, 'remove');
        } catch {
            // Reported by the caller.
        } finally {
            setWorking(false);
        }
    };

    const toggle = (key: string) => setExpanded((prev) => {
        const next = new Set(prev);
        if (next.has(key)) next.delete(key); else next.add(key);
        return next;
    });

    return (
        <div className="table-scroll">
            <table className="product-table">
                <thead>
                    <tr>
                        <th>#</th>
                        {showScore ? <th>{he ? 'ציון' : 'Score'}</th> : null}
                        <th>{he ? 'מקור' : 'Source'}</th>
                        <th>{he ? 'דף' : 'Page'}</th>
                        <th>{he ? 'קטעים תואמים' : 'Matching passages'}</th>
                        {onCurate ? <th>{he ? 'פעולות' : 'Actions'}</th> : null}
                    </tr>
                </thead>
                <tbody>
                    {rows.map((row, index) => {
                        const key = row.url || row.title || String(index);
                        const open = expanded.has(key);
                        const passages = open ? row.passages : row.passages.slice(0, VISIBLE_PASSAGES);
                        return (
                            <tr key={key}>
                                <td className="num-cell">{index + 1}</td>
                                {showScore ? <td>{row.score ?? '—'}</td> : null}
                                <td className="index-cell"><span className="chip">{row.vendor || '—'}</span></td>
                                <td style={{ minWidth: 180 }}>
                                    <div className="product-name">
                                        {row.url
                                            ? <a href={row.url} target="_blank" rel="noopener noreferrer">{row.title || row.url}</a>
                                            : (row.title || '—')}
                                    </div>
                                    {row.url ? <div className="product-meta">{hostOf(row.url)}</div> : null}
                                </td>
                                <td style={{ minWidth: 320 }}>
                                    {passages.map((passage, passageIndex) => (
                                        <p
                                            key={passageIndex}
                                            className={open ? undefined : 'clamp-2'}
                                            style={{ margin: passageIndex ? '8px 0 0' : 0, lineHeight: 1.5 }}
                                        >
                                            {highlight(plainText(passage.text), query)}
                                        </p>
                                    ))}
                                    {row.passages.length > VISIBLE_PASSAGES || open ? (
                                        <button className="btn ghost btn-xs" style={{ marginTop: 6 }} onClick={() => toggle(key)} aria-expanded={open}>
                                            {open
                                                ? (he ? 'הצג פחות' : 'Show less')
                                                : (he ? `הצג את כל הקטעים (${row.passages.length})` : `Show all passages (${row.passages.length})`)}
                                        </button>
                                    ) : null}
                                </td>
                                {onCurate ? (
                                    <td>
                                        <div className="inline" style={{ gap: 6, flexWrap: 'nowrap' }}>
                                            {loadText && row.url ? (
                                                <button className="btn ghost btn-xs" disabled={working} title={he ? 'ערוך' : 'Edit'}
                                                        aria-label={he ? `ערוך ${row.title || row.url}` : `Edit ${row.title || row.url}`}
                                                        onClick={() => setEditing(row)}>
                                                    <Icon name="edit" size={14} />
                                                </button>
                                            ) : null}
                                            <button className="btn ghost btn-xs" disabled={working || !row.url} title={he ? 'הסר מהחיפוש' : 'Remove from search'}
                                                    aria-label={he ? `הסר מהחיפוש: ${row.title || row.url}` : `Remove from search: ${row.title || row.url}`}
                                                    onClick={() => { void remove(row); }}>
                                                <Icon name="trash" size={14} />
                                            </button>
                                        </div>
                                    </td>
                                ) : null}
                            </tr>
                        );
                    })}
                </tbody>
            </table>
            {editing && onCurate && loadText ? (
                <PageEditDialog
                    heading={editing.title || editing.url}
                    load={() => loadText(editing)}
                    save={(fields) => onCurate(editing, 'edit', fields)}
                    onClose={() => setEditing(null)}
                />
            ) : null}
        </div>
    );
}
