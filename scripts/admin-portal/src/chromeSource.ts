export interface BrowserResource { url: string; kind: 'image' | 'video' | 'document' | 'link' | 'embed'; label: string; data?: string; reason?: string; upload_id?: string }
export interface OriginalDescriptor { kind: 'image' | 'video' | 'document'; index: number; label: string; url?: string }
export interface BrowserCapture { url: string; title: string; text: string; resources?: BrowserResource[]; originals?: OriginalDescriptor[]; originalTabId?: number; hierarchy?: string[]; questions_answers?: {question: string; answer: string; provenance: string}[] }
export interface CrawlTask { parentUrl: string; label?: string; occurrence?: number }
export interface ChromeScan { url: string; tabId: number; children: CrawlTask[]; capture: BrowserCapture | null }

export function isChromeKnowledgeSource(value: string): boolean {
    try {
        const url = new URL(value);
        return ['https://consist.wyze1.info', 'https://sendix.wyze1.info'].includes(url.origin)
            && !url.username && !url.password && url.pathname === '/' && !url.search;
    } catch { return false; }
}

export function scanChromeSource(url: string, task: CrawlTask, tabId?: number): Promise<ChromeScan> {
    return new Promise((resolve, reject) => {
        const id = crypto.randomUUID();
        const timer = window.setTimeout(() => {
            window.removeEventListener('message', receive);
            reject(new Error('התוסף לא השיב. עדכנו אותו לגרסה 0.5 ורעננו את הפורטל לפני המשך.'));
        }, 100000);
        function receive(event: MessageEvent) {
            if (event.source !== window || event.origin !== location.origin || event.data?.type !== 'indexify-source-result' || event.data.id !== id) return;
            clearTimeout(timer); window.removeEventListener('message', receive);
            if (event.data.error) { reject(new Error(String(event.data.error))); return; }
            const data = event.data.scan as ChromeScan;
            try {
                if (!data || new URL(data.url).origin !== new URL(url).origin || !Array.isArray(data.children) || data.children.length > 1000) throw new Error();
                if (data.capture && (data.capture.url !== data.url || typeof data.capture.text !== 'string' || data.capture.text.length > 1000000)) throw new Error();
                if (data.capture && !Array.isArray(data.capture.originals)) {
                    reject(new Error('נדרש עדכון התוסף לגרסה 0.5 ורענון הפורטל כדי לאסוף צרופות מקוריות.'));
                    return;
                }
                resolve(data);
            } catch { reject(new Error('התקבלה תשובת סחיבה לא תקינה.')); }
        }
        window.addEventListener('message', receive);
        window.postMessage({type: 'indexify-source-request', id, action: 'scan', url, task, tabId}, location.origin);
    });
}

export function captureChromeArticle(url: string): Promise<BrowserCapture> {
    return new Promise((resolve, reject) => {
        const id = crypto.randomUUID();
        const timer = window.setTimeout(() => {
            window.removeEventListener('message', receive);
            reject(new Error('תוסף החיבור אינו זמין. התקינו אותו ורעננו את הפורטל.'));
        }, 15000);
        function receive(event: MessageEvent) {
            if (event.source !== window || event.origin !== location.origin || event.data?.type !== 'indexify-source-result' || event.data.id !== id) return;
            clearTimeout(timer); window.removeEventListener('message', receive);
            const capture = event.data.capture as BrowserCapture | undefined;
            if (event.data.error) reject(new Error(String(event.data.error)));
            else if (capture && typeof capture.text === 'string' && capture.text.length <= 1000000 && new URL(capture.url).origin === new URL(url).origin) resolve(capture);
            else reject(new Error('התקבלה תשובה לא תקינה מתוסף החיבור.'));
        }
        window.addEventListener('message', receive);
        window.postMessage({type: 'indexify-source-request', id, action: 'capture', url}, location.origin);
    });
}

export function requestChromeOriginal(url: string, tabId: number, action: 'original' | 'chunk' | 'release', options: {original?: OriginalDescriptor; handle?: string; offset?: number} = {}): Promise<{handle?: string; size?: number; filename?: string; data?: string}> {
    return new Promise((resolve, reject) => {
        const id = crypto.randomUUID();
        const timer = window.setTimeout(() => { window.removeEventListener('message', receive); reject(new Error('העברת הצרופה לא השיבה בזמן; הפריט נשמר לבדיקה.')); }, 120000);
        function receive(event: MessageEvent) {
            if (event.source !== window || event.origin !== location.origin || event.data?.type !== 'indexify-source-result' || event.data.id !== id) return;
            clearTimeout(timer); window.removeEventListener('message', receive);
            if (event.data.error) reject(new Error(String(event.data.error)));
            else resolve(event.data.original || {});
        }
        window.addEventListener('message', receive);
        window.postMessage({type: 'indexify-source-request', id, action, url, tabId, ...options}, location.origin);
    });
}
