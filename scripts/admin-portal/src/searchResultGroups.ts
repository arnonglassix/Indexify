import type { SearchResult } from './types';
import type { PageTableRow } from './components/PageMatchesTable';

/** Passages are stored as Markdown; show them as readable text. */
export function plainText(markdown: string): string {
    return markdown
        .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
        .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
        .replace(/[*_`#>|]+/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
}

/** A result that is one passage of a content page, rather than a catalog product. */
export function isPage(item: Pick<SearchResult, 'doc_type'>): boolean {
    return item.doc_type === 'page';
}

interface PassageSource {
    url?: string;
    product_name?: string;
    doc_id?: string;
    vendor?: string;
    score?: number;
    description?: string;
    snippet?: string;
    description_snippet?: string;
}

/** Group page passages by page, in the order the search ranked them. */
export function toPageRows(items: PassageSource[]): PageTableRow[] {
    const byPage = new Map<string, PageTableRow>();
    for (const item of items) {
        const url = item.url || '';
        const key = url.split('#')[0] || item.product_name || item.doc_id || String(byPage.size);
        const text = item.description || item.snippet || item.description_snippet || '';
        let row = byPage.get(key);
        if (!row) {
            row = { url, title: item.product_name || '', vendor: item.vendor || '', score: item.score, passages: [] };
            byPage.set(key, row);
        }
        if (text && !row.passages.some((passage) => passage.text === text)) row.passages.push({ text, score: item.score });
        row.score = Math.max(row.score ?? 0, item.score ?? 0);
    }
    return [...byPage.values()];
}
