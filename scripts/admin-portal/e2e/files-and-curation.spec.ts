import { test, expect, type Page } from '@playwright/test';
import type { CompanyIndex } from '../src/types';

// Uploading files, removing and restoring crawled pages, and the status screen's account of
// the last update. Every backend response is served from memory, as in portal.spec.ts.

const companyId = 'portal_fixture';
const company = { company_id: companyId, name: 'חברת בדיקת פורטל', vendors: [], active: true, domain_type: 'general' };

interface UploadRecord { file_id: string; filename: string; index_name: string; index_kind: string; format: string; size: number; uploaded_at: number; status: string; rows: number; presentation?: boolean }

function pageRow(url: string, title: string, source: string, words = 120) {
    return { vendor: 'מדריכים', data: { url, title, word_count: words, tables: 0, lang: 'he', source, content_hash: url, crawl_status: 'new', changed_at: 1788700000, crawled_at: 1788700000 } };
}

async function fixture(page: Page) {
    const state = {
        indexes: [] as CompanyIndex[],
        uploads: [] as UploadRecord[],
        mappings: [] as Record<string, string>[],
        published: 0,
        mediaEnabled: false,
        mediaVerified: false,
        mediaTestError: '',
        mediaTestCalls: 0,
        crawlSummary: undefined as undefined | { pages_crawled: number; downloads: number; downloads_completed: number; downloads_failed: number; fetch_failures: number; finish_reason: string },
        mediaAction: '',
        presentationRetry: false,
        curation: [] as { kind: string; key: string; action: string }[],
        removed: new Set<string>(),
        recentJobs: [] as Record<string, unknown>[],
        hold: null as Record<string, unknown> | null,
        holdActions: [] as string[],
        glassix: { enabled: false, workspace: '', user_name: '', lang: 'en-US', category_map: {} as Record<string, string>, include_pages: true, auto_push: true, has_api_key: false, has_api_secret: false },
        glassixSaves: [] as Record<string, unknown>[],
        glassixPushes: 0,
        glassixCategoryLoads: 0,
        glassixStatus: { state: 'idle' as string, failed: 0, missing_categories: [] as string[], dismissed_at: undefined as number | undefined },
        glassixDismissals: 0,
        mcpCalls: [] as Record<string, unknown>[],
        chatCalls: [] as Record<string, unknown>[],
        pages: [
            pageRow('https://fixture.invalid/help/install', 'התקנה', 'dom'),
            pageRow('https://fixture.invalid/manual.pdf#page=3', 'מדריך - מבוא', 'pdf'),
            pageRow('https://fixture.invalid/manual.pdf#page=9', 'מדריך - דופק', 'pdf'),
        ],
    };
    const pageErrors: string[] = [];
    page.on('pageerror', (error) => pageErrors.push(error.message));
    await page.route('**/*', async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin !== 'http://127.0.0.1:4317') return route.abort();
        if (!/^\/(v1|api|health|mcp)(\/|$)/.test(url.pathname)) return route.continue();
        const reply = (data: unknown, status = 200) => route.fulfill({ status, json: data });
        if (url.pathname.startsWith('/mcp')) {
            state.mcpCalls.push(request.postDataJSON());
            return reply({ jsonrpc: '2.0', id: 1, result: { isError: false, content: [{ type: 'text', text: '{"products":[],"total_found":0}' }] } });
        }
        const headers = request.headers();
        if (headers['x-company-admin-key'] !== 'fixture-admin' || (headers['x-company-id'] !== companyId && url.pathname !== '/v1/admin/company/workspace')) return reply({ detail: 'מפתח חברה לא תקין' }, 401);
        const path = url.pathname;
        if (path === `/v1/media/companies/${companyId}`) return reply({
            config: { model: 'gemini-3.8-flash', daily_images: 200, daily_video_minutes: 60, verified: state.mediaVerified, has_key: true },
            usage: { images: 1, seconds: 20 },
            sources: state.indexes.map(i => ({ name: i.name, storage_name: i.name.replaceAll(' ', '_'), kind: i.kind, media_enabled: state.mediaEnabled, crawl_content_types: i.crawl_content_types || ['pages', 'pdf', 'documents', 'images', 'videos', 'presentations'], crawl_summary: state.crawlSummary })),
            presentations: state.uploads.filter(u => u.presentation).map(u => ({ id: u.file_id, index: u.index_name, title: u.filename, status: 'waiting_renderer', error: 'ממתין לרכיב המרת המצגות',
                slides: [{ slide_id: '256', slide_number: 1, title: 'החלפת מסנן', text: 'טקסט השקופית', notes: 'החלף את המסנן אחת לשלושה חודשים', preview_ready: true,
                    kind: 'image', source_url: '', url: `/v1/presentations/companies/${companyId}/${u.file_id}/slides/256`, requires_auth: true }] })),
            items: [{ id: 'a'.repeat(40), kind: 'video', status: state.mediaAction === 'exclude' ? 'excluded' : 'ready', error: '',
                refs: [{ media_id: 'a'.repeat(40), index: state.indexes[0]?.name, kind: 'video', title: 'החלפת מסנן', source_url: 'https://fixture.invalid/help', url: 'https://www.youtube.com/watch?v=abcdefghijk', requires_auth: false }],
                result: { segments: [{ original_text: 'Disconnect power', hebrew_text: 'נתק את החשמל לפני החלפת המסנן', visual_description: 'פתיחת מכסה', uncertainties: '', start_seconds: 12, end_seconds: 20 }] } }],
        });
        if (path === '/v1/admin/media/test') {
            state.mediaTestCalls++;
            if (state.mediaTestError) return reply({ detail: state.mediaTestError }, 400);
            state.mediaVerified = true; return reply({ ok: true });
        }
        if (path.startsWith('/v1/admin/presentations/') && path.endsWith('/retry')) { state.presentationRetry = true; return reply({ ok: true }); }
        if (path.startsWith(`/v1/presentations/companies/${companyId}/`)) return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') });
        if (path === '/v1/admin/media/config') return reply({ ok: true });
        if (path === '/v1/admin/media/crawl-scope') {
            state.indexes.find(i => i.name === url.searchParams.get('index'))!.crawl_content_types = request.postDataJSON().content_types;
            return reply({ ok: true });
        }
        if (path === '/v1/admin/media/index') { state.mediaEnabled = request.postDataJSON().enabled; return reply({ ok: true }); }
        if (path.startsWith('/v1/admin/media/') && path.endsWith('/action')) { state.mediaAction = request.postDataJSON().operation; return reply({ ok: true }); }
        if (path === '/v1/admin/companies') return reply({ items: [company], role: 'company_admin' });
        if (path === '/v1/admin/company/workspace') return reply({ company, role: 'company_admin' });
        const schedule = { company_id: companyId, schedule_enabled: false, trigger_type: 'daily', time_of_day: '02:00', mode: 'crawl-sync', last_run_status: 'idle' };
        if (path.endsWith('/operations')) {
            return reply({ at: 1788900000, database_available: true, items: [{ company_id: companyId, name: company.name, status: 'healthy',
                searchable_products: 3, index_count: state.indexes.length, alerts: [] }] });
        }
        if (path.endsWith('/crawl-schedule')) return reply(schedule);
        if (path.endsWith('/automation')) {
            return reply({ ok: true, company_id: companyId, phase: null, error: null, collected_products: 0, searchable_products: 3, catalog_available: true,
                queue: { position: null, pending: [], pending_count: 0 }, crawler_running: false, schedule,
                indexes: { total: state.indexes.length, enabled: state.indexes.length, healthy: 0, failed: 0, indexes: state.indexes }, recent_jobs: state.recentJobs,
                publish_hold: state.hold });
        }
        if (path.endsWith('/glassix-kb/test')) { state.glassixCategoryLoads++; return reply({ ok: true, categories: ['מדריכים', 'מוצרים'] }); }
        if (path.endsWith('/glassix-kb/push')) { state.glassixPushes++; return reply({ ok: true }); }
        if (path.endsWith('/glassix-kb/status/dismiss')) {
            state.glassixDismissals++;
            state.glassixStatus.dismissed_at = Math.floor(Date.now() / 1000);
            return reply({ ok: true, config: state.glassix, status: state.glassixStatus, env_available: false });
        }
        if (path.endsWith('/glassix-kb')) {
            if (request.method() === 'POST') {
                const body = request.postDataJSON();
                state.glassixSaves.push(body);
                const { api_key: key, api_secret: secret, ...rest } = body;
                state.glassix = { ...state.glassix, ...rest, has_api_key: state.glassix.has_api_key || !!key, has_api_secret: state.glassix.has_api_secret || !!secret };
            }
            return reply({ ok: true, config: state.glassix, status: state.glassixStatus, env_available: false });
        }
        const held = /\/automation\/held\/(publish|discard)$/.exec(path);
        if (held && request.method() === 'POST') {
            state.holdActions.push(held[1]);
            state.hold = null;
            return reply({ ok: true });
        }
        if (path === '/api/vendors') return reply({ ok: true, vendors: state.indexes });
        if (path === '/v1/admin/ai/calibrate') {
            const source = state.indexes.find(i => i.name === request.postDataJSON().vendor_name)!;
            const preview = { kind: 'content', status: 'captured', url: 'https://fixture.invalid/hc/he/articles/456',
                reason: '', title: 'JIMMY | H11 Pro | ניקוי המסנן', excerpt: 'יש לנקות את המסנן בעדינות.',
                word_count: 83, fields: { source: 'zendesk_api', media_count: 0 } };
            return reply({ ok: true, vendor_name: source.name, summary: 'אומת מסלול ציבורי חלופי', note: null,
                recipe: { vendor_name: source.name, target_url: source.start_urls[0], domain_type: 'content',
                    stealth_settings: {}, ai_recommendations: 'אומת מסלול ציבורי חלופי',
                    content_plan: { scope: 'section', include_url_patterns: ['/hc/he/categories/123'],
                        exclude_url_patterns: [], max_pages: 200, use_playwright: false, sitemap_pages: 0,
                        verified_discovery: { method: 'zendesk_help_center_api', articles: 133,
                            readable_articles: 105, limited: false, sample_url: preview.url } } }, preview });
        }
        if (path.endsWith('/chat-simulation')) {
            state.chatCalls.push(request.postDataJSON());
            return reply({ mcp_tool: 'holycow_guided_finder', mcp_arguments: { part_or_category: 'JIMMY', sources: ['JIMMY'] },
                mcp_result: { status: 'DISAMBIGUATION_REQUIRED', products: [
                    { name: 'H11 Pro', catalog_number: 'H11', vendor: 'JIMMY' },
                    { name: 'H12 Pro', catalog_number: 'H12', vendor: 'JIMMY' }],
                possible_options: ['H11', 'H12'] },
                agent: { mode: 'ai', reply: 'איזה דגם מתאים לך, H11 או H12?' } });
        }
        if (path === '/api/v1/index-templates') return reply({ ok: true, templates: [] });
        if (path === '/api/run/state') return reply({ running: false });
        if (path === '/api/run/logs') return reply({ ok: true, text: '' });
        if (path === '/api/products/live') return reply({ ok: true, products: [], total_products: 0 });
        if (path === '/api/pages/live') {
            const pages = state.pages.map((row) => (state.removed.has(row.data.url)
                ? { ...row, data: { ...row.data, curation: { state: 'removed', edited_fields: [] } } } : row));
            return reply({ ok: true, pages, total_pages: pages.length, selected_vendors: ['מדריכים'] });
        }
        if (path.endsWith('/learning')) return reply({ model_version: 'fixture-model', entries: 0, revision: 0, corrected_entries: 0, learning_type: 'local_query_memory' });
        if (path === '/v1/admin/curation') {
            const body = request.postDataJSON();
            state.curation.push(body);
            if (body.action === 'remove') state.removed.add(body.key);
            if (body.action === 'restore') state.removed.delete(body.key);
            return reply({ ok: true, entry: null, deferred: false, published: true });
        }
        if (path === '/v1/admin/uploads/publish') { state.published += 1; return reply({ ok: true, deferred: false, published: true, ingest: { ingested: 5 } }); }
        if (path === '/v1/admin/uploads' && request.method() === 'GET') {
            return reply({ ok: true, items: state.uploads.filter((item) => item.index_name === url.searchParams.get('index')), fields: [] });
        }
        if (path === '/v1/admin/uploads' && request.method() === 'POST') {
            const filename = url.searchParams.get('filename') || '';
            const index = state.indexes.find((item) => item.name === url.searchParams.get('index'));
            const catalog = index?.kind !== 'content';
            const presentation = /\.(pptx|ppsx|ppt|odp)$/i.test(filename);
            const upload: UploadRecord = { file_id: `f${state.uploads.length + 1}`, filename, index_name: index?.name || '', index_kind: catalog ? 'catalog' : 'content',
                format: filename.split('.').pop() || '', size: request.postDataBuffer()?.length || 0, uploaded_at: 1788700300, status: catalog && !presentation ? 'needs_mapping' : 'ready', rows: presentation ? 0 : catalog ? 2 : 3, presentation };
            state.uploads.push(upload);
            if (!catalog || presentation) return reply({ ok: true, upload });
            return reply({ ok: true, upload, preview: {
                columns: ['מק"ט', 'שם מוצר', 'צבע'], mapping: { 'מק"ט': 'sku', 'שם מוצר': 'product_name', 'צבע': 'specs' },
                sample: [['L-1', 'מנעול', 'אדום'], ['L-2', 'ציר', 'שחור']], rows: 2,
                fields: [{ key: 'product_name', label: 'שם מוצר' }, { key: 'sku', label: 'מק"ט' }, { key: 'specs', label: 'מפרט נוסף' }, { key: 'ignore', label: 'לא להוסיף' }] } });
        }
        const mapping = /^\/v1\/admin\/uploads\/([^/]+)\/mapping$/.exec(path);
        if (mapping) {
            state.mappings.push(request.postDataJSON().mapping);
            const upload = state.uploads.find((item) => item.file_id === mapping[1])!;
            upload.status = 'ready';
            return reply({ ok: true, upload });
        }
        return reply({ detail: `Unexpected fixture request ${request.method()} ${path}` }, 501);
    });
    return { state, pageErrors };
}

async function login(page: Page) {
    await page.goto('/');
    const panel = page.getByRole('region', { name: 'כניסה ל-Indexify' });
    await expect(panel).toBeVisible();
    await panel.getByLabel('מזהה חברה', { exact: true }).fill(companyId);
    await panel.getByLabel('מפתח מנהל חברה', { exact: true }).fill('fixture-admin');
    await panel.getByRole('button', { name: 'כניסה לחברה' }).click();
    await expect(panel).toBeHidden();
    await expect(page).toHaveURL(/company\/portal_fixture\/status/);
}

test('source rows fit their card without horizontal scrolling', async ({ page }, testInfo) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [
        { name: 'קונסיסט מוצרים ומדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true, last_run_status: 'triggered_running' } as CompanyIndex,
        { name: 'אינדקס מוצרים וציוד מקצועי', kind: 'catalog', start_urls: ['https://fixture.invalid/shop/'], enabled: true, last_run_status: 'triggered_running' } as CompanyIndex,
    ];
    await login(page);
    for (const section of ['מקורות ידע', 'אינדקסים']) {
        await page.locator('.sidebar').getByRole('button', { name: section, exact: true }).click();
        const card = page.getByTestId('source-list-card');
        await expect(card.getByText('בסחיבה', { exact: true })).toBeVisible();
        await expect(card.getByRole('button', { name: 'הוסף קבצים' })).toBeVisible();
        const fits = await card.locator('.index-table-wrap').evaluate(element => {
            const bounds = element.getBoundingClientRect();
            return element.scrollWidth <= element.clientWidth + 1 && Array.from(element.querySelectorAll('th, td, button')).every(cell => {
                const box = cell.getBoundingClientRect();
                return box.left >= bounds.left - 1 && box.right <= bounds.right + 1 && cell.scrollWidth <= cell.clientWidth + 1;
            });
        });
        expect(fits).toBe(true);
        await card.locator('.index-table-wrap').screenshot({ path: testInfo.outputPath(`${section}.png`) });
    }
    expect(pageErrors).toEqual([]);
});

test('calibration keeps a one-page sample visible without pushing to Glassix', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'JIMMY', kind: 'content',
        start_urls: ['https://fixture.invalid/hc/he/categories/123'], enabled: true } as CompanyIndex];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'מקורות ידע', exact: true }).click();
    await page.getByRole('button', { name: 'כייל מחדש' }).click();
    const dialog = page.getByRole('dialog', { name: 'כיול: JIMMY' });
    await dialog.getByRole('button', { name: 'כייל ושמור' }).click();
    await expect(dialog.getByText('תוצאת סחיבה לדוגמה · דף אחד')).toBeVisible();
    await expect(dialog.getByText('JIMMY | H11 Pro | ניקוי המסנן')).toBeVisible();
    await expect(dialog.getByText('יש לנקות את המסנן בעדינות.')).toBeVisible();
    await expect(dialog.getByText('83 מילים')).toBeVisible();
    expect(state.glassixPushes).toBe(0);
    expect(pageErrors).toEqual([]);
});

test('files are uploaded into a content source, and a spreadsheet is mapped into an index', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [
        { name: 'מדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex,
        { name: 'מחירון', kind: 'catalog', start_urls: ['https://fixture.invalid/shop/'], enabled: true } as CompanyIndex,
    ];
    await login(page);

    await page.locator('.sidebar').getByRole('button', { name: 'מקורות ידע', exact: true }).click();
    await page.getByRole('button', { name: 'הוסף קבצים' }).first().click();
    const content = page.getByRole('dialog', { name: 'הוספת קבצים: מדריכים' });
    await expect(content).toBeVisible();
    await content.locator('input[type="file"]').setInputFiles([
        { name: 'guide.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7 fixture') },
        { name: 'notes.docx', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', buffer: Buffer.from('PK fixture') },
    ]);
    await expect(content.locator('.upload-item.done')).toHaveCount(2);
    await expect(content.locator('.upload-item.done').first()).toContainText('3 עמודים');
    // Search is refreshed once for the whole batch.
    await expect.poll(() => state.published).toBe(1);
    await content.getByRole('button', { name: 'סגירה' }).click();

    await page.locator('.sidebar').getByRole('button', { name: 'אינדקסים', exact: true }).click();
    await page.getByRole('button', { name: 'הוסף קבצים' }).first().click();
    const catalog = page.getByRole('dialog', { name: 'הוספת קבצים: מחירון' });
    await catalog.locator('input[type="file"]').setInputFiles({ name: 'prices.csv', mimeType: 'text/csv', buffer: Buffer.from('מק"ט,שם מוצר,צבע\nL-1,מנעול,אדום\n') });
    await expect(catalog.getByText('בדקו שכל עמודה משויכת לשדה הנכון')).toBeVisible();
    await catalog.getByLabel('שדה עבור צבע').selectOption('ignore');
    await catalog.getByRole('button', { name: 'הוסף לאינדקס' }).click();

    await expect.poll(() => state.mappings.length).toBe(1);
    expect(state.mappings[0]).toEqual({ 'מק"ט': 'sku', 'שם מוצר': 'product_name', 'צבע': 'ignore' });
    await expect.poll(() => state.published).toBe(2);
    expect(pageErrors).toEqual([]);
});

test('a dialog takes the keyboard, keeps it, closes on Escape and gives it back', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'מחירון', kind: 'catalog', start_urls: [], enabled: true } as CompanyIndex];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'אינדקסים', exact: true }).click();
    const opener = page.getByRole('button', { name: 'הוסף קבצים' }).first();
    await opener.focus();
    await opener.press('Enter');
    const dialog = page.getByRole('dialog', { name: /^הוספת קבצים: / });
    await expect(dialog).toBeVisible();
    // Focus is in the dialog at once, and the page behind stops scrolling.
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'))).toBe(true);
    expect(await page.evaluate(() => document.body.style.overflow)).toBe('hidden');
    // Tab and Shift+Tab go round inside the dialog and never out to the page.
    for (const key of [...Array(14).fill('Tab'), ...Array(14).fill('Shift+Tab')]) {
        await page.keyboard.press(key);
        expect(await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'))).toBe(true);
    }
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(opener).toBeFocused();
    expect(await page.evaluate(() => document.body.style.overflow)).toBe('');
    // Clicking beside the dialog closes it as well.
    await opener.click();
    await expect(dialog).toBeVisible();
    await page.mouse.click(4, 4);
    await expect(dialog).toBeHidden();
    expect(pageErrors).toEqual([]);
});

test('presentation upload keeps notes and protected slide preview without creating products', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'מחירון', kind: 'catalog', start_urls: [], enabled: true } as CompanyIndex];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'אינדקסים', exact: true }).click();
    await page.getByRole('button', { name: 'הוסף קבצים' }).click();
    const dialog = page.getByRole('dialog', { name: 'הוספת קבצים: מחירון' });
    await dialog.locator('input[type="file"]').setInputFiles({ name: 'guide.pptx', mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation', buffer: Buffer.from('isolated backend fixture') });
    await expect(dialog.locator('.upload-item.done')).toContainText('המצגת נשמרה');
    expect(state.mappings).toEqual([]);
    expect(state.uploads[0].rows).toBe(0);
    await dialog.getByRole('button', { name: 'סגירה' }).click();
    await expect(page.getByRole('button', { name: 'תמונות, סרטונים ומצגות', exact: true })).toHaveCount(0);
    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    await page.getByRole('row').filter({ hasText: 'guide.pptx' }).getByRole('button', { name: 'צפייה בפרטים' }).click();
    const decks = page.getByRole('dialog', { name: 'guide.pptx', exact: true });
    await expect(decks.getByText('החלף את המסנן אחת לשלושה חודשים', { exact: true })).toBeVisible();
    await decks.getByRole('button', { name: 'צפייה בשקופית 1', exact: true }).click();
    await expect(decks.getByRole('img', { name: 'החלפת מסנן' })).toBeVisible();
    await decks.getByRole('button', { name: 'נסה שוב להכין את המצגת' }).click();
    await expect.poll(() => state.presentationRetry).toBe(true);
    expect(pageErrors).toEqual([]);
});

test('a crawled page is removed and restored, and the status screen says what the last update changed', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'מדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex];
    state.recentJobs = [{ event: 'ready', ts: 1788700200, changes: { added: 2, updated: 1, removed: 0, unchanged: 5, repeated_sections_dropped: 3 } }];
    await login(page);

    const changes = page.getByTestId('last-update-changes');
    await expect(changes).toContainText('נוספו');
    await expect(changes).toContainText('כפילויות שסוננו');
    await expect(page.getByText('נכנס לחיפוש', { exact: false }).first()).toBeVisible();

    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    await expect(page.getByRole('button', { name: /PDF \(/ })).toContainText('1 קבצים, 2 חלקים', { timeout: 15000 });
    // The PDF is one row that opens its parts in page order.
    await page.getByRole('button', { name: 'פתח את manual.pdf' }).click();
    const parts = page.locator('.page-child-row strong');
    await expect(parts).toHaveText(['עמוד 3 · מדריך - מבוא', 'עמוד 9 · מדריך - דופק']);

    page.once('dialog', (dialog) => dialog.accept());
    await page.getByRole('button', { name: 'הסר מהחיפוש: התקנה' }).click();
    await expect.poll(() => state.curation.length).toBe(1);
    expect(state.curation[0]).toMatchObject({ kind: 'page', key: 'https://fixture.invalid/help/install', action: 'remove' });

    const removedFilter = page.getByRole('button', { name: /^הוסרו/ });
    await expect(removedFilter).toContainText('1');
    await removedFilter.click();
    await page.getByRole('button', { name: 'שחזר', exact: true }).click();
    await expect.poll(() => state.curation.map((item) => item.action)).toEqual(['remove', 'restore']);
    expect(pageErrors).toEqual([]);
});

test('ticking the Glassix knowledge base opens its settings, which save without echoing the secrets', async ({ page }) => {
    const { state } = await fixture(page);
    state.indexes = [{ name: 'מדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'Glassix ובוטים', exact: true }).click();

    const card = page.getByTestId('glassix-kb');
    const toggle = card.getByRole('checkbox', { name: 'מאגר הידע של Glassix' });
    await expect(toggle).not.toBeChecked();
    await expect(card.getByText('GLASSIX_WORKSPACE')).toHaveCount(0);
    await toggle.check();

    await card.getByLabel(/GLASSIX_WORKSPACE/).fill('fixture-space');
    await card.getByLabel(/GLASSIX_API_KEY/).fill('fixture-key');
    await card.getByLabel(/GLASSIX_API_SECRET/).fill('fixture-secret');
    await card.getByLabel(/GLASSIX_USER_NAME/).fill('api@fixture.invalid');
    await card.getByLabel(/GLASSIX_LANG/).selectOption('he');
    // A push uses the saved settings, so it waits until the typed ones are saved.
    await expect(card.getByRole('button', { name: 'דחוף עכשיו' })).toBeDisabled();
    await card.getByRole('button', { name: 'בדוק חיבור' }).click();
    await expect(card.getByText('נמצאו 2 קטגוריות ב-Glassix', { exact: false })).toBeVisible();
    await card.getByLabel('קטגוריה עבור מדריכים').fill('מדריכים');
    await card.getByRole('button', { name: 'שמור', exact: true }).click();

    await expect.poll(() => state.glassixSaves.length).toBe(1);
    expect(state.glassixSaves[0]).toMatchObject({ enabled: true, workspace: 'fixture-space', api_key: 'fixture-key', api_secret: 'fixture-secret',
        user_name: 'api@fixture.invalid', lang: 'he', category_map: { 'מדריכים': 'מדריכים' } });
    // Saved secrets are not put back into the form; the field says they are kept.
    await expect(card.getByLabel(/GLASSIX_API_SECRET/)).toHaveValue('');
    await expect(card.getByLabel(/GLASSIX_API_SECRET/)).toHaveAttribute('placeholder', /שמור בשרת/);
});

test('a crawl that came back much weaker waits on the status screen for approval', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.hold = { company_id: companyId, version: 'run-2', threshold_pct: 30, held_at: 1788700400,
        findings: [{ vendor: 'מחירון', metric: 'products', before: 120, after: 40, drop_pct: 66.7 }] };
    await login(page);

    const card = page.getByTestId('publish-hold');
    await expect(card).toContainText('הסחיבה האחרונה ממתינה לאישור');
    await expect(card.getByRole('row').nth(1)).toContainText('מחירון');
    await expect(card).toContainText('66.7%');
    await card.getByRole('button', { name: 'דחה והשאר את החיפוש' }).click();
    await expect.poll(() => state.holdActions).toEqual(['discard']);
    await expect(card).toBeHidden();
    expect(pageErrors).toEqual([]);
});


test('catalog PDF documents remain visible when filtering by the configured source name', async ({ page }) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'garmin manuals', kind: 'catalog', start_urls: ['https://fixture.invalid/manuals/'], enabled: true, crawl_content_types: ['pdf'] } as CompanyIndex];
    state.pages = [2, 8].map(n => ({ ...pageRow(`https://fixture.invalid/device.pdf#page=${n}`, `מדריך Garmin ${n}`, 'pdf'), vendor: 'garmin_manuals' }));
    state.crawlSummary = { pages_crawled: 121, downloads: 2, downloads_completed: 1, downloads_failed: 1, fetch_failures: 0, finish_reason: 'queue_exhausted' };
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    const content = page.getByRole('region', { name: 'תוכן שנאסף בסחיבה' });
    const filter = content.getByRole('combobox').first();
    await filter.selectOption({ label: 'garmin manuals' });
    await expect(filter.getByRole('option', { name: 'garmin_manuals', exact: true })).toHaveCount(0);
    await expect(content.getByRole('row').filter({ hasText: 'device.pdf' })).toBeVisible();
    await expect(content.getByRole('status')).toContainText('האיסוף אינו מלא');
    await expect(content.getByRole('status')).toContainText('1 הורדות נכשלו');
    expect(pageErrors).toEqual([]);
});

test('load existing Glassix categories and assign a source without publishing', async ({ page }) => {
    test.setTimeout(90000);
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'JIMMY', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex];
    state.glassix = { ...state.glassix, enabled: true, workspace: 'fixture-space', user_name: 'api@fixture.invalid',
        has_api_key: true, has_api_secret: true, auto_push: false };
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'Glassix ובוטים', exact: true }).click();
    const card = page.getByTestId('glassix-kb');
    const before = state.glassixCategoryLoads;
    await card.getByRole('button', { name: 'משוך קטגוריות קיימות מ-Glassix' }).click();
    await expect.poll(() => state.glassixCategoryLoads).toBeGreaterThan(before);
    await expect(card.getByText('נטענו 2 קטגוריות קיימות')).toBeVisible();
    await card.getByLabel('בחרו קטגוריה קיימת').selectOption('מוצרים');
    await card.getByLabel('בחרו מקור לשיוך').selectOption('JIMMY');
    await card.getByRole('button', { name: 'שייך למקור' }).click();
    await expect(card.getByLabel('קטגוריה עבור JIMMY')).toHaveValue('מוצרים');
    expect(state.glassixPushes).toBe(0);
    await card.getByRole('button', { name: 'שמור', exact: true }).click();
    await expect.poll(() => state.glassixSaves.length).toBe(1);
    expect(state.glassixSaves[0]).toMatchObject({ category_map: { JIMMY: 'מוצרים' }, auto_push: false });
    expect(state.glassixPushes).toBe(0);
    await expect(page.getByLabel('מקור או קטגוריה לסימולציה').getByRole('option', { name: 'מוצרים' })).toBeAttached();
    expect(pageErrors).toEqual([]);
});

test('dismiss a past Glassix push message across reloads without publishing', async ({ page }) => {
    test.setTimeout(90000);
    const { state, pageErrors } = await fixture(page);
    state.glassixStatus = { state: 'done_with_errors', failed: 104, missing_categories: ['garmin_manuals'], dismissed_at: undefined };
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'Glassix ובוטים', exact: true }).click();
    const result = page.getByTestId('glassix-kb-result');
    await expect(result).toContainText('garmin_manuals');
    await result.getByRole('button', { name: 'הסר הודעה' }).click();
    await expect(result).toHaveCount(0);
    await page.reload();
    await expect(result).toHaveCount(0);
    expect(state.glassixDismissals).toBe(1);
    expect(state.glassixStatus.failed).toBe(104);
    expect(state.glassixPushes).toBe(0);
    expect(pageErrors).toEqual([]);
});

test('both Glassix simulations filter sources and the chat sends its selected agent prompt', async ({ page }, testInfo) => {
    test.setTimeout(90000);
    const { state, pageErrors } = await fixture(page);
    state.indexes = [
        { name: 'JIMMY', kind: 'catalog', start_urls: ['https://fixture.invalid/catalog'], enabled: true } as CompanyIndex,
        { name: 'מדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help'], enabled: true } as CompanyIndex,
    ];
    state.glassix.category_map = { JIMMY: 'שירות', 'מדריכים': 'שירות' };
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'Glassix ובוטים', exact: true }).click();
    const scope = page.getByLabel('מקור או קטגוריה לסימולציה');
    await expect(scope.getByRole('option', { name: 'שירות' })).toBeAttached();
    await scope.selectOption('category:שירות');
    await page.getByRole('button', { name: 'שלוף מהקטלוג' }).click();
    await expect.poll(() => state.mcpCalls.length).toBe(1);
    expect((state.mcpCalls[0].params as { arguments: { sources: string[] } }).arguments.sources).toEqual(['JIMMY', 'מדריכים']);
    await expect(page.getByText('בקשת MCP')).toBeVisible();

    await page.getByRole('button', { name: 'סימולטור לקוח' }).click();
    await scope.selectOption('source:JIMMY');
    await page.getByLabel('סוכן לסימולציה').selectOption('smart');
    await page.getByPlaceholder('שאלו כל שאלה או חפשו מוצר...').fill('איזה שואב מתאים לרכב?');
    await page.getByRole('button', { name: 'שלח', exact: true }).click();
    await expect(page.getByText('איזה דגם מתאים לך, H11 או H12?')).toBeVisible();
    await expect.poll(() => state.chatCalls.length).toBe(1);
    expect(state.chatCalls[0]).toMatchObject({ sources: ['JIMMY'] });
    expect(String(state.chatCalls[0].agent_prompt)).toContain('שאלה ממקדת');
    const columns = await page.locator('.chat-simulator-columns').evaluate((element) =>
        getComputedStyle(element).gridTemplateColumns.split(' ').length);
    expect(columns).toBe(testInfo.project.name === 'mobile-rtl' ? 1 : 2);
    await page.getByPlaceholder('שאלו כל שאלה או חפשו מוצר...').fill('H11');
    await page.getByRole('button', { name: 'שלח', exact: true }).click();
    await expect.poll(() => state.chatCalls.length).toBe(2);
    const history = state.chatCalls[1].history as { role: string; text: string }[];
    expect(history.map((turn) => turn.text)).toEqual([
        'איזה שואב מתאים לרכב?', 'איזה דגם מתאים לך, H11 או H12?', 'H11',
    ]);
    expect(pageErrors).toEqual([]);
});

test('media knowledge enables after connection test and exposes timed citations and exclusion', async ({ page }, testInfo) => {
    const { state, pageErrors } = await fixture(page);
    state.indexes = [{ name: 'מדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    const content = page.getByRole('region', { name: 'תוכן שנאסף בסחיבה' });
    // Nothing is selected when the screen opens (see the live-crawl selection test), and a
    // source's inclusion choices are shown for the sources that are selected.
    await page.locator('.crawler-vendors-list input[type="checkbox"]').first().check();
    await page.locator('summary').filter({ hasText: 'מה לכלול בסחיבה' }).click();
    const choices = page.getByRole('group', { name: 'מדריכים', exact: true });
    await choices.getByRole('checkbox', { name: 'תמונות', exact: true }).uncheck();
    await expect(page.getByRole('button', { name: 'הפעל זחלן', exact: true })).toBeDisabled();
    await choices.getByRole('button', { name: 'שמור בחירה' }).click();
    await expect.poll(() => state.indexes[0].crawl_content_types?.includes('images')).toBe(false);
    expect(state.indexes[0].crawl_content_types).toContain('pdf');
    await expect(page.getByRole('button', { name: 'הפעל זחלן', exact: true })).toBeEnabled();
    await page.screenshot({ path: testInfo.outputPath('crawl-inclusion.png'), fullPage: true });
    await choices.getByText('פענוח חזותי וחיבור Gemini', { exact: true }).click();
    const panel = page.getByRole('region', { name: 'פענוח חזותי בסחיבה' });
    const toggle = panel.getByRole('checkbox', { name: 'הבנת תמונות וסרטונים באינדקס זה' });
    await expect(toggle).toBeDisabled();
    // The connection action must be reachable without opening advanced settings.
    state.mediaTestError = 'המודל עמוס זמנית';
    await panel.getByRole('button', { name: 'בדוק חיבור ופענוח' }).click();
    await expect(panel.getByRole('alert')).toContainText('המודל עמוס זמנית');
    await expect(toggle).toBeDisabled();
    expect(state.mediaEnabled).toBe(false);
    state.mediaTestError = '';
    await panel.getByRole('button', { name: 'בדוק חיבור ופענוח' }).click();
    await expect(toggle).toBeEnabled();
    await expect(panel.getByText('החיבור מאומת. ניתן להפעיל את הפענוח במקור זה.', { exact: true })).toBeVisible();
    expect(state.mediaTestCalls).toBe(2);
    await panel.getByText('הגדרות פענוח ומכסה לחברה', { exact: true }).click();
    await panel.getByLabel('מודל', { exact: true }).fill('gemini-edited');
    await expect(panel.getByRole('button', { name: 'בדוק חיבור ופענוח' })).toBeDisabled();
    await expect(panel.getByText('יש לשמור את השינויים בהגדרות לפני בדיקת החיבור.', { exact: true })).toBeVisible();
    await panel.getByLabel('מודל', { exact: true }).fill('gemini-3.8-flash');
    await panel.getByText('הגדרות פענוח ומכסה לחברה', { exact: true }).click();
    expect(await panel.evaluate(el => {
        const box = el.getBoundingClientRect();
        return box.left >= 0 && box.right <= window.innerWidth && el.scrollWidth <= el.clientWidth + 1;
    })).toBe(true);
    await panel.screenshot({ path: testInfo.outputPath('media-connection.png') });
    await toggle.check();
    await expect.poll(() => state.mediaEnabled).toBe(true);
    await content.getByRole('row').filter({ hasText: 'החלפת מסנן' }).getByRole('button', { name: 'צפייה בפרטים' }).click();
    const preview = page.getByRole('dialog', { name: 'החלפת מסנן', exact: true });
    await expect(preview.getByText('נתק את החשמל לפני החלפת המסנן', { exact: true })).toBeVisible();
    await expect(preview.getByRole('link', { name: 'צפייה בסרטון · 0:12' })).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abcdefghijk&t=12');
    await preview.getByRole('button', { name: 'החרג', exact: true }).click();
    await expect.poll(() => state.mediaAction).toBe('exclude');
    await expect(preview.getByText('הוחרג', { exact: true })).toBeVisible();
    expect(pageErrors).toEqual([]);
});
