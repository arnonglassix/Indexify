import React, { createContext, useContext, useState, useEffect } from 'react';

export type Language = 'he' | 'en';

export interface Translations {
    // App Shell & TopBar
    brandName: string;
    brandSub: string;
    systemCoreReady: string;
    keysSet: string;
    noKeys: string;
    settings: string;
    role: string;
    active: string;
    inactive: string;

    // Common Global Buttons
    btnRefresh: string;
    btnSearch: string;
    btnClear: string;
    btnSave: string;
    btnCancel: string;
    btnDelete: string;
    btnEdit: string;
    btnCopy: string;
    btnSend: string;
    btnBack: string;
    btnClose: string;
    btnGenerateApiKey: string;
    btnTestConnection: string;
    btnRunCrawl: string;

    // Sidebar Categories
    navMainHub: string;
    navCoreConsole: string;
    navAiAgents: string;
    navAutonomousCrawlers: string;
    navTeamSecurity: string;
    navVectorDb: string;
    navGlobalGov: string;

    // Sidebar Tabs
    tabHome: string;
    tabManageCompanies: string;
    tabCustomerSimulator: string;
    tabGlassixMcp: string;
    tabSmartCrawler: string;
    tabCrawlerDashboard: string;
    tabVendorSources: string;
    tabCompanyOverview: string;
    tabCompanyDashboard: string;
    tabCompanyUsers: string;
    tabCompanySecurity: string;
    tabVectorSandbox: string;
    tabCompanySearch: string;
    tabGlobalSecurity: string;
    tabBackToHub: string;

    tabIndexes: string;
    tabLiveCrawl: string;
    tabSearch: string;
    tabGlassix: string;
    tabTeam: string;
    indexesTitle: string;
    indexesSub: string;
    indexesEnabled: string;
    indexesCrawlNow: string;
    indexesNightly: string;
    addIndexWizard: string;
    pasteUrlLabel: string;
    templateLabel: string;
    automationTitle: string;
    queuePosition: string;
    nextRunLabel: string;
    lastRunLabel: string;
    indexesHealth: string;
    subtabMcp: string;
    subtabSimulator: string;
    subtabCatalog: string;
    subtabVector: string;
    subtabUsers: string;
    subtabSecurity: string;

    // Welcome Page
    welcomeTitle: string;
    welcomeSub: string;
    welcomeSearchPlaceholder: string;
    welcomeNoCompanies: string;
    welcomeNoCompaniesDesc: string;
    welcomeCreateFirstBtn: string;
    welcomeNoVendors: string;
    welcomeOpenWorkspaceBtn: string;

    // Company Studio / Form
    studioTitle: string;
    studioSub: string;
    studioTabWizard: string;
    studioTabEndpoints: string;
    studioTabAddIndex: string;
    studioTabList: string;
    newCompanyBtn: string;
    refreshBtn: string;
    saveAndGenerateBtn: string;
    deleteCompanyBtn: string;
    resetFormBtn: string;
    companyNameLabel: string;
    companySlugLabel: string;
    vendorsLabel: string;
    descriptionLabel: string;
    activeTenantLabel: string;
    domainSelectorLabel: string;

    // Endpoints Panel
    endpointsTitle: string;
    endpointsSub: string;
    endpointsMcpTitle: string;
    endpointsSearchTitle: string;
    endpointsIngestTitle: string;
    endpointsApiKeyTitle: string;
    copyMcpBtn: string;
    copySearchBtn: string;
    copyIngestBtn: string;
    copyApiKeyBtn: string;
    copiedToast: string;

    // Add Index Panel
    addIndexTitle: string;
    addIndexSub: string;
    optionAiCrawlerTitle: string;
    optionAiCrawlerDesc: string;
    optionAiCrawlerBtn: string;
    optionDirectUploadTitle: string;
    optionDirectUploadDesc: string;
    optionDirectUploadBtn: string;
    directUploadPlaceholder: string;

    // Team & Users
    teamTitle: string;
    teamSub: string;
    addUserBtn: string;
    searchUserPlaceholder: string;
    colUser: string;
    colEmail: string;
    colRole: string;
    colStatus: string;
    colJoined: string;
    colLastLogin: string;
    colActions: string;
    deactivateBtn: string;
    activateBtn: string;
    deleteBtn: string;
    openWorkspaceBtn: string;

    // Roles
    roleOwner: string;
    roleAdmin: string;
    roleEditor: string;
    roleViewer: string;

    // Simulator
    simulatorTitle: string;
    simulatorSub: string;
    simulatorPresetsTitle: string;
    simulatorAgentName: string;
    simulatorConnectedStatus: string;
    simulatorInputPlaceholder: string;
    simulatorClearBtn: string;
    simulatorInspectorTitle: string;

    // Language Toggle
    currentLangLabel: string;
}

const TRANSLATIONS: Record<Language, Translations> = {
    he: {
        brandName: 'HOLYCOW INDEX',
        brandSub: 'ארכיטקטורת AI 2028',
        systemCoreReady: '⚡ GEMINI 3.8 FLASH מוכן',
        keysSet: '🔑 מפתחות מוגדרים',
        noKeys: '⚠️ חסרים מפתחות',
        settings: '⚙️ הגדרות',
        role: 'הרשאה',
        active: 'פעיל',
        inactive: 'לא פעיל',

        btnRefresh: '↻ רענן',
        btnSearch: '🔍 חפש',
        btnClear: '🧹 נקה',
        btnSave: '💾 שמור',
        btnCancel: 'ביטול',
        btnDelete: '🗑️ מחק',
        btnEdit: '✏️ ערוך',
        btnCopy: '📋 העתק',
        btnSend: 'שלח ↵',
        btnBack: '← חזרה',
        btnClose: '✕ סגור',
        btnGenerateApiKey: '🔑 צור מפתח API אוטומטי',
        btnTestConnection: '⚡ בדוק חיבור',
        btnRunCrawl: '🚀 הפעל סחיבה',

        navMainHub: 'מרכז ראשי',
        navCoreConsole: 'לוח בקרה',
        navAiAgents: 'סוכני AI ובוטים',
        navAutonomousCrawlers: 'זחלנים אוטונומיים',
        navTeamSecurity: 'צוות ואבטחה',
        navVectorDb: 'מסד וקטורי וחיפוש',
        navGlobalGov: 'ניהול גלובלי',

        tabHome: 'בית וסקירה',
        tabManageCompanies: 'מרכז חברות ולקוחות',
        tabCustomerSimulator: 'סימולטור לקוח בוט',
        tabGlassixMcp: 'קטלוג ל-Glassix (MCP)',
        tabSmartCrawler: 'Smart AI Crawler',
        tabCrawlerDashboard: 'לוח זחלנים',
        tabVendorSources: 'מקורות ספקים',
        tabCompanyOverview: 'מבט כללי וסטטוס',
        tabCompanyDashboard: 'מדדי זמן אמת',
        tabCompanyUsers: 'משתמשים והרשאות',
        tabCompanySecurity: 'אבטחה ו-IP Filter',
        tabVectorSandbox: 'PGVector Sandbox',
        tabCompanySearch: 'חיפוש בקטלוג',
        tabGlobalSecurity: 'אבטחה גלובלית',
        tabBackToHub: '← חזרה לכל החברות',

        tabIndexes: 'אינדקסים',
        tabLiveCrawl: 'סחיבה חיה',
        tabSearch: 'חיפוש',
        tabGlassix: 'Glassix ובוטים',
        tabTeam: 'צוות ואבטחה',
        indexesTitle: 'אינדקסים לסחיבה',
        indexesSub: 'מקורות הסחיבה של החברה. כל אינדקס מבודד ללקוח זה בלבד.',
        indexesEnabled: 'כלול באוטומציה',
        indexesCrawlNow: 'סחוב עכשיו',
        indexesNightly: 'כלול בסחיבה המתוזמנת',
        addIndexWizard: 'הוספת אינדקס חכם',
        pasteUrlLabel: 'כתובת אתר לקטלוג',
        templateLabel: 'או בחר תבנית',
        automationTitle: 'מרכז אוטומציה',
        queuePosition: 'מיקום בתור',
        nextRunLabel: 'הרצה הבאה',
        lastRunLabel: 'הרצה אחרונה',
        indexesHealth: 'בריאות אינדקסים',
        subtabMcp: 'MCP ל-Glassix',
        subtabSimulator: 'סימולטור לקוח',
        subtabCatalog: 'חיפוש קטלוג',
        subtabVector: 'PGVector',
        subtabUsers: 'משתמשים',
        subtabSecurity: 'אבטחה',

        welcomeTitle: '🐮 HOLYCOW INDEX 2.0',
        welcomeSub: 'בחרו חברה, סחבו אינדקסים, וספקו ל-Glassix את הקטלוג דרך MCP.',
        welcomeSearchPlaceholder: '🔍 חיפוש חברה לפי שם או מזהה...',
        welcomeNoCompanies: 'אין עדיין חברות במערכת',
        welcomeNoCompaniesDesc: 'התחל בהקמת החברה הראשונה שלך.',
        welcomeCreateFirstBtn: '+ פתח חברה חדשה',
        welcomeNoVendors: 'אין ספקים',
        welcomeOpenWorkspaceBtn: 'פתח מרחב →',

        studioTitle: 'מרכז ניהול והקמת חברות (Client Studio)',
        studioSub: 'הקמת לקוח חדש, שיוך תחום עסקי, הנפקת כתובת Glassix MCP ייעודית, וסנכרון אינדקס.',
        studioTabWizard: '1. אשף הקמת / עריכת חברה',
        studioTabEndpoints: '2. כתובות ומפתחות שהונפקו',
        studioTabAddIndex: '3. איך מוסיפים אינדקס לחברה?',
        studioTabList: '4. כל החברות',
        newCompanyBtn: '✨ פתח חברה חדשה',
        refreshBtn: '↻ רענן',
        saveAndGenerateBtn: '💾 שמור חברה והנפק כתובות',
        deleteCompanyBtn: '🗑️ מחק חברה',
        resetFormBtn: 'איפוס טופס',
        companyNameLabel: 'שם החברה / הלקוח *',
        companySlugLabel: 'מזהה ייחודי (Company Slug ID)',
        vendorsLabel: 'ספקים וקטלוגים מורשים (מופרדים בפסיק)',
        descriptionLabel: 'תיאור החברה / הערות',
        activeTenantLabel: 'חברה פעילה (Active Tenant)',
        domainSelectorLabel: 'בחר תחום פעילות (Domain Identity):',

        endpointsTitle: 'כתובות, נקודות קצה ומפתחות שהונפקו עבור החברה',
        endpointsSub: 'כל חברה מקבלת נקודות קצה ומפתחות ייעודיים לחיבור בוטים של Glassix, חיפוש סמנטי, והזנת קטלוג.',
        endpointsMcpTitle: 'כתובת MCP שמדביקים ב-Glassix (Glassix קורא לקטלוג שלנו):',
        endpointsSearchTitle: 'כתובת חיפוש סמנטי והיברידי (Search API):',
        endpointsIngestTitle: 'כתובת הזנה וסנכרון קטלוג (Catalog Ingestion Webhook):',
        endpointsApiKeyTitle: 'מפתח API מונפק אוטומטית (Live API Key):',
        copyMcpBtn: '📋 העתק כתובת MCP',
        copySearchBtn: '📋 העתק כתובת חיפוש',
        copyIngestBtn: '📋 העתק כתובת הזנה',
        copyApiKeyBtn: '📋 העתק מפתח API',
        copiedToast: 'הועתק ללוח בהצלחה!',

        addIndexTitle: 'איך מוסיפים אינדקס לחברה?',
        addIndexSub: 'קיימים 3 מסלולים מהירים ונוחים להזנת רופאים, חלקי רכב, או מוצרים לאינדקס ה-PGVector:',
        optionAiCrawlerTitle: 'אפשרות א\': סחיבה אוטונומית חכמה עם Gemini AI',
        optionAiCrawlerDesc: 'ה-AI סורק ומכייל את אתר הלקוח (כולל תמיכה באתרים עם שם משתמש וסיסמה), מחלץ את שדות היעד ושומר ישירות לקטלוג החברה.',
        optionAiCrawlerBtn: '🚀 פתח סחיבה חכמה עבור חברה זו →',
        optionDirectUploadTitle: 'אפשרות ב\': הזנה ישירה (Paste / Upload JSON)',
        optionDirectUploadDesc: 'הדבק מערך פריטים בפורמט JSON להזנה מיידית לאינדקס ה-PGVector של החברה.',
        optionDirectUploadBtn: '📥 הזן נתונים לאינדקס החברה',
        directUploadPlaceholder: '[{"title": "ד״ר כהן - מומחה כף יד", "sku": "DOC-101", "specialty": "אורתופד כף יד"}]',

        teamTitle: 'ניהול משתמשי חברה והרשאות',
        teamSub: 'משתמשים הרשאים להתחבר ישירות למרחב החברה, לערוך קטלוגים, להפעיל זחלנים, או לצפות בסימולטור.',
        addUserBtn: '➕ הוסף משתמש חדש',
        searchUserPlaceholder: '🔍 חיפוש משתמש לפי שם או אימייל...',
        colUser: 'משתמש',
        colEmail: 'אימייל',
        colRole: 'תפקיד והרשאה',
        colStatus: 'סטטוס',
        colJoined: 'הצטרף בתאריך',
        colLastLogin: 'התחברות אחרונה',
        colActions: 'פעולות',
        deactivateBtn: 'השבת גישה',
        activateBtn: 'הפעל גישה',
        deleteBtn: 'מחק',
        openWorkspaceBtn: 'פתח מרחב →',

        roleOwner: '👑 בעלים (Owner)',
        roleAdmin: '🛠️ מנהל (Admin)',
        roleEditor: '✏️ עורך קטלוג (Editor)',
        roleViewer: '👁️ צופה (Viewer)',

        simulatorTitle: '💬 סימולטור לקוח ושיחת AI חיה (Glassix MCP Live Demo)',
        simulatorSub: 'התנסה בשיחת לקוח אמיתית מול סוכן ה-AI, וראה כיצד ה-DB וה-MCP מתשאלים ומאתרים את המוצר בזמן אמת.',
        simulatorPresetsTitle: 'תרחישים מוכנים להדגמה:',
        simulatorAgentName: 'סוכן מכירות ושירות (Glassix AI)',
        simulatorConnectedStatus: 'מחובר ל-HOLYCOW INDEX (PGVector)',
        simulatorInputPlaceholder: 'הקלד הודעה... (למשל: "כואב לי ביד" או "רפידות בלם לטויוטה")',
        simulatorClearBtn: '🧹 נקה שיחה',
        simulatorInspectorTitle: '🔎 Live MCP Tool Inspector (קריאות שרת בזמן אמת)',

        currentLangLabel: 'עברית 🇮🇱',
    },
    en: {
        brandName: 'HOLYCOW INDEX',
        brandSub: '2028 AI ARCHITECTURE',
        systemCoreReady: '⚡ GEMINI 3.8 FLASH READY',
        keysSet: '🔑 Keys set',
        noKeys: '⚠️ No keys',
        settings: '⚙️ Settings',
        role: 'Role',
        active: 'Active',
        inactive: 'Inactive',

        btnRefresh: '↻ Refresh',
        btnSearch: '🔍 Search',
        btnClear: '🧹 Clear',
        btnSave: '💾 Save',
        btnCancel: 'Cancel',
        btnDelete: '🗑️ Delete',
        btnEdit: '✏️ Edit',
        btnCopy: '📋 Copy',
        btnSend: 'Send ↵',
        btnBack: '← Back',
        btnClose: '✕ Close',
        btnGenerateApiKey: '🔑 Generate Auto API Key',
        btnTestConnection: '⚡ Test Connection',
        btnRunCrawl: '🚀 Run Crawl',

        navMainHub: 'Main Hub',
        navCoreConsole: 'Core Console',
        navAiAgents: 'AI Agents & Bots',
        navAutonomousCrawlers: 'Autonomous Crawlers',
        navTeamSecurity: 'Team & Security',
        navVectorDb: 'Vector Search & DB',
        navGlobalGov: 'Global Governance',

        tabHome: 'Home & Overview',
        tabManageCompanies: 'Clients & Companies',
        tabCustomerSimulator: 'Customer AI Simulator',
        tabGlassixMcp: 'Catalog to Glassix (MCP)',
        tabSmartCrawler: 'Smart AI Crawler',
        tabCrawlerDashboard: 'Crawler Dashboard',
        tabVendorSources: 'Vendor Sources',
        tabCompanyOverview: 'Overview & Status',
        tabCompanyDashboard: 'Live Analytics',
        tabCompanyUsers: 'Team & Users',
        tabCompanySecurity: 'Security & IP Filter',
        tabVectorSandbox: 'PGVector Sandbox',
        tabCompanySearch: 'Catalog Search',
        tabGlobalSecurity: 'Global Security',
        tabBackToHub: '← Back to All Companies',

        tabIndexes: 'Indexes',
        tabLiveCrawl: 'Live Crawl',
        tabSearch: 'Search',
        tabGlassix: 'Glassix & Bots',
        tabTeam: 'Team & Security',
        indexesTitle: 'Crawl indexes',
        indexesSub: 'This client’s crawl sources. Each index is isolated to this company.',
        indexesEnabled: 'Include in automation',
        indexesCrawlNow: 'Crawl now',
        indexesNightly: 'Include in scheduled crawl',
        addIndexWizard: 'Smart index wizard',
        pasteUrlLabel: 'Catalog URL',
        templateLabel: 'Or pick a template',
        automationTitle: 'Automation center',
        queuePosition: 'Queue position',
        nextRunLabel: 'Next run',
        lastRunLabel: 'Last run',
        indexesHealth: 'Index health',
        subtabMcp: 'MCP for Glassix',
        subtabSimulator: 'Customer simulator',
        subtabCatalog: 'Catalog search',
        subtabVector: 'PGVector',
        subtabUsers: 'Users',
        subtabSecurity: 'Security',

        welcomeTitle: '🐮 HOLYCOW INDEX 2.0',
        welcomeSub: 'Open a company, crawl indexes, and serve the catalog to Glassix over MCP.',
        welcomeSearchPlaceholder: '🔍 Search companies by name or ID...',
        welcomeNoCompanies: 'No companies yet',
        welcomeNoCompaniesDesc: 'Get started by creating your first company.',
        welcomeCreateFirstBtn: '+ Create Company',
        welcomeNoVendors: 'No vendors',
        welcomeOpenWorkspaceBtn: 'Open Workspace →',

        studioTitle: 'Company Management & Provisioning Studio',
        studioSub: 'Onboard new clients, assign business domain, generate dedicated Glassix MCP endpoint, and sync index.',
        studioTabWizard: '1. Company Wizard',
        studioTabEndpoints: '2. Provisioned Endpoints & Keys',
        studioTabAddIndex: '3. Add Index & Catalogs',
        studioTabList: '4. All Companies',
        newCompanyBtn: '✨ New Company',
        refreshBtn: '↻ Refresh',
        saveAndGenerateBtn: '💾 Save & Generate Endpoints',
        deleteCompanyBtn: '🗑️ Delete Company',
        resetFormBtn: 'Reset Form',
        companyNameLabel: 'Company / Client Name *',
        companySlugLabel: 'Unique Identifier (Company Slug ID)',
        vendorsLabel: 'Authorized Vendors & Catalogs (comma-separated)',
        descriptionLabel: 'Company Description / Notes',
        activeTenantLabel: 'Active Tenant',
        domainSelectorLabel: 'Select Business Domain Identity:',

        endpointsTitle: 'Provisioned Endpoints & Keys for Company',
        endpointsSub: 'Each company receives dedicated endpoints and secure API keys for Glassix bots, semantic search, and catalog ingestion.',
        endpointsMcpTitle: 'MCP URL to paste in Glassix (Glassix reads our catalog):',
        endpointsSearchTitle: 'Semantic & Hybrid Search API:',
        endpointsIngestTitle: 'Catalog Ingest & Sync Webhook:',
        endpointsApiKeyTitle: 'Auto-Generated Secure Live API Key:',
        copyMcpBtn: '📋 Copy MCP Webhook',
        copySearchBtn: '📋 Copy Search URL',
        copyIngestBtn: '📋 Copy Ingest URL',
        copyApiKeyBtn: '📋 Copy API Key',
        copiedToast: 'Copied to clipboard successfully!',

        addIndexTitle: 'How to Add Index to this Company?',
        addIndexSub: 'Choose from 3 fast and convenient paths to ingest doctors, auto parts, or products into PGVector:',
        optionAiCrawlerTitle: 'Option A: Autonomous Web Scraping with Gemini AI',
        optionAiCrawlerDesc: 'AI crawls and calibrates client websites (including login-protected sites), extracts target fields, and indexes directly.',
        optionAiCrawlerBtn: '🚀 Launch Smart AI Crawler for this Company →',
        optionDirectUploadTitle: 'Option B: Direct Upload / Paste JSON',
        optionDirectUploadDesc: 'Paste an array of product or doctor objects in JSON format to index immediately into PGVector.',
        optionDirectUploadBtn: '📥 Ingest Data into Company Index',
        directUploadPlaceholder: '[{"title": "Dr. Cohen - Hand Specialist", "sku": "DOC-101", "specialty": "Orthopedic Surgeon"}]',

        teamTitle: 'Company Team & RBAC Management',
        teamSub: 'Users authorized to log into this company workspace, edit catalogs, launch crawlers, or test the bot simulator.',
        addUserBtn: '➕ Add Team Member',
        searchUserPlaceholder: '🔍 Search by name or email...',
        colUser: 'Member',
        colEmail: 'Email',
        colRole: 'Role & Permissions',
        colStatus: 'Status',
        colJoined: 'Joined Date',
        colLastLogin: 'Last Login',
        colActions: 'Actions',
        deactivateBtn: 'Deactivate',
        activateBtn: 'Activate',
        deleteBtn: 'Delete',
        openWorkspaceBtn: 'Open Workspace →',

        roleOwner: '👑 Owner',
        roleAdmin: '🛠️ Admin',
        roleEditor: '✏️ Editor',
        roleViewer: '👁️ Viewer',

        simulatorTitle: '💬 Customer AI & Live Chat Simulator (Glassix MCP Live Demo)',
        simulatorSub: 'Experience realistic customer conversations against the AI agent, seeing how PGVector & MCP retrieve SKUs in real time.',
        simulatorPresetsTitle: 'Ready-made Demo Scenarios:',
        simulatorAgentName: 'Sales & Service Agent (Glassix AI)',
        simulatorConnectedStatus: 'Connected to HOLYCOW INDEX (PGVector)',
        simulatorInputPlaceholder: 'Type a message... (e.g., "hand pain" or "Toyota brake pads")',
        simulatorClearBtn: '🧹 Clear Chat',
        simulatorInspectorTitle: '🔎 Live MCP Tool Inspector (Real-time server calls)',

        currentLangLabel: 'English 🇬🇧',
    },
};

interface I18nContextType {
    lang: Language;
    setLang: (l: Language) => void;
    t: Translations;
    dir: 'rtl' | 'ltr';
}

const I18nContext = createContext<I18nContextType>({
    lang: 'he',
    setLang: () => {},
    t: TRANSLATIONS.he,
    dir: 'rtl',
});

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [lang, setLangState] = useState<Language>(() => {
        const saved = localStorage.getItem('holycow_lang');
        return (saved === 'en' || saved === 'he') ? saved : 'he';
    });

    const setLang = (newLang: Language) => {
        setLangState(newLang);
        localStorage.setItem('holycow_lang', newLang);
        document.documentElement.dir = newLang === 'he' ? 'rtl' : 'ltr';
        document.documentElement.lang = newLang;
    };

    useEffect(() => {
        document.documentElement.dir = lang === 'he' ? 'rtl' : 'ltr';
        document.documentElement.lang = lang;
    }, [lang]);

    const dir = lang === 'he' ? 'rtl' : 'ltr';
    const t = TRANSLATIONS[lang];

    return (
        <I18nContext.Provider value={{ lang, setLang, t, dir }}>
            {children}
        </I18nContext.Provider>
    );
};

export function useI18n() {
    return useContext(I18nContext);
}
