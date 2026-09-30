import { test, expect } from '@playwright/test';

test('backup history, verified download and cloud scheduling', async ({ page }, testInfo) => {
    let config = { enabled: false, remote: 'fixture-cloud', folder: 'backups', interval_hours: 24, mode: 'data' };
    let state = 'never';
    let hasBackup = false;
    let verified = false;
    const errors: string[] = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.origin !== 'http://127.0.0.1:4317') return route.abort();
        if (!url.pathname.startsWith('/v1/')) return route.continue();
        const request = route.request();
        const reply = (json: unknown) => route.fulfill({ json });
        if (url.pathname.endsWith('/session/bootstrap')) return reply({ global: { super_admin_key: 'fixture-operator' } });
        if (request.headers()['x-super-admin-key'] !== 'fixture-operator') return route.fulfill({ status: 401, json: { detail: 'fixture unauthorized' } });
        if (url.pathname === '/v1/admin/companies') return reply({ items: [], role: 'super_admin' });
        if (url.pathname.endsWith('/cloud/test')) return reply({ ok: true });
        if (url.pathname.endsWith('/cloud/run')) { state = 'success'; return reply({ ok: true }); }
        if (url.pathname.endsWith('/cloud')) {
            if (request.method() === 'PUT') { config = request.postDataJSON(); return reply(config); }
            return reply({ config, remotes: ['fixture-cloud'], status: { state, last_success_at: state === 'success' ? 1788900000 : null }, next_run_at: config.enabled ? 1789000000 : null });
        }
        if (url.pathname.endsWith('/verify')) { verified = true; return reply({ ok: true }); }
        if (url.pathname.endsWith('/download')) return route.fulfill({ contentType: 'application/zip', body: Buffer.from('fixture ZIP download') });
        if (url.pathname === '/v1/admin/backups') {
            if (request.method() === 'POST') hasBackup = true;
            const item = { backup_id: '20260909T120000Z-aaaaaaaaaaaa', created_at: 1788900000, scope: 'all', mode: 'configuration', company_ids: ['alpha', 'beta'], size_bytes: 1024, file_count: 8, database_included: false, verified_at: 1788900000 };
            return reply(request.method() === 'POST' ? item : { items: hasBackup ? [item] : [] });
        }
        return route.fulfill({ status: 404, json: { detail: 'Unexpected fixture request' } });
    });
    await page.goto('/#/hub/backups');
    await expect(page.getByRole('heading', { name: 'גיבויים', level: 1 })).toBeVisible();
    await expect(page.locator('.page-kicker')).toHaveText('כל החברות');
    await expect(page.getByText('אין עדיין גיבויים שמורים')).toBeVisible();
    await page.getByRole('button', { name: 'צור גיבוי', exact: true }).click();
    await expect(page.getByText('alpha, beta', { exact: false })).toBeVisible();
    await page.getByRole('button', { name: 'בדוק תקינות', exact: true }).click();
    await expect(page.getByRole('status').filter({ hasText: 'כל הקבצים בגיבוי תקינים' })).toBeVisible();
    expect(verified).toBeTruthy();
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'הורד ZIP' }).click();
    expect((await download).suggestedFilename()).toContain('holycow-');
    await page.getByLabel('הפעל גיבוי אוטומטי').check();
    await page.getByRole('combobox', { name: 'תדירות', exact: true }).selectOption('6');
    await page.getByRole('button', { name: 'שמור תזמון' }).click();
    await expect(page.getByText('הגדרות הענן נשמרו', { exact: true })).toBeVisible();
    expect(config.enabled).toBeTruthy();
    expect(config.interval_hours).toBe(6);
    await page.getByRole('button', { name: 'גבה לענן עכשיו' }).click();
    await expect(page.getByText('מצב: הועלה ואומת')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    await page.screenshot({ path: testInfo.outputPath('backups.png'), fullPage: true });
    expect(errors).toEqual([]);
});
