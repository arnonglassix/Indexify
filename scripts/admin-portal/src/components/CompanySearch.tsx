import { MediaCitationLink } from './MediaKnowledge';
import { useState } from 'react';
import type { Company, ApiKeys, SearchResult, SearchResponse } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { VectorSearchSandbox } from './VectorSearchSandbox';
import { ProductResultsTable, type ProductTableRow } from './ProductResultsTable';
import { PageMatchesTable, type PageTableRow } from './PageMatchesTable';
import { isPage, toPageRows } from '../searchResultGroups';
import { CompanyLearning } from './CompanyLearning';
import { useCuration } from '../hooks/useCuration';

interface CompanySearchProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

function normalize(value: unknown): string {
    return String(value ?? '').trim().toLowerCase();
}

function nestedField(source: Record<string, unknown> | undefined, key: string): string {
    if (!source) return '';
    return normalize(source[key]);
}

function lookupResultField(item: SearchResult, key: string): string {
    const direct = normalize((item as unknown as Record<string, unknown>)[key]);
    if (direct) return direct;
    const fromData = nestedField(item.data, key);
    if (fromData) return fromData;
    return nestedField(item.row, key);
}

function dedupeKey(item: SearchResult): string {
    // Several passages of one page share its URL. Each is a separate answer -- the
    // price can be the third passage of a page -- so they are kept and grouped later.
    if (isPage(item)) return `page|${item.doc_id || `${lookupResultField(item, 'url')}|${normalize(item.snippet || item.description)}`}`;
    const vendor = lookupResultField(item, 'vendor');
    const catalog = lookupResultField(item, 'catalog_number');
    const sku = lookupResultField(item, 'sku');
    const mpn = lookupResultField(item, 'mpn');
    if (catalog || sku || mpn) return `${vendor}|id|${catalog}|${sku}|${mpn}`;
    const url = lookupResultField(item, 'url').split('?')[0].replace(/\/+$/, '');
    if (url) return `${vendor}|url|${url}`;
    const productName = lookupResultField(item, 'product_name');
    const brand = lookupResultField(item, 'brand');
    const model = lookupResultField(item, 'model');
    return `${vendor}|name|${productName}|${brand}|${model}`;
}

function dedupeResults(items: SearchResult[], seen?: Set<string>): SearchResult[] {
    const localSeen = seen ?? new Set<string>();
    const out: SearchResult[] = [];
    for (const item of items) {
        const key = dedupeKey(item);
        if (localSeen.has(key)) continue;
        localSeen.add(key);
        out.push(item);
    }
    return out;
}

function pickList(data: SearchResponse, kind: 'primary' | 'related'): SearchResult[] {
    if (kind === 'primary') {
        return data.results || data.primary_products || data.rows || [];
    }
    return data.related || data.related_products || [];
}

function toTableRows(items: SearchResult[]): ProductTableRow[] {
    return items.map((item) => {
        const nested = (item.data || item.row || {}) as Record<string, unknown>;
        return {
            vendor: item.vendor || String(nested.vendor || ''),
            score: item.score,
            matched: item.matched_fields,
            data: {
                ...nested,
                product_name: item.product_name || nested.product_name,
                catalog_number: item.catalog_number || nested.catalog_number,
                sku: item.sku || nested.sku,
                mpn: item.mpn || nested.mpn,
                image_url: item.image_url || nested.image_url,
                url: item.url || nested.url,
                product_description: item.description || item.snippet || item.description_snippet || nested.product_description,
            },
        };
    });
}

type KindFilter = 'all' | 'product' | 'page';

export function CompanySearch({ company, keys, onToast }: CompanySearchProps) {
    const { t, lang, dir } = useI18n();
    const he = lang === 'he';
    const kinds = company.data_types?.length ? company.data_types : ['catalog', 'content'];
    const usesCatalog = kinds.includes('catalog');
    const usesContent = kinds.includes('content');
    const [kindFilter, setKindFilter] = useState<KindFilter>('all');
    const [query, setQuery] = useState('');
    const [vendors, setVendors] = useState('');
    const [topK, setTopK] = useState(8);
    const [relatedK, setRelatedK] = useState(4);
    const [mode, setMode] = useState<'recommend' | 'agent'>('recommend');
    const [primary, setPrimary] = useState<SearchResult[]>([]);
    const [related, setRelated] = useState<SearchResult[]>([]);
    const [searching, setSearching] = useState(false);
    const [pane, setPane] = useState<'catalog' | 'vector'>('catalog');
    const [searchError, setSearchError] = useState('');
    const [searchedQuery, setSearchedQuery] = useState('');

    const onSearch = async () => {
        if (!query.trim()) {
            onToast(lang === 'he' ? 'אנא הזן שאילתת חיפוש תחילה' : 'Enter a search query first', 'error');
            return;
        }
        setSearching(true);
        setSearchError('');
        setPrimary([]);
        setRelated([]);
        setKindFilter('all');
        onToast(lang === 'he' ? 'מחפש...' : 'Searching...', 'info');
        try {
            const res = await api.runSearch(keys, company.company_id, mode, query, vendors, topK, relatedK);
            const d = res.data;
            setSearchedQuery(query.trim());
            const primaryUnique = dedupeResults(pickList(d, 'primary'));
            const relatedUnique = mode === 'agent'
                ? []
                : dedupeResults(pickList(d, 'related'), new Set(primaryUnique.map(dedupeKey)));
            setPrimary(primaryUnique);
            setRelated(relatedUnique);
            const found = primaryUnique.filter((item) => !isPage(item)).length + toPageRows(primaryUnique.filter(isPage)).length;
            onToast(lang === 'he' ? `נמצאו ${found} תוצאות` : `Found ${found} results`, 'success');
        } catch (err: unknown) {
            const message = err instanceof Error ? err.message : String(err);
            setSearchError(message);
            onToast(`Error: ${message}`, 'error');
        } finally {
            setSearching(false);
        }
    };

    // A wrong answer can be removed or corrected right where it was found; the search
    // then runs again so the result shows the change.
    const curate = useCuration(keys, company.company_id, onToast, onSearch);
    const curateProduct = (row: ProductTableRow, action: api.CurationAction, fields?: Record<string, string>) =>
        curate({ kind: 'product', key: api.productKey(row.data), action, fields, label: String(row.data.product_name || ''), vendor: row.vendor });
    const curatePage = (row: PageTableRow, action: 'remove' | 'edit', fields?: { title: string; markdown: string }) =>
        curate({ kind: 'page', key: row.url, action, fields, label: row.title, vendor: row.vendor });
    const loadPageText = async (row: PageTableRow) => {
        const page = await api.loadCrawlerPageText(keys, company.company_id, row.url);
        return { title: page.data.title || row.title, markdown: page.data.markdown || '', lang: page.data.lang };
    };

    // Products and pages answer differently, so each gets the table that fits it; the
    // kind holding the best match comes first.
    const renderResults = (label: string, items: SearchResult[]) => {
        const products = kindFilter === 'page' ? [] : items.filter((item) => !isPage(item) && item.doc_type !== 'media');
        const isPresentation = (item: SearchResult) => item.citations?.some(citation => citation.presentation_id);
        const pages = kindFilter === 'product' ? [] : toPageRows(items.filter(item => isPage(item) && !isPresentation(item)));
        const media = items.filter(item => item.doc_type === 'media' || (isPage(item) && isPresentation(item) && kindFilter !== 'product'));
        if (!products.length && !pages.length && !media.length) return null;
        const productBlock = products.length ? (
            <div className="section" style={{ marginTop: 14 }}>
                <div className="label">{label} · {he ? 'מוצרים' : 'Products'} ({products.length})</div>
                <ProductResultsTable rows={toTableRows(products)} showScore onCurate={api.canAny('curate') ? curateProduct : undefined} />
            </div>
        ) : null;
        const pageBlock = pages.length ? (
            <div className="section" style={{ marginTop: 14 }}>
                <div className="label">{label} · {he ? 'דפי מידע' : 'Pages'} ({pages.length})</div>
                <PageMatchesTable rows={pages} query={searchedQuery} showScore onCurate={api.canAny('curate') ? curatePage : undefined} loadText={loadPageText} />
            </div>
        ) : null;
        const pagesFirst = pages.length > 0 && (!products.length || (pages[0].score ?? 0) >= (products[0].score ?? 0));
        return <>{pagesFirst ? <>{pageBlock}{productBlock}</> : <>{productBlock}{pageBlock}</>}{media.length > 0 && <section className="section"><h3>{he ? 'ידע מתוך מצגות, תמונות וסרטונים' : 'Knowledge from presentations, images and videos'}</h3>{media.map(item => <article className="card" key={item.doc_id}><strong>{item.product_name}</strong><p style={{ whiteSpace: 'pre-wrap' }}>{item.description || item.snippet}</p>{item.citations?.map((citation, n) => <div key={n}><MediaCitationLink citation={citation} keys={keys} companyId={company.company_id} />{citation.source_url.startsWith('http') && <a href={citation.source_url} target="_blank" rel="noopener noreferrer">{he ? 'מקור' : 'Source'}</a>}</div>)}</article>)}</section>}</>;
    };

    return (
        <div style={{ direction: dir }}>
            <CompanyLearning companyId={company.company_id} keys={keys} query={query} />
            <div className="subtabs">
                <button className={`subtab ${pane === 'catalog' ? 'active' : ''}`} onClick={() => setPane('catalog')}>{t.subtabCatalog}</button>
                <button className={`subtab ${pane === 'vector' ? 'active' : ''}`} onClick={() => setPane('vector')}>{t.subtabVector}</button>
            </div>
            {pane === 'vector' ? (
                <VectorSearchSandbox activeCompany={company} apiKeys={keys} showToast={onToast} />
            ) : (
                <>
            <div className="section-title">
                {usesCatalog && usesContent
                    ? (he ? `חיפוש בקטלוג ובמקורות הידע: ${company.name}` : `Catalog & content search: ${company.name}`)
                    : usesContent
                        ? (he ? `חיפוש במקורות הידע: ${company.name}` : `Content search: ${company.name}`)
                        : (he ? `חיפוש בקטלוג: ${company.name}` : `Catalog Search: ${company.name}`)}
            </div>

            <div className="card">
                {searchError && <p className="status-error" role="alert">{searchError}</p>}
                <div className="search-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '12px' }}>
                    <div>
                        <div className="label">{lang === 'he' ? 'שאילתת חיפוש' : 'Query'}</div>
                        <input
                            className="input"
                            placeholder={usesCatalog && usesContent
                                ? (he ? 'חפשו מוצר או שאלו שאלה...' : 'Search a product or ask a question...')
                                : usesContent
                                    ? (he ? 'שאלו שאלה, למשל: כמה עולה מנוי?' : 'Ask a question, e.g. how much is a subscription?')
                                    : (he ? 'חפש מוצרים, רופאים, חלפים...' : 'Search products, doctors...')}
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') onSearch(); }}
                        />
                    </div>
                    {usesCatalog ? (
                    <div>
                        <div className="label">{lang === 'he' ? 'ספק / מותג' : 'Brand / Vendor'}</div>
                        <input
                            className="input"
                            placeholder={lang === 'he' ? 'אופציונלי' : 'Optional'}
                            value={vendors}
                            onChange={(e) => setVendors(e.target.value)}
                        />
                    </div>
                    ) : null}
                    <div>
                        <div className="label">{lang === 'he' ? 'מצב חיפוש' : 'Search Mode'}</div>
                        <select
                            className="input select"
                            value={mode}
                            onChange={(e) => setMode(e.target.value as 'recommend' | 'agent')}
                        >
                            <option value="recommend">{lang === 'he' ? 'המלצה היברידית' : 'Recommend'}</option>
                            <option value="agent">{lang === 'he' ? 'חיפוש סוכן מדויק' : 'Agent Search'}</option>
                        </select>
                    </div>
                    <div>
                        <div className="label">Top K</div>
                        <input
                            className="input"
                            type="number"
                            value={topK}
                            min={1}
                            max={100}
                            onChange={(e) => setTopK(Number(e.target.value))}
                        />
                    </div>
                    {usesCatalog ? (
                    <div>
                        <div className="label">Related K</div>
                        <input
                            className="input"
                            type="number"
                            value={relatedK}
                            min={0}
                            max={50}
                            onChange={(e) => setRelatedK(Number(e.target.value))}
                        />
                    </div>
                    ) : null}
                    <div style={{ alignSelf: 'end' }}>
                        <button className="btn" onClick={onSearch} disabled={searching} style={{ width: '100%' }}>
                            {searching ? '...' : t.btnSearch}
                        </button>
                    </div>
                </div>
            </div>

            {(!searching && primary.length === 0 && related.length === 0) ? (
                <div className="card" style={{ marginTop: 16, textAlign: 'center', padding: '40px', color: 'var(--muted)' }}>
                    {searchError
                        ? (lang === 'he' ? 'החיפוש לא הושלם' : 'Search did not complete')
                        : searchedQuery
                            ? (usesContent
                                ? (he ? `לא נמצאו תוצאות עבור "${searchedQuery}"` : `No results found for "${searchedQuery}"`)
                                : (he ? `לא נמצאו מוצרים עבור "${searchedQuery}"` : `No products found for "${searchedQuery}"`))
                            : (lang === 'he' ? 'הזן שאילתת חיפוש לצפייה בתוצאות' : 'Run a search to see results here')}
                </div>
            ) : (
                <>
                    {primary.some(isPage) && primary.some((item) => !isPage(item)) ? (
                        <div className="subtabs" role="group" aria-label={he ? 'סוג תוצאה' : 'Result type'} style={{ marginTop: 14 }}>
                            {([
                                ['all', he ? 'הכל' : 'All'],
                                ['page', he ? 'דפי מידע' : 'Pages'],
                                ['product', he ? 'מוצרים' : 'Products'],
                            ] as [KindFilter, string][]).map(([value, label]) => (
                                <button key={value} className={`subtab ${kindFilter === value ? 'active' : ''}`} aria-pressed={kindFilter === value} onClick={() => setKindFilter(value)}>
                                    {label}
                                </button>
                            ))}
                        </div>
                    ) : null}
                    {renderResults(he ? 'תוצאות' : 'Results', primary)}
                    {renderResults(he ? 'קשורים' : 'Related', related)}
                </>
            )}
                </>
            )}
        </div>
    );
}
