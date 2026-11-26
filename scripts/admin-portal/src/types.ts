/** 'catalog' is the product catalog; 'content' is pages kept as Markdown. */
export type DataType = 'catalog' | 'content';

export interface Company {
    company_id: string;
    name: string;
    domain_type?: string;
    /** Which kinds of data the company keeps. Missing means both. */
    data_types?: DataType[];
    description?: string;
    contact_email?: string;
    vendors: string[];
    active: boolean;
    admin_keys_count: number;
    api_keys_count: number;
    ip_allowlist_enabled: boolean;
    ip_allowlist_count: number;
    endpoint_agent_search: string;
    endpoint_recommend: string;
    dashboard_url: string;
    updated_at_epoch: number;
}

export interface SecurityConfig {
    ip_allowlist_enabled: boolean;
    ip_allowlist: string[];
    api_keys_count: number;
    client_ip?: string;
    trust_proxy?: boolean;
}

export interface CompanySecurityConfig {
    ip_allowlist_enabled: boolean;
    ip_allowlist: string[];
    api_keys_count: number;
}

export interface SearchResult {
    media?: MediaCitation[];
    citations?: MediaCitation[];
    doc_id?: string;
    /** 'page' is one passage of a content page; anything else is a catalog product. */
    doc_type?: 'product' | 'page' | 'media';
    score: number;
    vendor: string;
    product_name: string;
    catalog_number?: string;
    sku?: string;
    mpn?: string;
    image_url?: string;
    matched_fields: string[];
    description_snippet: string;
    snippet?: string;
    description?: string;
    url?: string;
    data?: Record<string, unknown>;
    row?: Record<string, unknown>;
}

export interface SearchResponse {
    results?: SearchResult[];
    related?: SearchResult[];
    primary_products?: SearchResult[];
    related_products?: SearchResult[];
    rows?: SearchResult[];
    scope_blocked?: boolean;
    count?: number;
    total?: number;
    query?: string;
    debug?: {
        scanned_candidates?: number;
        matched_results?: number;
    };
}

export interface WorkspaceResponse {
    company: Company;
    role: string;
}

export interface CompaniesResponse {
    items: Company[];
    companies?: Company[];
    role: string;
}

/** One id per screen. Older ids (an overview beside the status, a sandbox beside the search,
 *  the crawler's former screens) are translated to these by screens.ts (LEGACY_TABS). */
export type TabId =
    | 'companyOperations'
    | 'searchQuality'
    | 'configurationHistory'
    | 'companyBackups'
    | 'globalBackups'
    | 'welcome'
    | 'companyIndexes'
    | 'contentSources'
    | 'companySearch'
    | 'glassixMcp'
    | 'companyUsers'
    | 'manageCompanies'
    | 'globalSecurity'
    | 'crawlerDashboard';

export interface CompanyUser {
    user_id: string;
    company_id: string;
    email: string;
    full_name: string;
    role: 'owner' | 'admin' | 'catalog_editor' | 'viewer';
    active: boolean;
    created_at: number;
    updated_at: number;
    last_login_at?: number;
    /** The user's own actions and sources; null means the role's actions and every source. */
    permissions?: UserAction[] | null;
    sources?: string[] | null;
    /** What the user may actually do once the role is applied. */
    actions?: UserAction[];
}

/** Something a company user may be allowed to change (see backend/services/permissions.py). */
export type UserAction = 'curate' | 'upload' | 'crawl' | 'sources' | 'publish' | 'quality';

export interface CompanyUserCreatePayload {
    email: string;
    full_name: string;
    password: string;
    role: 'owner' | 'admin' | 'catalog_editor' | 'viewer';
    active: boolean;
    permissions?: UserAction[] | null;
    sources?: string[] | null;
}

/** What fell in a crawl that was held instead of published. */
export interface PublishHoldFinding {
    vendor: string;
    metric: 'products' | 'pages' | 'coverage';
    before: number;
    after: number;
    drop_pct: number;
}

export interface PublishHold {
    company_id: string;
    job_id?: string | null;
    version: string;
    findings: PublishHoldFinding[];
    threshold_pct: number;
    held_at: number;
}

export interface ApiKeys {
    apiKey: string;
    companyEndpointKey: string;
    superAdminKey: string;
    companyAdminKey: string;
}

export interface GlobalKeys {
    apiKey: string;
    superAdminKey: string;
}

export interface CompanyScopedKeys {
    companyEndpointKey: string;
    companyAdminKey: string;
}

export type AiProvider = 'gemini' | 'claude' | 'openai';

export interface AiModelOption {
    model_id: string;
    provider: AiProvider;
    name: string;
    badge: string;
    description: string;
    recommended: boolean;
}

export interface CompanyAiConfig {
    company_id: string;
    provider: AiProvider;
    model: string;
    api_key?: string | null;
    has_custom_key: boolean;
    updated_at: number;
}

export interface CompanyAiConfigSavePayload {
    provider: AiProvider;
    model: string;
    api_key?: string | null;
}

export interface AiTestConnectionResponse {
    ok: boolean;
    provider: string;
    model: string;
    latency_ms: number;
    message: string;
    error?: string | null;
}

export interface CompanyFeatureFlags {
    crawling_enabled: boolean;
    smart_ai_enabled: boolean;
    vector_search_enabled: boolean;
    glassix_mcp_enabled: boolean;
    auth_crawling_enabled: boolean;
    auto_healing_enabled: boolean;
}

export interface CompanyCrawlSchedule {
    company_id: string;
    schedule_enabled: boolean;
    trigger_type: 'daily' | 'interval' | 'weekly' | 'custom';
    time_of_day: string;
    interval_hours: number;
    days_of_week: string[];
    cron_expression?: string;
    mode: 'crawl' | 'crawl-sync';
    max_pages: number;
    max_depth: number;
    force_playwright: boolean;
    sync_to_glassix: boolean;
    last_run_at?: number | null;
    last_run_status?: string | null;
    next_run_at?: number | null;
    updated_at?: number | null;
}

export interface CompanyCrawlTriggerResponse {
    ok: boolean;
    company_id: string;
    message: string;
    job_id: string;
    triggered_at: number;
    mode: string;
    status?: string;
}

export interface CompanyIndex {
    local_browser_enabled?: boolean;
    auth_config?: {
        enabled?: boolean; auth_mode?: string; login_url?: string; username?: string;
        password?: string; password_set?: boolean; username_selector?: string;
        password_selector?: string; submit_selector?: string; success_indicator?: string;
    } | null;
    access_header?: { name?: string; value?: string; value_set?: boolean; origin?: string } | null;
    media_enabled?: boolean;
    crawl_content_types?: string[];
    name: string;
    start_urls: string[];
    allowed_hosts: string[];
    use_playwright?: boolean;
    max_pages?: number;
    max_depth?: number;
    enabled?: boolean;
    recipe?: Record<string, unknown> | null;
    last_run_at?: number | null;
    last_run_status?: string;
    product_count?: number;
    catalog_coverage_pct?: number;
    catalog_missing?: number;
    needs_recrawl?: boolean;
    /** 'catalog' extracts products; 'content' keeps pages as Markdown. */
    kind?: 'catalog' | 'content';
    /** How far a content source may follow links. */
    scope?: 'single' | 'list' | 'section' | 'site';
    include_url_patterns?: string[];
    exclude_url_patterns?: string[];
    min_words?: number;
    page_count?: number;
    word_count?: number;
    /** What the operator said a crawl missed, and what calibration did about it. */
    calibration_notes?: CalibrationNote[];
    /** Polite mode: a slower pace for sites that protect themselves, e.g. behind Cloudflare. */
    polite_mode?: boolean;
    request_delay_sec?: number;
    /** 0 means no ceiling. */
    max_requests_per_minute?: number;
    respect_robots?: boolean;
}

export interface CalibrationNote {
    id: string;
    text: string;
    created_at: number;
    author?: string;
    kind?: 'catalog' | 'content';
    intent: string;
    /** local-model, rules, gemini or default: how the note was understood. */
    source: string;
    /** applied: changed and waiting for a crawl; resolved / unresolved after one. */
    status: 'applied' | 'resolved' | 'unresolved' | 'open';
    explanation: string;
    changes?: Record<string, unknown>;
    evidence?: string[];
    checked_at?: number;
    result?: string;
}

export interface AutomationStatus {
    ok: boolean;
    company_id: string;
    queue: {
        position: number | null;
        running_company_id: string | null;
        pending: string[];
        pending_count: number;
        running_job_id?: string | null;
        running_phase?: string | null;
    };
    crawler_running: boolean;
    schedule: CompanyCrawlSchedule;
    indexes: {
        total: number;
        enabled: number;
        healthy: number;
        failed: number;
        indexes: CompanyIndex[];
    };
    recent_jobs: Array<Record<string, unknown>>;
    mcp_ready_at?: number | null;
    last_ingest_at?: number | null;
    phase?: string | null;
    error?: string | null;
    collected_products?: number;
    searchable_products?: number;
    last_collected_at?: number | null;
    active_catalog_version?: string | null;
    catalog_available?: boolean;
    publish_hold?: PublishHold | null;
    quality?: {
        catalog_coverage_pct?: number;
        products_total?: number;
        catalog_missing?: number;
        needs_heal?: boolean;
        indexes?: Array<Record<string, unknown>>;
        weak_vendors?: string[];
    };
}

export interface MediaCitation { media_id?: string; index?: string; source_kind?: string; kind: string; source_url: string; url: string; link_url?: string; title?: string; page?: number; paragraph?: number; start_seconds?: number; end_seconds?: number; method?: string; requires_auth: boolean; product_id?: string; presentation_id?: string; slide_number?: number; slide_id?: string; document_name?: string; content_part?: 'slide' | 'speaker_notes' | 'media' }
