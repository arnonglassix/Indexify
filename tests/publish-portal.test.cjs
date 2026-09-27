const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { publish, configuredTarget } = require('../scripts/admin-portal/scripts/publish-local.cjs');

test('a published build survives checkout entry-point renaming and keeps old assets', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'indexify-portal-'));
    const source = path.join(root, 'build'), target = path.join(root, 'runtime');
    fs.mkdirSync(path.join(source, 'assets'), { recursive: true });
    fs.writeFileSync(path.join(source, 'assets/app-a.js'), 'first');
    const first = '<script src="./assets/app-a.js"></script>';
    fs.writeFileSync(path.join(source, 'index.html'), first);
    publish(source, target);
    fs.renameSync(path.join(source, 'index.html'), path.join(source, 'index [conflicted 1].html'));
    assert.equal(fs.readFileSync(path.join(target, 'index.html'), 'utf8'), first);
    assert.throws(() => publish(source, target));
    assert.equal(fs.readFileSync(path.join(target, 'index.html'), 'utf8'), first);
    fs.writeFileSync(path.join(source, 'index.html'), '<script src="./assets/missing.js"></script>');
    assert.throws(() => publish(source, target));
    assert.equal(fs.readFileSync(path.join(target, 'index.html'), 'utf8'), first);
    fs.writeFileSync(path.join(source, 'assets/app-b.js'), 'second');
    fs.writeFileSync(path.join(source, 'index.html'), '<script src="./assets/app-b.js"></script>');
    publish(source, target);
    assert.ok(fs.existsSync(path.join(target, 'assets/app-a.js')));
    assert.match(fs.readFileSync(path.join(target, 'index.html'), 'utf8'), /app-b/);
    assert.ok(!fs.existsSync(path.join(target, 'index [conflicted 1].html')));
    assert.throws(() => publish(source, path.join(source, 'child')));
    assert.throws(() => publish(source, root));
});

test('the existing Compose target is honored without exposing other settings', () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'indexify-portal-config-'));
    fs.writeFileSync(path.join(root, '.env'), 'UNRELATED=fixture-only\nPORTAL_DIST_HOST="C:/Example Folder/portal"\n');
    assert.equal(configuredTarget(root, {}), 'C:/Example Folder/portal');
    assert.equal(configuredTarget(root, { PORTAL_DIST_HOST: '/custom/portal' }), '/custom/portal');
});
