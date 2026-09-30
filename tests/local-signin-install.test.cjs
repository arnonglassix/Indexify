const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const script = path.resolve(__dirname, '../scripts/install-local-signin.ps1');
const run = (folder, ...flags) => execFileSync('powershell.exe',
    ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', script, '-StartupFolder', folder, ...flags],
    { encoding: 'utf8', windowsHide: true, timeout: 60000 });

test('the Startup shortcut is added once, points at the project starter, and is removed cleanly', { skip: process.platform !== 'win32' }, () => {
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'indexify-startup-'));
    const link = path.join(folder, 'Indexify local sign-in.lnk');
    try {
        // -NoStart: this only proves the shortcut; the helper itself is covered elsewhere.
        run(folder, '-NoStart');
        run(folder, '-NoStart');
        assert.deepEqual(fs.readdirSync(folder), ['Indexify local sign-in.lnk']);
        const details = execFileSync('powershell.exe', ['-NoProfile', '-Command',
            `$s=(New-Object -ComObject WScript.Shell).CreateShortcut('${link}'); $s.TargetPath; $s.Arguments; $s.WindowStyle`],
        { encoding: 'utf8', windowsHide: true }).split(/\r?\n/);
        assert.match(details[0], /powershell\.exe$/i);
        assert.ok(details[1].includes('start-local-signin.ps1'), details[1]);
        assert.ok(details[1].includes('-WindowStyle Hidden'), details[1]);
        assert.equal(details[2].trim(), '7');
        run(folder, '-Remove');
        assert.deepEqual(fs.readdirSync(folder), []);
        assert.match(run(folder, '-Remove'), /not installed/i);
    } finally { fs.rmSync(folder, { recursive: true, force: true }); }
});
