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
        if (url.pathname.endsWith('/operations')) {
            return reply({ at: 1788900000, database_available: true, items: [{ company_id: companyId, name: company.name,
                status: state.indexes.length ? 'healthy' : 'attention', searchable_products: state.searchable, index_count: state.indexes.length,
                alerts: state.indexes.length ? [] : [{ message: 'לא הוגדרו אינדקסים', action: 'indexes' }] }] });
        }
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
        if (url.pathname === `/v1/media/companies/${companyId}`) return reply({ items: [], presentations: [], sources: [], config: { verified: false }, usage: { images: 0, seconds: 0 } });
        if (url.pathname === '/api/vendors/save') { state.indexes = request.postDataJSON().vendors; return reply({ ok: true, vendors: state.indexes }); }
        if (url.pathname === '/api/v1/index-templates') return reply({ ok: true, templates: [] });
        if (url.pathname === '/api/run/state') return reply({ running: state.phase === 'crawling' });
        if (url.pathname === '/api/run/logs') return reply({ ok: true, text: '' });
        if (url.pathname === '/api/products/live') return reply({ ok: true, products: state.collected ? [{ vendor: 'Fixture', data: product }] : [], total_products: state.collected });
        // The live crawl screen lists what was captured as products and as pages (no pages here).
        if (url.pathname === '/api/pages/live') return reply({ ok: true, pages: [], total_pages: 0, selected_vendors: [] });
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
    const panel = page.getByRole('region', { name: 'כניסה ל-Indexify' });
    await expect(panel).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);   // nothing pops up by itself
    await panel.getByLabel('מזהה חברה', { exact: true }).fill(companyId);
    await panel.getByLabel('מפתח מנהל חברה', { exact: true }).fill('wrong-key');
    await panel.getByRole('button', { name: 'כניסה לחברה' }).click();
    await expect(panel.getByRole('alert')).toContainText('מפתח חברה לא תקין');
    await panel.getByLabel('מפתח מנהל חברה', { exact: true }).fill('fixture-admin');
    await panel.getByRole('button', { name: 'כניסה לחברה' }).click();
    await expect(panel).toBeHidden();
    await expect(page).toHaveURL(/company\/portal_fixture\/status/);
}

async function checkLayout(page: Page) {
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('html')).toHaveAttribute('lang', 'he');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    const main = await page.locator('main').boundingBox();
    expect(main?.width).toBeGreaterThan(300);
}

test('live crawl starts with no indexes or knowledge sources selected', async ({ page }) => {
    test.setTimeout(90_000);
    const { state, pageErrors } = await fixture(page);
    state.indexes = [
        { name: 'Fixture products', kind: 'catalog', start_urls: ['https://fixture.invalid/products/'], enabled: true } as CompanyIndex,
        { name: 'Fixture knowledge', kind: 'content', start_urls: ['https://fixture.invalid/help/'], enabled: true } as CompanyIndex,
    ];
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    const choices = page.locator('.crawler-vendors-list input[type="checkbox"]');
    await expect(choices).toHaveCount(2);
    await expect(choices.nth(0)).not.toBeChecked();
    await expect(choices.nth(1)).not.toBeChecked();
    await expect(page.getByText('נבחרו 0 מתוך 2')).toBeVisible();
    const start = page.getByRole('button', { name: 'הפעל זחלן' });
    await expect(start).toBeDisabled();

    await choices.nth(0).check();
    await expect(start).toBeEnabled();
    await page.locator('.page-header').getByRole('button', { name: 'רענן' }).click();
    await expect(choices.nth(0)).toBeChecked();
    await expect(choices.nth(1)).not.toBeChecked();
    await expect(page.getByRole('button', { name: 'נקה', exact: true })).toBeEnabled({ timeout: 45_000 });
    await page.getByRole('button', { name: 'נקה', exact: true }).click();
    await expect(start).toBeDisabled();
    await page.getByRole('button', { name: 'בחר הכל' }).click();
    await expect(choices.nth(0)).toBeChecked();
    await expect(choices.nth(1)).toBeChecked();
    expect(pageErrors).toEqual([]);
});

test('company login -> index -> queued crawl -> publication -> exact SKU search', async ({ page }, testInfo) => {
    test.setTimeout(60_000);
    const { state, unexpected, pageErrors } = await fixture(page);
    await login(page);
    await page.getByRole('button', { name: 'פתח אינדקסים', exact: true }).click();
    await expect(page.getByText('אין אינדקסים עדיין', { exact: true })).toBeVisible();
    await page.getByLabel('שם אינדקס לעריכה').fill('Fixture');
    await page.getByLabel('כתובות התחלה', { exact: true }).fill('https://fixture.invalid/catalog');
    await page.getByLabel('אתרים מותרים', { exact: true }).fill('fixture.invalid');
    await page.getByRole('button', { name: 'שמור', exact: true }).click();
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
    await page.locator('.sidebar').getByRole('button', { name: 'חיפוש', exact: true }).click();
    await page.getByPlaceholder('חפשו מוצר או שאלו שאלה...').fill('SAFE-100');
    await page.getByPlaceholder('חפשו מוצר או שאלו שאלה...').press('Enter');
    await expect(page.locator('.product-name', { hasText: product.product_name })).toBeVisible();
    await page.getByRole('button', { name: 'תיקון פירוש החיפוש' }).click();
    await page.getByLabel('השאילתה לתיקון').fill('מנעול לחשמלאי');
    await page.getByLabel('מונחים מתוקנים, מופרדים בפסיקים').fill('מנעול, מבודד');
    await page.getByRole('button', { name: 'שמור תיקון', exact: true }).click();
    await expect(page.getByTestId('learning-status')).toContainText('תיקונים: 1');
    expect(state.terms).toEqual(['מנעול', 'מבודד']);
    await page.getByPlaceholder('חפשו מוצר או שאלו שאלה...').fill('missing product');
    await page.getByPlaceholder('חפשו מוצר או שאלו שאלה...').press('Enter');
    await expect(page.locator('.product-name', { hasText: product.product_name })).toHaveCount(0);
    state.searchFail = true;
    await page.getByPlaceholder('חפשו מוצר או שאלו שאלה...').press('Enter');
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
    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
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

test('loads company screen code once a company is open, and pauses hidden-screen polling', async ({ page }) => {
    await fixture(page);
    const scripts: string[] = [];
    page.on('request', request => {
        if (request.resourceType() === 'script') scripts.push(request.url());
    });
    await page.goto('/');
    await expect(page.getByRole('region', { name: 'כניסה ל-Indexify' })).toBeVisible();
    // Nothing of a company's screens is fetched before a company is open.
    expect(scripts.some(url => /CompanyStatus-|CrawlerDashboard-|CompanySearch-/.test(url))).toBe(false);
    await login(page);
    await page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true }).click();
    await expect(page.getByTestId('work-phase')).toBeVisible();
    expect(scripts.some(url => url.includes('CrawlerDashboard-'))).toBe(true);
    // Once it is, the other company screens are fetched in the background, so a later
    // click in the menu shows its screen without a "loading screen" pause.
    await expect.poll(() => scripts.some(url => url.includes('CompanySearch-'))).toBe(true);
    await page.clock.install();
    let polls = 0;
    page.on('request', request => {
        if (new URL(request.url()).pathname.endsWith('/automation')) polls += 1;
    });
    await page.evaluate(() => {
        Object.defineProperty(document, 'hidden', { configurable: true, value: true });
        document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.clock.runFor(20_000);
    expect(polls).toBe(0);
    await page.evaluate(() => {
        Object.defineProperty(document, 'hidden', { configurable: true, value: false });
        document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect.poll(() => polls).toBe(1);
});

test('deep company link waits for recovered credentials before opening workspace', async ({ page }) => {
    await fixture(page);
    await page.route('**/v1/admin/session/bootstrap', route => route.fulfill({status: 403, json: {detail: 'Administrator credentials are required'}}));
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.route('http://127.0.0.1:18777/session', async route => {
        await pending;
        return route.fulfill({json: {global: {super_admin_key: 'deep-fixture-admin'}}});
    });
    await page.route('**/v1/admin/companies', route => route.fulfill({json: {items: [company]}}));
    const workspaceKeys: string[] = [];
    await page.route('**/v1/admin/company/workspace?**', route => {
        workspaceKeys.push(route.request().headers()['x-super-admin-key'] || '');
        return route.fulfill({json: {company, role: 'super_admin'}});
    });
    await page.goto(`/#/company/${companyId}/status`);
    await expect(page.getByText('מחדש גישה וטוען חברות…', {exact: true})).toBeVisible();
    expect(workspaceKeys).toEqual([]);
    release();
    await expect.poll(() => workspaceKeys.length).toBe(1);
    expect(workspaceKeys).toEqual(['deep-fixture-admin']);
    await expect(page.locator('.sidebar-company-badge')).toContainText(companyId);
});

test('fresh local browser restores authorized companies without entering keys', async ({ page }) => {
    let companyRequests = 0;
    await page.route('**/v1/admin/session/bootstrap', route => route.fulfill({ json: { ok: true, global: { super_admin_key: 'local-fixture-admin' } } }));
    await page.route('**/v1/admin/companies', route => {
        expect(route.request().headers()['x-super-admin-key']).toBe('local-fixture-admin');
        companyRequests += 1;
        return route.fulfill({ json: { items: [{ ...company, company_id: 'bug', name: 'BUG' }] } });
    });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible();
    await expect(page.getByRole('dialog')).toBeHidden();
    await page.reload();
    await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible();
    expect(companyRequests).toBeGreaterThanOrEqual(2);
});


test('stale local credentials recover and remain valid after reload', async ({ page }) => {
    await page.addInitScript(() => {
        if (!localStorage.getItem('holycow_keys_v2')) {
            localStorage.setItem('holycow_keys_v2', JSON.stringify({ version: 2, global: { apiKey: 'stale-api', superAdminKey: 'stale-admin' }, companyScoped: {} }));
        }
    });
    await page.route('**/v1/admin/session/bootstrap', route => route.fulfill({ json: { ok: true, global: { api_key: 'current-api', super_admin_key: 'current-admin' } } }));
    await page.route('**/v1/admin/companies', route => {
        if (route.request().headers()['x-super-admin-key'] !== 'current-admin') {
            return route.fulfill({ status: 401, json: { detail: 'Valid credentials are required' } });
        }
        return route.fulfill({ json: { items: [{ ...company, company_id: 'bug', name: 'BUG' }] } });
    });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible();
    await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('holycow_keys_v2')!).global.superAdminKey)).toBe('current-admin');
    await page.reload();
    await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible();
    await expect(page.getByRole('dialog')).toBeHidden();
});

for (const stale of [false, true]) {
    test(`Docker local session repairs ${stale ? 'stale administrator' : 'fresh browser'} credentials across reloads`, async ({ page }) => {
        if (stale) await page.addInitScript(() => {
            if (!localStorage.getItem('holycow_keys_v2')) localStorage.setItem('holycow_keys_v2', JSON.stringify({
                version: 2, global: { apiKey: 'old-api', superAdminKey: 'old-admin' }, companyScoped: {},
            }));
        });
        await page.route('**/v1/admin/session/bootstrap', route => route.fulfill({ status: 403, json: { detail: 'Administrator credentials are required' } }));
        let recoveries = 0;
        let releaseRecovery!: () => void;
        const pendingRecovery = new Promise<void>(resolve => { releaseRecovery = resolve; });
        await page.route('http://127.0.0.1:18777/session', async route => {
            expect(route.request().method()).toBe('POST');
            expect(route.request().headers()['x-holycow-local-session']).toBe('1');
            recoveries++;
            if (recoveries === 1) await pendingRecovery;
            return route.fulfill({ json: { global: { api_key: 'docker-api', super_admin_key: 'docker-admin' } } });
        });
        await page.route('**/v1/admin/companies', async route => {
            if (route.request().headers()['x-super-admin-key'] !== 'docker-admin') {
                // A slow failure from a previous load must not erase recovered companies.
                await new Promise(resolve => setTimeout(resolve, 300));
                return route.fulfill({ status: 403, json: { detail: 'Administrator credentials are required' } });
            }
            return route.fulfill({ json: { items: [{ ...company, company_id: 'bug', name: 'BUG' }] } });
        });
        await page.goto('/');
        await expect(page.getByText('מחדש גישה וטוען חברות…', { exact: true })).toBeVisible();
        await expect(page.getByRole('alert')).toHaveCount(0);
        await expect(page.getByRole('dialog')).toBeHidden();
        releaseRecovery();
        await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible();
        await page.reload();
        await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible();
        await expect(page.getByRole('dialog')).toBeHidden();
        expect(recoveries).toBeGreaterThanOrEqual(2);
    });
}

test('Docker recovery denied preserves ordinary sign-in', async ({ page }) => {
    await page.route('**/v1/admin/session/bootstrap', route => route.fulfill({ status: 403, json: { detail: 'Administrator credentials are required' } }));
    await page.route('http://127.0.0.1:18777/session', route => route.fulfill({ status: 403, json: { error: 'Forbidden origin' } }));
    await page.goto('/');
    // Refused, not merely absent: the ordinary sign-in panel stays, and says the automatic one was refused.
    const panel = page.getByRole('region', { name: 'כניסה ל-Indexify' });
    await expect(panel).toBeVisible();
    await expect(panel.getByRole('status')).toContainText('נדחתה');
    await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toHaveCount(0);
});

test('an absent local sign-in service is named, with a way to retry, and is retried by itself', async ({ page }) => {
    const helperCalls: number[] = [];
    await page.route('**/v1/admin/session/bootstrap', route => route.fulfill({ status: 403, json: { detail: 'Administrator credentials are required' } }));
    await page.route('http://127.0.0.1:18777/session', route => {
        helperCalls.push(helperCalls.length);
        // Nothing listens on the port: the first two attempts fail, the third finds the service.
        return helperCalls.length < 3
            ? route.abort('connectionrefused')
            : route.fulfill({ json: { ok: true, global: { super_admin_key: 'local-fixture-admin' } } });
    });
    await page.route('**/v1/admin/companies', route => route.fulfill({ json: { items: [{ ...company, company_id: 'bug', name: 'BUG' }] } }));
    await page.goto('/');
    const panel = page.getByRole('region', { name: 'כניסה ל-Indexify' });
    await expect(panel.getByRole('status')).toContainText('שירות הכניסה המקומית אינו פועל');
    await expect(panel.getByRole('button', { name: 'נסה שוב עכשיו' })).toBeVisible();
    // Signed in by itself once the service is there; the person entered nothing.
    await expect(page.getByRole('heading', { name: 'BUG', exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(panel).toBeHidden();
    expect(helperCalls.length).toBeGreaterThanOrEqual(3);
});

test('preloads navigation and limits live product rendering to one page', async ({ page }) => {
    const { pageErrors } = await fixture(page);
    await page.route('**/api/products/live*', route => route.fulfill({ json: {
        ok: true, total_products: 121,
        products: Array.from({ length: 121 }, (_, i) => ({ vendor: 'bambulab', data: { ...product, product_name: `Product ${i + 1}`, sku: `SKU-${i + 1}`, url: `https://fixture.invalid/products/${i + 1}` } })),
    } }));
    // The screen's code is fetched ahead of the click: once the company opens (all its
    // screens are preloaded) or, at the latest, when the menu button gets focus. Which
    // of the two comes first depends on timing, so every fetch is recorded from the start.
    const crawlChunks: boolean[] = [];
    page.on('response', response => {
        if (/CrawlerDashboard-.*\.js$/.test(response.url())) crawlChunks.push(response.ok());
    });
    await login(page);
    const metrics = page.locator('.kpi-train');
    await expect(metrics.locator(':scope > .card')).toHaveCount(8);
    expect(await metrics.evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy();
    await checkLayout(page);
    const crawl = page.locator('.sidebar').getByRole('button', { name: 'סחיבה חיה', exact: true });
    await crawl.focus();
    await expect.poll(() => crawlChunks).toContain(true);
    await crawl.click();
    const table = page.locator('.product-table');
    await expect(table.locator('tbody tr')).toHaveCount(50);
    // The live crawl screen can remove or edit a product, so its table ends with actions.
    await expect(table.locator('thead th').last()).toHaveText('פעולות');
    const badge = table.locator('.index-cell .chip').first();
    await expect(badge).toHaveText('bambulab');
    expect(await badge.evaluate(el => getComputedStyle(el).whiteSpace)).toBe('nowrap');
    expect(await page.locator('.tab-content').evaluate(el => getComputedStyle(el).animationName)).toBe('none');
    const pages = page.getByRole('navigation', { name: 'עמודי מוצרים' });
    await pages.getByRole('button', { name: 'הבא', exact: true }).click();
    await expect(table.locator('.num-cell').first()).toHaveText('51');
    await pages.getByRole('button', { name: 'הבא', exact: true }).click();
    await expect(table.locator('tbody tr')).toHaveCount(21);
    await expect(table.locator('.num-cell').last()).toHaveText('121');
    await expect(pages.getByRole('button', { name: 'הבא', exact: true })).toBeDisabled();
    await pages.getByRole('button', { name: 'הקודם', exact: true }).click();
    await expect(table.locator('.num-cell').first()).toHaveText('51');
    expect(pageErrors).toEqual([]);
});
