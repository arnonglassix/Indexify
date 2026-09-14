import { useState, type ReactNode } from 'react';
import { useI18n } from '../i18n';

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
}

const VISIBLE_PASSAGES = 2;

/** Passages are stored as Markdown; show them as readable text. */
function plainText(markdown: string): string {
    return markdown
        .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
        .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
        .replace(/[*_`#>|]+/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
}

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

export function PageMatchesTable({ rows, query = '', showScore = false }: PageMatchesTableProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [expanded, setExpanded] = useState<Set<string>>(new Set());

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
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
}
