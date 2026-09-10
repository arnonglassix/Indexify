import type { TabId } from './types';

export const screenLoaders = {
    operations: () => import('./components/Operations').then(module => ({ default: module.Operations })),
    searchQuality: () => import('./components/SearchQuality').then(module => ({ default: module.SearchQuality })),
    configurationHistory: () => import('./components/ConfigurationHistory').then(module => ({ default: module.ConfigurationHistory })),
    companyBackups: () => import('./components/Backups').then(module => ({ default: module.Backups })),
    globalBackups: () => import('./components/Backups').then(module => ({ default: module.Backups })),
    companyOverview: () => import('./components/CompanyOverview').then(module => ({ default: module.CompanyOverview })),
    companySearch: () => import('./components/CompanySearch').then(module => ({ default: module.CompanySearch })),
    manageCompanies: () => import('./components/CompanyForm').then(module => ({ default: module.CompanyForm })),
    globalSecurity: () => import('./components/GlobalSecurity').then(module => ({ default: module.GlobalSecurity })),
    crawlerDashboard: () => import('./components/CrawlerDashboard').then(module => ({ default: module.CrawlerDashboard })),
    companyIndexes: () => import('./components/CompanyIndexes').then(module => ({ default: module.CompanyIndexes })),
    glassixMcp: () => import('./components/CompanyGlassix').then(module => ({ default: module.CompanyGlassix })),
    companyUsers: () => import('./components/CompanyTeam').then(module => ({ default: module.CompanyTeam })),
};

export function preloadScreen(tab: TabId) {
    if (tab in screenLoaders) {
        // Imports are cached by the browser; failed prefetches leave normal navigation available.
        void screenLoaders[tab as keyof typeof screenLoaders]().catch(() => undefined);
    }
}
