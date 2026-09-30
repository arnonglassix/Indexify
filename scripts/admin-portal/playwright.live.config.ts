import { defineConfig } from '@playwright/test';

// A walk through the running portal (not the mocked one): `npm run test:live`.
// It needs the server on 127.0.0.1:8777 and the local sign-in service, which the
// desktop launcher or scripts/install-local-signin.ps1 starts. It only reads.
export default defineConfig({
    testDir: './e2e-live',
    workers: 1,
    retries: 0,
    timeout: 300_000,
    reporter: [['list']],
    outputDir: process.env.PLAYWRIGHT_OUTPUT_DIR || 'test-results/live',
    use: {
        baseURL: 'http://127.0.0.1:8777',
        channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
        serviceWorkers: 'block',
        trace: 'off',
        screenshot: 'off',
    },
    projects: [
        { name: 'desktop-rtl', use: { viewport: { width: 1440, height: 1000 } } },
        { name: 'mobile-rtl', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
    ],
});
