import { useEffect, useMemo, useState } from 'react';
import type { ApiKeys, Company } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { GlassixMcpConnector } from './GlassixMcpConnector';
import { CustomerChatSimulator } from './CustomerChatSimulator';
import { CompanyAiModelSelector } from './CompanyAiModelSelector';
import { GlassixKnowledgeBase } from './GlassixKnowledgeBase';
import type { SimulationScope } from './SimulationScopeSelect';

interface CompanyGlassixProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

export function CompanyGlassix({ company, keys, onToast }: CompanyGlassixProps) {
    const { t } = useI18n();
    const [pane, setPane] = useState<'mcp' | 'sim'>('mcp');
    const [scopes, setScopes] = useState<SimulationScope[]>([]);
    const [scopeKey, setScopeKey] = useState('all');
    const [scopeRevision, setScopeRevision] = useState(0);

    useEffect(() => {
        let cancelled = false;
        const load = async () => {
            const [definitions, glassix] = await Promise.allSettled([
                api.loadVendorDefinitions(keys, company.company_id),
                api.loadGlassixKb(keys, company.company_id),
            ]);
            if (cancelled) return;
            const names = definitions.status === 'fulfilled'
                ? [...new Set(definitions.value.vendors.map((row) => row.name).filter(Boolean))]
                : [];
            const mapping = glassix.status === 'fulfilled' ? glassix.value.config.category_map || {} : {};
            const groups = new Map<string, string[]>();
            for (const name of names) {
                const category = mapping[name]?.trim() || name;
                groups.set(category, [...(groups.get(category) || []), name]);
            }
            const nextScopes = [
                ...names.map((name) => ({ key: `source:${name}`, label: name, sources: [name] })),
                ...[...groups].map(([category, sources]) => ({ key: `category:${category}`, label: category, sources })),
            ];
            setScopes(nextScopes);
            setScopeKey((current) => current === 'all' || nextScopes.some((scope) => scope.key === current) ? current : 'all');
        };
        void load();
        return () => { cancelled = true; };
    }, [keys, company.company_id, scopeRevision]);

    const selectedSources = useMemo(() => scopeKey === 'all' ? undefined : scopes.find((scope) => scope.key === scopeKey)?.sources || [],
        [scopes, scopeKey]);

    return (
        <div>
            <div className="subtabs">
                <button className={`subtab ${pane === 'mcp' ? 'active' : ''}`} onClick={() => setPane('mcp')}>{t.subtabMcp}</button>
                <button className={`subtab ${pane === 'sim' ? 'active' : ''}`} onClick={() => setPane('sim')}>{t.subtabSimulator}</button>
            </div>
            <GlassixKnowledgeBase company={company} keys={keys} onToast={onToast}
                onSaved={() => setScopeRevision((revision) => revision + 1)} />
            <CompanyAiModelSelector
                companyId={company.company_id}
                companyName={company.name}
                keys={keys}
                onToast={onToast}
            />
            {pane === 'mcp' ? (
                <GlassixMcpConnector activeCompany={company} apiKeys={keys} showToast={onToast}
                    scopes={scopes} scopeKey={scopeKey} onScopeChange={setScopeKey} selectedSources={selectedSources} />
            ) : (
                <CustomerChatSimulator activeCompany={company} apiKeys={keys} showToast={onToast}
                    scopes={scopes} scopeKey={scopeKey} onScopeChange={setScopeKey} selectedSources={selectedSources} />
            )}
        </div>
    );
}
