import { preloadScreen } from '../screens';
import { Icon } from './icons';
import * as api from '../api';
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


export function Sidebar({ activeTab, onSetTab, activeCompany, onCloseWorkspace, userRole }: SidebarProps) {
    const hasCompany = !!activeCompany;
    const { t, lang } = useI18n();
    const he = lang === 'he';
    const canAdmin = !userRole || ['owner', 'admin'].includes(userRole);
    // A user sees the screens their own permissions reach, not just their role's.
    const canBuild = canAdmin || api.canAny('sources') || api.canAny('upload') || api.canAny('crawl');
    const canQuality = canAdmin || api.canAny('quality');
    const dataTypes = activeCompany?.data_types?.length ? activeCompany.data_types : ['catalog', 'content'];
    const usesCatalog = dataTypes.includes('catalog');
    const usesContent = dataTypes.includes('content');
    const buildTitle = usesCatalog ? (he ? 'בניית הקטלוג' : 'Build catalog') : (he ? 'בניית המידע' : 'Build content');

    const isActive = (tab: TabId, aliases: TabId[] = []) => activeTab === tab || aliases.includes(activeTab);

    const btn = (tab: TabId, icon: string, label: string, aliases: TabId[] = []) => (
        <button
            className={`menu-btn ${isActive(tab, aliases) ? 'active' : ''}`}
            onPointerEnter={() => preloadScreen(tab)}
            onFocus={() => preloadScreen(tab)}
            onPointerDown={() => preloadScreen(tab)}
            onClick={() => onSetTab(tab)}
        >
            <span className="icon"><Icon name={icon} size={17} /></span>
            <span>{label}</span>
        </button>
    );

    return (
        <aside className="sidebar">
            {hasCompany ? (
                <>
                    <div className="sidebar-company-badge">
                        <div className="sidebar-company-icon"><Icon name="building" size={22} /></div>
                        <div>
                            <div className="sidebar-company-name">{activeCompany.name}</div>
                            <div className="sidebar-company-id">{activeCompany.company_id}</div>
                        </div>
                    </div>

                    {/* Menu ordered by the product lifecycle: overview -> build -> use -> manage */}
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'סקירה' : 'Overview'}</div>
                        {btn('companyOperations', 'chart', he ? 'מצב החברה' : 'Company status')}
                        {canAdmin && btn('companyOverview', 'overview', t.tabCompanyOverview)}
                    </div>

                    {canBuild && <div className="sidebar-section">
                        <div className="sidebar-section-title">{buildTitle}</div>
                        {usesCatalog && btn('companyIndexes', 'indexes', t.tabIndexes, INDEX_TABS)}
                        {usesContent && btn('contentSources', 'link', he ? 'מקורות ידע' : 'Content sources')}
                        {canAdmin && btn('crawlerDashboard', 'crawl', t.tabLiveCrawl)}
                    </div>}

                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'שימוש בקטלוג' : 'Use catalog'}</div>
                        {btn('companySearch', 'search', t.tabSearch, COMPANY_SEARCH_TABS)}
                        {canQuality && btn('searchQuality', 'clipboard', he ? 'איכות החיפוש' : 'Search quality')}
                        {canAdmin && btn('glassixMcp', 'chat', t.tabGlassix, GLASSIX_TABS)}
                    </div>

                    {canAdmin && <div className="sidebar-section">
                        <div className="sidebar-section-title">{he ? 'ניהול' : 'Manage'}</div>
                        {btn('companyUsers', 'team', t.tabTeam, TEAM_TABS)}
                        {(!userRole || userRole === 'owner') && btn('companyBackups', 'package', he ? 'גיבויים' : 'Backups')}
                        {btn('configurationHistory', 'clock', he ? 'היסטוריית שינויים' : 'Change history')}
                    </div>}

                    <div className="sidebar-bottom">
                        <button className="menu-btn back-btn" onClick={onCloseWorkspace}>
                            <span className="icon"><Icon name="back" size={17} /></span>{userRole ? (he ? 'חזרה למצב החברה' : 'Back to company status') : t.tabBackToHub}
                        </button>
                    </div>
                </>
            ) : (
                <>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navMainHub}</div>
                        {btn('welcome', 'home', t.tabHome)}
                        {btn('operations', 'chart', he ? 'מצב כל החברות' : 'All company status')}
                        {btn('manageCompanies', 'building', t.tabManageCompanies)}
                    </div>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navGlobalGov}</div>
                        {btn('globalSecurity', 'shield', t.tabGlobalSecurity)}
                        {btn('globalBackups', 'package', he ? 'גיבויים וענן' : 'Backups & cloud')}
                    </div>
                </>
            )}
        </aside>
    );
}
