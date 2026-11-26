const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {transformSync} = require('../scripts/admin-portal/node_modules/esbuild');

function fixture(count = 250, failure, scanner) {
  const url = 'https://consist.wyze1.info/#/';
  const storage = new Map();
  const calls = [], uploads = [], delays = [];
  const source = fs.readFileSync(require.resolve('../scripts/admin-portal/src/chromeCrawl.ts'), 'utf8');
  const context = {module: {exports: {}}, exports: {}, URL, Date, Event,
    setTimeout: (fn, ms) => { delays.push(ms); fn(); },
    localStorage: {getItem: key => storage.get(key) || null, setItem: (key, value) => storage.set(key, value)},
    navigator: {locks: {request: async (_name, _options, callback) => callback({})}},
    window: {dispatchEvent() {}, setInterval: () => 1, clearInterval() {}},
    require: () => ({scanChromeSource: async (_url, task) => {
      calls.push(task.parentUrl);
      if (failure) throw new Error(failure);
      if (scanner) return {tabId: 1, ...scanner(task)};
      return task.parentUrl === url
        ? {url, tabId: 1, capture: null, children: Array.from({length: count}, (_, i) => ({parentUrl: `https://consist.wyze1.info/#/object/view/${i}`}))}
        : {url: task.parentUrl, tabId: 1, children: [], capture: {url: task.parentUrl, title: 'Article', text: 'Source content', originals: []}};
    }}),
  };
  vm.runInNewContext(transformSync(source, {loader: 'ts', format: 'cjs'}).code, context);
  const options = {key: 'trial', url, stopped: () => false, progress() {}, save: async capture => {uploads.push(capture.url);}};
  return {run: extra => context.module.exports.runChromeCrawl({...options, ...extra}), state: () => JSON.parse(storage.get('trial')), calls, uploads, delays};
}

test('full collection passes 200 items and exhausts newly discovered queue', async () => {
  const f = fixture();
  await f.run();
  assert.equal(f.state().state, 'completed');
  assert.equal(f.state().saved, 250);
  assert.equal(f.state().folders, 1);
  assert.equal(f.state().queue.length, 0);
  assert.equal(new Set(f.uploads).size, 250);
  assert.equal(f.delays.filter(ms => ms === 4000).length, 250);
});

test('an explicit trial limit pauses, then full resume completes without duplicate ACKs', async () => {
  const f = fixture();
  await f.run({limit: 200});
  assert.equal(f.state().state, 'paused');
  assert.equal(f.state().saved, 199);
  assert.equal(f.state().queue.length, 51);
  await f.run();
  assert.equal(f.state().state, 'completed');
  assert.equal(f.uploads.length, 250);
  assert.equal(new Set(f.uploads).size, 250);
});

test('full collection still pauses for login rather than repeatedly requesting access', async () => {
  const f = fixture(250, 'נדרשת כניסה מחדש');
  await f.run();
  assert.equal(f.calls.length, 1);
  assert.equal(f.uploads.length, 0);
  assert.equal(f.state().state, 'paused');
  assert.equal(f.state().queue.length, 1);
  assert.match(f.state().error, /כניסה מחדש/);
});

test('a completed queue can start a fresh run and upload failures retain the pending item', async () => {
  const f = fixture(2);
  await f.run();
  await f.run({save: async () => {throw new Error('ACK failed');}});
  assert.equal(f.state().state, 'paused');
  assert.equal(f.state().saved, 0);
  assert.equal(f.state().queue.length, 2);
  assert.match(f.state().error, /ACK failed/);
});

test('folder relationships survive shortcut-first captures, duplicate visits and resume', async () => {
  const root = 'https://consist.wyze1.info/#/';
  const folder = root + 'object/view/folder';
  const article = root + 'object/view/article';
  const f = fixture(0, null, task => {
    if (!task.label) return {url: root, capture: null, children: [{parentUrl: root, label: 'Shortcut'}, {parentUrl: root, label: 'Support'}]};
    if (task.label === 'Support') return {url: folder, capture: null, children: [{parentUrl: folder, label: 'Article'}]};
    return {url: article, capture: {url: article, title: 'Article', text: 'body'}, children: []};
  });
  const snapshots = [];
  await f.run({limit: 3, saveStructure: async graph => snapshots.push(JSON.parse(JSON.stringify(graph)))});
  assert.equal(f.state().state, 'paused');
  assert.equal(f.state().structure.completed, false);
  await f.run({saveStructure: async graph => snapshots.push(JSON.parse(JSON.stringify(graph)))});
  assert.equal(f.uploads.length, 1);
  const graph = f.state().structure;
  assert.equal(graph.completed, true);
  assert.ok(graph.edges.some(edge => edge.parent === folder && edge.child === article));
  assert.equal(graph.nodes.find(node => node.url === folder).title, 'Support');
  assert.equal(snapshots.at(-1).completed, true);
});

test('a lost structure ACK keeps the pending task and can resume', async () => {
  const f = fixture(1);
  await f.run({saveStructure: async () => {throw new Error('Structure ACK failed');}});
  assert.equal(f.state().state, 'paused');
  assert.equal(f.state().queue.length, 2);
  await f.run({saveStructure: async () => {}});
  assert.equal(f.state().state, 'completed');
  assert.equal(f.uploads.length, 1);
});

test('structure-only collection preserves articles and binaries without re-uploading', async () => {
  const f = fixture(3);
  const snapshots = [];
  await f.run({structureOnly: true, saveStructure: async graph => snapshots.push(JSON.parse(JSON.stringify(graph)))});
  assert.equal(f.state().state, 'completed');
  assert.equal(f.state().saved, 3);
  assert.equal(f.uploads.length, 0);
  assert.equal(snapshots.at(-1).nodes.filter(n => n.kind === 'article').length, 3);
});
