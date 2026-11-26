const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function fixture(login = false, starting = false, redirected = false, origin = 'https://consist.wyze1.info') {
  const url = origin + '/#/';
  const item = {innerText: 'Knowledge', getClientRects: () => [{}]};
  const main = {innerText: 'מה תרצו לחפש היום?', querySelector: selector => selector === '[role=progressbar]' ? {} : null,
    querySelectorAll: () => [item]};
  let reads = 0;
  const context = {module: {exports: {}}, URL, setTimeout: fn => setTimeout(fn, 0), Date,
    location: {href: url, hash: '#/', origin},
    document: {body: {innerText: 'Knowledge'}, querySelector: selector => selector === 'main' ? main : login ? {} : null},
    chrome: {tabs: {get: async () => redirected ? {url: origin + '/#/login', status: 'complete'} : starting && reads++ === 0 ? {pendingUrl: url, status: 'loading'} : {url, status: 'complete'}}, scripting: {executeScript: async ({func, args}) => [{result: func(...args)}]}}};
  const source = fs.readFileSync(path.join(__dirname, '../scripts/chrome-source-connector/scan.js'), 'utf8');
  vm.runInNewContext(source + '\nmodule.exports={readTab,permitted,scanStep,settled};', context);
  return context.module.exports;
}
test('readable tree is accepted despite persistent progressbar', async () => {
  const result = await fixture().readTab(1, null);
  assert.equal(result.children.length, 1);
  assert.equal(result.capture, null);
  assert.equal(result.children[0].label, 'Knowledge');
});
test('login interrupts collection without harvesting credentials', async () => {
  await assert.rejects(fixture(true).readTab(1, null), /נדרשת השלמת כניסה/);
});
test('navigation is restricted to observed Consist read routes', async () => {
  const scan = fixture();
  for (const url of ['https://evil.invalid/#/', 'https://consist.wyze1.info/#/admin', 'https://consist.wyze1.info/account']) assert.equal(scan.permitted(url), false);
  await assert.rejects(scan.scanStep({url: 'https://consist.wyze1.info/#/', task: {parentUrl: 'https://evil.invalid/#/'}}), /לא תקינה/);
});

test('new tabs wait for an allowed pending destination before reading', async () => {
  const scan = fixture(false, true);
  assert.equal(scan.permitted(undefined), false);
  assert.equal(scan.permitted(''), false);
  const result = await scan.settled(1);
  assert.equal(result.children.length, 1);
});

test('expired sign-in asks for user action without broadening allowed read routes', async () => {
  const scan = fixture(false, false, true);
  assert.equal(scan.permitted('https://consist.wyze1.info/#/login'), false);
  await assert.rejects(scan.settled(1), /נדרשת כניסה מחדש/);
});

test('Sendix uses its own origin and rejects cross-tenant traversal before opening tabs', async () => {
  const origin = 'https://sendix.wyze1.info';
  const scan = fixture(false, false, false, origin);
  assert.equal((await scan.settled(1, null, Date.now() + 45000, origin)).children.length, 1);
  assert.equal(scan.permitted(origin + '/#/', origin), true);
  assert.equal(scan.permitted('https://consist.wyze1.info/#/', origin), false);
  assert.equal(scan.permitted('https://user:secret@sendix.wyze1.info/#/'), false);
  await assert.rejects(scan.scanStep({url: origin + '/#/', task: {parentUrl: 'https://consist.wyze1.info/#/'}}), /לא תקינה/);
});
