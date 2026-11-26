importScripts('scan.js', 'originals.js');
let scanning = false;
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (!sender.tab || !sender.url?.startsWith('http://127.0.0.1:8777/portal/') || !['capture', 'scan', 'original', 'chunk', 'release'].includes(message?.action)) return;
  if (['original', 'chunk', 'release'].includes(message.action)) {
    if (scanning) { reply({error: 'כבר מתבצע מעבר במקור. המתינו.'}); return; }
    scanning = true;
    originalCommand(message).then(original => reply({original})).catch(error => reply({error: error.message})).finally(() => { scanning = false; });
    return true;
  }
  if (message.action === 'scan') {
    if (scanning) { reply({error: 'כבר מתבצע מעבר במקור. המתינו.'}); return; }
    scanning = true;
    scanStep(message).then(scan => reply({scan})).catch(error => reply({error: error.message})).finally(() => { scanning = false; });
    return true;
  }
  (async () => {
    if (!permitted(message.url)) throw new Error('המקור אינו נתמך בחיבור זה.');
    const expectedOrigin = new URL(message.url).origin;
    const tabs = await chrome.tabs.query({url: `${expectedOrigin}/*`});
    const articles = tabs.filter(tab => permitted(tab.url, expectedOrigin) && /^#\/object\/view\/[\w-]+$/.test(new URL(tab.url).hash));
    if (articles.length !== 1) throw new Error('פתחו מאמר אחד במקור שנבחר והשאירו לשונית מאמר אחת פתוחה.');
    const [{result}] = await chrome.scripting.executeScript({target: {tabId: articles[0].id}, func: () => {
      const main = document.querySelector('main');
      const title = main?.querySelector('h3')?.textContent?.trim();
      if (!main || !title || document.querySelector('input[type=password]')) throw new Error('נדרשת כניסה ופתיחת מאמר.');
      // Only the currently rendered article. No cookies, storage, API calls or hidden fields.
      const text = main.innerText.trim();
      if (text.length < 100 || text.length > 1000000) throw new Error('לא נמצא תוכן מתאים במאמר.');
      return {url: location.href, title, text, partial: true};
    }});
    // Recheck after execution so a navigation cannot return another origin.
    if (!permitted(result.url, expectedOrigin)) throw new Error('כתובת המקור השתנתה.');
    reply({capture: result});
  })().catch(error => reply({error: error.message || 'איסוף המאמר נכשל.'}));
  return true;
});
