import { useState, useEffect, useCallback, useMemo, useRef, lazy, Suspense } from 'react';
import type { Company, TabId, ApiKeys, GlobalKeys, CompanyScopedKeys } from './types';
import * as api from './api';
import { screenLoaders, preloadScreen, canonicalTab } from './screens';
import { AppFooter } from './components/AppFooter';
import { clearRequestCache } from './lib/requestCache';
import { TopBar } from './components/TopBar';
import { Sidebar } from './components/Sidebar';
import { WelcomePage } from './components/WelcomePage';
import { Toast } from './components/Toast';
import { useI18n, fill } from './i18n';
import { UserAccountBar, UserSignIn } from './components/UserAccess';
import { SignInPanel, type LocalAccessState } from './components/SignInPanel';
import type { StatusAction } from './components/CompanyStatus';
import { ChromeCrawlMonitor } from './components/ChromeCrawlMonitor';

const CompanyStatus = lazy(screenLoaders.companyOperations);
const Backups = lazy(screenLoaders.companyBackups);
const CompanySearch = lazy(screenLoaders.companySearch);
const CompanyForm = lazy(screenLoaders.manageCompanies);
const GlobalSecurity = lazy(screenLoaders.globalSecurity);
const CrawlerDashboard = lazy(screenLoaders.crawlerDashboard);
const CompanyIndexes = lazy(screenLoaders.companyIndexes);
const CompanyGlassix = lazy(screenLoaders.glassixMcp);
const CompanyTeam = lazy(screenLoaders.companyUsers);
const SearchQuality = lazy(screenLoaders.searchQuality);
const ConfigurationHistory = lazy(screenLoaders.configurationHistory);

const KEYS_STORAGE_V2 = 'holycow_keys_v2';
const KEYS_STORAGE_LEGACY = 'holycrawler_api_keys';
const DEFAULT_COMPANY_KEYS: CompanyScopedKeys = { companyEndpointKey: '', companyAdminKey: '' };
const DEFAULT_GLOBAL_KEYS: GlobalKeys = { apiKey: '', superAdminKey: '' };
const DEFAULT_COMPANY_SCOPE = '__default__';
// While the local sign-in service is not there yet (a fresh Windows logon, a server that
// is still starting) the portal shows its sign-in panel and keeps trying in the background.
const LOCAL_RETRY_MS = 3000;
const LOCAL_RETRY_BUDGET_MS = 90_000;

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
  status: 'companyOperations',
  quality: 'searchQuality',
  history: 'configurationHistory',
  backups: 'companyBackups',
  overview: 'companyOperations', // the former overview screen is part of the status screen
  indexes: 'companyIndexes',
  content: 'contentSources',
  crawl: 'crawlerDashboard',
  search: 'companySearch',
  glassix: 'glassixMcp',
  team: 'companyUsers',
};

const HASH_COMPANY_SLUG: Partial<Record<TabId, string>> = {
  companyOperations: 'status',
  searchQuality: 'quality',
  configurationHistory: 'history',
  companyBackups: 'backups',
  companyIndexes: 'indexes',
  contentSources: 'content',
  crawlerDashboard: 'crawl',
  companySearch: 'search',
  glassixMcp: 'glassix',
  companyUsers: 'team',
};

function parseLocationHash(): { companyId: string | null; tab: TabId } {
  const raw = (window.location.hash || '').replace(/^#\/?/, '');
  const parts = raw.split('/').filter(Boolean);
  if (parts[0] === 'company' && parts[1]) {
    const slug = parts[2] || 'status';
    return { companyId: parts[1].toLowerCase(), tab: COMPANY_HASH[slug] || 'companyOperations' };
  }
  if (parts[0] === 'hub' && parts[1] === 'companies') return { companyId: null, tab: 'manageCompanies' };
  if (parts[0] === 'hub' && parts[1] === 'security') return { companyId: null, tab: 'globalSecurity' };
  if (parts[0] === 'hub' && parts[1] === 'backups') return { companyId: null, tab: 'globalBackups' };
  // #/hub/status was the all-companies status screen, which is now the home screen.
  return { companyId: null, tab: 'welcome' };
}

function buildHash(tab: TabId, companyId: string | null): string {
  if (companyId) {
    const slug = HASH_COMPANY_SLUG[tab] || 'status';
    return `#/company/${companyId}/${slug}`;
  }
  if (tab === 'manageCompanies') return '#/hub/companies';
  if (tab === 'globalSecurity') return '#/hub/security';
  if (tab === 'globalBackups') return '#/hub/backups';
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

const COMPANY_TABS: TabId[] = [
  'companyOperations', 'searchQuality', 'configurationHistory',
  'companyBackups',
  'companySearch',
  'companyUsers',
  'crawlerDashboard',
  'companyIndexes',
  'contentSources',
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
  const { lang, dir, t } = useI18n();
  const initialHash = parseLocationHash();
  const [tab, setTab] = useState<TabId>(initialHash.tab);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [companiesError, setCompaniesError] = useState('');
  const companiesRequestVersion = useRef(0);
  const [restoringAccess, setRestoringAccess] = useState(true);
  const [localAccess, setLocalAccess] = useState<LocalAccessState>(null);
  const [retryTick, setRetryTick] = useState(0);
  const [refreshAfterKey, setRefreshAfterKey] = useState(false);
  const [studioCompanyId, setStudioCompanyId] = useState<string | null>(null);
  const signedInRef = useRef(false);
  const [userMode, setUserMode] = useState(() => localStorage.getItem('holycow_access_mode') === 'user' || window.location.hash.startsWith('#/login'));
  const [userSession, setUserSession] = useState<api.PortalSession | null>(null);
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
    if (userMode) return;
    const payload: StoredKeysV2 = {
      version: 2,
      global: {
        apiKey: String(globalKeys.apiKey || '').trim(),
        superAdminKey: String(globalKeys.superAdminKey || '').trim(),
      },
      companyScoped: companyKeysById,
    };
    localStorage.setItem(KEYS_STORAGE_V2, JSON.stringify(payload));
  }, [globalKeys, companyKeysById, userMode]);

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
    const requestVersion = ++companiesRequestVersion.current;
    setCompaniesError('');
    if (!userSession && !activeApiKeys.superAdminKey && !activeApiKeys.companyAdminKey) {
      setCompanies([]);
      return;
    }
    setLoading(true);
    try {
      const data = await api.loadCompanies(activeApiKeys, activeCompany?.company_id);
      const list = data?.items || data?.companies || [];
      if (requestVersion !== companiesRequestVersion.current) return;
      setCompanies(list);
    } catch (err) {
      if (requestVersion !== companiesRequestVersion.current) return;
      setCompanies([]);
      setCompaniesError(err instanceof Error ? err.message : String(err));
      showToast(fill(t.toastCompaniesFailed, { error: err instanceof Error ? err.message : String(err) }), 'error');
    } finally {
      setLoading(false);
    }
  }, [activeApiKeys, activeCompany, showToast, t, userSession]);

  const acceptUserSession = async (session: api.PortalSession) => {
    const requested = parseLocationHash();
    api.setPortalSession(session);
    localStorage.setItem('holycow_access_mode', 'user');
    localStorage.removeItem(KEYS_STORAGE_V2); localStorage.removeItem(KEYS_STORAGE_LEGACY);
    setGlobalKeys({ ...DEFAULT_GLOBAL_KEYS }); setCompanyKeysById({});
    // The destination is known from the session alone, so fetch its chunk while the
    // workspace request is in flight rather than waiting for it to resolve first.
    const destination = requested.companyId === session.user.company_id ? requested.tab : 'companyOperations';
    preloadScreen(canonicalTab(destination));
    const workspace = await api.openWorkspace({ ...DEFAULT_GLOBAL_KEYS, ...DEFAULT_COMPANY_KEYS }, session.user.company_id);
    setUserSession(session); setCompanies([workspace.company]); setActiveCompany(workspace.company);
    setActiveRole(session.user.role); setCompaniesError(''); setToast(null);
    setTab(destination); window.location.hash = buildHash(destination, session.user.company_id);
  };

  const signOut = async () => {
    await api.signOutUser(); setUserSession(null); setActiveCompany(null); setCompanies([]);
    setGlobalKeys({ ...DEFAULT_GLOBAL_KEYS }); setCompanyKeysById({});
    localStorage.removeItem(KEYS_STORAGE_V2); localStorage.removeItem(KEYS_STORAGE_LEGACY);
    localStorage.setItem('holycow_access_mode', 'user'); window.location.hash = '#/login';
  };

  useEffect(() => {
    const expired = () => {
      api.setPortalSession(null); setUserSession(null); setActiveCompany(null); setCompanies([]);
      setToast(null); window.location.hash = '#/login';
    };
    window.addEventListener('portal-session-expired', expired);
    return () => window.removeEventListener('portal-session-expired', expired);
  }, []);

  // Once a company is open, fetch the code of every company screen in the background,
  // so a click in the menu shows the screen at once instead of "loading screen".
  const openCompanyId = activeCompany?.company_id;
  useEffect(() => {
    if (!openCompanyId) return;
    const handle = window.setTimeout(() => COMPANY_TABS.forEach((screen) => preloadScreen(screen)), 400);
    return () => window.clearTimeout(handle);
  }, [openCompanyId]);

  useEffect(() => {
    let cancelled = false;
    if (userMode) {
      setRestoringAccess(true);
      void api.currentUserSession().then(async session => {
        const requested = window.location.hash.startsWith('#/login/') ? window.location.hash.split('/')[2] : '';
        if (requested && requested !== session.user.company_id) { await api.signOutUser(); return; }
        if (!cancelled) await acceptUserSession(session);
      })
        .catch(() => { api.setPortalSession(null); setUserSession(null); })
        .finally(() => { if (!cancelled) setRestoringAccess(false); });
      return () => { cancelled = true; };
    }
    // Native bootstrap or the host launcher authorizes local recovery.
    if (!['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)) {
      setRestoringAccess(false);
      return;
    }
    const restoreLocalSession = async () => {
      const startedAt = Date.now();
      // The first attempt decides whether the sign-in panel shows. A retry goes on in the
      // background, and stops once the local service answers or the person signs in.
      for (let attempt = 0; !cancelled; attempt += 1) {
        try {
          const session = await api.restoreLocalSession(globalApiKeys, { native: attempt === 0 });
          const restored = { apiKey: session.global?.api_key || '', superAdminKey: session.global?.super_admin_key || '' };
          if (cancelled || !restored.superAdminKey) break;
          // Replace stale saved keys with the credentials authorized by this server.
          applyGlobalKeys(restored, true);
          ++companiesRequestVersion.current;
          const data = await api.loadCompanies({ ...restored, ...DEFAULT_COMPANY_KEYS });
          if (!cancelled) {
            setCompanies(data?.items || data?.companies || []);
            setCompaniesError('');
            setToast(null);
            setLocalAccess(null);
          }
          break;
        } catch (error) {
          // Servers that disable local bootstrap retain the normal sign-in flow.
          const reason = error instanceof api.LocalSessionError ? error.reason
            : error instanceof DOMException && ['TimeoutError', 'AbortError'].includes(error.name) ? 'server_not_ready' : 'denied';
          if (cancelled) break;
          setLocalAccess(reason);
          if (attempt === 0) setRestoringAccess(false);
          const retryable = reason === 'helper_down' || reason === 'server_not_ready';
          if (!retryable || signedInRef.current || Date.now() - startedAt > LOCAL_RETRY_BUDGET_MS) break;
          await new Promise<void>((resolve) => { window.setTimeout(resolve, LOCAL_RETRY_MS); });
        }
      }
      if (!cancelled) setRestoringAccess(false);
    };
    setLocalAccess('checking');
    void restoreLocalSession();
    return () => { cancelled = true; };
    // Recover when opening the local portal, on a mode change or when asked, never while editing credentials.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userMode, retryTick]);

  const handleOpenWorkspace = useCallback(async (companyId: string, nextTab: TabId = 'companyOperations') => {
    preloadScreen(canonicalTab(nextTab === 'welcome' ? 'companyOperations' : nextTab));
    setLoading(true);
    try {
      // Entering a different company must not read anything cached for the last one.
      clearRequestCache();
      const requestKeys = composeApiKeys(globalKeys, companyKeysById, companyId);
      const data = await api.openWorkspace(requestKeys, companyId);
      setActiveCompany(data.company);
      setActiveRole(data.role);
      const mapped = canonicalTab(nextTab === 'welcome' ? 'companyOperations' : nextTab);
      setTab(mapped);
      window.location.hash = buildHash(mapped, data.company.company_id || companyId);
    } catch (err) {
      showToast(fill(t.toastOpenFailed, { error: err instanceof Error ? err.message : String(err) }), 'error');
    } finally {
      setLoading(false);
    }
  }, [globalKeys, companyKeysById, showToast, t]);

  const handleCompanyLogin = async (companyId: string, adminKey: string) => {
    const id = normalizeCompanyId(companyId);
    const nextKeys = { companyAdminKey: adminKey.trim(), companyEndpointKey: '' };
    const requestKeys = { ...globalApiKeys, ...nextKeys };
    const data = await api.openWorkspace(requestKeys, id);
    applyCompanyKeys(id, nextKeys, true);
    setActiveCompany(data.company);
    setActiveRole(data.role);
    setCompanies([data.company]);
    setTab('companyOperations');
    window.location.hash = buildHash('companyOperations', id);
    showToast(fill(t.toastSignedInCompany, { name: data.company.name }), 'success');
  };

  // A person with their own account signs in on this page, not through a reload.
  const switchToUserSignIn = () => {
    localStorage.setItem('holycow_access_mode', 'user');
    localStorage.removeItem(KEYS_STORAGE_V2); localStorage.removeItem(KEYS_STORAGE_LEGACY);
    setGlobalKeys({ ...DEFAULT_GLOBAL_KEYS }); setCompanyKeysById({});
    setUserSession(null); setActiveCompany(null); setCompanies([]); setCompaniesError('');
    window.location.hash = '#/login';
    setUserMode(true);
  };

  const switchToOperator = async () => {
    await api.signOutUser();
    localStorage.setItem('holycow_access_mode', 'operator');
    setUserSession(null); setActiveCompany(null); setCompanies([]);
    setTab('welcome');
    window.location.hash = '#/hub';
    setUserMode(false);
  };

  const submitOperatorKey = (key: string) => {
    setGlobalKeys((prev) => ({ ...prev, superAdminKey: key.trim() }));
    setRefreshAfterKey(true);
  };

  // Back to the list of companies (the menu offers it to whoever has one).
  const handleCloseWorkspace = useCallback(() => {
    setActiveCompany(null);
    setActiveRole('viewer');
    setTab('welcome');
    window.location.hash = '#/hub';
  }, []);

  useEffect(() => {
    if (userMode || restoringAccess) return;
    const parsed = parseLocationHash();
    if (parsed.companyId) {
      void handleOpenWorkspace(parsed.companyId, parsed.tab);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userMode, restoringAccess, globalKeys.superAdminKey]);

  useEffect(() => {
    const onHash = () => {
      if (restoringAccess) return;
      const parsed = parseLocationHash();
      if (parsed.companyId) {
        const sameCompany = normalizeCompanyId(activeCompany?.company_id) === normalizeCompanyId(parsed.companyId);
        if (sameCompany) {
          setTab(canonicalTab(parsed.tab));
        } else {
          void handleOpenWorkspace(parsed.companyId, parsed.tab);
        }
      } else {
        setActiveCompany(null);
        setTab(canonicalTab(parsed.tab));
      }
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [activeCompany, handleOpenWorkspace, restoringAccess]);

  const handleSetTab = (newTab: TabId) => {
    const mapped = canonicalTab(newTab);
    if (COMPANY_TABS.includes(mapped) && !activeCompany) {
      showToast(t.toastPickCompanyFirst, 'error');
      setTab('welcome');
      window.location.hash = '#/hub';
      return;
    }
    preloadScreen(mapped);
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
    const role = userSession?.user.role;
    // Owners, admins and key-based access see every screen; other users see the
    // screens their own permissions reach.
    const buildTabs: TabId[] = ['companyIndexes', 'contentSources'];
    const permitted: TabId[] = !role || role === 'owner' || role === 'admin' ? COMPANY_TABS : [
      'companyOperations', 'companySearch',
      ...(api.canAny('sources') || api.canAny('upload') || api.canAny('crawl') ? buildTabs : []),
      ...(api.canAny('quality') ? ['searchQuality' as TabId] : []),
    ];
    if (userSession && (!permitted.includes(tab) || (tab === 'companyBackups' && role !== 'owner'))) return <p role="status">{lang === 'he' ? 'המסך אינו זמין לתפקיד שלך. בחרו מסך מהתפריט.' : 'This screen is not available for your role. Choose a screen from the menu.'}</p>;
    const openStatusAction = (action: StatusAction) => {
      const targets: Record<StatusAction, TabId> = { indexes: 'companyIndexes', crawl: role === 'catalog_editor' ? 'companyIndexes' : 'crawlerDashboard', backups: 'companyBackups', quality: 'searchQuality' };
      handleSetTab(targets[action]);
    };
    // A screen for a kind of data the company does not keep (reached by an old link
    // or a shortcut) says so and points to the kind it does keep.
    const companyKinds = activeCompany?.data_types?.length ? activeCompany.data_types : ['catalog', 'content'];
    if (activeCompany && ((tab === 'companyIndexes' && !companyKinds.includes('catalog')) || (tab === 'contentSources' && !companyKinds.includes('content')))) {
      const other: TabId = tab === 'companyIndexes' ? 'contentSources' : 'companyIndexes';
      return (
        <div className="empty-state">
          <div className="empty-title">{tab === 'companyIndexes'
            ? (lang === 'he' ? 'החברה לא משתמשת בקטלוג מוצרים' : 'This company does not use a product catalog')
            : (lang === 'he' ? 'החברה לא משתמשת במקורות ידע' : 'This company does not use content sources')}</div>
          <p className="empty-copy">
            {lang === 'he'
              ? 'סוגי המידע של החברה נקבעים בניהול החברות. אפשר להפעיל שם את הסוג הזה.'
              : 'A company\'s data types are set in Manage companies, where this type can be switched on.'}
          </p>
          <button className="btn" onClick={() => handleSetTab(other)}>
            {other === 'contentSources' ? (lang === 'he' ? 'למקורות הידע' : 'Go to content sources') : (lang === 'he' ? 'לאינדקסים' : 'Go to indexes')}
          </button>
        </div>
      );
    }
    switch (tab) {
      case 'companyOperations':
        return activeCompany ? <CompanyStatus company={activeCompany} keys={activeApiKeys} onToast={showToast} onOpen={openStatusAction} /> : companyScreenMissing;
      case 'searchQuality':
        return activeCompany ? <SearchQuality keys={activeApiKeys} company={activeCompany} /> : companyScreenMissing;
      case 'configurationHistory':
        return activeCompany ? <ConfigurationHistory keys={activeApiKeys} company={activeCompany} /> : companyScreenMissing;
      case 'welcome':
        return <WelcomePage keys={activeApiKeys} accessRequired={!activeApiKeys.superAdminKey && !activeApiKeys.companyAdminKey} loadError={companiesError} companies={companies} onRefresh={refreshCompanies} loading={loading}
          onOpenWorkspace={handleOpenWorkspace} onNavigate={handleSetTab}
          onEditCompany={(id) => { setStudioCompanyId(id); handleSetTab('manageCompanies'); }}
          accessPanel={<SignInPanel local={localAccess} onRetryLocal={() => setRetryTick((tick) => tick + 1)}
            onCompanyLogin={handleCompanyLogin} onOperatorKey={submitOperatorKey} onUserSignIn={switchToUserSignIn} />} />;
      case 'companyIndexes':
        return activeCompany ? (
          <CompanyIndexes
            company={activeCompany}
            keys={activeApiKeys}
            onToast={showToast}
            onOpenLiveCrawl={() => handleSetTab(role === 'catalog_editor' ? 'companyOperations' : 'crawlerDashboard')}
          />
        ) : companyScreenMissing;
      case 'contentSources':
        return activeCompany ? (
          <CompanyIndexes
            company={activeCompany}
            keys={activeApiKeys}
            onToast={showToast}
            kind="content"
            onOpenLiveCrawl={() => handleSetTab(role === 'catalog_editor' ? 'companyOperations' : 'crawlerDashboard')}
          />
        ) : companyScreenMissing;
      case 'companySearch':
        return activeCompany ? <CompanySearch company={activeCompany} keys={activeApiKeys} onToast={showToast} /> : companyScreenMissing;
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
      case 'glassixMcp':
        return activeCompany ? (
          <CompanyGlassix company={activeCompany} keys={activeApiKeys} onToast={showToast} />
        ) : companyScreenMissing;
      case 'manageCompanies':
        return <CompanyForm companies={companies} keys={globalApiKeys}
          onRefresh={refreshCompanies} onToast={showToast} loading={loading}
          onNavigateTab={handleSetTab} editCompanyId={studioCompanyId} />;
      case 'globalSecurity':
        return <GlobalSecurity keys={globalApiKeys} onToast={showToast} />;
      case 'globalBackups':
        return <Backups key="all-backups" keys={globalApiKeys} />;
      case 'companyBackups':
        return activeCompany ? <Backups key={activeCompany.company_id} keys={activeApiKeys} company={activeCompany} /> : companyScreenMissing;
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

  // Whatever way the person got in, a background retry of the local sign-in has nothing left to do.
  useEffect(() => { signedInRef.current = hasKeys || !!userSession; }, [hasKeys, userSession]);
  useEffect(() => {
    if (refreshAfterKey && activeApiKeys.superAdminKey) {
      setRefreshAfterKey(false);
      void refreshCompanies();
    }
  }, [refreshAfterKey, activeApiKeys.superAdminKey, refreshCompanies]);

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

  if (userMode && !userSession && !restoringAccess) return <>
    <UserSignIn onSignIn={acceptUserSession} onOperator={switchToOperator} />
    <AppFooter />
  </>;

  return (
    <div className="app-shell" dir={dir}>
      {userSession ? <UserAccountBar session={userSession} onLogout={signOut} /> : <TopBar
        globalKeys={globalKeys}
        companyKeys={activeCompanyKeys}
        onGlobalKeysChange={handleGlobalKeysChange}
        onCompanyKeysChange={handleActiveCompanyKeysChange}
        activeCompany={activeCompany}
        activeRole={activeRole}
        onCredentialsSaved={() => { void refreshCompanies(); }}
        onProvisionKeys={async (overwrite = true) => {
          try {
            await provisionKeys(activeCompany?.company_id, overwrite);
            showToast(t.toastKeysProvisioned, 'success');
          } catch (err) {
            showToast(fill(t.toastKeyProvisionFailed, { error: err instanceof Error ? err.message : String(err) }), 'error');
          }
        }}
      />}
      <div className="layout">
        <Sidebar
          userRole={userSession?.user.role}
          activeTab={tab}
          onSetTab={handleSetTab}
          activeCompany={activeCompany}
          onCloseWorkspace={handleCloseWorkspace}
        />
        <main className="main">
          {/* Keyed by company only. Switching tenant must discard whatever the
              previous one left on screen; switching tab already swaps components,
              and keying on it too forced a remount even between tabs that render
              the same screen (indexes is reached under several tab ids). */}
          <div key={activeCompany?.company_id || 'hub'} className="tab-content">
            {activeCompany && !restoringAccess && !['crawlerDashboard', 'companyIndexes', 'contentSources'].includes(tab) ? <ChromeCrawlMonitor companyId={activeCompany.company_id} onOpen={() => handleSetTab('crawlerDashboard')} /> : null}
            <Suspense fallback={<div className="empty-state" role="status">{lang === 'he' ? 'טוען מסך…' : 'Loading screen…'}</div>}>
              {restoringAccess
                ? <div className="empty-state" role="status">{lang === 'he' ? 'מחדש גישה וטוען חברות…' : 'Restoring access and loading companies…'}</div>
                : renderTab()}
            </Suspense>
          </div>
        </main>
      </div>
      <AppFooter />
      {toast && !restoringAccess && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
    </div>
  );
}
