// One bounded, serial step. The portal owns the durable queue and upload ACK.
const ORIGIN = 'https://consist.wyze1.info';
const SUPPORTED_ORIGINS = new Set([ORIGIN, 'https://sendix.wyze1.info']);
const ownedScanTabs = new Set();
function needsSourceLogin(url) {
  try { const parsed = new URL(url); return SUPPORTED_ORIGINS.has(parsed.origin) && parsed.hash.split('?')[0] === '#/login'; }
  catch { return false; }
}
function permitted(url, expectedOrigin) {
  let parsed;
  try { parsed = new URL(url); } catch { return false; }
  return SUPPORTED_ORIGINS.has(parsed.origin) && !parsed.username && !parsed.password && (!expectedOrigin || parsed.origin === expectedOrigin) && parsed.pathname === '/' && !parsed.search &&
    (parsed.hash === '#/' || /^#\/object\/view\/[\w-]+$/.test(parsed.hash));
}
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function readTab(tabId, label, occurrence = 0, expectedOrigin = ORIGIN) {
  const [{result}] = await chrome.scripting.executeScript({target: {tabId}, args: [label, occurrence, expectedOrigin], func: (label, occurrence, expectedOrigin) => {
    if (location.origin !== expectedOrigin) throw new Error('כתובת המקור השתנתה.');
    const main = document.querySelector('main');
    const visible = el => el.getClientRects().length > 0;
    const body = document.body?.innerText || '';
    if (document.querySelector('input[type=password]') || /performing security verification|verify you are human|just a moment|failed to load configuration/i.test(body)) throw new Error('נדרשת השלמת כניסה או אימות בחלון המקור. הסחיבה נעצרה.');
    // Consist keeps a progressbar mounted even after its knowledge tree is
    // readable. Rendered items/title and stable content establish readiness.
    if (!main || /Loading Configuration/i.test(body)) return {loading: true};
    if (location.hash === '#/' && !main.innerText.includes('מה תרצו לחפש היום')) return {loading: true};
    const items = Array.from(main.querySelectorAll('a.app-list-item-title,a.gallery-item-name')).filter(visible);
    if (label !== null) {
      const chosen = items.filter(el => el.innerText.trim() === label)[occurrence];
      if (!chosen) throw new Error('פריט הידע השתנה או אינו זמין. הסחיבה נעצרה.');
      chosen.click();
      return {clicked: true};
    }
    const occurrences = {};
    const children = items.map(el => {
      const label = el.innerText.trim();
      const occurrence = occurrences[label] || 0;
      occurrences[label] = occurrence + 1;
      return {parentUrl: location.href, label, occurrence};
    }).filter(item => item.label).slice(0, 1000);
    const title = main.querySelector('h3')?.innerText?.trim();
    if (!title && !children.length) return {loading: true};
    const text = main.innerText.split('\n').filter(line => !/^(home|search|star_border|info|share|textsms|more_vert|chevron_left|description|folder|expand_less|expand_more|keyboard_arrow_\w+|keyboard_double_arrow_\w+|arrow_upward)$/.test(line.trim())).join('\n').trim();
    return {url: location.href, children, capture: title && !children.length && text.split(/\s+/).length >= 25 ? {url: location.href, title, text} : null};
  }});
  return result;
}
async function settled(tabId, previousUrl = null, deadline = Date.now() + 45000, expectedOrigin = ORIGIN) {
  const until = Math.min(deadline, Date.now() + 45000);
  let last = '', stable = 0;
  while (Date.now() < until) {
    const tab = await chrome.tabs.get(tabId);
    if (needsSourceLogin(tab.url)) throw new Error('נדרשת כניסה מחדש בחלון המקור. התור נשמר להמשך.');
    // Chrome can return an empty URL while a newly created tab commits its
    // first document. Wait only for a known permitted pending destination.
    if ((!tab.url || tab.url === 'about:blank') && permitted(tab.pendingUrl, expectedOrigin)) {
      await delay(500);
      continue;
    }
    if (!permitted(tab.url, expectedOrigin)) throw new Error('חלון המקור יצא מהכתובת המותרת.');
    let data;
    try { data = await readTab(tabId, null, 0, expectedOrigin); }
    catch (error) { if (tab.status === 'loading') { await delay(500); continue; } throw error; }
    if (!data.loading && (!previousUrl || data.url !== previousUrl)) {
      const signature = JSON.stringify(data);
      stable = signature === last ? stable + 1 : 0;
      last = signature;
      if (stable >= 2) return data;
    }
    await delay(500);
  }
  throw new Error('טעינת פריט הידע לא הושלמה בזמן. אפשר להמשיך מאוחר יותר.');
}
async function scanStep(message) {
  const deadline = Date.now() + 80000;
  if (!permitted(message.url)) throw new Error('כתובת המקור אינה נתמכת.');
  const expectedOrigin = new URL(message.url).origin;
  const task = message.task;
  if (!task || !permitted(task.parentUrl, expectedOrigin) || (task.label !== undefined && (typeof task.label !== 'string' || task.label.length > 1000))) throw new Error('בקשת מעבר לא תקינה.');
  let tab;
  if (Number.isInteger(message.tabId)) {
    try { tab = await chrome.tabs.get(message.tabId); } catch { /* A closed owned tab is recreated. */ }
    if (tab && needsSourceLogin(tab.url)) throw new Error('נדרשת כניסה מחדש בחלון המקור. התור נשמר להמשך.');
    if (tab && !permitted(tab.url, expectedOrigin)) throw new Error('חלון הסחיבה הוחלף. נדרשת התחלה מחדש.');
  }
  if (!tab || tab.url !== task.parentUrl) {
    await delay(4000);
    // A fresh parent document avoids Consist restoring the previous object's
    // hash during an in-place transition. Cookies remain in the same browser.
    tab = await chrome.tabs.create({url: task.parentUrl, active: false});
    ownedScanTabs.add(tab.id);
    for (const old of ownedScanTabs) {
      if (old !== tab.id) {
        try { await chrome.tabs.remove(old); } catch { /* Already closed. */ }
        ownedScanTabs.delete(old);
      }
    }
  }
  let data = await settled(tab.id, null, deadline, expectedOrigin);
  if (task.label !== undefined) {
    await delay(4000);
    await readTab(tab.id, task.label, task.occurrence || 0, expectedOrigin);
    data = await settled(tab.id, data.url, deadline, expectedOrigin);
  }
  if (data.capture) {
    const [{result: expanded}] = await chrome.scripting.executeScript({target: {tabId: tab.id}, func: () => {
      const button = Array.from(document.querySelectorAll('main button')).find(el => el.innerText.includes('הרחב הכל') && !el.disabled);
      if (button) { button.click(); return true; }
      return false;
    }});
    if (expanded) { await delay(1000); data = await settled(tab.id, null, deadline, expectedOrigin); }
  }
  if (data.capture) {
    const [{result: resources}] = await chrome.scripting.executeScript({target: {tabId: tab.id}, func: () => {
      const main = document.querySelector('main');
      const records = []; const seen = new Set();
      function add(url, kind, label, extra = {}) {
        try {
          const parsed = new URL(url, location.href);
          if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) return;
          // References for migration must not carry temporary signed query credentials.
          parsed.search = '';
          if (!parsed.hash.startsWith('#/object/view/')) parsed.hash = '';
          const key = kind + parsed.href;
          if (seen.has(key) || records.length >= 200) return;
          seen.add(key); records.push({url: parsed.href, kind, label: String(label || '').slice(0, 1000), ...extra});
        } catch { /* Non-web references are not migration URLs. */ }
      }
      for (const image of main.querySelectorAll('img')) {
        add(image.currentSrc || image.src, 'image', image.alt, {reason: 'original_transfer_pending'});
      }
      for (const element of main.querySelectorAll('a[href],video,video source,iframe[src]')) {
        const url = element.href || element.currentSrc || element.src;
        const kind = element.tagName === 'IFRAME' ? 'embed' : element.closest('video') ? 'video' : /\.(pdf|docx?|xlsx?|pptx?|ppsx?|csv|zip)(?:[?#]|$)/i.test(url) ? 'document' : 'link';
        add(url, kind, element.innerText || element.title || element.getAttribute('aria-label') || '', {reason: 'reference_only'});
      }
      return records;
    }});
    data.capture.resources = resources;
    for (const resource of resources) {
      if (resource.kind === 'link' && permitted(resource.url, expectedOrigin) && resource.url !== data.url && data.children.length < 1000) {
        data.children.push({parentUrl: resource.url});
      }
    }
  }
  if (data.capture && data.capture.text.length > 1000000) throw new Error('המאמר חורג ממגבלת הטקסט.');
  if (data.capture) {
    data.capture.originals = await originalInventory(tab.id);
    data.capture.originalTabId = tab.id;
    const [{result: structure}] = await chrome.scripting.executeScript({target: {tabId: tab.id}, func: () => {
      const main = document.querySelector('main');
      const hierarchy = Array.from(main.querySelectorAll('.v-breadcrumbs li'))
        .map(el => el.innerText.trim()).filter(text => text && text !== '/').slice(0, 30).map(text => text.slice(0, 500));
      const qa = []; const seen = new Set();
      const add = (question, answer, provenance) => {
        if (typeof question !== 'string' || typeof answer !== 'string' || !question.trim() || !answer.trim() || qa.length >= 200) return;
        const key = question.trim() + '\n' + answer.trim();
        if (seen.has(key)) return;
        seen.add(key);
        qa.push({question: question.trim().slice(0, 2000), answer: answer.trim().slice(0, 20000), provenance});
      };
      for (const details of main.querySelectorAll('details')) {
        const question = details.querySelector('summary')?.innerText?.trim();
        if (question?.endsWith('?')) add(question, details.innerText.trim().slice(question.length).trim(), 'visible_details');
      }
      for (const element of document.querySelectorAll('script[type="application/ld+json"]')) {
        if (element.textContent.length > 1000000) continue;
        try {
          const root = JSON.parse(element.textContent);
          const nodes = Array.isArray(root) ? root : [root, ...(Array.isArray(root['@graph']) ? root['@graph'] : [])];
          for (const node of nodes) {
            if (node?.['@type'] !== 'FAQPage' || !Array.isArray(node.mainEntity)) continue;
            for (const item of node.mainEntity) {
              if (item?.['@type'] !== 'Question') continue;
              const answers = Array.isArray(item.acceptedAnswer) ? item.acceptedAnswer : [item.acceptedAnswer];
              for (const answer of answers) if (answer?.['@type'] === 'Answer') add(item.name, answer.text, 'source_faq_schema');
            }
          }
        } catch { /* Unrecognized metadata is not invented as questions/answers. */ }
      }
      return {hierarchy, questions_answers: qa};
    }});
    Object.assign(data.capture, structure);
  }
  return {...data, tabId: tab.id};
}
