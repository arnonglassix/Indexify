import { useState, useEffect, useMemo } from 'react';
import type { Company, TabId } from '../types';
import { useI18n } from '../i18n';

interface WelcomePageProps {
    companies: Company[];
    accessRequired: boolean;
    loadError: string;
    onRefresh: () => void;
    onOpenWorkspace: (id: string, tab?: TabId) => void;
    onNavigate: (tab: TabId) => void;
    loading: boolean;
}

export function WelcomePage({ companies, onRefresh, onOpenWorkspace, onNavigate, loading, accessRequired, loadError }: WelcomePageProps) {
    const { t, lang, dir } = useI18n();
    const [filter, setFilter] = useState('');

    useEffect(() => {
        onRefresh();
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    const filtered = useMemo(() => {
        if (!filter) return companies;
        const needle = filter.toLowerCase();
        return companies.filter((c) =>
            `${c.company_id} ${c.name} ${(c.vendors || []).join('')}`.toLowerCase().includes(needle)
        );
    }, [companies, filter]);

    return (
        <div style={{ direction: dir }}>
            {/* Welcome Banner - Light Pastel Gradient */}
            <div
                style={{
                    background: 'linear-gradient(135deg, #ede9fe 0%, #e0e7ff 50%, #f0f9ff 100%)',
                    borderRadius: '18px',
                    padding: '28px 32px',
                    border: '1px solid rgba(99, 102, 241, 0.2)',
                    boxShadow: '0 4px 20px rgba(99, 102, 241, 0.08)',
                    marginBottom: '24px',
                }}
            >
                <h1 style={{ fontSize: '24px', fontWeight: 800, color: '#1e1b4b', marginBottom: '8px' }}>
                    {t.welcomeTitle}
                </h1>
                <p style={{ margin: 0, fontSize: '14px', color: '#475569', lineHeight: '1.5' }}>
                    {t.welcomeSub}
                </p>
            </div>

            {/* Filter & Refresh Bar */}
            <div style={{ display: 'flex', gap: '12px', marginBottom: '20px' }}>
                <input
                    className="input"
                    placeholder={t.welcomeSearchPlaceholder}
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    style={{ flex: 1 }}
                />
                <button className="btn" onClick={onRefresh} disabled={loading}>
                    {loading ? '...' : t.btnRefresh}
                </button>
                <button
                    className="btn ghost"
                    onClick={() => onNavigate('manageCompanies')}
                    style={{ fontWeight: 800 }}
                >
                    {t.welcomeCreateFirstBtn}
                </button>
            </div>

            {accessRequired ? (
                <div className="card" role="status">
                    <h3>{lang === 'he' ? 'נדרשת כניסה להצגת החברות' : 'Sign in to view companies'}</h3>
                    <p>{lang === 'he' ? 'פתחו הגדרות והזינו מפתח מנהל מערכת או היכנסו לחברה עם מזהה ומפתח מנהל חברה.' : 'Open Settings and enter an administrator key, or sign in using a company ID and company admin key.'}</p>
                </div>
            ) : loadError ? (
                <div className="card" role="alert">
                    <h3>{lang === 'he' ? 'לא ניתן לטעון את החברות' : 'Unable to load companies'}</h3>
                    <p>{loadError}</p>
                </div>
            ) : loading && companies.length === 0 ? (
                <div style={{ textAlign: 'center', padding: '60px', color: 'var(--muted)' }}>
                    {lang === 'he' ? 'טוען חברות...' : 'Loading companies...'}
                </div>
            ) : filtered.length === 0 ? (
                <div className="card" style={{ textAlign: 'center', padding: '50px 20px' }}>
                    <div style={{ fontSize: '36px', marginBottom: '10px' }}>
                        {companies.length === 0 ? '' : ''}
                    </div>
                    <h3 style={{ fontSize: '16px', fontWeight: 800, color: 'var(--ink)', marginBottom: '6px' }}>
                        {companies.length === 0 ? t.welcomeNoCompanies : (lang === 'he' ? 'לא נמצאו תוצאות' : 'No results found')}
                    </h3>
                    <p style={{ fontSize: '13px', color: 'var(--muted)', marginBottom: '16px' }}>
                        {companies.length === 0
                            ? t.welcomeNoCompaniesDesc
                            : (lang === 'he' ? `אין חברות התואמות לחיפוש "${filter}".` : `No companies match "${filter}".`)}
                    </p>
                    {companies.length === 0 && (
                        <button className="btn" onClick={() => onNavigate('manageCompanies')}>
                            {t.welcomeCreateFirstBtn}
                        </button>
                    )}
                </div>
            ) : (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '16px' }}>
                    {filtered.map((c) => (
                        <div
                            key={c.company_id}
                            className="card"
                            onClick={() => onOpenWorkspace(c.company_id)}
                            style={{
                                cursor: 'pointer',
                                transition: 'all 0.2s ease',
                                display: 'flex',
                                flexDirection: 'column',
                                justifyContent: 'space-between',
                                marginBottom: 0,
                            }}
                        >
                            <div>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '10px' }}>
                                    <div>
                                        <h3 style={{ fontSize: '15px', fontWeight: 800, color: 'var(--ink)', margin: '0 0 4px 0' }}>
                                            {c.name || c.company_id}
                                        </h3>
                                        <code style={{ color: '#4338ca', fontSize: '11px' }}>{c.company_id}</code>
                                    </div>
                                    <span className={`cc-status ${c.active !== false ? 'active' : 'inactive'}`}>
                                        {c.active !== false ? t.active : t.inactive}
                                    </span>
                                </div>

                                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', margin: '10px 0' }}>
                                    {(c.vendors || []).length > 0 ? (
                                        (c.vendors || []).slice(0, 4).map((v) => (
                                            <span key={v} className="chip">
                                                {v}
                                            </span>
                                        ))
                                    ) : (
                                        <span style={{ color: 'var(--muted)', fontSize: '11px' }}>{t.welcomeNoVendors}</span>
                                    )}
                                </div>
                            </div>

                            <div
                                style={{
                                    display: 'flex',
                                    justifyContent: 'space-between',
                                    alignItems: 'center',
                                    paddingTop: '12px',
                                    borderTop: '1px solid var(--line)',
                                    marginTop: '8px',
                                }}
                            >
                                <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                                    API: {c.api_keys_count || 0}
                                </span>
                                <div style={{ display: 'flex', gap: 6 }}>
                                    <button
                                        className="btn btn-xs ghost"
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            onOpenWorkspace(c.company_id, c.data_types?.length && !c.data_types.includes('catalog') ? 'contentSources' : 'companyIndexes');
                                        }}
                                    >
                                        {lang === 'he' ? 'אינדקסים' : 'Indexes'}
                                    </button>
                                    <button
                                        className="btn btn-xs"
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            onOpenWorkspace(c.company_id);
                                        }}
                                    >
                                        {t.welcomeOpenWorkspaceBtn}
                                    </button>
                                </div>
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
