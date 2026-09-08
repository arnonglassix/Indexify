import type { Company, TabId } from '../types';
import { useI18n } from '../i18n';

interface SidebarProps {
    activeTab: TabId;
    onSetTab: (tab: TabId) => void;
    activeCompany: Company | null;
    onCloseWorkspace: () => void;
}

const COMPANY_SEARCH_TABS: TabId[] = ['companySearch', 'vectorSandbox'];
const GLASSIX_TABS: TabId[] = ['glassixMcp', 'customerSimulator'];
const TEAM_TABS: TabId[] = ['companyUsers', 'companySecurity'];
const INDEX_TABS: TabId[] = ['companyIndexes', 'vendorSources', 'smartAiCrawler'];

export function Sidebar({ activeTab, onSetTab, activeCompany, onCloseWorkspace }: SidebarProps) {
    const hasCompany = !!activeCompany;
    const { t, lang } = useI18n();
    const he = lang === 'he';

    const isActive = (tab: TabId, aliases: TabId[] = []) => activeTab === tab || aliases.includes(activeTab);

    const btn = (tab: TabId, icon: string, label: string, aliases: TabId[] = []) => (
        <button
            className={`menu-btn ${isActive(tab, aliases) ? 'active' : ''}`}
            onClick={() => onSetTab(tab)}
        >
            <span className="icon">{icon}</span>
            <span>{label}</span>
        </button>
    );

    return (
        <aside className="sidebar">
            {hasCompany ? (
                <>
                    <div className="sidebar-company-badge">
                        <div className="sidebar-company-icon">
                            {activeCompany.domain_type === 'medical_doctors' && '🩺'}
                            {activeCompany.domain_type === 'auto_parts' && '🚗'}
                            {activeCompany.domain_type === 'safety_industrial' && '🦺'}
                            {activeCompany.domain_type === 'ecommerce' && '🛒'}
                            {(!activeCompany.domain_type || activeCompany.domain_type === 'general') && '🏢'}
                        </div>
                        <div>
                            <div className="sidebar-company-name">{activeCompany.name}</div>
                            <div className="sidebar-company-id">{activeCompany.company_id}</div>
                        </div>
                    </div>

                    {/* Menu ordered by the product lifecycle: overview -> build -> use -> manage */}
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'סקירה' : 'Overview'}</div>
                        {btn('companyOverview', '📋', t.tabCompanyOverview)}
                    </div>

                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'בניית הקטלוג' : 'Build catalog'}</div>
                        {btn('companyIndexes', '📚', t.tabIndexes, INDEX_TABS)}
                        {btn('crawlerDashboard', '🕸️', t.tabLiveCrawl)}
                    </div>

                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'שימוש בקטלוג' : 'Use catalog'}</div>
                        {btn('companySearch', '🔍', t.tabSearch, COMPANY_SEARCH_TABS)}
                        {btn('glassixMcp', '🤖', t.tabGlassix, GLASSIX_TABS)}
                    </div>

                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'ניהול' : 'Manage'}</div>
                        {btn('companyUsers', '👥', t.tabTeam, TEAM_TABS)}
                    </div>

                    <div className="sidebar-bottom">
                        <button className="menu-btn back-btn" onClick={onCloseWorkspace}>
                            <span className="icon">←</span>{t.tabBackToHub}
                        </button>
                    </div>
                </>
            ) : (
                <>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navMainHub}</div>
                        {btn('welcome', '🏠', t.tabHome)}
                        {btn('manageCompanies', '🏢', t.tabManageCompanies)}
                    </div>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navGlobalGov}</div>
                        {btn('globalSecurity', '🛡️', t.tabGlobalSecurity)}
                    </div>
                </>
            )}
        </aside>
    );
}
