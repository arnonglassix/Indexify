import { test, expect, type Page } from '@playwright/test';
import type { CompanyIndex } from '../src/types';

const companyId = 'portal_fixture';
const company = { company_id: companyId, name: 'חברת בדיקת פורטל', vendors: [], active: true, domain_type: 'general' };
const product = { product_name: 'מנעול בטיחות אדום', catalog_number: 'SAFE-100', sku: 'SAFE-100', vendor: 'Fixture', url: 'https://fixture.invalid/products/SAFE-100' };

// Browser contract tests: every backend/crawl/search response is isolated in memory.
// Real PostgreSQL publication and retrieval are covered by tests/integration.
async function fixture(page: Page) {
    const state = { indexes: [] as CompanyIndex[], phase: 'idle', collected: 0, searchable: 0, error: '', unavailable: false, searchFail: false, revision: 0, terms: [] as string[] };
    const unexpected: string[] = [];
    const pageErrors: string[] = [];
    page.on('pageerror', error => pageErrors.push(error.message));
    await page.route('**/*', async route => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin !== 'http://127.0.0.1:4317') return route.abort();
        if (!/^\/(v1|api|health)(\/|$)/.test(url.pathname)) return route.continue();
        const reply = (data: unknown, status = 200) => route.fulfill({ status, json: data });
        const headers = request.headers();
        const authorized = headers['x-company-admin-key'] === 'fixture-admin' && headers['x-company-id'] === companyId;
        if (!authorized) return reply({ detail: 'מפתח חברה לא תקין' }, 401);
        if (url.pathname === '/v1/admin/companies') return reply({ items: [company], role: 'company_admin' });
        if (url.pathname === '/v1/admin/company/workspace') return reply({ company, role: 'company_admin' });
        if (url.pathname.endsWith('/crawl-schedule/trigger')) { state.phase = 'queued'; state.error = ''; return reply({ ok: true, message: 'הריצה נוספה לתור', job_id: 'fixture-job' }); }
        if (url.pathname.endsWith('/automation/cancel')) { state.phase = 'cancelled'; return reply({ ok: true, status: 'cancelled' }); }
        const schedule = { company_id: companyId, schedule_enabled: false, trigger_type: 'daily', time_of_day: '02:00', mode: 'crawl-sync', last_run_status: state.phase };
        if (url.pathname.endsWith('/crawl-schedule')) return reply(schedule);
        if (url.pathname.endsWith('/automation')) {
            if (state.unavailable) return reply({ detail: 'שירות המצב אינו זמין' }, 503);
            return reply({ ok: true, company_id: companyId, phase: state.phase, error: state.error || null,
                collected_products: state.collected, searchable_products: state.searchable, catalog_available: state.searchable > 0,
                last_collected_at: state.collected ? 1788700000 : null, last_ingest_at: state.searchable ? 1788700100 : null,
                active_catalog_version: state.searchable ? 'fixture-v1' : null,
                queue: { position: state.phase === 'queued' ? 1 : ['ingesting', 'crawling'].includes(state.phase) ? 0 : null, pending: [], pending_count: 0 },
                crawler_running: state.phase === 'crawling', schedule,
                indexes: { total: state.indexes.length, enabled: state.indexes.length, healthy: 0, failed: 0, indexes: state.indexes }, recent_jobs: [],
            });
        }
        if (url.pathname === '/api/vendors') return reply({ ok: true, vendors: state.indexes });
        if (url.pathname === '/api/vendors/save') { state.indexes = request.postDataJSON().vendors; return reply({ ok: true, vendors: state.indexes }); }
        if (url.pathname === '/api/v1/index-templates') return reply({ ok: true, templates: [] });
        if (url.pathname === '/api/run/state') return reply({ running: state.phase === 'crawling' });
        if (url.pathname === '/api/run/logs') return reply({ ok: true, text: '' });
        if (url.pathname === '/api/products/live') return reply({ ok: true, products: state.collected ? [{ vendor: 'Fixture', data: product }] : [], total_products: state.collected });
        if (url.pathname.endsWith('/learning')) {
            if (request.method() === 'POST') { state.terms = request.postDataJSON().terms; state.revision += 1; }
            return reply({ model_version: 'fixture-model', entries: state.revision, revision: state.revision, corrected_entries: state.revision, learning_type: 'local_query_memory' });
        }
        if (url.pathname.endsWith('/recommend')) {
            if (state.searchFail) return reply({ detail: 'שירות החיפוש אינו זמין' }, 503);
            const found = state.searchable > 0 && request.postDataJSON().query.includes('SAFE-100');
            return reply({ results: found ? [{ ...product, score: 1, matched_fields: ['catalog_number'] }] : [], related: [] });
        }
        unexpected.push(`${request.method()} ${url.pathname}`);
        return reply({ detail: 'Unexpected fixture request' }, 501);
    });
    return { state, unexpected, pageErrors };
}

async function login(page: Page) {
    await page.goto('/');
    const dialog = page.getByRole('dialog', { name: 'הגדרות גישה' });
    await expect(dialog).toBeVisible();
    await dialog.getByLabel('מזהה חברה', { exact: true }).fill(companyId);
    await dialog.getByLabel('מפתח מנהל חברה', { exact: true }).fill('wrong-key');
    await dialog.getByRole('button', { name: 'כניסה לחברה' }).click();
    await expect(dialog.getByRole('alert')).toContainText('מפתח חברה לא תקין');
    await dialog.getByLabel('מפתח מנהל חברה', { exact: true }).fill('fixture-admin');
    await dialog.getByRole('button', { name: 'כניסה לחברה' }).click();
    await expect(dialog).toBeHidden();
    await expect(page).toHaveURL(/company\/portal_fixture\/overview/);
}

async function checkLayout(page: Page) {
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('html')).toHaveAttribute('lang', 'he');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    const main = await page.locator('main').boundingBox();
    expect(main?.width).toBeGreaterThan(300);
}

test('company login -> index -> queued crawl -> publication -> exact SKU search', async ({ page }, testInfo) => {
    const { state, unexpected, pageErrors } = await fixture(page);
    await login(page);
    await page.getByRole('button', { name: 'פתח אינדקסים', exact: true }).click();
    await expect(page.getByText('אין אינדקסים עדיין', { exact: true })).toBeVisible();
    await page.getByLabel('שם אינדקס לעריכה').fill('Fixture');
    await page.getByLabel('Start URLs', { exact: true }).fill('https://fixture.invalid/catalog');
    await page.getByLabel('Hosts', { exact: true }).fill('fixture.invalid');
    await page.getByRole('button', { name: '💾 שמור', exact: true }).click();
    await expect(page.getByRole('cell', { name: 'Fixture', exact: true })).toBeVisible();
    expect(state.indexes).toHaveLength(1);
    await checkLayout(page);
    await page.screenshot({ path: testInfo.outputPath('indexes.png'), fullPage: true });
    await page.getByRole('button', { name: 'סחוב עכשיו', exact: true }).click();
    const status = page.getByRole('region', { name: 'מצב הקטלוג' });
    await expect(status.getByTestId('work-phase')).toHaveText('ממתין בתור #1');
    state.phase = 'ingesting'; state.collected = 1;
    await status.getByRole('button', { name: 'רענן מצב' }).click();
    await expect(status.getByTestId('work-phase')).toHaveText('טוען לחיפוש');
    await expect(status.getByTestId('collected-count')).toHaveText('1');
    await expect(status.getByTestId('searchable-count')).toHaveText('0');
    state.phase = 'completed'; state.searchable = 1;
    await status.getByRole('button', { name: 'רענן מצב' }).click();
    await expect(status.getByTestId('searchable-count')).toHaveText('1');
    await checkLayout(page);
    await page.screenshot({ path: testInfo.outputPath('crawl-ready.png'), fullPage: true });
    await page.locator('.sidebar').getByRole('button', { name: 'חיפוש', exact: false }).click();
    await page.getByPlaceholder('חפש מוצרים, רופאים, חלפים...').fill('SAFE-100');
    await page.getByPlaceholder('חפש מוצרים, רופאים, חלפים...').press('Enter');
    await expect(page.locator('.product-name', { hasText: product.product_name })).toBeVisible();
    await page.getByRole('button', { name: 'תיקון פירוש החיפוש' }).click();
    await page.getByLabel('השאילתה לתיקון').fill('מנעול לחשמלאי');
    await page.getByLabel('מונחים מתוקנים, מופרדים בפסיקים').fill('מנעול, מבודד');
    await page.getByRole('button', { name: 'שמור תיקון', exact: true }).click();
    await expect(page.getByTestId('learning-status')).toContainText('תיקונים: 1');
    expect(state.terms).toEqual(['מנעול', 'מבודד']);
    await page.getByPlaceholder('חפש מוצרים, רופאים, חלפים...').fill('missing product');
    await page.getByPlaceholder('חפש מוצרים, רופאים, חלפים...').press('Enter');
    await expect(page.locator('.product-name', { hasText: product.product_name })).toHaveCount(0);
    state.searchFail = true;
    await page.getByPlaceholder('חפש מוצרים, רופאים, חלפים...').press('Enter');
    await expect(page.getByRole('alert')).toContainText('שירות החיפוש אינו זמין');
    await checkLayout(page);
    await page.screenshot({ path: testInfo.outputPath('search.png'), fullPage: true });
    expect(unexpected).toEqual([]);
    expect(pageErrors).toEqual([]);
});

test('failure preserves active catalog, retry and queue cancellation, unavailable status', async ({ page }, testInfo) => {
    const { state, unexpected, pageErrors } = await fixture(page);
    state.phase = 'interrupted'; state.collected = 2; state.searchable = 1; state.error = 'הטעינה לחיפוש נכשלה; הקטלוג הקודם נשמר';
    await login(page);
    await page.getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    const status = page.getByRole('region', { name: 'מצב הקטלוג' });
    await expect(status.getByRole('alert')).toContainText('הקטלוג הקודם נשמר');
    await expect(status.getByTestId('searchable-count')).toHaveText('1');
    await status.getByRole('button', { name: 'נסה שוב' }).click();
    await expect(status.getByTestId('work-phase')).toHaveText('ממתין בתור #1');
    await status.getByRole('button', { name: 'בטל ריצה' }).click();
    await expect(status.getByTestId('work-phase')).toHaveText('בוטל');
    state.unavailable = true;
    await status.getByRole('button', { name: 'רענן מצב' }).click();
    await expect(status.getByRole('alert')).toContainText('שירות המצב אינו זמין');
    await checkLayout(page);
    await page.screenshot({ path: testInfo.outputPath('crawl-error.png'), fullPage: true });
    expect(unexpected).toEqual([]);
    expect(pageErrors).toEqual([]);
});
