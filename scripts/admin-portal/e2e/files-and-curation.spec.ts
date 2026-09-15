import { test, expect, type Page } from '@playwright/test';
import type { CompanyIndex } from '../src/types';

// Uploading files, removing and restoring crawled pages, and the overview's account of
// the last update. Every backend response is served from memory, as in portal.spec.ts.

const companyId = 'portal_fixture';
const company = { company_id: companyId, name: 'חברת בדיקת פורטל', vendors: [], active: true, domain_type: 'general' };

interface UploadRecord { file_id: string; filename: string; index_name: string; index_kind: string; format: string; size: number; uploaded_at: number; status: string; rows: number }

function pageRow(url: string, title: string, source: string, words = 120) {
    return { vendor: 'מדריכים', data: { url, title, word_count: words, tables: 0, lang: 'he', source, content_hash: url, crawl_status: 'new', changed_at: 1788700000, crawled_at: 1788700000 } };
}

async function fixture(page: Page) {
    const state = {
        indexes: [] as CompanyIndex[],
        uploads: [] as UploadRecord[],
        mappings: [] as Record<string, string>[],
        published: 0,
        curation: [] as { kind: string; key: string; action: string }[],
        removed: new Set<string>(),
        recentJobs: [] as Record<string, unknown>[],
        hold: null as Record<string, unknown> | null,
        holdActions: [] as string[],
        glassix: { enabled: false, workspace: '', user_name: '', lang: 'en-US', category_map: {} as Record<string, string>, include_pages: true, auto_push: true, has_api_key: false, has_api_secret: false },
        glassixSaves: [] as Record<string, unknown>[],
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
        if (!/^\/(v1|api|health)(\/|$)/.test(url.pathname)) return route.continue();
        const reply = (data: unknown, status = 200) => route.fulfill({ status, json: data });
        const headers = request.headers();
        if (headers['x-company-admin-key'] !== 'fixture-admin' || headers['x-company-id'] !== companyId) return reply({ detail: 'מפתח חברה לא תקין' }, 401);
        const path = url.pathname;
        if (path === '/v1/admin/companies') return reply({ items: [company], role: 'company_admin' });
        if (path === '/v1/admin/company/workspace') return reply({ company, role: 'company_admin' });
        const schedule = { company_id: companyId, schedule_enabled: false, trigger_type: 'daily', time_of_day: '02:00', mode: 'crawl-sync', last_run_status: 'idle' };
        if (path.endsWith('/crawl-schedule')) return reply(schedule);
        if (path.endsWith('/automation')) {
            return reply({ ok: true, company_id: companyId, phase: null, error: null, collected_products: 0, searchable_products: 3, catalog_available: true,
                queue: { position: null, pending: [], pending_count: 0 }, crawler_running: false, schedule,
                indexes: { total: state.indexes.length, enabled: state.indexes.length, healthy: 0, failed: 0, indexes: state.indexes }, recent_jobs: state.recentJobs,
                publish_hold: state.hold });
        }
        if (path.endsWith('/glassix-kb/test')) return reply({ ok: true, categories: ['מדריכים', 'מוצרים'] });
        if (path.endsWith('/glassix-kb')) {
            if (request.method() === 'POST') {
                const body = request.postDataJSON();
                state.glassixSaves.push(body);
                const { api_key: key, api_secret: secret, ...rest } = body;
                state.glassix = { ...state.glassix, ...rest, has_api_key: state.glassix.has_api_key || !!key, has_api_secret: state.glassix.has_api_secret || !!secret };
            }
            return reply({ ok: true, config: state.glassix, status: { state: 'idle' }, env_available: false });
        }
        const held = /\/automation\/held\/(publish|discard)$/.exec(path);
        if (held && request.method() === 'POST') {
            state.holdActions.push(held[1]);
            state.hold = null;
            return reply({ ok: true });
        }
        if (path === '/api/vendors') return reply({ ok: true, vendors: state.indexes });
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
            const upload: UploadRecord = { file_id: `f${state.uploads.length + 1}`, filename, index_name: index?.name || '', index_kind: catalog ? 'catalog' : 'content',
                format: filename.split('.').pop() || '', size: request.postDataBuffer()?.length || 0, uploaded_at: 1788700300, status: catalog ? 'needs_mapping' : 'ready', rows: catalog ? 2 : 3 };
            state.uploads.push(upload);
            if (!catalog) return reply({ ok: true, upload });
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
    const dialog = page.getByRole('dialog', { name: 'הגדרות גישה' });
    await expect(dialog).toBeVisible();
    await dialog.getByLabel('מזהה חברה', { exact: true }).fill(companyId);
    await dialog.getByLabel('מפתח מנהל חברה', { exact: true }).fill('fixture-admin');
    await dialog.getByRole('button', { name: 'כניסה לחברה' }).click();
    await expect(dialog).toBeHidden();
    await expect(page).toHaveURL(/company\/portal_fixture\/overview/);
}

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

test('a crawled page is removed and restored, and the overview says what the last update changed', async ({ page }) => {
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

test('ticking Glassix API Knowledge Base opens its settings, which save without echoing the secrets', async ({ page }) => {
    const { state } = await fixture(page);
    state.indexes = [{ name: 'מדריכים', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'Glassix ובוטים', exact: true }).click();

    const card = page.getByTestId('glassix-kb');
    const toggle = card.getByRole('checkbox', { name: 'Glassix API Knowledge Base' });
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

test('a crawl that came back much weaker waits on the overview for approval', async ({ page }) => {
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
