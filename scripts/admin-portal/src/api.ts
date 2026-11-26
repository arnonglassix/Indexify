import { share, invalidateReads, clearRequestCache } from './lib/requestCache';
import { apiError, networkFailure } from './errors';

// Every request in this file goes through here, so one that never reaches the server (offline,
// the service stopped) is worded like any other failure instead of the browser's own
// "Failed to fetch". An aborted request passes through unchanged.
const fetch: typeof globalThis.fetch = (input, init) => globalThis.fetch(input, init).catch(error => { throw networkFailure(error); });
import type {
    ApiKeys,
    CompaniesResponse,
    Company,
    CompanySecurityConfig,
    SearchResponse,
    SecurityConfig,
    WorkspaceResponse,
    AiModelOption,
    CompanyAiConfig,
    CompanyAiConfigSavePayload,
    AiTestConnectionResponse,
    AiProvider,
    CompanyUser,
    CompanyUserCreatePayload,
    UserAction,
} from './types';

export interface PortalSession { user: CompanyUser; csrf: string; expires_at: number }
let portalSession: PortalSession | null = null;
export function setPortalSession(session: PortalSession | null) {
    // Signing in or out changes who is asking, so nothing read as the previous
    // viewer may survive into the next session.
    portalSession = session;
    clearRequestCache();
}
export function hasCatalogAccess() { return !!portalSession && userActions(portalSession.user).length > 0; }
export function isUserSession() { return portalSession !== null; }
export function userRole() { return portalSession?.user.role; }

const ALL_ACTIONS: UserAction[] = ['curate', 'upload', 'crawl', 'sources', 'publish', 'quality'];
function userActions(user: CompanyUser): UserAction[] {
    // A session from before per-user permissions carries no actions: fall back to the role.
    return user.actions ?? (user.role === 'viewer' ? [] : ALL_ACTIONS);
}

/** Whether the signed-in user may take this action -- on the named source, or, without
 *  one, across the whole company. Operator and company-key access is not a user session
 *  and may do everything. The server enforces the same rules either way. */
export function can(action: UserAction, source?: string): boolean {
    if (!portalSession) return true;
    const { user } = portalSession;
    if (!userActions(user).includes(action)) return false;
    if (!user.sources) return true;
    const wanted = (source ?? '').trim().toLowerCase();
    return !!wanted && user.sources.some((name) => name.toLowerCase() === wanted);
}

/** Whether the user may take the action on at least one source. */
export function canAny(action: UserAction): boolean {
    if (!portalSession) return true;
    const { user } = portalSession;
    return userActions(user).includes(action) && (!user.sources || user.sources.length > 0);
}

function buildHeaders(keys: ApiKeys, companyId?: string): Record<string, string> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (portalSession) {
        headers['x-portal-csrf'] = portalSession.csrf;
        if (companyId) headers['x-company-id'] = companyId;
        return headers;
    }
    if (keys.apiKey) headers['x-api-key'] = keys.apiKey;
    if (keys.companyEndpointKey) headers['x-company-api-key'] = keys.companyEndpointKey;
    if (keys.superAdminKey) headers['x-super-admin-key'] = keys.superAdminKey;
    if (keys.companyAdminKey) headers['x-company-admin-key'] = keys.companyAdminKey;
    if (companyId) headers['x-company-id'] = companyId;
    return headers;
}

export type BackupMode = 'configuration' | 'data';
export interface BackupSummary {
    backup_id: string; created_at: number; scope: string; mode: BackupMode;
    size_bytes: number; file_count: number; database_included: boolean; verified_at: number;
    company_ids: string[];
}
export interface CloudBackupConfig {
    enabled: boolean; remote: string; folder: string; interval_hours: number; mode: BackupMode;
}
export interface CloudBackupState {
    config: CloudBackupConfig; remotes: string[]; connection_error: string | null; next_run_at: number | null;
    status: { state: string; last_success_at?: number; started_at?: number; error?: string; backup_id?: string };
}
function backupsUrl(companyId?: string) {
    return companyId ? `/v1/admin/companies/${encodeURIComponent(companyId)}/backups` : '/v1/admin/backups';
}
export async function listBackups(keys: ApiKeys, companyId?: string) {
    return handleResponse<{ items: BackupSummary[] }>(await fetch(backupsUrl(companyId), { headers: buildHeaders(keys, companyId) }));
}
export async function createBackup(keys: ApiKeys, mode: BackupMode, companyId?: string) {
    return handleResponse<BackupSummary>(await fetch(backupsUrl(companyId), { method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify({ mode }) }));
}
export async function verifyBackup(keys: ApiKeys, id: string, companyId?: string) {
    return handleResponse<{ ok: boolean }>(await fetch(`${backupsUrl(companyId)}/${encodeURIComponent(id)}/verify`, { method: 'POST', headers: buildHeaders(keys, companyId) }));
}
export async function downloadBackup(keys: ApiKeys, id: string, companyId?: string) {
    const response = await fetch(`${backupsUrl(companyId)}/${encodeURIComponent(id)}/download`, { headers: buildHeaders(keys, companyId) });
    if (!response.ok) { await handleResponse(response); return; }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url; link.download = `holycow-${id}.zip`;
    document.body.appendChild(link); link.click(); link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}
export async function loadCloudBackup(keys: ApiKeys) {
    return handleResponse<CloudBackupState>(await fetch('/v1/admin/backups/cloud', { headers: buildHeaders(keys) }));
}
export async function saveCloudBackup(keys: ApiKeys, config: CloudBackupConfig) {
    return handleResponse(await fetch('/v1/admin/backups/cloud', { method: 'PUT', headers: buildHeaders(keys), body: JSON.stringify(config) }));
}
export async function testCloudBackup(keys: ApiKeys, config: CloudBackupConfig) {
    return handleResponse(await fetch('/v1/admin/backups/cloud/test', { method: 'POST', headers: buildHeaders(keys), body: JSON.stringify(config) }));
}
export async function runCloudBackup(keys: ApiKeys) {
    return handleResponse(await fetch('/v1/admin/backups/cloud/run', { method: 'POST', headers: buildHeaders(keys) }));
}

async function handleResponse<T>(resp: Response): Promise<T> {
    // Parsed defensively: an error from something in front of the API (a proxy or
    // gateway) has an HTML body, and parsing before checking the status turned that
    // into a JSON syntax error instead of reporting the actual failure.
    const raw = await resp.text();
    let data: unknown = null;
    try {
        data = raw ? JSON.parse(raw) : null;
    } catch {
        data = null;
    }
    if (!resp.ok) {
        if (resp.status === 401 && portalSession) window.dispatchEvent(new Event('portal-session-expired'));
        throw apiError(resp.status, data);
    }
    return data as T;
}

async function handleCrawlerResponse<T>(resp: Response): Promise<T> {
    const raw = await resp.text();
    let data: { ok?: boolean; error?: unknown; detail?: unknown } = {};
    try {
        data = raw ? JSON.parse(raw) : {};
    } catch {
        data = { ok: false, error: raw || `HTTP ${resp.status}` };
    }
    if (!resp.ok || data?.ok === false) {
        if (resp.status === 401 && portalSession) window.dispatchEvent(new Event('portal-session-expired'));
        throw apiError(resp.status, data, `HTTP ${resp.status}`);
    }
    return data as T;
}

function buildCrawlerHeaders(keys: ApiKeys, companyId: string): Record<string, string> {
    if (portalSession) return buildHeaders(keys, companyId);
    const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        'x-company-id': companyId,
    };
    if (keys.apiKey) headers['x-api-key'] = keys.apiKey;
    if (keys.superAdminKey) headers['x-super-admin-key'] = keys.superAdminKey;
    if (keys.companyAdminKey) headers['x-company-admin-key'] = keys.companyAdminKey;
    if (keys.companyEndpointKey) headers['x-company-api-key'] = keys.companyEndpointKey;
    return headers;
}

export interface CrawlerVendorDef {
    name: string;
    kind?: 'catalog' | 'content';
    start_urls?: string[];
}

export interface CrawlerVendorsResponse {
    ok: boolean;
    vendors: CrawlerVendorDef[];
    count: number;
    scoped_by_company?: boolean;
    company_id?: string;
    company_name?: string;
    company_vendors?: string[];
}

export interface CrawlerRunStateResponse {
    running: boolean;
    pid?: number;
    started_at_epoch?: number;
    exit_code?: number | null;
    pause_requested?: boolean;
    stop_requested?: boolean;
    log_path?: string;
    control_dir?: string;
}

export interface CrawlerLogsResponse {
    ok: boolean;
    text?: string;
    lines?: string[];
    line_count?: number;
}

export interface CrawlerProductLiveRow {
    vendor: string;
    data: Record<string, unknown>;
}

export interface CrawlerProductsResponse {
    ok: boolean;
    products: CrawlerProductLiveRow[];
    total_products: number;
    selected_vendors: string[];
    running?: boolean;
}

export interface CrawlerRunResponse {
    ok: boolean;
    command_text?: string;
    selected_vendors?: string[];
    running?: boolean;
}

export interface VendorDefinition {
    local_browser_enabled?: boolean;
    name: string;
    start_urls: string[];
    allowed_hosts: string[];
    use_playwright?: boolean;
    max_pages?: number;
    max_depth?: number;
}

export interface VendorDefinitionsResponse {
    ok: boolean;
    vendors: VendorDefinition[];
    count: number;
    config_path?: string;
}

export async function loadCrawlerVendors(keys: ApiKeys, companyId: string): Promise<CrawlerVendorsResponse> {
    const q = new URLSearchParams({ company_id: companyId });
    const resp = await fetch(`/api/vendors?${q.toString()}`, { method: 'GET', headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<CrawlerVendorsResponse>(resp);
}

export async function loadCrawlerRunState(keys: ApiKeys, companyId: string): Promise<CrawlerRunStateResponse> {
    const q = new URLSearchParams({ company_id: companyId });
    const resp = await fetch(`/api/run/state?${q.toString()}`, { method: 'GET', headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<CrawlerRunStateResponse>(resp);
}

export async function loadCrawlerLogs(keys: ApiKeys, companyId: string, tail = 220): Promise<CrawlerLogsResponse> {
    const q = new URLSearchParams({ company_id: companyId, tail: String(tail) });
    const resp = await fetch(`/api/run/logs?${q.toString()}`, { method: 'GET', headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<CrawlerLogsResponse>(resp);
}

export async function loadCrawlerProducts(keys: ApiKeys, companyId: string, limit = 150): Promise<CrawlerProductsResponse> {
    const q = new URLSearchParams({ company_id: companyId, limit: String(limit) });
    const resp = await fetch(`/api/products/live?${q.toString()}`, { method: 'GET', headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<CrawlerProductsResponse>(resp);
}

export interface CrawledPageRow {
    vendor: string;
    data: {
        url: string;
        title: string;
        /** Left out when the list is loaded without text; see loadCrawlerPageText. */
        markdown?: string;
        word_count: number;
        tables: number;
        lang: string;
        source: string;
        content_hash: string;
        /** Set by the server: a PDF document, whatever its source field says. */
        is_pdf?: boolean;
        /** What the last crawl found compared with the one before it. Absent on
         *  pages captured before this was recorded. */
        crawl_status?: 'new' | 'updated' | 'unchanged';
        /** Epoch seconds: when the page's text last changed, and when it was crawled. */
        changed_at?: number | null;
        crawled_at?: number;
        /** For a page converted from an uploaded file: the file's name. */
        source_file?: string;
        capture_url?: string;
        curation?: CurationMark;
        images?: { url: string; alt: string }[];
    };
}

export interface CrawlerPagesResponse {
    ok: boolean;
    pages: CrawledPageRow[];
    total_pages: number;
    pdf_pages?: number;
    source_counts?: Record<string, number>;
    selected_vendors: string[];
    running?: boolean;
}

/** Enough to list every page a crawl captured; the server caps a request at 100000. */
export const ALL_PAGES = 100000;

export async function loadCrawlerPages(
    keys: ApiKeys,
    companyId: string,
    limit = 200,
    options: { includeText?: boolean } = {},
): Promise<CrawlerPagesResponse> {
    const q = new URLSearchParams({ company_id: companyId, limit: String(limit) });
    if (options.includeText === false) q.set('include_text', 'false');
    const resp = await fetch(`/api/pages/live?${q.toString()}`, { method: 'GET', headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<CrawlerPagesResponse>(resp);
}

/** Set on a row the operator removed from search or edited by hand. */
export interface CurationMark {
    state: 'removed' | 'edited';
    edited_fields: string[];
    updated_at?: number;
}

export type CurationAction = 'remove' | 'restore' | 'edit' | 'revert';

export interface CurationRequest {
    kind: 'page' | 'product';
    key: string;
    action: CurationAction;
    fields?: Record<string, string | number | null>;
    label?: string;
    vendor?: string;
}

/** Removes, restores, edits or reverts one page or product, then refreshes search. */
export async function curateItem(keys: ApiKeys, companyId: string, request: CurationRequest) {
    return handleResponse<UploadPublishResult & { entry: unknown }>(await fetch('/v1/admin/curation', {
        method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify(request),
    }));
}

/** The identity a product keeps between crawls; matches curation_service.product_key. */
export function productKey(data: Record<string, unknown>): string {
    return String(data.doc_id || data.url || data.sku || '').trim();
}

export type UploadStatus = 'processing' | 'ready' | 'needs_mapping' | 'failed';

export interface UploadMeta {
    file_id: string;
    filename: string;
    index_name: string;
    index_kind: 'catalog' | 'content';
    format: 'pdf' | 'docx' | 'xlsx' | 'csv' | 'jpg' | 'jpeg' | 'png' | 'webp' | 'mp4' | 'webm' | 'mov' | 'pptx' | 'ppsx' | 'ppt' | 'odp';
    presentation?: boolean;
    media_kind?: 'image' | 'video';
    media_only?: boolean;
    size: number;
    uploaded_at: number;
    status: UploadStatus;
    rows: number;
    error?: string | null;
    replaced?: boolean;
    changes?: { new: number; updated: number; unchanged: number };
    mapping?: Record<string, string> | null;
}

export interface UploadField { key: string; label: string }

export interface UploadPreview {
    columns: string[];
    mapping: Record<string, string>;
    sample: string[][];
    rows: number;
    fields: UploadField[];
}

export interface UploadPublishResult {
    ok: boolean;
    deferred?: boolean;
    message?: string;
    published?: boolean;
    ingest?: { ingested?: number; error?: string | null };
}

/** Largest file the server accepts. */
export const MAX_UPLOAD_BYTES = 50_000_000;

/** Sends one file as the request body, reporting upload progress (0..1). */
export function uploadFile(
    keys: ApiKeys,
    companyId: string,
    indexName: string,
    file: File,
    onProgress?: (fraction: number) => void,
    productId = '',
): Promise<{ upload: UploadMeta; preview?: UploadPreview }> {
    return new Promise((resolve, reject) => {
        const q = new URLSearchParams({ index: indexName, filename: file.name });
        if (productId) q.set('product_id', productId);
        const xhr = new XMLHttpRequest();
        xhr.open('POST', `/v1/admin/uploads?${q.toString()}`);
        const headers = buildHeaders(keys, companyId);
        delete headers['Content-Type'];
        Object.entries(headers).forEach(([name, value]) => xhr.setRequestHeader(name, value));
        xhr.setRequestHeader('Content-Type', 'application/octet-stream');
        xhr.upload.onprogress = (event) => {
            if (event.lengthComputable && onProgress) onProgress(event.loaded / event.total);
        };
        xhr.onload = () => {
            let data: { ok?: boolean; detail?: unknown; error?: unknown; upload?: UploadMeta; preview?: UploadPreview } | null = null;
            try {
                data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
            } catch {
                data = null;
            }
            if (xhr.status >= 200 && xhr.status < 300 && data && data.ok !== false && data.upload) {
                resolve({ upload: data.upload, preview: data.preview });
                return;
            }
            if (xhr.status === 401 && portalSession) window.dispatchEvent(new Event('portal-session-expired'));
            reject(apiError(xhr.status, data));
        };
        xhr.onerror = () => reject(networkFailure(new TypeError('upload failed')));
        xhr.send(file);
    });
}

export async function listUploads(keys: ApiKeys, companyId: string, indexName: string) {
    const q = new URLSearchParams({ index: indexName });
    return handleResponse<{ items: UploadMeta[]; fields: UploadField[] }>(
        await fetch(`/v1/admin/uploads?${q.toString()}`, { headers: buildHeaders(keys, companyId) }));
}

export async function loadUploadPreview(keys: ApiKeys, companyId: string, fileId: string) {
    return handleResponse<{ upload: UploadMeta; preview: UploadPreview }>(
        await fetch(`/v1/admin/uploads/${encodeURIComponent(fileId)}/preview`, { headers: buildHeaders(keys, companyId) }));
}

export async function applyUploadMapping(keys: ApiKeys, companyId: string, fileId: string, mapping: Record<string, string>) {
    return handleResponse<{ upload: UploadMeta }>(await fetch(`/v1/admin/uploads/${encodeURIComponent(fileId)}/mapping`, {
        method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify({ mapping }),
    }));
}

export async function publishUploads(keys: ApiKeys, companyId: string) {
    return handleResponse<UploadPublishResult>(await fetch('/v1/admin/uploads/publish', {
        method: 'POST', headers: buildHeaders(keys, companyId),
    }));
}

export async function deleteUpload(keys: ApiKeys, companyId: string, fileId: string) {
    return handleResponse<UploadPublishResult>(await fetch(`/v1/admin/uploads/${encodeURIComponent(fileId)}`, {
        method: 'DELETE', headers: buildHeaders(keys, companyId),
    }));
}

export async function loadCrawlerPageText(keys: ApiKeys, companyId: string, url: string, vendor?: string): Promise<CrawledPageRow> {
    const q = new URLSearchParams({ company_id: companyId, url });
    if (vendor) q.set('vendor', vendor);
    const resp = await fetch(`/api/pages/text?${q.toString()}`, { method: 'GET', headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<CrawledPageRow>(resp);
}

export async function startCrawlerRun(
    keys: ApiKeys,
    companyId: string,
    body: {
        mode: string;
        out: string;
        vendors: string;
        sync_to_glassix: boolean;
        max_pages: number;
        max_depth: number;
        dashboard: boolean;
        ignore_robots: boolean;
        force_playwright: boolean;
        no_js_fallback: boolean;
        save_html_snapshots: boolean;
        company_id: string;
    }
): Promise<CrawlerRunResponse> {
    const q = new URLSearchParams({ company_id: companyId });
    const resp = await fetch(`/api/run?${q.toString()}`, {
        method: 'POST',
        headers: buildCrawlerHeaders(keys, companyId),
        body: JSON.stringify(body),
    });
    return handleCrawlerResponse<CrawlerRunResponse>(resp);
}

export async function pauseCrawlerRun(keys: ApiKeys, companyId: string): Promise<CrawlerRunResponse> {
    const q = new URLSearchParams({ company_id: companyId });
    const resp = await fetch(`/api/run/pause?${q.toString()}`, {
        method: 'POST',
        headers: buildCrawlerHeaders(keys, companyId),
        body: JSON.stringify({ company_id: companyId }),
    });
    return handleCrawlerResponse<CrawlerRunResponse>(resp);
}

export async function resumeCrawlerRun(keys: ApiKeys, companyId: string): Promise<CrawlerRunResponse> {
    const q = new URLSearchParams({ company_id: companyId });
    const resp = await fetch(`/api/run/resume?${q.toString()}`, {
        method: 'POST',
        headers: buildCrawlerHeaders(keys, companyId),
        body: JSON.stringify({ company_id: companyId }),
    });
    return handleCrawlerResponse<CrawlerRunResponse>(resp);
}

export async function stopCrawlerRun(keys: ApiKeys, companyId: string, force = false): Promise<CrawlerRunResponse> {
    const q = new URLSearchParams({ company_id: companyId });
    const resp = await fetch(`/api/run/stop?${q.toString()}`, {
        method: 'POST',
        headers: buildCrawlerHeaders(keys, companyId),
        body: JSON.stringify({ company_id: companyId, force }),
    });
    return handleCrawlerResponse<CrawlerRunResponse>(resp);
}

export async function loadVendorDefinitions(keys: ApiKeys, companyId?: string): Promise<VendorDefinitionsResponse> {
    const q = companyId ? `?company_id=${encodeURIComponent(companyId)}` : '';
    const headers = companyId ? buildCrawlerHeaders(keys, companyId) : buildHeaders(keys);
    const resp = await fetch(`/api/vendors${q}`, { method: 'GET', headers });
    return handleCrawlerResponse<VendorDefinitionsResponse>(resp);
}

export interface SourceBrowserStatus {
    available: boolean; byparr_available: boolean; enabled: boolean;
    state: string; prompt_id: string; words: number; updated_at: number;
    engine?: string;
    reason?: string; retry_after?: number;
    stage?: string; authentication?: string;
}
async function localCrawlRequest(send: () => Promise<Response>, onWait?: (seconds: number) => void): Promise<Response> {
    for (let attempt = 0; ; attempt++) {
        const response = await send();
        if (response.status !== 429 || attempt >= 2) return response;
        const value = response.headers.get('Retry-After') || '5';
        const seconds = /^\d+$/.test(value) ? Number(value) : Math.ceil((Date.parse(value) - Date.now()) / 1000);
        // Respect the local server's window; longer pauses return to the saved
        // queue instead of holding the browser's temporary original indefinitely.
        if (!Number.isFinite(seconds) || seconds > 120) return response;
        const wait = Math.max(1, seconds) + 1;
        onWait?.(wait);
        await new Promise(resolve => window.setTimeout(resolve, wait * 1000));
    }
}

export async function saveBrowserCapture(keys: ApiKeys, companyId: string, source: string, capture: {url: string; title: string; text: string}) {
    const response = await localCrawlRequest(() => fetch(`/api/v1/source-browser/capture?company_id=${encodeURIComponent(companyId)}&index=${encodeURIComponent(source)}`,
        {method: 'POST', headers: {...buildCrawlerHeaders(keys, companyId), 'Content-Type': 'application/json'}, body: JSON.stringify(capture), signal: AbortSignal.timeout(30000)}));
    return handleCrawlerResponse<{ok: boolean; upload: {status: string; rows?: number}}>(response);
}
export async function saveKnowledgeStructure(keys: ApiKeys, companyId: string, source: string, structure: import('./chromeCrawl').ChromeStructure) {
    const response = await localCrawlRequest(() => fetch(`/api/v1/source-browser/structure?company_id=${encodeURIComponent(companyId)}&index=${encodeURIComponent(source)}`,
        {method: 'POST', headers: {...buildCrawlerHeaders(keys, companyId), 'Content-Type': 'application/json'}, body: JSON.stringify(structure), signal: AbortSignal.timeout(30000)}));
    return handleCrawlerResponse<{ok: boolean}>(response);
}
export async function exportSourceKnowledge(keys: ApiKeys, companyId: string, source: string) {
    const response = await fetch(`/api/v1/source-browser/export?company_id=${encodeURIComponent(companyId)}&index=${encodeURIComponent(source)}`,
        {headers: buildCrawlerHeaders(keys, companyId)});
    if (!response.ok) { await handleCrawlerResponse(response); return; }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url; link.download = 'indexify-kms-export.zip';
    document.body.appendChild(link); link.click(); link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}
export async function transferOriginalFile(keys: ApiKeys, companyId: string, source: string,
    file: {filename: string; size: number; source_url: string}, read: (offset: number) => Promise<Uint8Array>,
    progress: (offset: number) => void, waiting?: (seconds: number) => void) {
    const base = '/api/v1/source-browser/files';
    const query = `?company_id=${encodeURIComponent(companyId)}&index=${encodeURIComponent(source)}`;
    const headers = buildCrawlerHeaders(keys, companyId);
    const transfer = await handleCrawlerResponse<{id: string; offset: number; chunk_size: number}>(await localCrawlRequest(() => fetch(base + query,
        {method: 'POST', headers, body: JSON.stringify(file), signal: AbortSignal.timeout(30000)}), waiting));
    try {
    let offset = transfer.offset;
    while (offset < file.size) {
        const chunk = await read(offset);
        if (!chunk.length || chunk.length > transfer.chunk_size || offset + chunk.length > file.size) throw new Error('מקטע הצרופה אינו תקין.');
        const send = () => localCrawlRequest(() => fetch(`${base}/${transfer.id}${query}&offset=${offset}`,
            {method: 'PUT', headers: {...headers, 'Content-Type': 'application/octet-stream'}, body: new Uint8Array(chunk).buffer, signal: AbortSignal.timeout(30000)}), waiting);
        let response: Response;
        try { response = await send(); } catch { response = await send(); }
        const ack = await handleCrawlerResponse<{offset: number}>(response);
        if (ack.offset !== offset + chunk.length) throw new Error('השרת לא אישר את מקטע הצרופה.');
        offset = ack.offset; progress(offset);
    }
    const finish = () => localCrawlRequest(() => fetch(`${base}/${transfer.id}/finish${query}`, {method: 'POST', headers, signal: AbortSignal.timeout(120000)}), waiting);
    let response: Response;
    try { response = await finish(); } catch { response = await finish(); }
    return await handleCrawlerResponse<{upload: {file_id: string; status: string}}>(response);
    } catch (error) {
        await fetch(`${base}/${transfer.id}${query}`, {method: 'DELETE', headers, signal: AbortSignal.timeout(5000)}).catch(() => undefined);
        throw error;
    }
}
export async function loadSourceBrowser(keys: ApiKeys, companyId: string, source: string): Promise<SourceBrowserStatus> {
    const response = await fetch(`/api/v1/source-browser/status?company_id=${encodeURIComponent(companyId)}&index=${encodeURIComponent(source)}`,
        { headers: buildCrawlerHeaders(keys, companyId) });
    return handleCrawlerResponse<SourceBrowserStatus>(response);
}
export async function commandSourceBrowser(keys: ApiKeys, companyId: string, source: string, action: 'open' | 'verify' | 'close' | 'enable') {
    const response = await fetch(`/api/v1/source-browser/${action}?company_id=${encodeURIComponent(companyId)}&index=${encodeURIComponent(source)}`,
        { method: 'POST', headers: buildCrawlerHeaders(keys, companyId), body: '{}' });
    return handleCrawlerResponse<{ ok: boolean; state: string }>(response);
}

export async function openSendixInRegularChrome(): Promise<void> {
    try {
        const response = await fetch('http://127.0.0.1:18777/source-login/sendix', {
            method: 'POST', headers: {'x-holycow-local-session': '1'}, signal: AbortSignal.timeout(15000),
        });
        if (response.ok) return;
    } catch { /* Explain a stopped helper without exposing raw network errors. */ }
    throw new Error('לא ניתן לפתוח את Chrome הרגיל. הפעילו את קיצור הדרך של Indexify ונסו שוב.');
}

export async function loadCompanies(keys: ApiKeys, companyId?: string): Promise<CompaniesResponse> {
    const q = companyId ? `?company_id=${encodeURIComponent(companyId)}` : '';
    const resp = await fetch(`/v1/admin/companies${q}`, { method: 'GET', headers: buildHeaders(keys, companyId), signal: AbortSignal.timeout(15000) });
    return handleResponse<CompaniesResponse>(resp);
}

export async function saveCompany(
    keys: ApiKeys,
    body: {
        company_id?: string | null;
        name: string;
        domain_type?: string;
        description?: string;
        contact_email?: string;
        vendors?: string | null;
        admin_keys?: string | null;
        active: boolean;
        data_types?: import('./types').DataType[];
    }
): Promise<{ company: Company }> {
    const resp = await fetch('/v1/admin/companies', { method: 'POST', headers: buildHeaders(keys), body: JSON.stringify(body) });
    return handleResponse<{ company: Company }>(resp);
}

export async function deleteCompany(keys: ApiKeys, companyId: string): Promise<void> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}`, { method: 'DELETE', headers: buildHeaders(keys) });
    await handleResponse<unknown>(resp);
}

export async function generateCompanyApiKey(keys: ApiKeys, companyId: string, keyType: 'live' | 'admin' = 'live'): Promise<{
    ok: boolean;
    company_id: string;
    key_type: string;
    api_key: string;
    api_keys: string[];
    admin_keys: string[];
}> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/generate-key?key_type=${keyType}`, {
        method: 'POST',
        headers: buildHeaders(keys),
    });
    return handleResponse(resp);
}

export interface SessionBootstrapResponse {
    ok: boolean;
    global: {
        api_key: string;
        super_admin_key: string;
        api_key_source?: string;
        super_admin_source?: string;
    };
    company?: {
        company_id: string;
        company_endpoint_key: string;
        company_admin_key: string;
        rotated?: boolean;
    } | null;
}

export async function bootstrapSession(keys: ApiKeys, companyId?: string, rotateCompany = false): Promise<SessionBootstrapResponse> {
    const q = new URLSearchParams();
    if (companyId) q.set('company_id', companyId);
    if (rotateCompany) q.set('rotate_company', 'true');
    const suffix = q.toString() ? `?${q.toString()}` : '';
    // Bounded so an unresponsive backend falls through to the loopback helper below
    // instead of leaving the portal waiting on a request that never settles.
    const resp = await fetch(`/v1/admin/session/bootstrap${suffix}`, {
        method: 'GET', headers: buildHeaders(keys, companyId), signal: AbortSignal.timeout(15000),
    });
    return handleResponse<SessionBootstrapResponse>(resp);
}

/** Why the local administrator session could not be restored. `helper_down` (nothing is
 *  listening on the helper's port) and `server_not_ready` (the helper answered that the
 *  server behind it is not ready) are worth retrying; the others are not. */
export type LocalSessionFailure = 'not_local' | 'helper_down' | 'server_not_ready' | 'denied';
export class LocalSessionError extends Error {
    readonly reason: LocalSessionFailure;
    constructor(reason: LocalSessionFailure, message: string) {
        super(message);
        this.name = 'LocalSessionError';
        this.reason = reason;
    }
}

export async function restoreLocalSession(keys: ApiKeys, options: { native?: boolean } = {}): Promise<SessionBootstrapResponse> {
    // `native: false` on a retry: the server's own bootstrap was already refused once, and
    // asking again only adds a refused request to the console every few seconds.
    if (options.native !== false) {
        try {
            const session = await bootstrapSession(keys);
            if (session.global?.super_admin_key) return session;
        } catch {
            // Docker's network boundary may prevent the native loopback bootstrap.
        }
    }
    if (!['127.0.0.1', 'localhost'].includes(window.location.hostname)) {
        throw new LocalSessionError('not_local', 'Local session recovery is unavailable');
    }
    // The launcher (or scripts/install-local-signin.ps1, at Windows logon) starts this
    // loopback-only host helper. It accepts only the local production portal Origin and
    // obtains an authenticated Docker session. The timeout stays above the helper's own
    // 45s `docker compose exec` budget (scripts/docker-local-session.cjs); a cold
    // container legitimately takes that long, so shortening it here would break first launch.
    let response: Response;
    try {
        response = await fetch('http://127.0.0.1:18777/session', {
            method: 'POST', headers: { 'x-holycow-local-session': '1' },
            credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(50000),
        });
    } catch (error) {
        const slow = error instanceof DOMException && (error.name === 'TimeoutError' || error.name === 'AbortError');
        throw new LocalSessionError(slow ? 'server_not_ready' : 'helper_down', 'The local sign-in service did not answer');
    }
    if (response.status === 503) throw new LocalSessionError('server_not_ready', 'The server is not ready yet');
    if (!response.ok) throw new LocalSessionError('denied', `Local sign-in was refused (HTTP ${response.status})`);
    return handleResponse<SessionBootstrapResponse>(response);
}

export async function openWorkspace(keys: ApiKeys, companyId: string): Promise<WorkspaceResponse> {
    const resp = await fetch(`/v1/admin/company/workspace?company_id=${encodeURIComponent(companyId)}`, { method: 'GET', headers: buildHeaders(keys, companyId) });
    return handleResponse<WorkspaceResponse>(resp);
}

export interface CompanyEndpointsResponse {
    ok: boolean;
    company_id: string;
    company_name: string;
    domain_type: string;
    endpoints: {
        glassix_mcp_url: string;
        search_api_url: string;
        catalog_ingest_url: string;
        agent_search_url: string;
        admin_workspace_url: string;
    };
    glassix_config: {
        server_url: string;
        headers: Record<string, string>;
        transport: string;
        tool_name: string;
        direction?: string;
    };
    issued_keys?: {
        company_endpoint_key?: string;
        company_admin_key?: string;
    };
    curl_search_example: string;
    curl_ingest_example: string;
}

export async function loadCompanyEndpoints(keys: ApiKeys, companyId: string): Promise<CompanyEndpointsResponse> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/endpoints`, {
        method: 'GET',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse<CompanyEndpointsResponse>(resp);
}

export async function ingestCompanyCatalog(keys: ApiKeys, companyId: string, items: unknown[]): Promise<{ ok: boolean; message: string; ingested_count: number }> {
    const resp = await fetch(`/v1/catalogs/ingest?company_id=${encodeURIComponent(companyId)}`, {
        method: 'POST',
        headers: buildHeaders(keys, companyId),
        body: JSON.stringify({ items }),
    });
    return handleResponse<{ ok: boolean; message: string; ingested_count: number }>(resp);
}

export async function loadGlobalSecurity(keys: ApiKeys): Promise<SecurityConfig> {
    const resp = await fetch('/v1/admin/security', { method: 'GET', headers: buildHeaders(keys) });
    return handleResponse<SecurityConfig>(resp);
}

export async function saveVendorDefinitions(keys: ApiKeys, vendors: VendorDefinition[], companyId?: string): Promise<VendorDefinitionsResponse> {
    const q = companyId ? `?company_id=${encodeURIComponent(companyId)}` : '';
    const headers = companyId ? buildCrawlerHeaders(keys, companyId) : buildHeaders(keys);
    const resp = await fetch(`/api/vendors/save${q}`, {
        method: 'POST',
        headers,
        body: JSON.stringify(companyId ? { vendors, company_id: companyId } : { vendors }),
    });
    return handleCrawlerResponse<VendorDefinitionsResponse>(resp);
}

export async function saveGlobalSecurity(
    keys: ApiKeys,
    body: { ip_allowlist_enabled: boolean; ip_allowlist: string | null }
): Promise<SecurityConfig> {
    const resp = await fetch('/v1/admin/security', { method: 'POST', headers: buildHeaders(keys), body: JSON.stringify(body) });
    return handleResponse<SecurityConfig>(resp);
}

export async function loadCompanySecurity(keys: ApiKeys, companyId: string): Promise<CompanySecurityConfig> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/security`, { method: 'GET', headers: buildHeaders(keys, companyId) });
    return handleResponse<CompanySecurityConfig>(resp);
}


export async function saveCompanySecurity(
    keys: ApiKeys,
    companyId: string,
    body: { api_keys?: string | null; ip_allowlist_enabled: boolean; ip_allowlist?: string | null }
): Promise<CompanySecurityConfig> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/security`, { method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify(body) });
    return handleResponse<CompanySecurityConfig>(resp);
}

export async function runSearch(
    keys: ApiKeys,
    companyId: string,
    mode: 'recommend' | 'agent',
    query: string,
    brandHint: string,
    topK: number,
    relatedK: number
): Promise<{ data: SearchResponse; requestId: string }> {
    const ce = encodeURIComponent(companyId);
    let resp: Response;
    if (mode === 'agent') {
        resp = await fetch(`/v1/company/${ce}/agent/search`, {
            method: 'POST',
            headers: buildHeaders(keys, companyId),
            body: JSON.stringify({ query, brand_hint: brandHint || null, limit: topK, include_related: true, related_k: relatedK }),
        });
    } else {
        resp = await fetch(`/v1/company/${ce}/recommend`, {
            method: 'POST',
            headers: buildHeaders(keys, companyId),
            body: JSON.stringify({ query, brand_hint: brandHint || null, top_k: topK, related_k: relatedK }),
        });
    }
    const requestId = resp.headers.get('x-request-id') ?? '';
    const data = await handleResponse<SearchResponse>(resp);
    return { data, requestId };
}

// ── AI Smart Crawler & Google Gemini ───────────────────────────────────────

export interface SiteRecipeData {
    vendor_name: string;
    target_url: string;
    domain_type: string;
    requires_auth: boolean;
    pagination_type: string;
    pagination_selector?: string;
    pagination_pattern?: string;
    product_link_patterns: string[];
    extraction_selectors: Record<string, string>;
    stealth_settings: Record<string, unknown>;
    sample_extracted_record?: Record<string, unknown>;
    ai_recommendations: string;
    /** Present for a content source: crawl settings read from the site itself. */
    content_plan?: ContentCalibrationPlan;
}

export interface ContentCalibrationPlan {
    strategy_evaluation?: {status: 'verified' | 'provisional' | 'unverified'; selected: string | null; reason: string; speed_comparable?: boolean;
        candidates: {method: string; coverage: number | null; complete: boolean; items_per_minute: number | null; missing_types: string[]}[]};
    scope: string;
    include_url_patterns: string[];
    exclude_url_patterns: string[];
    max_pages: number;
    use_playwright: boolean;
    sitemap_pages: number;
    sections: { path: string; pages: number }[];
    robots_exclusions: string[];
    embedded_data: boolean;
    visible_words: number;
    verified_discovery?: { method: 'zendesk_help_center_api'; articles: number; readable_articles: number; limited: boolean; sample_url: string } | null;
    /** "cloudflare" or "rate_limited" when the site protects itself; polite settings come with it. */
    protection?: string;
    polite_mode?: boolean;
    request_delay_sec?: number;
    max_requests_per_minute?: number;
    respect_robots?: boolean;
    summary: string;
}

export interface CalibrationPreview {
    kind: 'content' | 'catalog';
    status: 'captured' | 'empty' | 'blocked' | 'error' | 'skipped';
    url: string;
    reason: string;
    title: string;
    excerpt: string;
    word_count: number;
    fields: Record<string, string | number>;
}

export async function calibrateIndex(keys: ApiKeys, data: {
    vendor_name: string;
    url?: string;
    kind?: 'catalog' | 'content';
    note?: string;
    domain_type?: string;
    company_id: string;
}): Promise<{ ok: boolean; vendor_name: string; recipe: SiteRecipeData; summary: string; preview: CalibrationPreview; note?: import('./types').CalibrationNote | null }> {
    const resp = await fetch('/v1/admin/ai/calibrate', {
        method: 'POST',
        headers: buildHeaders(keys, data.company_id),
        body: JSON.stringify(data),
    });
    return handleResponse<{ ok: boolean; vendor_name: string; recipe: SiteRecipeData; summary: string; preview: CalibrationPreview; note?: import('./types').CalibrationNote | null }>(resp);
}

export async function loadCompanyUsers(keys: ApiKeys, companyId: string): Promise<{ ok: boolean; company_id: string; users: CompanyUser[]; total: number }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/users`, {
        method: 'GET',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse<{ ok: boolean; company_id: string; users: CompanyUser[]; total: number }>(resp);
}

export async function createCompanyUser(keys: ApiKeys, companyId: string, data: CompanyUserCreatePayload): Promise<{ ok: boolean; user: CompanyUser }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/users`, {
        method: 'POST',
        headers: buildHeaders(keys, companyId),
        body: JSON.stringify(data),
    });
    return handleResponse<{ ok: boolean; user: CompanyUser }>(resp);
}

export async function updateCompanyUser(keys: ApiKeys, companyId: string, userId: string, data: Partial<CompanyUserCreatePayload>): Promise<{ ok: boolean; user: CompanyUser }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/users/${encodeURIComponent(userId)}`, {
        method: 'PUT',
        headers: buildHeaders(keys, companyId),
        body: JSON.stringify(data),
    });
    return handleResponse<{ ok: boolean; user: CompanyUser }>(resp);
}

export async function deleteCompanyUser(keys: ApiKeys, companyId: string, userId: string): Promise<{ ok: boolean; user_id: string }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/users/${encodeURIComponent(userId)}`, {
        method: 'DELETE',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse<{ ok: boolean; user_id: string }>(resp);
}

// ===== MULTI-PROVIDER AI GATEWAY APIS =====

export async function loadAiModels(keys: ApiKeys): Promise<AiModelOption[]> {
    const resp = await fetch('/v1/admin/ai/models', {
        method: 'GET',
        headers: buildHeaders(keys),
    });
    return handleResponse<AiModelOption[]>(resp);
}

export async function loadCompanyAiConfig(keys: ApiKeys, companyId: string): Promise<CompanyAiConfig> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/ai-config`, {
        method: 'GET',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse<CompanyAiConfig>(resp);
}

export async function saveCompanyAiConfig(
    keys: ApiKeys,
    companyId: string,
    payload: CompanyAiConfigSavePayload
): Promise<CompanyAiConfig> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/ai-config`, {
        method: 'POST',
        headers: buildHeaders(keys, companyId),
        body: JSON.stringify(payload),
    });
    return handleResponse<CompanyAiConfig>(resp);
}

export async function testAiConnection(
    keys: ApiKeys,
    payload: {
        provider: AiProvider;
        model: string;
        api_key?: string | null;
        company_id?: string | null;
    }
): Promise<AiTestConnectionResponse> {
    const resp = await fetch('/v1/admin/ai/test-connection', {
        method: 'POST',
        headers: buildHeaders(keys, payload.company_id || undefined),
        body: JSON.stringify(payload),
    });
    return handleResponse<AiTestConnectionResponse>(resp);
}

export async function loadCompanyFeatures(
    keys: ApiKeys,
    companyId: string
): Promise<{ ok: boolean; company_id: string; features: import('./types').CompanyFeatureFlags }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/features`, {
        method: 'GET',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

export async function saveCompanyFeatures(
    keys: ApiKeys,
    companyId: string,
    features: Partial<import('./types').CompanyFeatureFlags>
): Promise<{ ok: boolean; company_id: string; features: import('./types').CompanyFeatureFlags }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/features`, {
        method: 'POST',
        headers: buildHeaders(keys, companyId),
        body: JSON.stringify(features),
    });
    return handleResponse(resp);
}

export async function loadCompanyCrawlSchedule(
    keys: ApiKeys,
    companyId: string
): Promise<{ ok: boolean } & import('./types').CompanyCrawlSchedule> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/crawl-schedule`, {
        method: 'GET',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

export async function saveCompanyCrawlSchedule(
    keys: ApiKeys,
    companyId: string,
    payload: Partial<import('./types').CompanyCrawlSchedule>
): Promise<{ ok: boolean } & import('./types').CompanyCrawlSchedule> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/crawl-schedule`, {
        method: 'POST',
        headers: buildHeaders(keys, companyId),
        body: JSON.stringify(payload),
    });
    return handleResponse(resp);
}

export async function triggerCompanyCrawl(
    keys: ApiKeys,
    companyId: string
): Promise<import('./types').CompanyCrawlTriggerResponse> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/crawl-schedule/trigger`, {
        method: 'POST',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

export async function loadCompanyAutomation(
    keys: ApiKeys,
    companyId: string
): Promise<import('./types').AutomationStatus> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/automation`, {
        method: 'GET',
        headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

export async function cancelCompanyAutomation(keys: ApiKeys, companyId: string): Promise<{ ok: boolean; status: string }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/automation/cancel`, {
        method: 'POST', headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

/** Publishes a crawl that was held because it came back much weaker. */
export async function publishHeldCrawl(keys: ApiKeys, companyId: string): Promise<{ ok: boolean; ingested?: number }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/automation/held/publish`, {
        method: 'POST', headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

/** Discards a held crawl; search keeps what it has. */
export async function discardHeldCrawl(keys: ApiKeys, companyId: string): Promise<{ ok: boolean; discarded?: string }> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/automation/held/discard`, {
        method: 'POST', headers: buildHeaders(keys, companyId),
    });
    return handleResponse(resp);
}

/** A company's Glassix knowledge base connection. The key and secret never come back. */
export interface GlassixKbConfig {
    enabled: boolean;
    workspace: string;
    user_name: string;
    lang: string;
    category_map: Record<string, string>;
    include_pages: boolean;
    auto_push: boolean;
    has_api_key: boolean;
    has_api_secret: boolean;
    updated_at?: number;
}
export interface GlassixKbStatus {
    state: 'idle' | 'running' | 'done' | 'done_with_errors' | 'failed';
    /** While running: queued, connecting, collecting (reading search) or pushing. */
    stage?: 'queued' | 'connecting' | 'collecting' | 'pushing' | 'rate_limited';
    /** Writes sent per minute at most, under Glassix's limit; while rate limited, when sending resumes. */
    per_minute?: number;
    wait_until?: number;
    /** Snippets to send, and how many were handled so far. */
    total?: number;
    done?: number;
    too_short?: number;
    started_at?: number;
    finished_at?: number;
    dismissed_at?: number;
    created?: number;
    updated?: number;
    skipped?: number;
    failed?: number;
    products?: number;
    pages?: number;
    missing_categories?: string[];
    errors?: string[];
    error?: string;
}
export interface GlassixKbView { ok: boolean; config: GlassixKbConfig; status: GlassixKbStatus; env_available: boolean; started?: boolean }
export interface GlassixKbSettings {
    enabled?: boolean;
    workspace?: string;
    api_key?: string;
    api_secret?: string;
    user_name?: string;
    lang?: string;
    category_map?: Record<string, string>;
    include_pages?: boolean;
    auto_push?: boolean;
    import_env?: boolean;
}
const glassixKbUrl = (companyId: string, suffix = '') => `/v1/admin/companies/${encodeURIComponent(companyId)}/glassix-kb${suffix}`;

export async function loadGlassixKb(keys: ApiKeys, companyId: string): Promise<GlassixKbView> {
    return handleResponse<GlassixKbView>(await fetch(glassixKbUrl(companyId), { headers: buildHeaders(keys, companyId) }));
}

export interface ChatSimulationResponse {
    mcp_tool: string;
    mcp_arguments: Record<string, unknown>;
    mcp_result: Record<string, unknown>;
    agent: { mode: 'ai' | 'guided'; reply: string; reason?: string; model?: string };
}

export async function simulateCompanyChat(keys: ApiKeys, companyId: string, payload: {
    history: { role: 'user' | 'assistant'; text: string }[];
    agent_prompt: string;
    sources?: string[];
}): Promise<ChatSimulationResponse> {
    return handleResponse<ChatSimulationResponse>(await fetch(
        `/v1/admin/companies/${encodeURIComponent(companyId)}/chat-simulation`,
        { method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify(payload) },
    ));
}

export async function saveGlassixKb(keys: ApiKeys, companyId: string, settings: GlassixKbSettings): Promise<GlassixKbView> {
    return handleResponse<GlassixKbView>(await fetch(glassixKbUrl(companyId), {
        method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify(settings),
    }));
}

/** Signs in to Glassix and lists its categories; nothing is written there. */
export async function testGlassixKb(keys: ApiKeys, companyId: string, settings: GlassixKbSettings): Promise<{ ok: boolean; categories?: string[]; error?: string; workspace?: string; user_name?: string }> {
    return handleResponse(await fetch(glassixKbUrl(companyId, '/test'), {
        method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify(settings),
    }));
}

export async function pushGlassixKb(keys: ApiKeys, companyId: string): Promise<GlassixKbView> {
    const resp = await fetch(glassixKbUrl(companyId, '/push'), { method: 'POST', headers: buildHeaders(keys, companyId) });
    return handleResponse<GlassixKbView>(resp);
}

export async function dismissGlassixKbStatus(keys: ApiKeys, companyId: string): Promise<GlassixKbView> {
    return handleResponse<GlassixKbView>(await fetch(glassixKbUrl(companyId, '/status/dismiss'), {
        method: 'POST', headers: buildHeaders(keys, companyId),
    }));
}

export interface LocalLearningStatus {
    model_version: string;
    entries: number;
    revision: number;
    corrected_entries: number;
    learning_type: string;
}

export async function loadLocalLearning(keys: ApiKeys, companyId: string): Promise<LocalLearningStatus> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/learning`, { headers: buildHeaders(keys, companyId) });
    return handleResponse(resp);
}

export async function correctLocalLearning(keys: ApiKeys, companyId: string, correction: { query: string; terms: string[]; wants_accessory: boolean }): Promise<unknown> {
    const resp = await fetch(`/v1/admin/companies/${encodeURIComponent(companyId)}/learning`, {
        method: 'POST', headers: buildHeaders(keys, companyId), body: JSON.stringify(correction),
    });
    return handleResponse(resp);
}

export async function loadIndexTemplates(keys: ApiKeys, companyId?: string): Promise<{ ok: boolean; templates: import('./types').CompanyIndex[]; count: number }> {
    const resp = await fetch('/api/v1/index-templates', { method: 'GET', headers: buildHeaders(keys, companyId) });
    return handleCrawlerResponse(resp);
}

export async function portalRequest<T>(keys: ApiKeys, path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
    // A company's key is honoured only together with the company it belongs to, which the
    // path of a company's own screens names. Without it a company administrator's request
    // (status, search quality, history) was refused, while the same screens worked for a
    // person signed in with an account.
    const company = /\/companies\/([^/?]+)/.exec(path)?.[1];
    const send = () => fetch(path, { method, headers: buildHeaders(keys, company ? decodeURIComponent(company) : undefined),
        ...(body === undefined ? {} : { body: JSON.stringify(body) }), signal })
        .then(resp => handleResponse<T>(resp));
    if (method !== 'GET') {
        // A write can change what any subsequent read returns.
        invalidateReads();
        return send();
    }
    // A cancellable request is never shared: the caller that aborts would otherwise
    // cancel the request another component is waiting on.
    if (signal) return send();
    // Credentials are part of the identity of a read, so a key change cannot be
    // answered from a response fetched under the previous credentials.
    const scope = `${keys.superAdminKey || ''}|${keys.apiKey || ''}|${keys.companyAdminKey || ''}|${keys.companyEndpointKey || ''}`;
    return share<T>(`${path}\n${scope}`, send);
}
export async function signInUser(company_id: string, email: string, password: string) {
    return handleResponse<PortalSession>(await fetch('/v1/auth/company-login', { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ company_id, email, password }) }));
}
export async function currentUserSession() {
    return handleResponse<PortalSession>(await fetch('/v1/auth/session', { cache: 'no-store' }));
}
export async function signOutUser() {
    await handleResponse(await fetch('/v1/auth/logout', { method: 'POST', headers: { 'x-portal-client': '1' } }));
    setPortalSession(null);
}
export async function changeUserPassword(current_password: string, new_password: string) {
    await handleResponse(await fetch('/v1/auth/password', { method: 'POST', headers: {
        'Content-Type': 'application/json', 'x-portal-csrf': portalSession?.csrf || '',
    }, body: JSON.stringify({ current_password, new_password }) }));
    setPortalSession(null);
}

export async function mediaBlob(keys: ApiKeys, companyId: string, path: string): Promise<string> {
    if (!['media', 'presentations'].some(kind => path.startsWith(`/v1/${kind}/companies/${encodeURIComponent(companyId)}/`))) throw new Error('Invalid media address');
    const [url, fragment] = path.split('#');
    const response = await fetch(url, { headers: buildHeaders(keys, companyId) });
    if (!response.ok) throw new Error('לא ניתן לפתוח את המדיה / Media is unavailable');
    const objectUrl = URL.createObjectURL(await response.blob());
    return objectUrl + (fragment ? '#' + fragment : '');
}

export async function mediaRequest<T>(keys: ApiKeys, companyId: string, path: string, method = 'GET', body?: unknown): Promise<T> {
    return handleResponse<T>(await fetch(path, { method, headers: buildHeaders(keys, companyId),
        ...(body === undefined ? {} : { body: JSON.stringify(body) }) }));
}
