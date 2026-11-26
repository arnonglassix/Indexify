import { test, expect, type Page, type Request } from '@playwright/test';

/*
 * A read-only walk through the portal that is actually running: open it (it signs in
 * through the local sign-in service by itself), open the hub and companies, click every
 * entry of the menu and look for what a person would notice -- a screen that does not
 * load, an error banner, a failed request, English in the Hebrew interface, a page that
 * scrolls sideways on a phone, two menu entries that look alike.
 *
 * It never clicks anything but the menu: no crawl, publish, Glassix or AI call. Every
 * request that is not a GET is reported, so the walk itself is proven read-only.
 */

const COMPANIES = (process.env.INDEXIFY_LIVE_COMPANIES || 'ronlight,gamida').split(',').map(id => id.trim()).filter(Boolean);
const LOADING = /טוען מסך|Loading screen|מחדש גישה|Restoring access|פותח את מרחב החברה/;

// English that belongs in a Hebrew screen: product, protocol and vendor names, header
// names, model ids and addresses. Anything else written in Latin letters is copy that
// was never translated.
const ENGLISH_OK = /^(Indexify|Glassix|MCP|PGVector|API|Gemini|Zendesk|JIMMY|CSV|TSV|PDF|URL|AI|QA|SKU|ID|Claude|OpenAI|Google|Garmin|CRM|Excel|PowerPoint|Word|JSON|HTML|Markdown|LibreOffice|rclone|Playwright|Google Gemini|Anthropic Claude|OpenAI GPT|x-[a-z-]+|gemini-[\w.-]+|https?:\/\/\S+)$/i;

// Requests that read although they are POSTs: the Glassix screen signs in and lists the
// workspace's categories when it opens (glassix_kb.test_connection: "Nothing is written to Glassix").
const READS_BY_POST = /^\/v1\/admin\/companies\/[^/]+\/glassix-kb\/test$/;

// What the portal says when it is the portal that failed: a bare HTTP status, a JavaScript
// error leaking through, or a request that never left.
const BROKEN_ALERT = /HTTP \d{3}|Failed to fetch|NetworkError|undefined|\[object|Unexpected|TypeError|Traceback|Internal Server Error|Not Found|Unauthorized/i;

type Finding = string;

function watch(page: Page) {
    const findings: Finding[] = [];
    const writes: string[] = [];
    let screen = 'start';
    const startedOn = new WeakMap<Request, string>();
    const startedUrl = new WeakMap<Request, string>();
    page.on('pageerror', error => findings.push(`[${screen}] uncaught error: ${error.message}`));
    page.on('console', message => {
        if (message.type() !== 'error') return;
        const text = message.text();
        if (text.startsWith('Failed to load resource')) return; // reported with its URL below
        findings.push(`[${screen}] console error: ${text.slice(0, 200)}`);
    });
    page.on('response', response => {
        const status = response.status();
        const url = new URL(response.url());
        if (status < 400) return;
        // The first sign-in attempt on a fresh browser is meant to be refused; the local
        // service then supplies the session.
        if (url.pathname === '/v1/admin/session/bootstrap' && status === 401) return;
        findings.push(`[${screen}] HTTP ${status} ${response.request().method()} ${url.pathname}`);
    });
    page.on('requestfailed', (request: Request) => {
        const url = new URL(request.url());
        // The polling hook aborts its read when its screen unmounts. Ignore only
        // that exact endpoint/error after navigation; same-screen failures remain.
        if (request.method() === 'GET' && url.pathname === '/v1/admin/operations'
            && request.failure()?.errorText === 'net::ERR_ABORTED' && startedOn.has(request)
            && (startedOn.get(request) !== screen || startedUrl.get(request) !== page.url())) return;
        findings.push(`[${screen}] request failed ${request.method()} ${url.origin}${url.pathname}: ${request.failure()?.errorText}`);
    });
    page.on('request', request => {
        startedOn.set(request, screen);
        startedUrl.set(request, page.url());
        const url = new URL(request.url());
        if (request.method() !== 'GET' && request.method() !== 'OPTIONS' && url.port !== '18777' && !READS_BY_POST.test(url.pathname)) writes.push(`${request.method()} ${url.pathname}`);
    });
    return { findings, writes, at: (name: string) => { screen = name; } };
}

async function settle(page: Page) {
    // Native bootstrap (15s), host helper (50s) and companies (15s) are bounded
    // individually. Allow their documented cold-start budgets together.
    await expect(page.locator('.tab-content')).not.toContainText(LOADING, { timeout: 90_000 });
    await page.waitForLoadState('networkidle', { timeout: 8_000 }).catch(() => undefined);
    await page.waitForTimeout(400);
}

async function menu(page: Page) {
    return page.locator('aside.sidebar .menu-btn:not(.back-btn)');
}

async function inspect(page: Page, mobile: boolean, dataNames: string[]) {
    return page.evaluate(({ mobile, dataNames }) => {
        const root = document.querySelector('.tab-content') as HTMLElement | null;
        const text = (root?.innerText || '').trim();
        const visible = (el: Element) => { const r = (el as HTMLElement).getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        // Data (vendor chips, ids, table cells, values kept left-to-right) is not copy.
        const isData = (el: Element) => !!el.closest('.chip, code, td, option, input, textarea, [dir=ltr], bdi');
        const labels = Array.from(root?.querySelectorAll('h1, h2, h3, button, label, th, .label, .section-title, .meta, p') || [])
            .filter(el => visible(el) && !isData(el)).map(el => (el as HTMLElement).innerText.trim()).filter(Boolean)
            .filter(value => !dataNames.includes(value));
        // Whole strings written in Latin letters only, with at least two words or 8 letters.
        const english = labels.filter(value => /^[A-Za-z][A-Za-z0-9 ,.'&()/:+-]{7,}$/.test(value) && /[A-Za-z]{3}/.test(value));
        return {
            length: text.length,
            headings: Array.from(root?.querySelectorAll('h1') || []).filter(visible).map(el => (el as HTMLElement).innerText.trim()),
            kicker: (root?.querySelector('.page-kicker') as HTMLElement | null)?.innerText.trim() || '',
            alerts: Array.from(root?.querySelectorAll('[role=alert]') || []).filter(visible).map(el => (el as HTMLElement).innerText.trim().slice(0, 160)),
            english: Array.from(new Set(english)).slice(0, 12),
            overflow: mobile ? document.documentElement.scrollWidth - window.innerWidth : 0,
        };
    }, { mobile, dataNames });
}

test('the portal opens signed in and every menu screen of the hub and of each company works', async ({ page }, info) => {
    const mobile = info.project.name.startsWith('mobile');
    const { findings, writes, at } = watch(page);
    const report: string[] = [];
    const seenTitles = new Map<string, string>();
    const hubTitles = new Set<string>();
    let dataNames: string[] = [];

    const walk = async (scope: string) => {
        const entries = await menu(page);
        const count = await entries.count();
        expect(count, `${scope}: menu entries`).toBeGreaterThan(0);
        // Labels and icons of one menu are unique: two entries that look alike are a duplicate.
        const labels = await entries.evaluateAll(nodes => nodes.map(node => (node as HTMLElement).innerText.trim()));
        const icons = await entries.evaluateAll(nodes => nodes.map(node => node.querySelector('svg')?.innerHTML || 'none'));
        const duplicatedLabels = labels.filter((label, index) => labels.indexOf(label) !== index);
        const duplicatedIcons = labels.filter((_, index) => icons.indexOf(icons[index]) !== index);
        if (duplicatedLabels.length) findings.push(`[${scope}] menu labels repeat: ${duplicatedLabels.join(', ')}`);
        if (duplicatedIcons.length) findings.push(`[${scope}] menu icons repeat for: ${duplicatedIcons.join(', ')}`);
        for (let index = 0; index < count; index++) {
            const label = labels[index];
            const screen = `${scope} / ${label}`;
            at(screen);
            await (await menu(page)).nth(index).click();
            await settle(page);
            const seen = await inspect(page, mobile, dataNames);
            report.push(`${screen.padEnd(48)} h1=${seen.headings.length} text=${seen.length}${seen.headings[0] ? ` "${seen.headings[0]}"` : ''}`);
            if (seen.length < 20) findings.push(`[${screen}] the screen is empty`);
            // An alert is data when it says what happened to a company (an interrupted crawl); it
            // is a defect when it is a failure of the portal itself.
            seen.alerts.forEach(alert => {
                if (BROKEN_ALERT.test(alert)) findings.push(`[${screen}] alert on screen: ${alert}`);
                else report.push(`    note: ${alert}`);
            });
            seen.english.filter(value => !ENGLISH_OK.test(value)).forEach(value => findings.push(`[${screen}] English text: "${value}"`));
            if (seen.overflow > 1) findings.push(`[${screen}] scrolls sideways by ${seen.overflow}px`);
            // One title per screen, and a company screen does not carry a title of the hub.
            if (seen.headings.length !== 1) findings.push(`[${screen}] ${seen.headings.length} main headings (want 1)`);
            // A screen is told apart by its title and the line above it (the company, or "all companies").
            const first = seen.headings[0] ? `${seen.kicker} | ${seen.headings[0]}` : '';
            if (scope === 'hub' && first) hubTitles.add(first);
            if (scope !== 'hub' && first && hubTitles.has(first)) findings.push(`[${screen}] carries the hub's title "${first}"`);
            if (first) {
                const before = seenTitles.get(`${scope.split(' ')[0]}|${first}`);
                if (before && before !== label) findings.push(`[${screen}] the heading "${first}" is also the heading of "${before}"`);
                seenTitles.set(`${scope.split(' ')[0]}|${first}`, label);
            }
        }
    };

    at('open');
    await page.goto('/portal/#/hub');
    await settle(page);
    await expect(page.locator('aside.sidebar')).toBeVisible();
    // Signed in by itself: the companies are on the page, not a request for keys.
    for (const id of COMPANIES) await expect(page.locator('.tab-content')).toContainText(id, { timeout: 30_000 });
    at('hub');
    dataNames = await page.locator('.tab-content h2, .tab-content h3, .tab-content code').allInnerTexts();
    await walk('hub');

    for (const id of COMPANIES) {
        at(`open ${id}`);
        await page.goto('/portal/#/hub');
        await settle(page);
        await page.goto(`/portal/#/company/${id}/status`);
        await settle(page);
        await expect(page.locator('.sidebar-company-badge')).toContainText(id, { timeout: 30_000 });
        await walk(`company ${id}`);
    }

    console.log(`\n${info.project.name}\n${report.join('\n')}\nwrite requests: ${writes.length ? writes.join(', ') : 'none'}`);
    expect.soft(writes, 'the walk must only read').toEqual([]);
    expect.soft(findings.join('\n'), 'what a person would notice').toBe('');
});
