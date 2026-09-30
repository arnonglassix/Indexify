import { test, expect, type Page } from '@playwright/test';
import type { CompanyIndex } from '../src/types';

async function companyFixture(page: Page, role = 'admin') {
    const company = { company_id: 'alpha', name: 'חברת בדיקה עצמאית', active: true, domain_type: 'general', vendors: [] };
    const session = { user: { user_id: 'u1', company_id: 'alpha', email: 'admin@fixture.invalid', full_name: 'מנהל בדיקה', role, active: true }, csrf: 'fixture-csrf', expires_at: 1999999999 };
    const state = { signedIn: false, indexes: [] as CompanyIndex[], cases: [] as { id: string; query: string; expected: string; answer?: string; origin?: string }[],
        runs: [] as unknown[], job: null as null | Record<string, unknown>, polls: 0, runRequests: [] as unknown[], restored: false, conflict: true, refusal: false };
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
        if (path.endsWith('/crawl-schedule')) return reply({ company_id: 'alpha', schedule_enabled: false, trigger_type: 'daily', time_of_day: '02:00', mode: 'crawl-sync', last_run_status: 'idle' });
        if (path === '/api/vendors') return reply({ ok: true, vendors: state.indexes });
        if (path === '/api/vendors/save') { state.indexes = req.postDataJSON().vendors; return reply({ ok: true, vendors: state.indexes }); }
        if (path === '/api/v1/index-templates') return reply({ ok: true, templates: [] });
        if (path.endsWith('/automation')) return reply({ ok: true, phase: 'idle', searchable_products: 0, collected_products: 0, queue: {}, schedule: {}, indexes: { total: state.indexes.length, enabled: state.indexes.length, indexes: state.indexes }, recent_jobs: [] });
        if (path.endsWith('/learning')) return reply({ model_version: 'fixture-model', entries: 0, revision: 0, corrected_entries: 0 });
        if (path.endsWith('/search-quality/cases')) { state.cases.push({ id: `case${state.cases.length + 1}`, ...req.postDataJSON() }); return reply({ ok: true }); }
        if (path.endsWith('/search-quality/cases/import')) {
            expect(req.postDataJSON().text).toContain('ארון חשמל');
            state.cases.push({ id: `case${state.cases.length + 1}`, query: 'מנעול לארון חשמל', expected: 'LOCK-300', origin: 'imported' });
            return reply({ ok: true, added: 1, skipped: 0, rows: 1 });
        }
        if (path.endsWith('/search-quality/preview') && state.refusal) {
            // The shared error shape of backend/core/errors.py: an English sentence and a code.
            const detail = 'Your role does not permit this action';
            return reply({ detail, error: { code: 'role_not_allowed', message: detail, status: 403 } }, 403);
        }
        if (path.endsWith('/search-quality/preview')) return reply({ ok: true, query: req.postDataJSON().query, answer: null, results: [
            { rank: 1, name: 'מנעול בטיחות', doc_type: 'product', url: 'https://fixture.invalid/p/safe-100', identifier: 'SAFE-100', snippet: 'מנעול פליז לתלייה', expected: 'SAFE-100' }] });
        if (path.endsWith('/search-quality/suggest')) return reply({ ok: true, source: 'ai', suggestions: [
            { query: 'איזה מנעול מתאים לארגז כלים?', expected: 'LOCK-200', answer: 'פליז', title: 'מנעול תעשייתי LOCK-200', doc_type: 'product', origin: 'suggested' }] });
        if (path.endsWith('/search-quality/runs') && req.method() === 'POST') {
            state.runRequests.push(req.postDataJSON());
            state.job = { id: 'job1', state: 'running', with_ai: req.postDataJSON().with_ai, done: 0, total: state.cases.length, started_at: 1788900000 };
            return reply({ ok: true, job: state.job });
        }
        if (path.endsWith('/search-quality/runs/current')) {
            state.polls += 1;
            if (state.polls === 1) state.job = { ...state.job, done: 1 };
            else {
                const missed = (c: { id: string }) => c.id === 'case2';
                state.runs = [{ id: 'run1', at: 1788900000, count: state.cases.length, hit_at_5: 100, top_1: 100, mrr: 1, errors: 0, comparable: false, change: 100,
                    score: 100, passed: state.cases.length, with_ai: true, trigger: 'manual', answer_source: 100, answer_score: null, clarified: 0, ai_unavailable: 0,
                    cases: state.cases.map(c => ({ ...c, rank: missed(c) ? null : 1, failed: false, score: missed(c) ? 0 : 100, passed: !missed(c), latency_ms: 5,
                        ai_answer: { status: 'answered', reply: `מנעול בטיחות · מק״ט: ${c.expected}`, source_ok: true, facts_total: 0 },
                        results: [{ name: 'מנעול בטיחות', identifier: c.expected }] })) }];
                state.job = { ...state.job, state: 'done', done: state.cases.length, run_id: 'run1', score: 100 };
            }
            return reply({ ok: true, job: state.job });
        }
        if (path.endsWith('/search-quality')) return reply({ metrics, cases: state.cases, runs: state.runs, job: state.job, limit: 200, pass_score: 70,
            ai: { available: true, allowed: true, default_prompt: 'אתה סוכן מידע ושירות.' } });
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
    await expect(page.getByRole('heading', { name: 'מצב החברה', level: 1 })).toBeVisible();
    return { state, unexpected, errors };
}

test('dedicated tenant login, independent index administration, quality and safe restore', async ({ page }, testInfo) => {
    test.setTimeout(120_000); // Full multi-screen journey on Windows: reload, quality checks and conflict recovery.
    const { state, unexpected, errors } = await companyFixture(page);
    await expect(page.getByText('לא ניתן לאמת', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'פתח אינדקסים', exact: true }).click();
    await page.getByLabel('שם אינדקס לעריכה').fill('Own catalog');
    await page.getByLabel('כתובות התחלה', { exact: true }).fill('https://fixture.invalid/catalog');
    await page.getByRole('button', { name: 'שמור', exact: true }).click();
    await expect(page.getByRole('cell', { name: 'Own catalog', exact: true })).toBeVisible();
    expect(state.indexes).toHaveLength(1);
    await page.reload();
    await expect(page.getByRole('button', { name: 'יציאה', exact: true })).toBeVisible();
    await page.locator('.sidebar').getByRole('button', { name: 'איכות החיפוש', exact: true }).click();
    // A refusal is said in Hebrew, from its code, whatever sentence the server used.
    state.refusal = true;
    await page.getByRole('button', { name: 'בדוק ושפר' }).click();
    await expect(page.getByRole('alert')).toContainText('התפקיד שלכם אינו מאפשר את הפעולה');
    await expect(page.getByRole('alert')).not.toContainText('Your role');
    state.refusal = false;
    // An empty search opens as a trial question; the right result is kept with one click.
    await page.getByRole('button', { name: 'בדוק ושפר' }).click();
    await expect(page.getByLabel('מה הלקוח שואל?')).toHaveValue('מנעול');
    await page.getByRole('button', { name: 'זו התשובה הנכונה' }).click();
    await expect(page.getByText('השאלה נשמרה כבדיקה')).toBeVisible();
    expect(state.cases[0]).toMatchObject({ query: 'מנעול', expected: 'SAFE-100', origin: 'empty' });
    // Suggested questions are reviewed before they are added.
    await page.getByRole('button', { name: 'הצע שאלות' }).click();
    await expect(page.getByLabel('שאלת הבדיקה')).toHaveValue('איזה מנעול מתאים לארגז כלים?');
    await page.getByRole('button', { name: 'הוסף 1 שנבחרו' }).click();
    await expect(page.getByText('1 שאלות נוספו לבדיקות')).toBeVisible();
    expect(state.cases[1]).toMatchObject({ expected: 'LOCK-200', answer: 'פליז', origin: 'suggested' });
    await page.getByLabel('ייבוא מקובץ').setInputFiles({ name: 'questions.csv', mimeType: 'text/csv', buffer: Buffer.from('שאלה,תשובה צפויה\nמנעול לארון חשמל,LOCK-300\n') });
    await expect(page.getByText('יובאו 1 שאלות')).toBeVisible();
    // A check with AI answers runs in the background and reports its progress.
    await page.getByRole('button', { name: 'הרץ עם תשובות AI' }).click();
    await expect(page.getByText(/בודק 1 מתוך 3 שאלות/)).toBeVisible({ timeout: 10_000 });
    expect(state.runRequests[0]).toMatchObject({ with_ai: true, agent_prompt: 'אתה סוכן מידע ושירות.' });
    await expect(page.getByText('ציון כולל')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('100% נמצאו בחמש הראשונות')).toBeVisible();
    await expect(page.getByText('100% תשובות AI מהמקור הנכון')).toBeVisible();
    await expect(page.getByText('שינוי מהבדיקה הקודמת: +100%')).toBeVisible();
    await page.getByLabel('רק שאלות שנכשלו').check();
    await expect(page.getByTestId('quality-results').locator('.qa-question')).toHaveText(['איזה מנעול מתאים לארגז כלים?']);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    await page.screenshot({ path: testInfo.outputPath('quality-checks.png'), fullPage: true });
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
    await expect(page.locator('.sidebar').getByRole('button', { name: 'חיפוש', exact: true })).toBeVisible();
    expect(unexpected).toEqual([]); expect(errors).toEqual([]);
});
