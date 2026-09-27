/* Check whether the local launcher needs to build and publish the portal. */
const fs = require('node:fs');
const path = require('node:path');
const { configuredTarget } = require('./publish-local.cjs');

const portal = path.resolve(__dirname, '..');
const project = path.resolve(portal, '../..');
const inputs = [
    'src', 'public', 'index.html', 'package.json', 'package-lock.json',
    'tsconfig.json', 'tsconfig.app.json', 'tsconfig.node.json',
    'vite.config.ts', 'scripts/publish-local.cjs', 'scripts/portal-runtime-ready.cjs',
];

function newestInputTime(root = portal) {
    let newest = 0;
    function visit(file) {
        if (!fs.existsSync(file)) return;
        const stat = fs.lstatSync(file);
        if (stat.isSymbolicLink()) throw new Error('Portal build input contains a symbolic link.');
        if (stat.isDirectory()) {
            for (const name of fs.readdirSync(file)) visit(path.join(file, name));
        } else if (stat.isFile()) {
            newest = Math.max(newest, stat.mtimeMs);
        }
    }
    for (const input of inputs) visit(path.join(root, input));
    return newest;
}

function runtimeStatus(root = project, environment = process.env) {
    const app = path.join(root, 'scripts/admin-portal');
    const configured = configuredTarget(root, environment);
    const runtime = configured ? path.resolve(root, configured) : path.join(app, 'dist');
    const index = path.join(runtime, 'index.html');
    if (!fs.existsSync(index)) return { ready: false, reason: 'Portal entry point is missing.' };
    const entry = fs.readFileSync(index, 'utf8');
    const assets = [...entry.matchAll(/(?:src|href)="\.\/(assets\/[^"?#]+)"/g)];
    if (!assets.length || assets.some(([, relative]) => !fs.existsSync(path.join(runtime, relative)))) {
        return { ready: false, reason: 'Portal entry assets are missing.' };
    }
    if (newestInputTime(app) > fs.statSync(index).mtimeMs) {
        return { ready: false, reason: 'Portal source is newer than the published entry point.' };
    }
    return { ready: true, reason: 'Portal runtime is current.' };
}

if (require.main === module) {
    try {
        const status = runtimeStatus();
        if (!status.ready) {
            process.stdout.write(`${status.reason}\n`);
            process.exitCode = 10;
        }
    } catch (error) {
        process.stderr.write(`Portal preflight failed: ${error.message}\n`);
        process.exitCode = 1;
    }
}

module.exports = { newestInputTime, runtimeStatus };
