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

export function Sidebar({ activeTab, onSetTab, activeCompany, onCloseWorkspace, userRole }: SidebarProps) {
    const hasCompany = !!activeCompany;
    const { t } = useI18n();
    const canAdmin = !userRole || ['owner', 'admin'].includes(userRole);
    // A user sees the screens their own permissions reach, not just their role's.
    const canBuild = canAdmin || api.canAny('sources') || api.canAny('upload') || api.canAny('crawl');
    const canQuality = canAdmin || api.canAny('quality');
    const dataTypes = activeCompany?.data_types?.length ? activeCompany.data_types : ['catalog', 'content'];
    const usesCatalog = dataTypes.includes('catalog');
    const usesContent = dataTypes.includes('content');
    const buildTitle = usesCatalog ? t.navBuildCatalog : t.navBuildContent;
    // The group of search, checks and Glassix is named for what the company keeps.
    const useTitle = usesCatalog && usesContent ? t.navUse : usesCatalog ? t.navUseCatalog : t.navUseContent;

    const btn = (tab: TabId, icon: string, label: string) => (
        <button
            className={`menu-btn ${activeTab === tab ? 'active' : ''}`}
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
                        <div className="sidebar-section-title">{t.navOverview}</div>
                        {btn('companyOperations', 'chart', t.statusTitle)}
                    </div>

                    {canBuild && <div className="sidebar-section">
                        <div className="sidebar-section-title">{buildTitle}</div>
                        {usesCatalog && btn('companyIndexes', 'indexes', t.tabIndexes)}
                        {usesContent && btn('contentSources', 'link', t.tabContentSources)}
                        {canAdmin && btn('crawlerDashboard', 'crawl', t.tabLiveCrawl)}
                    </div>}

                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{useTitle}</div>
                        {btn('companySearch', 'search', t.tabSearch)}
                        {canQuality && btn('searchQuality', 'clipboard', t.tabQuality)}
                        {canAdmin && btn('glassixMcp', 'chat', t.tabGlassix)}
                    </div>

                    {canAdmin && <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navManage}</div>
                        {btn('companyUsers', 'team', t.tabTeam)}
                        {(!userRole || userRole === 'owner') && btn('companyBackups', 'package', t.tabBackups)}
                        {btn('configurationHistory', 'clock', t.tabHistory)}
                    </div>}

                    {/* Someone signed in to one company has no hub to go back to. */}
                    {!userRole && <div className="sidebar-bottom">
                        <button className="menu-btn back-btn" onClick={onCloseWorkspace}>
                            <span className="icon"><Icon name="back" size={17} /></span>{t.tabBackToHub}
                        </button>
                    </div>}
                </>
            ) : (
                <>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navMainHub}</div>
                        {btn('welcome', 'home', t.statusAllCompaniesTitle)}
                        {btn('manageCompanies', 'building', t.tabManageCompanies)}
                    </div>
                    <div className="sidebar-section">
                        <div className="sidebar-section-title">{t.navGlobalGov}</div>
                        {btn('globalSecurity', 'shield', t.tabGlobalSecurity)}
                        {btn('globalBackups', 'package', t.tabGlobalBackups)}
                    </div>
                </>
            )}
        </aside>
    );
}
