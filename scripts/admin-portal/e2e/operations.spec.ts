import { test, expect, type Page } from '@playwright/test';
import type { CompanyIndex } from '../src/types';

async function companyFixture(page: Page, role = 'admin') {
    const company = { company_id: 'alpha', name: 'חברת בדיקה עצמאית', active: true, domain_type: 'general', vendors: [] };
    const session = { user: { user_id: 'u1', company_id: 'alpha', email: 'admin@fixture.invalid', full_name: 'מנהל בדיקה', role, active: true }, csrf: 'fixture-csrf', expires_at: 1999999999 };
    const state = { signedIn: false, indexes: [] as CompanyIndex[], cases: [] as { id: string; query: string; expected: string }[], runs: [] as unknown[], restored: false, conflict: true };
    const unexpected: string[] = [], errors: string[] = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', async route => {
        const req = route.request(), url = new URL(req.url()), path = url.pathname;
        if (url.origin !== 'http://127.0.0.1:4317') return route.abort();
        if (!/^\/(v1|api)(\/|$)/.test(path)) return route.continue();
        const reply = (json: unknown, status = 200) => route.fulfill({ status, json });
        if (path === '/v1/auth/company-login') { state.signedIn = true; expect(req.postDataJSON().company_id).toBe('alpha'); return reply(session); }
        if (path === '/v1/auth/session') return reply(state.signedIn ? session : { detail: 'Sign in' }, state.signedIn ? 200 : 401);
        if (path === '/v1/auth/logout') { state.signedIn = false; return reply({ ok: true }); }
        expect(req.headers()['x-super-admin-key']).toBeUndefined();
        expect(req.headers()['x-company-admin-key']).toBeUndefined();
        if (!state.signedIn) return reply({ detail: 'Sign in' }, 401);
        if (req.method() !== 'GET') expect(req.headers()['x-portal-csrf']).toBe('fixture-csrf');
        if (path === '/v1/admin/company/workspace') return reply({ company, role: 'company_admin' });
        if (path === '/v1/admin/companies') return reply({ items: [company], role: 'company_admin' });
        const metrics = { searches: 8, empty: 4, errors: 1, empty_rate: 50, p95_ms: 120, days: 7, empty_queries: [{ query: 'מנעול', count: 4, last_at: 1788900000 }] };
        if (path.endsWith('/operations')) return reply({ at: 1788900000, database_available: false, items: [{ company_id: 'alpha', name: company.name, status: 'attention', searchable_products: null, index_count: state.indexes.length, search: metrics, alerts: [{ message: 'לא הוגדרו אינדקסים', action: 'indexes' }] }] });
        if (path === '/api/vendors') return reply({ ok: true, vendors: state.indexes });
        if (path === '/api/vendors/save') { state.indexes = req.postDataJSON().vendors; return reply({ ok: true, vendors: state.indexes }); }
        if (path === '/api/v1/index-templates') return reply({ ok: true, templates: [] });
        if (path.endsWith('/automation')) return reply({ ok: true, phase: 'idle', searchable_products: 0, collected_products: 0, queue: {}, schedule: {}, indexes: { total: state.indexes.length, enabled: state.indexes.length, indexes: state.indexes }, recent_jobs: [] });
        if (path.endsWith('/learning')) return reply({ model_version: 'fixture-model', entries: 0, revision: 0, corrected_entries: 0 });
        if (path.endsWith('/search-quality/cases')) { state.cases.push({ id: 'case1', ...req.postDataJSON() }); return reply({ ok: true }); }
        if (path.endsWith('/search-quality/evaluate')) {
            const run = { id: 'run1', at: 1788900000, count: 1, hit_at_5: 100, top_1: 100, errors: 0, change: 100, cases: state.cases.map(c => ({ ...c, rank: 1, failed: false, results: [{ name: 'מנעול בטיחות', identifier: c.expected }] })) };
            state.runs = [run]; return reply({ run });
        }
        if (path.endsWith('/search-quality')) return reply({ metrics, cases: state.cases, runs: state.runs });
        const revision = { id: 'rev1', at: 1788900000, domain: 'indexes', actor: 'מנהל בדיקה', state: 'complete' };
        if (path.endsWith('/history')) return reply({ items: [revision] });
        if (path.endsWith('/history/rev1')) return reply({ ...revision, before: [{ start_urls: ['https://fixture.invalid/old'] }], after: [{ start_urls: ['https://fixture.invalid/new'] }], current: [{ start_urls: ['https://fixture.invalid/new'] }], current_hash: 'fixture-hash' });
        if (path.endsWith('/history/rev1/restore')) {
            if (state.conflict) return reply({ detail: 'ההגדרות השתנו בינתיים. פתחו את ההשוואה מחדש.' }, 409);
            expect(req.postDataJSON()).toEqual({ target: 'before', expected_hash: 'fixture-hash' });
            state.restored = true; return reply({ ok: true });
        }
        unexpected.push(`${req.method()} ${path}`); return reply({ detail: 'Unexpected fixture request' }, 501);
    });
    await page.goto('/#/login/alpha');
    await expect(page.getByLabel('מזהה החברה', { exact: true })).toHaveValue('alpha');
    await page.getByLabel('דוא״ל', { exact: true }).fill('admin@fixture.invalid');
    await page.getByLabel('סיסמה', { exact: true }).fill('Fixture-password-42!');
    await page.getByRole('button', { name: 'כניסה', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'מצב המערכת והחברות' })).toBeVisible();
    return { state, unexpected, errors };
}

test('dedicated tenant login, independent index administration, quality and safe restore', async ({ page }, testInfo) => {
    test.setTimeout(60_000); // Full multi-screen journey on Windows, including reload and conflict recovery.
    const { state, unexpected, errors } = await companyFixture(page);
    await expect(page.getByText('לא ניתן לאמת', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'פתח אינדקסים', exact: true }).click();
    await page.getByLabel('שם אינדקס לעריכה').fill('Own catalog');
    await page.getByLabel('Start URLs', { exact: true }).fill('https://fixture.invalid/catalog');
    await page.getByRole('button', { name: 'שמור', exact: true }).click();
    await expect(page.getByRole('cell', { name: 'Own catalog' })).toBeVisible();
    expect(state.indexes).toHaveLength(1);
    await page.reload();
    await expect(page.getByRole('button', { name: 'יציאה', exact: true })).toBeVisible();
    await page.locator('.sidebar').getByRole('button', { name: 'איכות החיפוש', exact: true }).click();
    await page.getByRole('button', { name: 'בדוק ושפר' }).click();
    await expect(page.getByLabel('מה הלקוח מחפש?')).toHaveValue('מנעול');
    await page.getByLabel('מק״ט המוצר שצריך להופיע').fill('SAFE-100');
    await page.getByRole('button', { name: 'שמור דוגמה' }).click();
    await page.getByRole('button', { name: 'הרץ בדיקת איכות' }).click();
    await expect(page.getByText('100% נמצאו בחמש הראשונות')).toBeVisible();
    await expect(page.getByText('שינוי מהבדיקה הקודמת: +100%')).toBeVisible();
    await page.locator('.sidebar').getByRole('button', { name: 'היסטוריית שינויים', exact: true }).click();
    await page.getByRole('button', { name: 'הצג והשווה' }).click();
    await page.getByRole('button', { name: 'הכן שחזור למצב שלפני השינוי' }).click();
    expect(state.restored).toBeFalsy();
    await page.getByRole('button', { name: 'אשר ובצע שחזור' }).click();
    await expect(page.getByRole('alert')).toContainText('ההגדרות השתנו');
    state.conflict = false;
    await page.getByRole('button', { name: 'הצג והשווה' }).click();
    await page.getByRole('button', { name: 'הכן שחזור למצב שלפני השינוי' }).click();
    await page.getByRole('button', { name: 'אשר ובצע שחזור' }).click();
    await expect(page.getByRole('status')).toContainText('ההגדרות שוחזרו');
    expect(state.restored).toBeTruthy();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    await page.screenshot({ path: testInfo.outputPath('tenant-history.png'), fullPage: true });
    await page.getByRole('button', { name: 'יציאה', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'כניסה למרחב החברה' })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('heading', { name: 'כניסה למרחב החברה' })).toBeVisible();
    expect(unexpected).toEqual([]); expect(errors).toEqual([]);
});

test('viewer gets company status and search without management controls', async ({ page }) => {
    const { unexpected, errors } = await companyFixture(page, 'viewer');
    await expect(page.getByRole('button', { name: 'פתח אינדקסים' })).toHaveCount(0);
    await expect(page.locator('.sidebar').getByRole('button', { name: 'איכות החיפוש' })).toHaveCount(0);
    await expect(page.locator('.sidebar').getByRole('button', { name: 'היסטוריית שינויים' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'פתח חיפוש בחברה' })).toBeVisible();
    expect(unexpected).toEqual([]); expect(errors).toEqual([]);
});
