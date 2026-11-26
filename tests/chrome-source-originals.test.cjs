const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');

function fixture({external = false, video = false, noBlob = false, tenant = 'consist', backendTenant = tenant} = {}) {
  const url = `https://${tenant}.wyze1.info/#/object/view/52781`;
  const bytes = video ? Buffer.alloc(700000, 72) : Buffer.from('%PDF-1.7\nfixture-original\x00\xff', 'latin1');
  const nativeCreate = () => 'blob:fixture';
  const nativeOpen = () => null;
  let fetched = 0;
  const location = {href: url, origin: new URL(url).origin};
  const context = {module: {exports: {}}, Blob, Uint8Array, TextDecoder, Map, Promise, Date, Number,
    AbortController, crypto: webcrypto, clearTimeout,
    setTimeout: (fn, ms) => setTimeout(fn, ms === 20000 ? 10 : ms),
    btoa: value => Buffer.from(value, 'latin1').toString('base64'),
    URL: class extends URL {}, location,
    fetch: async () => { fetched++; return new Response(bytes, {headers: {'content-type': 'video/mp4'}}); },
    document: {querySelectorAll: () => [element]},
    permitted: value => value === url,
    needsSourceLogin: () => false,
    chrome: {tabs: {get: async () => ({url})}, scripting: {executeScript: async ({func, args}) => {
      assert.ok(args.every(value => value !== undefined), 'Chrome injection arguments must be JSON serializable');
      return [{result: await func(...args)}];
    }}},
  };
  context.URL.createObjectURL = nativeCreate;
  context.window = context;
  context.open = nativeOpen;
  const element = {innerText: 'Original',
    currentSrc: external ? 'https://unrelated.invalid/video.mp4' : video ? `https://${backendTenant}.backend.wyze1.info/data/video.mp4` : '',
    click: () => { if (!noBlob) context.URL.createObjectURL(new Blob([bytes], {type: 'application/pdf'})); }};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../scripts/chrome-source-connector/originals.js'), 'utf8') + '\nmodule.exports={originalCommand};', context);
  return {command: context.module.exports.originalCommand, context, bytes, url, nativeCreate, nativeOpen, fetched: () => fetched};
}

test('download control produces exact original PDF bytes and restores page hooks', async () => {
  const f = fixture();
  const result = await f.command({tabId: 1, url: f.url, action: 'original', original: {kind: 'document', index: 0, label: 'Original'}});
  assert.equal(result.filename, 'Original.pdf');
  const chunk = await f.command({tabId: 1, url: f.url, action: 'chunk', handle: result.handle, offset: 0});
  assert.deepEqual(Buffer.from(chunk.data, 'base64'), f.bytes);
  assert.equal(f.context.URL.createObjectURL, f.nativeCreate);
  assert.equal(f.context.open, f.nativeOpen);
  await f.command({tabId: 1, url: f.url, action: 'release', handle: result.handle});
  await assert.rejects(f.command({tabId: 1, url: f.url, action: 'chunk', handle: result.handle, offset: 0}));
});

test('original video crosses chunk boundary without re-encoding', async () => {
  const f = fixture({video: true});
  const result = await f.command({tabId: 1, url: f.url, action: 'original', original: {kind: 'video', index: 0, label: 'Original'}});
  const parts = [];
  for (const offset of [0, 524288]) {
    const chunk = await f.command({tabId: 1, url: f.url, action: 'chunk', handle: result.handle, offset});
    parts.push(Buffer.from(chunk.data, 'base64'));
  }
  assert.deepEqual(Buffer.concat(parts), f.bytes);
  assert.equal(result.filename, 'Original.mp4');
});

test('unapproved origin is rejected without fetching or changing browser access', async () => {
  const f = fixture({external: true});
  await assert.rejects(f.command({tabId: 1, url: f.url, action: 'original', original: {kind: 'video', index: 0, label: 'Original'}}), /מחוץ למקור/);
  assert.equal(f.fetched(), 0);
});

test('download timeout also restores the original page hooks', async () => {
  const f = fixture({noBlob: true});
  await assert.rejects(f.command({tabId: 1, url: f.url, action: 'original', original: {kind: 'document', index: 0, label: 'Original'}}), /לא החזיר קובץ/);
  assert.equal(f.context.URL.createObjectURL, f.nativeCreate);
  assert.equal(f.context.open, f.nativeOpen);
});

test('Sendix originals retain exact bytes and never fetch the Consist backend', async () => {
  const f = fixture({tenant: 'sendix', video: true});
  const original = await f.command({tabId: 1, url: f.url, action: 'original', original: {kind: 'video', index: 0, label: 'Original'}});
  const chunk = await f.command({tabId: 1, url: f.url, action: 'chunk', handle: original.handle, offset: 0});
  assert.deepEqual(Buffer.from(chunk.data, 'base64'), f.bytes.subarray(0, 524288));
  const other = fixture({tenant: 'sendix', backendTenant: 'consist', video: true});
  await assert.rejects(other.command({tabId: 1, url: other.url, action: 'original', original: {kind: 'video', index: 0, label: 'Original'}}), /מחוץ למקור/);
  assert.equal(other.fetched(), 0);
});
