import { useState, useEffect, useCallback, useMemo } from 'react';
import type { Company, TabId, ApiKeys, GlobalKeys, CompanyScopedKeys } from './types';
import * as api from './api';
import { TopBar } from './components/TopBar';
import { Sidebar } from './components/Sidebar';
import { WelcomePage } from './components/WelcomePage';
import { CompanyOverview } from './components/CompanyOverview';
import { CompanySearch } from './components/CompanySearch';
import { CompanyForm } from './components/CompanyForm';
import { GlobalSecurity } from './components/GlobalSecurity';
import { CrawlerDashboard } from './components/CrawlerDashboard';
import { CompanyIndexes } from './components/CompanyIndexes';
import { CompanyGlassix } from './components/CompanyGlassix';
import { CompanyTeam } from './components/CompanyTeam';
import { Toast } from './components/Toast';
import { useI18n } from './i18n';

const KEYS_STORAGE_V2 = 'holycow_keys_v2';
const KEYS_STORAGE_LEGACY = 'holycrawler_api_keys';
const DEFAULT_COMPANY_KEYS: CompanyScopedKeys = { companyEndpointKey: '', companyAdminKey: '' };
const DEFAULT_GLOBAL_KEYS: GlobalKeys = { apiKey: '', superAdminKey: '' };
const DEFAULT_COMPANY_SCOPE = '__default__';

interface StoredKeysV2 {
  version: 2;
  global: GlobalKeys;
  companyScoped: Record<string, CompanyScopedKeys>;
}

interface LoadedKeysState {
  global: GlobalKeys;
  companyScoped: Record<string, CompanyScopedKeys>;
}

function normalizeCompanyId(companyId: string | null | undefined): string {
  return String(companyId || '').trim().toLowerCase();
}

const COMPANY_HASH: Record<string, TabId> = {
  overview: 'companyOverview',
  indexes: 'companyIndexes',
  crawl: 'crawlerDashboard',
  search: 'companySearch',
  glassix: 'glassixMcp',
  team: 'companyUsers',
};

const HASH_COMPANY_SLUG: Partial<Record<TabId, string>> = {
  companyOverview: 'overview',
  companyIndexes: 'indexes',
  vendorSources: 'indexes',
  smartAiCrawler: 'indexes',
  crawlerDashboard: 'crawl',
  companySearch: 'search',
  vectorSandbox: 'search',
  glassixMcp: 'glassix',
  customerSimulator: 'glassix',
  companyUsers: 'team',
  companySecurity: 'team',
};

function parseLocationHash(): { companyId: string | null; tab: TabId } {
  const raw = (window.location.hash || '').replace(/^#\/?/, '');
  const parts = raw.split('/').filter(Boolean);
  if (parts[0] === 'company' && parts[1]) {
    const slug = parts[2] || 'overview';
    return { companyId: parts[1].toLowerCase(), tab: COMPANY_HASH[slug] || 'companyOverview' };
  }
  if (parts[0] === 'hub' && parts[1] === 'companies') return { companyId: null, tab: 'manageCompanies' };
  if (parts[0] === 'hub' && parts[1] === 'security') return { companyId: null, tab: 'globalSecurity' };
  return { companyId: null, tab: 'welcome' };
}

function buildHash(tab: TabId, companyId: string | null): string {
  if (companyId) {
    const slug = HASH_COMPANY_SLUG[tab] || 'overview';
    return `#/company/${companyId}/${slug}`;
  }
  if (tab === 'manageCompanies') return '#/hub/companies';
  if (tab === 'globalSecurity') return '#/hub/security';
  return '#/hub';
}

function cleanScopedKeys(value: CompanyScopedKeys | null | undefined): CompanyScopedKeys {
  return {
    companyEndpointKey: String(value?.companyEndpointKey || '').trim(),
    companyAdminKey: String(value?.companyAdminKey || '').trim(),
  };
}

function resolveCompanyScopedKeys(
  companyScoped: Record<string, CompanyScopedKeys>,
  companyId: string | null | undefined
): CompanyScopedKeys {
  const normalized = normalizeCompanyId(companyId);
  if (normalized && companyScoped[normalized]) return cleanScopedKeys(companyScoped[normalized]);
  return { ...DEFAULT_COMPANY_KEYS };
}

function mapTab(tab: TabId): TabId {
  if (tab === 'vendorSources' || tab === 'smartAiCrawler') return 'companyIndexes';
  if (tab === 'vectorSandbox') return 'companySearch';
  if (tab === 'customerSimulator') return 'glassixMcp';
  if (tab === 'companySecurity') return 'companyUsers';
  if (tab === 'companyDashboard') return 'companyOverview';
  return tab;
}

const COMPANY_TABS: TabId[] = [
  'companyOverview',
  'companySearch',
  'companyUsers',
  'crawlerDashboard',
  'companyIndexes',
  'glassixMcp',
];

function composeApiKeys(
  global: GlobalKeys,
  companyScoped: Record<string, CompanyScopedKeys>,
  companyId?: string | null
): ApiKeys {
  const scoped = companyId ? resolveCompanyScopedKeys(companyScoped, companyId) : DEFAULT_COMPANY_KEYS;
  return {
    apiKey: String(global.apiKey || '').trim(),
    superAdminKey: String(global.superAdminKey || '').trim(),
    companyEndpointKey: scoped.companyEndpointKey,
    companyAdminKey: scoped.companyAdminKey,
  };
}

function loadKeysFromStorage(): LoadedKeysState {
  try {
    const rawV2 = localStorage.getItem(KEYS_STORAGE_V2);
    if (rawV2) {
      const parsed = JSON.parse(rawV2) as StoredKeysV2;
      const global: GlobalKeys = {
        apiKey: String(parsed?.global?.apiKey || '').trim(),
        superAdminKey: String(parsed?.global?.superAdminKey || '').trim(),
      };
      const companyScoped: Record<string, CompanyScopedKeys> = {};
      const entries = Object.entries(parsed?.companyScoped || {});
      for (const [rawCompanyId, rawScoped] of entries) {
        const companyId = normalizeCompanyId(rawCompanyId);
        if (!companyId) continue;
        companyScoped[companyId] = cleanScopedKeys(rawScoped);
      }
      return { global, companyScoped };
    }
    const rawLegacy = localStorage.getItem(KEYS_STORAGE_LEGACY);
    if (rawLegacy) {
      const parsed = JSON.parse(rawLegacy) as Partial<ApiKeys>;
      const global: GlobalKeys = {
        apiKey: String(parsed?.apiKey || '').trim(),
        superAdminKey: String(parsed?.superAdminKey || '').trim(),
      };
      const fallbackScoped = cleanScopedKeys({
        companyEndpointKey: String(parsed?.companyEndpointKey || '').trim(),
        companyAdminKey: String(parsed?.companyAdminKey || '').trim(),
      });
      const companyScoped: Record<string, CompanyScopedKeys> = {};
      if (fallbackScoped.companyEndpointKey || fallbackScoped.companyAdminKey) {
        companyScoped[DEFAULT_COMPANY_SCOPE] = fallbackScoped;
      }
      return { global, companyScoped };
    }
  } catch { /* noop */ }
  return { global: { ...DEFAULT_GLOBAL_KEYS }, companyScoped: {} };
}

export default function App() {
  const { lang, dir } = useI18n();
  const initialHash = parseLocationHash();
  const [tab, setTab] = useState<TabId>(initialHash.tab);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [activeCompany, setActiveCompany] = useState<Company | null>(null);
  const [activeRole, setActiveRole] = useState('viewer');
  const [loading, setLoading] = useState(false);
  const [globalKeys, setGlobalKeys] = useState<GlobalKeys>(() => loadKeysFromStorage().global);
  const [companyKeysById, setCompanyKeysById] = useState<Record<string, CompanyScopedKeys>>(() => loadKeysFromStorage().companyScoped);
  const [toast, setToast] = useState<{ message: string; type: 'info' | 'success' | 'error' } | null>(null);

  const activeCompanyKeys = useMemo(
    () => resolveCompanyScopedKeys(companyKeysById, activeCompany?.company_id),
    [companyKeysById, activeCompany]
  );

  const activeApiKeys = useMemo(
    () => composeApiKeys(globalKeys, companyKeysById, activeCompany?.company_id),
    [globalKeys, companyKeysById, activeCompany]
  );

  const globalApiKeys = useMemo(
    () => composeApiKeys(globalKeys, companyKeysById),
    [globalKeys, companyKeysById]
  );

  // Persist keys to localStorage
  useEffect(() => {
    const payload: StoredKeysV2 = {
      version: 2,
      global: {
        apiKey: String(globalKeys.apiKey || '').trim(),
        superAdminKey: String(globalKeys.superAdminKey || '').trim(),
      },
      companyScoped: companyKeysById,
    };
    localStorage.setItem(KEYS_STORAGE_V2, JSON.stringify(payload));
  }, [globalKeys, companyKeysById]);

  const showToast = useCallback((message: string, type: 'info' | 'success' | 'error' = 'info') => {
    setToast({ message, type });
  }, []);

  const applyGlobalKeys = useCallback((next: GlobalKeys, overwrite = false) => {
    setGlobalKeys((prev) => ({
      apiKey: overwrite || !prev.apiKey ? String(next.apiKey || prev.apiKey || '').trim() : prev.apiKey,
      superAdminKey: overwrite || !prev.superAdminKey ? String(next.superAdminKey || prev.superAdminKey || '').trim() : prev.superAdminKey,
    }));
  }, []);

  const applyCompanyKeys = useCallback((companyId: string, next: CompanyScopedKeys, overwrite = false) => {
    const id = normalizeCompanyId(companyId);
    if (!id) return;
    const clean = cleanScopedKeys(next);
    if (!clean.companyEndpointKey && !clean.companyAdminKey) return;
    setCompanyKeysById((prev) => {
      const existing = cleanScopedKeys(prev[id]);
      const merged = {
        companyEndpointKey: overwrite || !existing.companyEndpointKey ? clean.companyEndpointKey || existing.companyEndpointKey : existing.companyEndpointKey,
        companyAdminKey: overwrite || !existing.companyAdminKey ? clean.companyAdminKey || existing.companyAdminKey : existing.companyAdminKey,
      };
      return { ...prev, [id]: merged };
    });
  }, []);

  const provisionKeys = useCallback(async (companyId?: string | null, overwrite = false) => {
    const requestKeys = composeApiKeys(globalKeys, companyKeysById, companyId);
    const data = await api.bootstrapSession(requestKeys, companyId || undefined, false);
    applyGlobalKeys({
      apiKey: data.global?.api_key || '',
      superAdminKey: data.global?.super_admin_key || '',
    }, overwrite);
    if (data.company?.company_id) {
      applyCompanyKeys(data.company.company_id, {
        companyEndpointKey: data.company.company_endpoint_key || '',
        companyAdminKey: data.company.company_admin_key || '',
      }, overwrite);
    }
    return data;
  }, [applyGlobalKeys, applyCompanyKeys, globalKeys, companyKeysById]);

  const refreshCompanies = useCallback(async () => {
    if (!activeApiKeys.superAdminKey && !activeApiKeys.companyAdminKey) {
      setCompanies([]);
      return;
    }
    setLoading(true);
    try {
      const data = await api.loadCompanies(activeApiKeys, activeCompany?.company_id);
      const list = data?.items || data?.companies || [];
      setCompanies(list);
      showToast(`${list.length} companies loaded`, 'success');
    } catch (err) {
      setCompanies([]);
      showToast(`Failed to load companies: ${err instanceof Error ? err.message : String(err)}`, 'error');
    } finally {
      setLoading(false);
    }
  }, [activeApiKeys, activeCompany, showToast]);

  const handleOpenWorkspace = useCallback(async (companyId: string, nextTab: TabId = 'companyOverview') => {
    setLoading(true);
    showToast(`Opening workspace ${companyId}...`, 'info');
    try {
      const requestKeys = composeApiKeys(globalKeys, companyKeysById, companyId);
      const data = await api.openWorkspace(requestKeys, companyId);
      setActiveCompany(data.company);
      setActiveRole(data.role);
      const mapped = mapTab(nextTab === 'welcome' ? 'companyOverview' : nextTab);
      setTab(mapped);
      window.location.hash = buildHash(mapped, data.company.company_id || companyId);
      showToast(`Entered ${data.company.name}`, 'success');
    } catch (err) {
      showToast(`Failed to open workspace: ${err instanceof Error ? err.message : String(err)}`, 'error');
    } finally {
      setLoading(false);
    }
  }, [globalKeys, companyKeysById, showToast]);

  const handleCompanyLogin = async (companyId: string, adminKey: string) => {
    const id = normalizeCompanyId(companyId);
    const nextKeys = { companyAdminKey: adminKey.trim(), companyEndpointKey: '' };
    const requestKeys = { ...globalApiKeys, ...nextKeys };
    const data = await api.openWorkspace(requestKeys, id);
    applyCompanyKeys(id, nextKeys, true);
    setActiveCompany(data.company);
    setActiveRole(data.role);
    setCompanies([data.company]);
    setTab('companyOverview');
    window.location.hash = buildHash('companyOverview', id);
    showToast(lang === 'he' ? `נכנסת לחברה ${data.company.name}` : `Signed in to ${data.company.name}`, 'success');
  };

  const handleCloseWorkspace = useCallback(() => {
    setActiveCompany(null);
    setActiveRole('viewer');
    setTab('welcome');
    window.location.hash = '#/hub';
    showToast('Returned to Super Admin Hub', 'info');
  }, [showToast]);

  useEffect(() => {
    const parsed = parseLocationHash();
    if (parsed.companyId) {
      void handleOpenWorkspace(parsed.companyId, parsed.tab);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const onHash = () => {
      const parsed = parseLocationHash();
      if (parsed.companyId) {
        const sameCompany = normalizeCompanyId(activeCompany?.company_id) === normalizeCompanyId(parsed.companyId);
        if (sameCompany) {
          setTab(mapTab(parsed.tab));
        } else {
          void handleOpenWorkspace(parsed.companyId, parsed.tab);
        }
      } else {
        setActiveCompany(null);
        setTab(mapTab(parsed.tab));
      }
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [activeCompany, handleOpenWorkspace]);

  const handleSetTab = (newTab: TabId) => {
    const mapped = mapTab(newTab);
    if (COMPANY_TABS.includes(mapped) && !activeCompany) {
      showToast(lang === 'he' ? 'פתחו קודם חברה כדי לראות אינדקסים וסחיבה' : 'Open a company first to see indexes and crawl', 'error');
      setTab('welcome');
      window.location.hash = '#/hub';
      return;
    }
    setTab(mapped);
    window.location.hash = buildHash(mapped, activeCompany?.company_id || null);
  };

  const companyScreenMissing = (
    <div className="empty-state">
      <div className="empty-title">{loading
        ? (lang === 'he' ? 'פותח את מרחב החברה…' : 'Opening company workspace…')
        : (lang === 'he' ? 'אין חברה פתוחה' : 'No company open')}</div>
      <p className="empty-copy">
        {lang === 'he'
          ? 'מסך האינדקסים, הסחיבה והחיפוש נמצאים בתוך חברה. פתחו לקוח מהבית ואז לחצו אינדקסים בסרגל.'
          : 'Indexes, crawl, and search live inside a company. Open a client from Home, then click Indexes.'}
      </p>
      <button className="btn" onClick={() => handleSetTab('welcome')}>
        {lang === 'he' ? 'חזרה לבית' : 'Back to home'}
      </button>
    </div>
  );

  const renderTab = () => {
    switch (tab) {
      case 'welcome':
        return <WelcomePage companies={companies} onRefresh={refreshCompanies} loading={loading}
          onOpenWorkspace={handleOpenWorkspace} onNavigate={handleSetTab} />;
      case 'companyIndexes':
      case 'vendorSources':
      case 'smartAiCrawler':
        return activeCompany ? (
          <CompanyIndexes
            company={activeCompany}
            keys={activeApiKeys}
            onToast={showToast}
            onOpenLiveCrawl={() => handleSetTab('crawlerDashboard')}
          />
        ) : companyScreenMissing;
      case 'companyOverview':
      case 'companyDashboard':
        return activeCompany ? (
          <CompanyOverview
            company={activeCompany}
            role={activeRole}
            keys={activeApiKeys}
            onToast={showToast}
            onOpenIndexes={() => handleSetTab('companyIndexes')}
            onOpenCrawl={() => handleSetTab('crawlerDashboard')}
          />
        ) : companyScreenMissing;
      case 'companySearch':
      case 'vectorSandbox':
        return activeCompany ? <CompanySearch company={activeCompany} keys={activeApiKeys} onToast={showToast} /> : companyScreenMissing;
      case 'companySecurity':
      case 'companyUsers':
        return activeCompany ? <CompanyTeam company={activeCompany} keys={activeApiKeys} onToast={showToast} /> : companyScreenMissing;
      case 'crawlerDashboard':
        return activeCompany ? (
          <CrawlerDashboard
            company={activeCompany}
            keys={activeApiKeys}
            onToast={showToast}
            onOpenVendorSources={() => handleSetTab('companyIndexes')}
            onOpenSmartAi={() => handleSetTab('companyIndexes')}
          />
        ) : companyScreenMissing;
      case 'customerSimulator':
      case 'glassixMcp':
        return activeCompany ? (
          <CompanyGlassix company={activeCompany} keys={activeApiKeys} onToast={showToast} />
        ) : companyScreenMissing;
      case 'manageCompanies':
        return <CompanyForm companies={companies} keys={globalApiKeys}
          onRefresh={refreshCompanies} onOpenWorkspace={handleOpenWorkspace} onToast={showToast} loading={loading}
          onNavigateTab={handleSetTab} />;
      case 'globalSecurity':
        return <GlobalSecurity keys={globalApiKeys} onToast={showToast} />;
      default:
        return companyScreenMissing;
    }
  };

  const hasAnyCompanyKeys = useMemo(
    () => Object.values(companyKeysById).some((item) => !!(item?.companyEndpointKey || item?.companyAdminKey)),
    [companyKeysById]
  );

  const hasKeys = !!(
    globalKeys.apiKey ||
    globalKeys.superAdminKey ||
    activeCompanyKeys.companyEndpointKey ||
    activeCompanyKeys.companyAdminKey ||
    hasAnyCompanyKeys
  );

  const handleGlobalKeysChange = useCallback((next: GlobalKeys) => {
    setGlobalKeys({
      apiKey: String(next.apiKey || '').trim(),
      superAdminKey: String(next.superAdminKey || '').trim(),
    });
  }, []);

  const handleActiveCompanyKeysChange = useCallback((next: CompanyScopedKeys) => {
    if (!activeCompany?.company_id) return;
    const companyId = normalizeCompanyId(activeCompany.company_id);
    if (!companyId) return;
    const clean = cleanScopedKeys(next);
    setCompanyKeysById((prev) => {
      const out = { ...prev };
      if (!clean.companyEndpointKey && !clean.companyAdminKey) {
        delete out[companyId];
      } else {
        out[companyId] = clean;
      }
      return out;
    });
  }, [activeCompany]);

  return (
    <div className="app-shell" dir={dir}>
      <TopBar
        globalKeys={globalKeys}
        companyKeys={activeCompanyKeys}
        onGlobalKeysChange={handleGlobalKeysChange}
        onCompanyKeysChange={handleActiveCompanyKeysChange}
        activeCompany={activeCompany}
        activeRole={activeRole}
        hasKeys={hasKeys}
        onCompanyLogin={handleCompanyLogin}
        onCredentialsSaved={() => { void refreshCompanies(); }}
        onProvisionKeys={async (overwrite = true) => {
          try {
            await provisionKeys(activeCompany?.company_id, overwrite);
            showToast(lang === 'he' ? 'המפתחות הונפקו ומולאו' : 'Keys issued and filled', 'success');
          } catch (err) {
            showToast(`Key provision failed: ${err instanceof Error ? err.message : String(err)}`, 'error');
          }
        }}
      />
      <div className="layout">
        <Sidebar
          activeTab={tab}
          onSetTab={handleSetTab}
          activeCompany={activeCompany}
          onCloseWorkspace={handleCloseWorkspace}
        />
        <main className="main">
          <div key={tab} className="tab-content">
            {renderTab()}
          </div>
        </main>
      </div>
      {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
    </div>
  );
}
