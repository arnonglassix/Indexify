/* Publish static assets outside a synced checkout when PORTAL_DIST_HOST is set.
 * Keep the last working entry point until all new assets are in place. */
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

function configuredTarget(project, environment = process.env) {
    if (environment.PORTAL_DIST_HOST) return environment.PORTAL_DIST_HOST;
    const file = path.join(project, '.env');
    if (!fs.existsSync(file)) return '';
    const match = fs.readFileSync(file, 'utf8').match(/^\s*PORTAL_DIST_HOST\s*=\s*(.*?)\s*$/m);
    if (!match) return '';
    const value = match[1];
    return value.startsWith('"') ? JSON.parse(value) : value.replace(/^'|'$/g, '');
}

function publish(source, destination) {
    source = path.resolve(source);
    destination = path.resolve(destination);
    if (source === destination) return false;
    const contains = (parent, child) => {
        const relative = path.relative(parent, child);
        return !relative || (!relative.startsWith(`..${path.sep}`) && relative !== '..' && !path.isAbsolute(relative));
    };
    if (contains(source, destination) || contains(destination, source)) throw new Error('Portal build and runtime directories must be separate.');
    const entry = fs.readFileSync(path.join(source, 'index.html'));
    for (const match of entry.toString('utf8').matchAll(/(?:src|href)="\.\/(assets\/[^"?#]+)"/g)) {
        const asset = path.resolve(source, match[1]);
        if (!contains(source, asset) || !fs.statSync(asset).isFile()) throw new Error('Portal build references a missing asset.');
    }
    function copyDirectory(from, to) {
        fs.mkdirSync(to, { recursive: true });
        for (const item of fs.readdirSync(from, { withFileTypes: true })) {
            if (item.name === 'index.html' || item.name.includes(' [conflicted ')) continue;
            if (item.isSymbolicLink()) throw new Error('Portal build must not contain symbolic links.');
            const input = path.join(from, item.name), output = path.join(to, item.name);
            if (item.isDirectory()) copyDirectory(input, output);
            else if (item.isFile()) fs.copyFileSync(input, output);
        }
    }
    copyDirectory(source, destination);
    const temporary = path.join(destination, `.index-${crypto.randomUUID()}.tmp`);
    try {
        fs.writeFileSync(temporary, entry, { flag: 'wx' });
        fs.renameSync(temporary, path.join(destination, 'index.html'));
    } finally {
        if (fs.existsSync(temporary)) fs.unlinkSync(temporary);
    }
    return true;
}

if (require.main === module) {
    const project = path.resolve(__dirname, '../../..');
    const target = configuredTarget(project);
    if (target && publish(path.join(__dirname, '..', 'dist'), path.resolve(project, target))) {
        console.log('Portal runtime updated; previous hashed assets retained for open browser tabs.');
    }
}

module.exports = { configuredTarget, publish };
