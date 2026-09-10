import { defineConfig } from '@playwright/test';

export default defineConfig({
    testDir: './e2e',
    fullyParallel: true,
    // Every worker shares one preview server, so parallelism does not shorten the
    // run -- it only makes on-demand screen chunks arrive late enough to trip the
    // visibility timeouts, failing a different test on each run. Serial is the same
    // wall-clock and deterministic.
    workers: 1,
    forbidOnly: !!process.env.CI,
    retries: process.env.CI ? 1 : 0,
    reporter: [['list'], ['html', { open: 'never' }]],
    use: {
        baseURL: 'http://127.0.0.1:4317',
        channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
        trace: 'retain-on-failure',
        screenshot: 'only-on-failure',
        serviceWorkers: 'block',
    },
    projects: [
        { name: 'desktop-rtl', use: { viewport: { width: 1440, height: 1000 } } },
        { name: 'mobile-rtl', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
    ],
    webServer: {
        command: 'npm run preview -- --host 127.0.0.1 --port 4317 --strictPort --configLoader runner',
        url: 'http://127.0.0.1:4317',
        reuseExistingServer: false,
        timeout: 60000,
    },
});
