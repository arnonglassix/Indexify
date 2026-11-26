window.addEventListener('message', async event => {
  if (event.source !== window || event.origin !== location.origin) return;
  const message = event.data;
  if (message?.type !== 'indexify-source-request' || !/^[a-f0-9-]{36}$/.test(message.id || '')) return;
  if (!['capture', 'scan', 'original', 'chunk', 'release'].includes(message.action)) return;
  try {
    const result = await chrome.runtime.sendMessage({action: message.action, url: message.url, task: message.task, tabId: message.tabId,
      original: message.original, handle: message.handle, offset: message.offset});
    window.postMessage({type: 'indexify-source-result', id: message.id, ...result}, location.origin);
  } catch {
    window.postMessage({type: 'indexify-source-result', id: message.id, error: 'חיבור התוסף נותק. רעננו את הפורטל.'}, location.origin);
  }
});
