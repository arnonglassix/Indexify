import type { CrawledPageRow } from './api';

/** A whole PDF or uploaded file, shown as one row whose sections open beneath it. */
export interface PageDocument {
    key: string;
    name: string;
    vendor: string;
    kind: 'pdf' | 'file';
    rows: CrawledPageRow[];
    words: number;
    tables: number;
    images: number;
    removed: number;
    status?: 'new' | 'updated' | 'unchanged';
}

export type PageListItem = { type: 'page'; row: CrawledPageRow } | { type: 'document'; doc: PageDocument };

export type PageSort = 'source' | 'changed' | 'words';

export function isPdfRow(row: CrawledPageRow): boolean {
    return Boolean(row.data.is_pdf) || row.data.source === 'pdf' || /\.pdf(?:$|[?#])/i.test(row.data.url || '');
}

/** The file a page belongs to, or null for an ordinary web page. */
export function documentKey(row: CrawledPageRow): string | null {
    if (row.data.capture_url) return null;
    const url = row.data.url || '';
    if (url.startsWith('upload://') || isPdfRow(row)) return url.split('#')[0];
    return null;
}

/** Where a section sits in its file: "#page=16", "#section-2", "#sheet-1". */
export function sectionNumber(url: string): number {
    const match = /#(?:page=|section-|sheet-)(\d+)/.exec(url || '');
    return match ? Number(match[1]) : 0;
}

function fileName(key: string, rows: CrawledPageRow[]): string {
    const named = rows.find((row) => row.data.source_file)?.data.source_file;
    if (named) return named;
    const last = key.split('/').filter(Boolean).pop() || key;
    try {
        return decodeURIComponent(last);
    } catch {
        return last;
    }
}

function combinedStatus(rows: CrawledPageRow[]): PageDocument['status'] {
    const statuses = rows.map((row) => row.data.crawl_status);
    if (statuses.some((status) => !status)) return undefined;
    if (statuses.every((status) => status === 'new')) return 'new';
    if (statuses.some((status) => status === 'new' || status === 'updated')) return 'updated';
    return 'unchanged';
}

function matches(row: CrawledPageRow, needle: string): boolean {
    const { title, url, source_file: file } = row.data;
    return [title, url, file, row.vendor].some((value) => String(value || '').toLocaleLowerCase().includes(needle));
}

const CHANGE_RANK: Record<string, number> = { new: 0, updated: 1 };

function itemName(item: PageListItem): string {
    return item.type === 'document' ? item.doc.name : (item.row.data.title || item.row.data.url || '');
}

function itemVendor(item: PageListItem): string {
    return item.type === 'document' ? item.doc.vendor : item.row.vendor;
}

function itemWords(item: PageListItem): number {
    return item.type === 'document' ? item.doc.words : Number(item.row.data.word_count || 0);
}

function itemChange(item: PageListItem): { rank: number; at: number } {
    const rows = item.type === 'document' ? item.doc.rows : [item.row];
    const status = item.type === 'document' ? item.doc.status : item.row.data.crawl_status;
    return { rank: CHANGE_RANK[status || ''] ?? 2, at: Math.max(0, ...rows.map((row) => Number(row.data.changed_at || 0))) };
}

/** The table's rows: files grouped with their sections in order, filtered by a search
 *  text and sorted. A file whose name matches keeps all its sections; otherwise only
 *  the sections that match are kept. */
export function buildPageList(rows: CrawledPageRow[], options: { query?: string; sort?: PageSort; locale?: string } = {}): PageListItem[] {
    const needle = (options.query || '').trim().toLocaleLowerCase();
    const groups = new Map<string, CrawledPageRow[]>();
    const items: PageListItem[] = [];
    for (const row of rows) {
        const key = documentKey(row);
        if (!key) {
            if (!needle || matches(row, needle)) items.push({ type: 'page', row });
            continue;
        }
        if (!groups.has(key)) {
            groups.set(key, []);
            items.push({ type: 'document', doc: { key } as PageDocument });
        }
        groups.get(key)!.push(row);
    }

    const result: PageListItem[] = [];
    for (const item of items) {
        if (item.type === 'page') {
            result.push(item);
            continue;
        }
        const all = [...(groups.get(item.doc.key) || [])].sort((a, b) => sectionNumber(a.data.url) - sectionNumber(b.data.url));
        const name = fileName(item.doc.key, all);
        const kept = !needle || name.toLocaleLowerCase().includes(needle) ? all : all.filter((row) => matches(row, needle));
        if (!kept.length) continue;
        result.push({
            type: 'document',
            doc: {
                key: item.doc.key,
                name,
                vendor: kept[0].vendor,
                kind: kept.some(isPdfRow) ? 'pdf' : 'file',
                rows: kept,
                words: kept.reduce((sum, row) => sum + Number(row.data.word_count || 0), 0),
                tables: kept.reduce((sum, row) => sum + Number(row.data.tables || 0), 0),
                images: kept.reduce((sum, row) => sum + (row.data.images?.length || 0), 0),
                removed: kept.filter((row) => row.data.curation?.state === 'removed').length,
                status: combinedStatus(kept),
            },
        });
    }

    const collator = new Intl.Collator(options.locale || undefined, { numeric: true, sensitivity: 'base' });
    const sort = options.sort || 'source';
    return result.sort((a, b) => {
        if (sort === 'changed') {
            const left = itemChange(a);
            const right = itemChange(b);
            return left.rank - right.rank || right.at - left.at || collator.compare(itemName(a), itemName(b));
        }
        if (sort === 'words') return itemWords(b) - itemWords(a) || collator.compare(itemName(a), itemName(b));
        return collator.compare(itemVendor(a), itemVendor(b))
            // Files first within a source: they hold many sections each.
            || Number(b.type === 'document') - Number(a.type === 'document')
            || collator.compare(itemName(a), itemName(b));
    });
}
