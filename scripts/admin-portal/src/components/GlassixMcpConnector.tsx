import { useEffect, useMemo, useState } from 'react';
import type { Company, ApiKeys } from '../types';
import { useI18n } from '../i18n';
import * as api from '../api';
import { PageHeader } from './PageHeader';
import { SimulationScopeSelect, type SimulationScope } from './SimulationScopeSelect';

interface GlassixMcpConnectorProps {
    activeCompany: Company | null;
    apiKeys: ApiKeys;
    showToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    scopes: SimulationScope[];
    scopeKey: string;
    onScopeChange: (key: string) => void;
    selectedSources?: string[];
}

function publicBackendOrigin(): string {
    const { protocol, hostname, port } = window.location;
    if (port === '3000') return `${protocol}//${hostname}:8777`;
    return `${protocol}//${hostname}${port ? `:${port}` : ''}`.replace(/\/portal\/?$/, '');
}

export function GlassixMcpConnector({ activeCompany, apiKeys, showToast, scopes, scopeKey, onScopeChange, selectedSources }: GlassixMcpConnectorProps) {
    const { t, lang, dir } = useI18n();
    const he = lang === 'he';
    const companyId = activeCompany?.company_id || '';

    const [testQuery, setTestQuery] = useState(
        he ? 'חפש כפפות עבודה עמידות לחיתוך' : 'find cut-resistant nitrile gloves'
    );
    const [testResult, setTestResult] = useState<string | null>(null);
    const [testRequest, setTestRequest] = useState<string | null>(null);
    const [loading, setLoading] = useState(false);
    const [endpoints, setEndpoints] = useState<api.CompanyEndpointsResponse | null>(null);

    useEffect(() => {
        if (!companyId) return;
        api.loadCompanyEndpoints(apiKeys, companyId)
            .then(setEndpoints)
            .catch(() => setEndpoints(null));
    }, [apiKeys, companyId]);

    const mcpUrl = endpoints?.glassix_config?.server_url
        || endpoints?.endpoints.glassix_mcp_url
        || (companyId ? `${publicBackendOrigin()}/mcp/${companyId}` : `${publicBackendOrigin()}/mcp`);

    const liveKey = endpoints?.issued_keys?.company_endpoint_key
        || apiKeys.companyEndpointKey
        || apiKeys.apiKey
        || '';

    const glassixConfig = useMemo(() => ({
        direction: 'inbound_from_glassix',
        server_url: mcpUrl,
        transport: 'HTTP JSON-RPC 2.0',
        headers: {
            'x-api-key': liveKey || 'hc_live_...',
            'x-company-id': companyId,
            'Content-Type': 'application/json',
        },
        tool_name: endpoints?.glassix_config?.tool_name || 'holycow_guided_finder',
    }), [mcpUrl, liveKey, companyId, endpoints?.glassix_config?.tool_name]);

    const copyToClipboard = (text: string, label: string) => {
        navigator.clipboard.writeText(text);
        showToast(he ? `${label} הועתק` : `${label} copied`, 'success');
    };

    const handleTestMcp = async () => {
        setLoading(true);
        setTestResult(null);
        try {
            const payload = {
                jsonrpc: '2.0',
                id: 1,
                method: 'tools/call',
                params: {
                    name: 'holycow_hybrid_search',
                    arguments: { query: testQuery, limit: 3, company_id: companyId,
                        ...(selectedSources ? { sources: selectedSources } : {}) },
                },
            };
            setTestRequest(JSON.stringify(payload, null, 2));
            const headers: Record<string, string> = { 'Content-Type': 'application/json' };
            if (liveKey) headers['x-api-key'] = liveKey;
            if (companyId) headers['x-company-id'] = companyId;
            const path = companyId ? `/mcp/${encodeURIComponent(companyId)}` : '/mcp';
            const res = await fetch(path, { method: 'POST', headers, body: JSON.stringify(payload) });
            const data = await res.json();
            setTestResult(JSON.stringify(data, null, 2));
            if (!res.ok || data.error || data.result?.isError) {
                showToast(he ? 'החיפוש ב-MCP נכשל; הפרטים מוצגים למטה' : 'MCP search failed; details are shown below', 'error');
            } else {
                showToast(he ? 'כך Glassix יקבל קטלוג מה-MCP' : 'This is what Glassix receives from MCP', 'success');
            }
        } catch (err: unknown) {
            setTestResult(`Error: ${err instanceof Error ? err.message : String(err)}`);
            showToast(he ? 'קריאת MCP נכשלה' : 'MCP test failed', 'error');
        } finally {
            setLoading(false);
        }
    };

    return (
        <div style={{ direction: dir }}>
            <PageHeader
                kicker={activeCompany?.name}
                title={he ? 'קטלוג ל-Glassix דרך MCP' : 'Catalog to Glassix via MCP'}
                subtitle={he
                    ? 'אנחנו שרת MCP. Glassix מתחבר אלינו ושואל את הקטלוג של החברה. אין חיבור יוצא ל-Glassix לצ׳אט.'
                    : 'We are the MCP server. Glassix connects here and queries this company catalog. Chat does not call out to Glassix.'}
            />

            <div className="card" style={{ marginBottom: 16, background: 'linear-gradient(135deg, #eef2ff, #f0f9ff)' }}>
                <div className="label">{he ? 'כיוון החיבור' : 'Connection direction'}</div>
                <p style={{ margin: '8px 0 0', fontSize: 14, lineHeight: 1.6, color: 'var(--ink-secondary)' }}>
                    {he
                        ? 'Glassix (בוט / סוכן AI)  ←  MCP  ←  Indexify (הקטלוג של החברה). מדביקים ב-Glassix את כתובת השרת ואת המפתח. מכאן הקטלוג זמין לשיחה.'
                        : 'Glassix (bot / AI agent)  ←  MCP  ←  Indexify (this company catalog). Paste the server URL and live key into Glassix.'}
                </p>
            </div>

            <div className="card" style={{ marginBottom: 16 }}>
                <div className="label">{he ? 'מה להדביק ב-Glassix' : 'Paste into Glassix MCP settings'}</div>
                <ol style={{ margin: '10px 0 16px', paddingInlineStart: 22, color: 'var(--ink-secondary)', fontSize: 13, lineHeight: 1.7 }}>
                    <li>{he ? 'ב-Glassix: סוכן AI → Integrations → MCP' : 'In Glassix: AI Agent → Integrations → MCP'}</li>
                    <li>{he ? 'Server URL = הכתובת למטה (חייבת להיות נגישה מ-Glassix, לא רק localhost)' : 'Server URL = the address below (must be reachable from Glassix, not only localhost)'}</li>
                    <li>{he ? 'Headers: x-api-key + x-company-id' : 'Headers: x-api-key + x-company-id'}</li>
                    <li>{he ? 'Glassix קורא tools/list ואז tools/call על הקטלוג של החברה הזו בלבד' : 'Glassix calls tools/list then tools/call, scoped to this company catalog'}</li>
                </ol>

                <div className="form-grid" style={{ gridTemplateColumns: '1fr' }}>
                    <div>
                        <div className="inline" style={{ justifyContent: 'space-between' }}>
                            <span className="label" style={{ margin: 0 }}>{he ? 'כתובת MCP ל-Glassix' : 'MCP URL for Glassix'}</span>
                            <button className="btn ghost btn-xs" onClick={() => copyToClipboard(mcpUrl, 'MCP URL')}>{t.btnCopy}</button>
                        </div>
                        <code style={{ display: 'block', direction: 'ltr', marginTop: 6 }}>{mcpUrl}</code>
                    </div>
                    <div>
                        <div className="inline" style={{ justifyContent: 'space-between' }}>
                            <span className="label" style={{ margin: 0 }}>x-api-key</span>
                            <button className="btn ghost btn-xs" onClick={() => copyToClipboard(liveKey || '', 'API key')}>{t.btnCopy}</button>
                        </div>
                        <code style={{ display: 'block', direction: 'ltr', marginTop: 6 }}>{liveKey || (he ? 'הנפיקו מפתח בהגדרות' : 'Issue a key in Settings')}</code>
                    </div>
                    <div>
                        <div className="inline" style={{ justifyContent: 'space-between' }}>
                            <span className="label" style={{ margin: 0 }}>x-company-id</span>
                            <button className="btn ghost btn-xs" onClick={() => copyToClipboard(companyId, 'company id')}>{t.btnCopy}</button>
                        </div>
                        <code style={{ display: 'block', direction: 'ltr', marginTop: 6 }}>{companyId || '—'}</code>
                    </div>
                </div>

                <div style={{ marginTop: 14 }}>
                    <div className="inline" style={{ justifyContent: 'space-between' }}>
                        <span className="label" style={{ margin: 0 }}>{he ? 'בלוק הגדרה מלא' : 'Full config block'}</span>
                        <button className="btn btn-xs" onClick={() => copyToClipboard(JSON.stringify(glassixConfig, null, 2), 'JSON')}>
                            {he ? 'העתק JSON ל-Glassix' : 'Copy JSON for Glassix'}
                        </button>
                    </div>
                    <pre className="json-pre" style={{ marginTop: 8 }}>{JSON.stringify(glassixConfig, null, 2)}</pre>
                </div>
            </div>

            <div className="card">
                <div className="label">{he ? 'סימולציה: מה Glassix שולח ל-MCP' : 'Simulate a Glassix MCP catalog query'}</div>
                <div style={{ marginTop: 12 }}>
                    <SimulationScopeSelect scopes={scopes} selected={scopeKey} onChange={(key) => { onScopeChange(key); setTestResult(null); setTestRequest(null); }} he={he} disabled={loading} />
                </div>
                <div className="inline" style={{ marginTop: 10 }}>
                    <input className="input" value={testQuery} onChange={(e) => setTestQuery(e.target.value)} />
                    <button className="btn" onClick={handleTestMcp} disabled={loading || !testQuery.trim()}>
                        {loading ? '...' : (he ? 'שלוף מהקטלוג' : 'Query catalog')}
                    </button>
                </div>
                {testRequest ? <><div className="label" style={{ marginTop: 14 }}>{he ? 'בקשת MCP' : 'MCP request'}</div>
                    <pre className="json-pre" style={{ marginTop: 8 }}>{testRequest}</pre></> : null}
                {testResult ? <><div className="label" style={{ marginTop: 14 }}>{he ? 'תשובת MCP' : 'MCP response'}</div>
                    <pre className="json-pre" style={{ marginTop: 8 }}>{testResult}</pre></> : null}
            </div>
        </div>
    );
}
