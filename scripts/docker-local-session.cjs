// Host-only bridge: Windows Docker access authorizes the local portal session.
// Never publish this listener or log the session response.
const http = require('node:http');
const path = require('node:path');
const { execFile, spawn } = require('node:child_process');
const fs = require('node:fs');
const { once } = require('node:events');
const { promisify } = require('node:util');

const PORT = 18777;
const ORIGINS = new Set(['http://127.0.0.1:8777', 'http://localhost:8777']);
const project = path.resolve(__dirname, '..');
const run = promisify(execFile);
const SENDIX_LOGIN = 'https://sendix.wyze1.info/#/';

function normalChromeLaunch(env = process.env, exists = filename => fs.existsSync(filename)) {
    const roots = [env.ProgramFiles, env['ProgramFiles(x86)'], env.LOCALAPPDATA].filter(Boolean);
    const executable = roots.map(root => path.join(root, 'Google', 'Chrome', 'Application', 'chrome.exe')).find(exists);
    if (!executable) throw new Error('Chrome unavailable');
    // The normal installed Chrome chooses its existing user profile. Never add
    // automation, proxy, user-data-dir or profile-import arguments here.
    return { executable, args: ['--new-tab', SENDIX_LOGIN] };
}

async function openSendixInChrome() {
    const launch = normalChromeLaunch();
    const child = spawn(launch.executable, launch.args, {shell: false, detached: true, stdio: 'ignore', windowsHide: false});
    await once(child, 'spawn');
    child.unref();
}
const bootstrapCode = `
import json, urllib.request
from backend.core.config import settings
from backend.services.operator_key_service import operator_key_service
key = next(iter(settings.SUPER_ADMIN_KEYS), '') or operator_key_service._load_file().get('super_admin_key', '')
if not key: raise RuntimeError('Operator session unavailable')
request = urllib.request.Request('http://127.0.0.1:8777/v1/admin/session/bootstrap', headers={'x-super-admin-key': key})
with urllib.request.urlopen(request, timeout=10) as response:
    session = json.load(response)
print(json.dumps({'ok': True, 'global': session['global']}))
`;

async function dockerSession(docker) {
    const { stdout } = await run(docker, [
        'compose', '--project-directory', project, '-f', path.join(project, 'docker-compose.yml'),
        'exec', '-T', 'holycow-backend', 'python', '-c', bootstrapCode,
    ], { windowsHide: true, timeout: 45000, maxBuffer: 65536 });
    const session = JSON.parse(stdout);
    if (!session?.global?.super_admin_key) throw new Error('Operator session unavailable');
    return session;
}

function createServer(getSession, openSource = openSendixInChrome) {
    return http.createServer(async (req, res) => {
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('X-Content-Type-Options', 'nosniff');
        const reply = (status, body) => {
            res.writeHead(status, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify(body));
        };
        // Exact Host validation also prevents DNS rebinding to the listener.
        if (req.headers.host !== `127.0.0.1:${PORT}`) return reply(403, { error: 'Forbidden host' });
        if (req.method === 'GET' && req.url === '/health') {
            return reply(200, { service: 'holycow-local-session', version: 1, project, source_login_chrome: true });
        }
        const origin = req.headers.origin;
        if (!ORIGINS.has(origin)) {
            return reply(403, { error: 'Forbidden origin' });
        }
        res.setHeader('Access-Control-Allow-Origin', origin);
        res.setHeader('Vary', 'Origin');
        if (!['/session', '/source-login/sendix'].includes(req.url)) return reply(404, { error: 'Not found' });
        if (req.method === 'OPTIONS') {
            if (req.headers['access-control-request-method'] !== 'POST') return reply(403, { error: 'Forbidden method' });
            res.setHeader('Access-Control-Allow-Methods', 'POST');
            res.setHeader('Access-Control-Allow-Headers', 'x-holycow-local-session');
            res.writeHead(204); return res.end();
        }
        if (req.method !== 'POST' || req.headers['x-holycow-local-session'] !== '1') {
            return reply(403, { error: 'Local session header required' });
        }
        if (req.url === '/source-login/sendix') {
            try { await openSource(); return reply(200, {ok: true, opened: true}); }
            catch { return reply(503, {error: 'Could not open regular Chrome', code: 'chrome_unavailable'}); }
        }
        try { return reply(200, await getSession()); }
        // Not a hint about why (Docker output can hold secrets): the portal only needs to know
        // that the helper is up and the server behind it is not ready yet, and to try again.
        catch { return reply(503, { error: 'Start HOLYCOW Docker to restore local access', code: 'backend_not_ready', retry_after: 5 }); }
    });
}

if (require.main === module) {
    const server = createServer(() => dockerSession(process.argv[2] || 'docker.exe'));
    server.requestTimeout = 50000;
    server.listen(PORT, '127.0.0.1');
}
module.exports = { createServer, dockerSession, normalChromeLaunch };
