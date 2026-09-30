import { useState } from 'react';
import { Icon } from './icons';
import type { Company, GlobalKeys, CompanyScopedKeys } from '../types';
import { useI18n } from '../i18n';

interface TopBarProps {
    globalKeys: GlobalKeys;
    companyKeys: CompanyScopedKeys;
    onGlobalKeysChange: (keys: GlobalKeys) => void;
    onCompanyKeysChange: (keys: CompanyScopedKeys) => void;
    activeCompany: Company | null;
    activeRole: string;
    onProvisionKeys?: (overwrite?: boolean) => Promise<void> | void;
    onCredentialsSaved: () => void;
}

export function TopBar({
    globalKeys,
    companyKeys,
    onGlobalKeysChange,
    onCompanyKeysChange,
    activeCompany,
    activeRole,
    onProvisionKeys,
    onCredentialsSaved,
}: TopBarProps) {
    const [open, setOpen] = useState(false);
    const [provisioning, setProvisioning] = useState(false);
    const { lang, setLang, t, dir } = useI18n();

    return (
        <>
            <header className="topbar">
                <div className="topbar-left">
                    <span className="topbar-brand">{t.brandName}</span>
                    {activeCompany && (
                        <div className="topbar-company">
                            <span className="topbar-company-dot" />
                            <span className="topbar-company-name">
                                {activeCompany.name}
                            </span>
                            <span className="topbar-company-role">{`${t.role}: ${activeRole}`}</span>
                        </div>
                    )}
                </div>
                <div className="topbar-right">
                    <button className="topbar-btn" onClick={() => setOpen(true)} title={lang === 'he' ? 'הגדרות' : 'Settings'}>
                        {t.settings}
                    </button>
                </div>
            </header>

            {open && (
                <div className="modal-overlay" onClick={() => setOpen(false)}>
                    <div className="modal" role="dialog" aria-modal="true" aria-label={lang === 'he' ? 'הגדרות גישה' : 'Access settings'} onClick={(e) => e.stopPropagation()} style={{ direction: dir }}>
                        <div className="modal-header">
                            <h2 style={{ fontSize: '18px', fontWeight: 800, color: 'var(--ink)', display: 'flex', alignItems: 'center', gap: '8px' }}>
                                                                <span>{lang === 'he' ? 'הגדרות מפתחות והרשאות מערכת' : 'API Keys & System Authorization'}</span>
                            </h2>
                            <button className="modal-close" onClick={() => setOpen(false)}><Icon name="close" size={15} /></button>
                        </div>
                        <div className="modal-body">
                            <div className="section">
                                <label className="label" htmlFor="settings-language">
                                    {lang === 'he' ? 'שפת הממשק' : 'Interface language'}
                                </label>
                                <select
                                    id="settings-language"
                                    className="select"
                                    style={{ maxWidth: 220 }}
                                    value={lang}
                                    onChange={(event) => setLang(event.target.value === 'en' ? 'en' : 'he')}
                                >
                                    <option value="he">עברית</option>
                                    <option value="en">English</option>
                                </select>
                            </div>
                            {onProvisionKeys && (globalKeys.superAdminKey || companyKeys.companyAdminKey) ? (
                                <button
                                    className="btn"
                                    disabled={provisioning}
                                    onClick={async () => {
                                        setProvisioning(true);
                                        try {
                                            await onProvisionKeys(false);
                                        } finally {
                                            setProvisioning(false);
                                        }
                                    }}
                                    style={{ marginBottom: 14 }}
                                >
                                    {provisioning
                                        ? '...'
                                        : (lang === 'he' ? 'טען מפתחות מורשים' : 'Load authorized keys')}
                                </button>
                            ) : null}

                            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                                {/* Field 1: Global API Key */}
                                <div style={{ background: '#f8fafc', padding: '14px 16px', borderRadius: '12px', border: '1px solid #e2e8f0' }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '6px' }}>
                                        <label style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)', margin: 0 }}>
                                            {lang === 'he' ? 'מפתח API גלובלי' : 'Global API Key'}
                                        </label>
                                        <code style={{ fontSize: '11px', color: '#4338ca', background: '#ede9fe', padding: '2px 8px', borderRadius: '6px', direction: 'ltr' }}>
                                            x-api-key
                                        </code>
                                    </div>
                                    <input
                                        type="password"
                                        className="input"
                                        placeholder={lang === 'he' ? 'הזן מפתח API גלובלי (או השאר ריק)...' : 'Enter global API key...'}
                                        value={globalKeys.apiKey}
                                        onChange={(e) => onGlobalKeysChange({ ...globalKeys, apiKey: e.target.value })}
                                        style={{ direction: 'ltr', width: '100%', fontFamily: 'monospace' }}
                                    />
                                </div>

                                {/* Field 2: Super Admin Key */}
                                <div style={{ background: '#f8fafc', padding: '14px 16px', borderRadius: '12px', border: '1px solid #e2e8f0' }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '6px' }}>
                                        <label style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)', margin: 0 }}>
                                            {lang === 'he' ? 'מפתח מנהל מערכת ראשי (Super Admin)' : 'Super Admin Key'}
                                        </label>
                                        <code style={{ fontSize: '11px', color: '#4338ca', background: '#ede9fe', padding: '2px 8px', borderRadius: '6px', direction: 'ltr' }}>
                                            x-super-admin-key
                                        </code>
                                    </div>
                                    <input
                                        type="password"
                                        className="input"
                                        placeholder={lang === 'he' ? 'הזן מפתח מנהל ראשי...' : 'Enter super admin key...'}
                                        value={globalKeys.superAdminKey}
                                        onChange={(e) => onGlobalKeysChange({ ...globalKeys, superAdminKey: e.target.value })}
                                        style={{ direction: 'ltr', width: '100%', fontFamily: 'monospace' }}
                                    />
                                </div>

                                {/* Field 3: Company Context & Keys */}
                                <div style={{ background: '#f8fafc', padding: '14px 16px', borderRadius: '12px', border: '1px solid #e2e8f0' }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '6px' }}>
                                        <label style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)', margin: 0 }}>
                                            {lang === 'he' ? 'מרחב חברה פעיל' : 'Active Company Context'}
                                        </label>
                                        <span
                                            style={{
                                                fontSize: '12px',
                                                fontWeight: 800,
                                                padding: '2px 10px',
                                                borderRadius: '20px',
                                                background: activeCompany ? 'var(--accent-emerald-pastel)' : '#f1f5f9',
                                                color: activeCompany ? 'var(--accent-emerald)' : '#64748b',
                                                border: activeCompany ? '1px solid rgba(5, 150, 105, 0.3)' : '1px solid #cbd5e1',
                                            }}
                                        >
                                            {activeCompany ? `${activeCompany.name} (${activeCompany.company_id})` : (lang === 'he' ? 'לא נבחרה חברה' : 'No company selected')}
                                        </span>
                                    </div>

                                    {!activeCompany ? (
                                        <input
                                            className="input"
                                            value={lang === 'he' ? 'פתח מרחב חברה בדף הבית כדי להגדיר את מפתחותיה' : 'Open a company workspace to configure its keys'}
                                            disabled
                                            style={{ width: '100%', color: 'var(--muted)', background: '#f1f5f9' }}
                                        />
                                    ) : (
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '10px' }}>
                                            <div>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                                                    <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--ink)' }}>
                                                        {lang === 'he' ? 'מפתח מנהל חברה:' : 'Company Admin Key:'}
                                                    </span>
                                                    <code style={{ fontSize: '10px' }}>x-company-admin-key</code>
                                                </div>
                                                <input
                                                    type="password"
                                                    className="input"
                                                    placeholder="hc_admin_..."
                                                    value={companyKeys.companyAdminKey}
                                                    onChange={(e) => onCompanyKeysChange({ ...companyKeys, companyAdminKey: e.target.value })}
                                                    style={{ direction: 'ltr', width: '100%', fontFamily: 'monospace' }}
                                                />
                                            </div>

                                            <div>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                                                    <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--ink)' }}>
                                                        {lang === 'he' ? 'מפתח API של החברה (Glassix / Live):' : 'Company API Key:'}
                                                    </span>
                                                    <code style={{ fontSize: '10px' }}>x-company-api-key</code>
                                                </div>
                                                <input
                                                    type="password"
                                                    className="input"
                                                    placeholder="hc_live_..."
                                                    value={companyKeys.companyEndpointKey}
                                                    onChange={(e) => onCompanyKeysChange({ ...companyKeys, companyEndpointKey: e.target.value })}
                                                    style={{ direction: 'ltr', width: '100%', fontFamily: 'monospace' }}
                                                />
                                            </div>
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>
                        <div className="modal-footer" style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '18px', paddingTop: '14px', borderTop: '1px solid var(--line)' }}>
                            <button
                                className="btn"
                                onClick={() => { setOpen(false); onCredentialsSaved(); }}
                                style={{ padding: '8px 24px', fontSize: '13px', fontWeight: 800 }}
                            >
                                {lang === 'he' ? 'שמור וסגור' : 'Save & Close'}
                            </button>
                        </div>

                    </div>
                </div>
            )}

        </>
    );
}
