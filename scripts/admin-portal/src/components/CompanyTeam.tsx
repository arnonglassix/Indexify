import { useState } from 'react';
import type { ApiKeys, Company } from '../types';
import { useI18n } from '../i18n';
import { CompanyUsers } from './CompanyUsers';
import { CompanySecurity } from './CompanySecurity';

interface CompanyTeamProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

export function CompanyTeam({ company, keys, onToast }: CompanyTeamProps) {
    const { t } = useI18n();
    const [pane, setPane] = useState<'users' | 'security'>('users');

    return (
        <div>
            <div className="subtabs">
                <button className={`subtab ${pane === 'users' ? 'active' : ''}`} onClick={() => setPane('users')}>{t.subtabUsers}</button>
                <button className={`subtab ${pane === 'security' ? 'active' : ''}`} onClick={() => setPane('security')}>{t.subtabSecurity}</button>
            </div>
            {pane === 'users' ? (
                <CompanyUsers company={company} keys={keys} onToast={onToast} />
            ) : (
                <CompanySecurity company={company} keys={keys} onToast={onToast} />
            )}
        </div>
    );
}
