// Original bytes only. Browser fetches use the site's normal CORS/session rules.
async function originalInventory(tabId) {
  const [{result}] = await chrome.scripting.executeScript({target: {tabId}, func: () => {
    const groups = {image: 'main img', video: 'main video', document: 'main [data-cy="downloadsContainer"] a'};
    const items = [];
    for (const [kind, selector] of Object.entries(groups)) {
      Array.from(document.querySelectorAll(selector)).forEach((element, index) => {
        let url = location.href;
        try {
          const parsed = new URL(element.currentSrc || element.src || element.href || location.href, location.href);
          parsed.search = '';
          if (!parsed.hash.startsWith('#/object/view/')) parsed.hash = '';
          if (['http:', 'https:'].includes(parsed.protocol) && !parsed.username && !parsed.password) url = parsed.href;
        } catch { /* A download without an href is associated with its article. */ }
        items.push({kind, index, url, label: (element.innerText || element.alt || element.title || kind).trim().slice(0, 180)});
      });
    }
    if (items.length > 200) throw new Error('במאמר יש יותר מ־200 צרופות. נדרשת התאמת מגבלת האיסוף.');
    return items;
  }});
  return result;
}

async function originalCommand(message) {
  const tab = await chrome.tabs.get(message.tabId);
  if (needsSourceLogin(tab.url)) throw new Error('נדרשת כניסה מחדש בחלון המקור לפני העתקת הצרופה.');
  if (!permitted(tab.url) || tab.url !== message.url) throw new Error('פריט המקור התחלף; הצרופה לא נאספה.');
  const [{result}] = await chrome.scripting.executeScript({target: {tabId: tab.id}, world: 'MAIN',
    // Chrome rejects undefined injection arguments before entering the page.
    args: [message.action, message.original ?? null, message.handle ?? null, message.offset ?? null],
    func: async (action, original, handle, offset) => {
      const cacheKey = '__indexifyOriginalTransfers';
      const cache = window[cacheKey] || (window[cacheKey] = new Map());
      for (const [key, value] of cache) if (Date.now() - value.at > 300000) cache.delete(key);
      if (action === 'release') { cache.delete(handle); return {ok: true}; }
      if (action === 'chunk') {
        const entry = cache.get(handle);
        if (!entry || !Number.isSafeInteger(offset) || offset < 0 || offset >= entry.blob.size) throw new Error('הצרופה אינה זמינה עוד. אפשר לאסוף אותה שוב.');
        entry.at = Date.now();
        const bytes = new Uint8Array(await entry.blob.slice(offset, offset + 524288).arrayBuffer());
        let binary = '';
        for (let i = 0; i < bytes.length; i += 16384) binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
        return {data: btoa(binary)};
      }
      const selectors = {image: 'main img', video: 'main video', document: 'main [data-cy="downloadsContainer"] a'};
      if (!original || !selectors[original.kind] || !Number.isInteger(original.index) || original.index < 0) throw new Error('בקשת צרופה אינה תקינה.');
      const element = document.querySelectorAll(selectors[original.kind])[original.index];
      if (!element) throw new Error('הצרופה אינה מופיעה עוד בפריט.');
      const label = (element.innerText || element.alt || element.title || original.kind).trim().slice(0, 180);
      if (label !== original.label) throw new Error('הצרופה השתנתה; האיסוף נעצר.');
      const allowed = value => {
        try {
          const url = new URL(value, location.href);
          const paired = {'https://consist.wyze1.info': 'https://consist.backend.wyze1.info', 'https://sendix.wyze1.info': 'https://sendix.backend.wyze1.info'};
          return url.protocol === 'https:' && !url.username && !url.password &&
            (url.origin === location.origin || url.origin === paired[location.origin]);
        } catch { return false; }
      };
      const fetchBlob = async value => {
        if (!allowed(value)) throw new Error('הקובץ נמצא מחוץ למקור המאושר; הקישור נשמר ללא העתקה.');
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 90000);
        try {
          const response = await fetch(value, {credentials: 'include', redirect: 'error', signal: controller.signal});
          if (!response.ok || Number(response.headers.get('content-length')) > 250000000) throw new Error('הקובץ חסום או גדול ממגבלת ההעברה.');
          const reader = response.body.getReader(); const chunks = []; let size = 0;
          while (true) {
            const {done, value: chunk} = await reader.read();
            if (done) break;
            size += chunk.length;
            if (size > 250000000) { await reader.cancel(); throw new Error('הקובץ גדול ממגבלת ההעברה.'); }
            chunks.push(chunk);
          }
          return new Blob(chunks, {type: response.headers.get('content-type') || ''});
        } finally { clearTimeout(timer); }
      };
      let blob;
      const source = element.currentSrc || element.src || element.href;
      if (original.kind !== 'document' || source) {
        if (!source || source.startsWith('blob:')) throw new Error('המדיה היא נגן זרימה ולא קובץ להורדה. ההפניה נשמרה.');
        blob = await fetchBlob(source);
      } else {
        // Observe only the Blob/URL produced by this explicitly selected download
        // control. No network interception, API discovery, cookies or storage reads.
        const create = URL.createObjectURL; const open = window.open;
        let resolveDownload;
        const downloaded = new Promise(resolve => { resolveDownload = resolve; });
        const captureCreate = function(value) {
          if (value instanceof Blob && value.size > 0) resolveDownload({blob: value});
          return create.call(this, value);
        };
        const captureOpen = function(value, ...args) {
          if (typeof value === 'string' && allowed(value)) resolveDownload({url: value});
          return open.call(this, value, ...args);
        };
        URL.createObjectURL = captureCreate; window.open = captureOpen;
        let timer;
        try {
          element.click();
          const result = await Promise.race([downloaded, new Promise((_, reject) => {
            timer = setTimeout(() => reject(new Error('רכיב ההורדה לא החזיר קובץ. נדרשת בדיקת הצרופה.')), 20000);
          })]);
          blob = result.blob || await fetchBlob(result.url);
        } finally {
          clearTimeout(timer);
          // Preserve a site's own later replacement rather than overwriting it.
          if (URL.createObjectURL === captureCreate) URL.createObjectURL = create;
          if (window.open === captureOpen) window.open = open;
        }
      }
      if (!blob.size || blob.size > 250000000) throw new Error('גודל הצרופה אינו נתמך.');
      const header = new Uint8Array(await blob.slice(0, 16).arrayBuffer());
      const ascii = String.fromCharCode(...header);
      const types = {'application/pdf': 'pdf', 'image/png': 'png', 'image/jpeg': 'jpg', 'image/gif': 'gif', 'image/webp': 'webp',
        'video/mp4': 'mp4', 'video/webm': 'webm', 'video/quicktime': 'mov', 'text/csv': 'csv',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'pptx'};
      let ext = ascii.startsWith('%PDF') ? 'pdf' : types[blob.type.split(';')[0]];
      if (!ext && ascii.startsWith('PK')) {
        const tail = new TextDecoder().decode(await blob.slice(Math.max(0, blob.size - 100000)).arrayBuffer());
        ext = tail.includes('word/document.xml') ? 'docx' : tail.includes('xl/workbook.xml') ? 'xlsx' : tail.includes('ppt/presentation.xml') ? 'pptx' : undefined;
      }
      if (!ext) throw new Error('לא זוהה פורמט קובץ מקורי נתמך; לא נשמרה המרה לטקסט.');
      const filename = (label.replace(/[\\/:*?"<>|]/g, '_').slice(0, 160).replace(/\.[A-Za-z0-9]{2,5}$/, '') || 'attachment') + '.' + ext;
      const id = crypto.randomUUID();
      // One original at a time; release follows the local upload ACK.
      cache.clear(); cache.set(id, {blob, at: Date.now()});
      return {handle: id, size: blob.size, filename};
    }});
  return result;
}
