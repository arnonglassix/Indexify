import type { TabId } from './types';

export const screenLoaders = {
    companyOperations: () => import('./components/CompanyStatus').then(module => ({ default: module.CompanyStatus })),
    searchQuality: () => import('./components/SearchQuality').then(module => ({ default: module.SearchQuality })),
    configurationHistory: () => import('./components/ConfigurationHistory').then(module => ({ default: module.ConfigurationHistory })),
    companyBackups: () => import('./components/Backups').then(module => ({ default: module.Backups })),
    globalBackups: () => import('./components/Backups').then(module => ({ default: module.Backups })),
    companySearch: () => import('./components/CompanySearch').then(module => ({ default: module.CompanySearch })),
    manageCompanies: () => import('./components/CompanyForm').then(module => ({ default: module.CompanyForm })),
    globalSecurity: () => import('./components/GlobalSecurity').then(module => ({ default: module.GlobalSecurity })),
    crawlerDashboard: () => import('./components/CrawlerDashboard').then(module => ({ default: module.CrawlerDashboard })),
    companyIndexes: () => import('./components/CompanyIndexes').then(module => ({ default: module.CompanyIndexes })),
    glassixMcp: () => import('./components/CompanyGlassix').then(module => ({ default: module.CompanyGlassix })),
    companyUsers: () => import('./components/CompanyTeam').then(module => ({ default: module.CompanyTeam })),
};

/** Ids that older links and code used for a screen that now has one id. */
export const LEGACY_TABS: Record<string, TabId> = {
    operations: 'welcome',
    companyOverview: 'companyOperations',
    companyDashboard: 'companyOperations',
    vendorSources: 'companyIndexes',
    smartAiCrawler: 'companyIndexes',
    vectorSandbox: 'companySearch',
    customerSimulator: 'glassixMcp',
    companySecurity: 'companyUsers',
};

/** The one id of a screen, whatever it was called when the link was made. */
export function canonicalTab(tab: string): TabId {
    return (LEGACY_TABS[tab] ?? tab) as TabId;
}

export function preloadScreen(tab: TabId) {
    if (tab in screenLoaders) {
        // Imports are cached by the browser; failed prefetches leave normal navigation available.
        void screenLoaders[tab as keyof typeof screenLoaders]().catch(() => undefined);
    }
}
