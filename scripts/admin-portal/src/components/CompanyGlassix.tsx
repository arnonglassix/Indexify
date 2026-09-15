import { useState } from 'react';
import type { ApiKeys, Company } from '../types';
import { useI18n } from '../i18n';
import { GlassixMcpConnector } from './GlassixMcpConnector';
import { CustomerChatSimulator } from './CustomerChatSimulator';
import { CompanyAiModelSelector } from './CompanyAiModelSelector';
import { GlassixKnowledgeBase } from './GlassixKnowledgeBase';

interface CompanyGlassixProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

export function CompanyGlassix({ company, keys, onToast }: CompanyGlassixProps) {
    const { t } = useI18n();
    const [pane, setPane] = useState<'mcp' | 'sim'>('mcp');

    return (
        <div>
            <div className="subtabs">
                <button className={`subtab ${pane === 'mcp' ? 'active' : ''}`} onClick={() => setPane('mcp')}>{t.subtabMcp}</button>
                <button className={`subtab ${pane === 'sim' ? 'active' : ''}`} onClick={() => setPane('sim')}>{t.subtabSimulator}</button>
            </div>
            <GlassixKnowledgeBase company={company} keys={keys} onToast={onToast} />
            <CompanyAiModelSelector
                companyId={company.company_id}
                companyName={company.name}
                keys={keys}
                onToast={onToast}
            />
            {pane === 'mcp' ? (
                <GlassixMcpConnector activeCompany={company} apiKeys={keys} showToast={onToast} />
            ) : (
                <CustomerChatSimulator activeCompany={company} apiKeys={keys} showToast={onToast} />
            )}
        </div>
    );
}
