const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { runtimeStatus } = require('../scripts/admin-portal/scripts/portal-runtime-ready.cjs');

test('launcher detects missing, incomplete, stale and current published portals', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'indexify-portal-ready-'));
    const app = path.join(root, 'scripts/admin-portal');
    const runtime = path.join(root, 'published');
    const index = path.join(runtime, 'index.html');
    const source = path.join(app, 'src/App.tsx');
    const asset = path.join(runtime, 'assets/app.js');
    const environment = { PORTAL_DIST_HOST: runtime };
    try {
        fs.mkdirSync(path.dirname(source), { recursive: true });
        fs.mkdirSync(path.dirname(asset), { recursive: true });
        fs.writeFileSync(source, 'export default 1');
        assert.equal(runtimeStatus(root, environment).ready, false);
        fs.writeFileSync(index, '<script src="./assets/app.js"></script>');
        assert.equal(runtimeStatus(root, environment).reason, 'Portal entry assets are missing.');
        fs.writeFileSync(asset, 'ok');
        const now = Date.now();
        fs.utimesSync(source, (now - 5000) / 1000, (now - 5000) / 1000);
        fs.utimesSync(index, now / 1000, now / 1000);
        assert.equal(runtimeStatus(root, environment).ready, true);
        fs.utimesSync(source, (now + 5000) / 1000, (now + 5000) / 1000);
        assert.equal(runtimeStatus(root, environment).reason, 'Portal source is newer than the published entry point.');
    } finally {
        fs.rmSync(root, { recursive: true, force: true });
    }
});
