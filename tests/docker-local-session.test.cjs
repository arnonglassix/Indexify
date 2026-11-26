const { test } = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const { createServer, normalChromeLaunch } = require('../scripts/docker-local-session.cjs');

test('source login launches installed regular Chrome without an isolated profile or arbitrary URL', () => {
    const launch = normalChromeLaunch({LOCALAPPDATA: 'C:/User/AppData/Local'}, () => true);
    assert.ok(launch.executable.endsWith('chrome.exe'));
    assert.deepEqual(launch.args, ['--new-tab', 'https://sendix.wyze1.info/#/']);
    assert.throws(() => normalChromeLaunch({}, () => false), /Chrome unavailable/);
});

test('host bridge denies untrusted requests and never leaks failed Docker output', async () => {
    let calls = 0;
    let fail = false;
    let opened = 0;
    const server = createServer(async () => {
        calls++;
        if (fail) throw new Error('sensitive-fixture-output');
        return { global: { super_admin_key: 'fixture-admin' } };
    }, async () => { opened++; if (fail) throw new Error('sensitive-fixture-output'); });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const request = (headers = {}, method = 'POST', url = '/session') => new Promise((resolve, reject) => {
        const req = http.request({ hostname: '127.0.0.1', port: server.address().port, path: url, method,
            headers: { Host: '127.0.0.1:18777', ...headers } }, res => {
            let body = '';
            res.on('data', chunk => { body += chunk; });
            res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body }));
        });
        req.on('error', reject); req.end();
    });
    const allowed = { Origin: 'http://127.0.0.1:8777', 'x-holycow-local-session': '1' };
    try {
        for (const headers of [
            {}, { ...allowed, Origin: 'https://evil.invalid' }, { ...allowed, Origin: 'null' },
            { ...allowed, Origin: 'http://127.0.0.1:9999' }, { ...allowed, Host: 'evil.invalid:18777' },
            { Origin: allowed.Origin },
        ]) {
            const response = await request(headers);
            assert.equal(response.status, 403);
            assert.ok(!response.body.includes('fixture-admin'));
        }
        assert.equal((await request(allowed, 'GET')).status, 403);
        assert.equal(calls, 0);
        for (const headers of [{}, {...allowed, Origin: 'https://evil.invalid'}, {Origin: allowed.Origin}, {...allowed, Host: 'evil.invalid:18777'}]) {
            assert.equal((await request(headers, 'POST', '/source-login/sendix')).status, 403);
        }
        assert.equal((await request(allowed, 'GET', '/source-login/sendix')).status, 403);
        assert.equal((await request(allowed, 'POST', '/source-login/sendix?url=https://evil.invalid')).status, 404);
        assert.equal(opened, 0);
        const sourceResponse = await request(allowed, 'POST', '/source-login/sendix');
        assert.equal(sourceResponse.status, 200);
        assert.deepEqual(JSON.parse(sourceResponse.body), {ok: true, opened: true});
        assert.equal(opened, 1);
        assert.equal(calls, 0);
        const preflight = await request({ Origin: allowed.Origin, 'Access-Control-Request-Method': 'POST' }, 'OPTIONS');
        assert.equal(preflight.status, 204);
        assert.equal(preflight.headers['access-control-allow-origin'], allowed.Origin);
        assert.equal(calls, 0);
        for (const origin of ['http://127.0.0.1:8777', 'http://localhost:8777']) {
            const response = await request({ ...allowed, Origin: origin });
            assert.equal(response.status, 200);
            assert.equal(response.headers['cache-control'], 'no-store');
            assert.equal(response.headers['access-control-allow-origin'], origin);
            assert.equal(JSON.parse(response.body).global.super_admin_key, 'fixture-admin');
        }
        fail = true;
        const failedSource = await request(allowed, 'POST', '/source-login/sendix');
        assert.equal(failedSource.status, 503);
        assert.ok(!failedSource.body.includes('sensitive-fixture-output'));
        const response = await request(allowed);
        assert.equal(response.status, 503);
        assert.ok(!response.body.includes('sensitive-fixture-output'));
        assert.deepEqual({ code: JSON.parse(response.body).code, retry: JSON.parse(response.body).retry_after }, { code: 'backend_not_ready', retry: 5 });
    } finally { await new Promise(resolve => server.close(resolve)); }
});
