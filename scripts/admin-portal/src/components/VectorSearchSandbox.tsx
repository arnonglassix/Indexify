import { useState, useCallback } from 'react';
import { Icon } from './icons';
import type { Company, ApiKeys } from '../types';
import { PageMatchesTable } from './PageMatchesTable';
import { isPage, toPageRows } from '../searchResultGroups';

interface VectorSearchSandboxProps {
    activeCompany: Company | null;
    apiKeys: ApiKeys;
    showToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

interface VectorProduct {
    doc_id: string;
    product_name: string;
    vendor: string;
    sku?: string;
    mpn?: string;
    url?: string;
    image_url?: string;
    description?: string;
    snippet?: string;
    specs?: Record<string, unknown>;
    score?: number;
    matched_fields?: string[];
    doc_type?: 'product' | 'page';
}

export function VectorSearchSandbox({ activeCompany, apiKeys, showToast }: VectorSearchSandboxProps) {
    const [query, setQuery] = useState('');
    const [brandHint, setBrandHint] = useState('');
    // The score is a hybrid rank (vector + full text), not a similarity percentage. A
    // default floor of 30 silently hid good answers: FreeTV's price passages score ~26.
    const [minSimilarity, setMinSimilarity] = useState(0);
    const [lastQuery, setLastQuery] = useState('');
    const [loading, setLoading] = useState(false);
    const [results, setResults] = useState<VectorProduct[]>([]);
    const [related, setRelated] = useState<VectorProduct[]>([]);
    const [selectedProduct, setSelectedProduct] = useState<VectorProduct | null>(null);

    const handleSearch = useCallback(async (e?: React.FormEvent) => {
        if (e) e.preventDefault();
        if (!query.trim()) return;

        setLoading(true);
        try {
            const baseUrl = 'http://127.0.0.1:8777';
            const endpoint = activeCompany
                ? `${baseUrl}/v1/company/${activeCompany.company_id}/agent/search`
                : `${baseUrl}/api/v1/search`;

            const params = new URLSearchParams({
                q: query.trim(),
                limit: '20',
            });
            if (brandHint.trim()) params.append('brand_hint', brandHint.trim());

            const headers: Record<string, string> = {
                'Content-Type': 'application/json',
            };
            if (apiKeys.apiKey) headers['x-api-key'] = apiKeys.apiKey;
            if (activeCompany) headers['x-company-id'] = activeCompany.company_id;

            const res = await fetch(`${endpoint}?${params.toString()}`, { headers });
            if (!res.ok) {
                throw new Error(`Search request failed with HTTP ${res.status}`);
            }
            const data = await res.json();
            const rawResults: VectorProduct[] = data.results || data.primary_products || [];
            const filtered = rawResults.filter(p => (p.score || 0) >= minSimilarity);
            setResults(filtered);
            setLastQuery(query.trim());
            setRelated(data.related || data.related_products || []);
            const pageCount = toPageRows(filtered.filter(isPage)).length;
            const productCount = filtered.filter((p) => !isPage(p)).length;
            showToast(`Found ${productCount} products and ${pageCount} pages`, 'success');
        } catch (err) {
            showToast(err instanceof Error ? err.message : 'Search failed', 'error');
        } finally {
            setLoading(false);
        }
    }, [query, brandHint, minSimilarity, activeCompany, apiKeys, showToast]);

    return (
        <div className="section">
            <div className="section-header">
                <div>
                    <h2> Indexify PGVector Search Sandbox</h2>
                    <p className="section-desc">
                        Test dense vector embeddings, cosine semantic similarity, and hybrid RRF rankings in real time.
                        {activeCompany && <span> (Company: <strong>{activeCompany.name}</strong>)</span>}
                    </p>
                </div>
            </div>

            {/* Search Bar Form */}
            <form onSubmit={handleSearch} style={{ display: 'flex', gap: 12, marginBottom: 20, flexWrap: 'wrap' }}>
                <input
                    className="input"
                    style={{ flex: '1 1 300px' }}
                    placeholder="Search query (e.g. anti-cut gloves for chemical assembly, ANSI Z87 goggles, lockout)..."
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
                <input
                    className="input"
                    style={{ width: 160 }}
                    placeholder="Brand / Vendor hint..."
                    value={brandHint}
                    onChange={(e) => setBrandHint(e.target.value)}
                />
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '0 8px', background: 'rgba(255,255,255,0.05)', borderRadius: 6 }}>
                    <span style={{ fontSize: 12, opacity: 0.8 }}>Min score:</span>
                    <input
                        type="range"
                        min="0"
                        max="90"
                        step="5"
                        value={minSimilarity}
                        onChange={(e) => setMinSimilarity(Number(e.target.value))}
                    />
                    <span style={{ fontSize: 12, fontWeight: 'bold' }}>{minSimilarity}</span>
                </div>
                <button type="submit" className="btn btn-primary" disabled={loading || !query.trim()}>
                    {loading ? 'Searching...' : 'Vector Search'}
                </button>
            </form>

            {/* Main Content Layout */}
            <div style={{ display: 'grid', gridTemplateColumns: selectedProduct ? '1fr 380px' : '1fr', gap: 20 }}>
                {/* Results List */}
                <div>
                    {results.length === 0 && !loading && (
                        <div style={{ padding: 40, textAlign: 'center', background: 'rgba(255,255,255,0.02)', borderRadius: 8, border: '1px dashed rgba(255,255,255,0.1)' }}>
                                                        <h3 style={{ marginTop: 12 }}>No vector results to display</h3>
                            <p style={{ opacity: 0.7, fontSize: 14 }}>Enter a search term above to query the PGVector index.</p>
                        </div>
                    )}

                    {results.some(isPage) && (
                        <div style={{ marginBottom: 16 }}>
                            <h3 style={{ fontSize: 15, margin: '0 0 8px' }}>Pages ({toPageRows(results.filter(isPage)).length})</h3>
                            <PageMatchesTable rows={toPageRows(results.filter(isPage))} query={lastQuery} showScore />
                        </div>
                    )}

                    <div style={{ display: 'grid', gap: 12 }}>
                        {results.filter((p) => !isPage(p)).map((p) => {
                            const isSelected = selectedProduct?.doc_id === p.doc_id;
                            const score = p.score || 0;
                            const scoreColor = score >= 75 ? '#10b981' : score >= 50 ? '#3b82f6' : '#f59e0b';

                            return (
                                <div
                                    key={p.doc_id}
                                    onClick={() => setSelectedProduct(p)}
                                    style={{
                                        display: 'flex',
                                        gap: 16,
                                        padding: 16,
                                        background: isSelected ? 'rgba(59, 130, 246, 0.15)' : 'rgba(255,255,255,0.03)',
                                        border: isSelected ? '1px solid #3b82f6' : '1px solid rgba(255,255,255,0.08)',
                                        borderRadius: 8,
                                        cursor: 'pointer',
                                        transition: 'all 0.2s',
                                    }}
                                >
                                    {p.image_url ? (
                                        <img
                                            src={p.image_url}
                                            alt={p.product_name}
                                            style={{ width: 80, height: 80, objectFit: 'contain', background: '#fff', borderRadius: 6, padding: 4 }}
                                            onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }}
                                        />
                                    ) : (
                                        <div style={{ width: 80, height: 80, background: 'rgba(255,255,255,0.05)', borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 24 }}>
                                            
                                        </div>
                                    )}

                                    <div style={{ flex: 1, minWidth: 0 }}>
                                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                                            <div>
                                                <span style={{ fontSize: 11, fontWeight: 'bold', textTransform: 'uppercase', color: '#60a5fa', background: 'rgba(96,165,250,0.1)', padding: '2px 6px', borderRadius: 4 }}>
                                                    {p.vendor}
                                                </span>
                                                <h4 style={{ margin: '6px 0 4px', fontSize: 16 }}>{p.product_name}</h4>
                                            </div>
                                            <div style={{ textAlign: 'right' }}>
                                                <span style={{ display: 'inline-block', padding: '3px 8px', borderRadius: 12, background: scoreColor, color: '#fff', fontSize: 12, fontWeight: 'bold' }}>
                                                    {score} score
                                                </span>
                                            </div>
                                        </div>

                                        {p.sku && <div style={{ fontSize: 12, opacity: 0.7, marginBottom: 4 }}>SKU: <code>{p.sku}</code></div>}
                                        <p style={{ fontSize: 13, opacity: 0.85, margin: '4px 0 8px', lineHeight: 1.4 }}>
                                            {p.snippet || p.description || 'No description available'}
                                        </p>

                                        {p.matched_fields && p.matched_fields.length > 0 && (
                                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                                {p.matched_fields.map((m, i) => (
                                                    <span key={i} style={{ fontSize: 10, background: 'rgba(255,255,255,0.08)', padding: '1px 6px', borderRadius: 4 }}>
                                                        {m}
                                                    </span>
                                                ))}
                                            </div>
                                        )}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                </div>

                {/* Selected Product Inspector */}
                {selectedProduct && (
                    <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, padding: 16, height: 'fit-content' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                            <h3 style={{ fontSize: 16, margin: 0 }}> Product Specs</h3>
                            <button className="btn" style={{ padding: '2px 8px', fontSize: 12 }} onClick={() => setSelectedProduct(null)}><Icon name="close" size={13} /></button>
                        </div>

                        {selectedProduct.image_url && (
                            <img
                                src={selectedProduct.image_url}
                                alt={selectedProduct.product_name}
                                style={{ width: '100%', height: 160, objectFit: 'contain', background: '#fff', borderRadius: 6, padding: 8, marginBottom: 12 }}
                            />
                        )}

                        <h4 style={{ margin: '0 0 6px', fontSize: 15 }}>{selectedProduct.product_name}</h4>
                        <div style={{ fontSize: 12, opacity: 0.7, marginBottom: 12 }}>
                            Vendor: <strong>{selectedProduct.vendor}</strong> | SKU: <code>{selectedProduct.sku || 'N/A'}</code>
                        </div>

                        {selectedProduct.url && (
                            <a
                                href={selectedProduct.url}
                                target="_blank"
                                rel="noreferrer"
                                className="btn btn-secondary"
                                style={{ display: 'block', textAlign: 'center', fontSize: 12, padding: '6px 12px', marginBottom: 16 }}
                            >
                                 Open Source Page
                            </a>
                        )}

                        <h5 style={{ fontSize: 13, margin: '12px 0 6px', opacity: 0.8 }}>Specifications:</h5>
                        {selectedProduct.specs && Object.keys(selectedProduct.specs).length > 0 ? (
                            <div style={{ maxHeight: 250, overflowY: 'auto', background: 'rgba(0,0,0,0.2)', padding: 8, borderRadius: 6 }}>
                                <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
                                    <tbody>
                                        {Object.entries(selectedProduct.specs).map(([k, v]) => (
                                            <tr key={k} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                                                <td style={{ padding: '4px 6px', opacity: 0.7, fontWeight: 'bold' }}>{k}</td>
                                                <td style={{ padding: '4px 6px' }}>{String(v)}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        ) : (
                            <div style={{ fontSize: 12, opacity: 0.5, fontStyle: 'italic' }}>No structured specs recorded</div>
                        )}
                    </div>
                )}
            </div>

            {related.length > 0 && (
                <div style={{ marginTop: 24, paddingTop: 16, borderTop: '1px solid rgba(255,255,255,0.08)' }}>
                    <h3 style={{ fontSize: 16, marginBottom: 12 }}> Related Catalog Recommendations</h3>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 12 }}>
                        {related.map((r) => (
                            <div
                                key={r.doc_id}
                                onClick={() => setSelectedProduct(r)}
                                style={{
                                    padding: 12,
                                    background: 'rgba(255,255,255,0.02)',
                                    border: '1px solid rgba(255,255,255,0.06)',
                                    borderRadius: 6,
                                    cursor: 'pointer',
                                }}
                            >
                                <span style={{ fontSize: 10, color: '#60a5fa', fontWeight: 'bold' }}>{r.vendor}</span>
                                <h5 style={{ margin: '4px 0', fontSize: 13 }}>{r.product_name}</h5>
                                {r.sku && <div style={{ fontSize: 11, opacity: 0.6 }}>SKU: {r.sku}</div>}
                            </div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}
