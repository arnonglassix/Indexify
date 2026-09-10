import { preloadScreen } from '../screens';
import type { ReactElement, ReactNode } from 'react';
import type { Company, TabId } from '../types';
import { useI18n } from '../i18n';

interface SidebarProps {
    userRole?: string;
    activeTab: TabId;
    onSetTab: (tab: TabId) => void;
    activeCompany: Company | null;
    onCloseWorkspace: () => void;
}

const COMPANY_SEARCH_TABS: TabId[] = ['companySearch', 'vectorSandbox'];
const GLASSIX_TABS: TabId[] = ['glassixMcp', 'customerSimulator'];
const TEAM_TABS: TabId[] = ['companyUsers', 'companySecurity'];
const INDEX_TABS: TabId[] = ['companyIndexes', 'vendorSources', 'smartAiCrawler'];

// Monochrome, stroke-based icons (inherit currentColor → indigo when active, muted otherwise).
function Ico({ children }: { children: ReactNode }): ReactElement {
    return (
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
    );
}

const ICONS: Record<string, ReactElement> = {
    overview: <Ico><rect x="3" y="3" width="7" height="9" rx="1.2" /><rect x="14" y="3" width="7" height="5" rx="1.2" /><rect x="14" y="12" width="7" height="9" rx="1.2" /><rect x="3" y="16" width="7" height="5" rx="1.2" /></Ico>,
    indexes: <Ico><path d="M12 2 2 7l10 5 10-5-10-5Z" /><path d="m2 17 10 5 10-5" /><path d="m2 12 10 5 10-5" /></Ico>,
    crawl: <Ico><circle cx="12" cy="12" r="9" /><path d="M3 12h18" /><path d="M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z" /></Ico>,
    search: <Ico><circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" /></Ico>,
    glassix: <Ico><rect x="3" y="4" width="18" height="13" rx="3" /><path d="m8 20 4-3 4 3" /><circle cx="9.2" cy="10.5" r="1" /><circle cx="14.8" cy="10.5" r="1" /></Ico>,
    team: <Ico><circle cx="9" cy="8" r="3.2" /><path d="M3 20a6 6 0 0 1 12 0" /><path d="M16 5.6a3 3 0 0 1 0 5.4" /><path d="M18 20a6 6 0 0 0-3.2-5.3" /></Ico>,
    home: <Ico><path d="m3 11 9-8 9 8" /><path d="M5 10v10h14V10" /></Ico>,
    companies: <Ico><rect x="4" y="3" width="16" height="18" rx="1.5" /><path d="M9 8h.01M15 8h.01M9 12h.01M15 12h.01M9 16h6" /></Ico>,
    security: <Ico><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3Z" /></Ico>,
    back: <Ico><path d="m14 6-6 6 6 6" /></Ico>,
    building: <Ico><rect x="4" y="3" width="16" height="18" rx="1.5" /><path d="M9 8h.01M15 8h.01M9 12h.01M15 12h.01M9 16h6" /></Ico>,
};

export function Sidebar({ activeTab, onSetTab, activeCompany, onCloseWorkspace, userRole }: SidebarProps) {
    const hasCompany = !!activeCompany;
    const { t, lang } = useI18n();
    const he = lang === 'he';
    const canEdit = userRole !== 'viewer';
    const canAdmin = !userRole || ['owner', 'admin'].includes(userRole);

    const isActive = (tab: TabId, aliases: TabId[] = []) => activeTab === tab || aliases.includes(activeTab);

    const btn = (tab: TabId, icon: string, label: string, aliases: TabId[] = []) => (
        <button
            className={`menu-btn ${isActive(tab, aliases) ? 'active' : ''}`}
            onPointerEnter={() => preloadScreen(tab)}
            onFocus={() => preloadScreen(tab)}
            onPointerDown={() => preloadScreen(tab)}
            onClick={() => onSetTab(tab)}
        >
            <span className="icon">{ICONS[icon]}</span>
            <span>{label}</span>
        </button>
    );

    return (
        <aside className="sidebar">
            {hasCompany ? (
                <>
                    <div className="sidebar-company-badge">
                        <div className="sidebar-company-icon">{ICONS.building}</div>
                        <div>
                            <div className="sidebar-company-name">{activeCompany.name}</div>
                            <div className="sidebar-company-id">{activeCompany.company_id}</div>
                        </div>
                    </div>

                    {/* Menu ordered by the product lifecycle: overview -> build -> use -> manage */}
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'סקירה' : 'Overview'}</div>
                        {btn('companyOperations', 'overview', he ? 'מצב החברה' : 'Company status')}
                        {canAdmin && btn('companyOverview', 'overview', t.tabCompanyOverview)}
                    </div>

                    {canEdit && <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'בניית הקטלוג' : 'Build catalog'}</div>
                        {btn('companyIndexes', 'indexes', t.tabIndexes, INDEX_TABS)}
                        {btn('contentSources', 'indexes', he ? 'מקורות מידע' : 'Content sources')}
                        {canAdmin && btn('crawlerDashboard', 'crawl', t.tabLiveCrawl)}
                    </div>}

                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'שימוש בקטלוג' : 'Use catalog'}</div>
                        {btn('companySearch', 'search', t.tabSearch, COMPANY_SEARCH_TABS)}
                        {canEdit && btn('searchQuality', 'search', he ? 'איכות החיפוש' : 'Search quality')}
                        {canAdmin && btn('glassixMcp', 'glassix', t.tabGlassix, GLASSIX_TABS)}
                    </div>

                    {canAdmin && <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'ניהול' : 'Manage'}</div>
                        {btn('companyUsers', 'team', t.tabTeam, TEAM_TABS)}
                        {(!userRole || userRole === 'owner') && btn('companyBackups', 'security', he ? 'גיבויים' : 'Backups')}
                        {btn('configurationHistory', 'overview', he ? 'היסטוריית שינויים' : 'Change history')}
                    </div>}

                    <div className="sidebar-bottom">
                        <button className="menu-btn back-btn" onClick={onCloseWorkspace}>
                            <span className="icon">{ICONS.back}</span>{userRole ? (he ? 'חזרה למצב החברה' : 'Back to company status') : t.tabBackToHub}
                        </button>
                    </div>
                </>
            ) : (
                <>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navMainHub}</div>
                        {btn('welcome', 'home', t.tabHome)}
                        {btn('operations', 'overview', he ? 'מצב כל החברות' : 'All company status')}
                        {btn('manageCompanies', 'companies', t.tabManageCompanies)}
                    </div>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navGlobalGov}</div>
                        {btn('globalSecurity', 'security', t.tabGlobalSecurity)}
                        {btn('globalBackups', 'security', he ? 'גיבויים וענן' : 'Backups & cloud')}
                    </div>
                </>
            )}
        </aside>
    );
}
