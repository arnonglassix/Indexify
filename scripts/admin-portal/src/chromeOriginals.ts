import { requestChromeOriginal, type BrowserCapture } from './chromeSource';
import { transferOriginalFile } from './api';
import type { ApiKeys } from './types';

export async function copyChromeOriginals(capture: BrowserCapture, keys: ApiKeys, company: string, source: string,
    progress: (text: string) => void, stopped: () => boolean): Promise<{copied: number; failed: number}> {
    const summary = {copied: 0, failed: 0};
    if (!capture.originals?.length) return summary;
    if (!Number.isInteger(capture.originalTabId) || capture.originals.length > 200) throw new Error('תשובת צרופות אינה תקינה.');
    const tab = capture.originalTabId!;
    capture.resources ||= [];
    for (const original of capture.originals) {
        if (stopped()) throw new Error('הסחיבה הושהתה. הפריט נשמר בתור להמשך.');
        await new Promise(resolve => setTimeout(resolve, 1000));
        let handle: string | undefined;
        const resource = {url: original.url || capture.url, kind: original.kind, label: original.label, reason: '', upload_id: ''};
        try {
            progress(`מכין צרופה מקורית: ${original.label}`);
            const file = await requestChromeOriginal(capture.url, tab, 'original', {original});
            handle = file.handle;
            if (!handle || !/^[a-f0-9-]{36}$/.test(handle) || !Number.isSafeInteger(file.size) || !file.size || file.size > 250000000 || !file.filename || file.filename.length > 200) throw new Error('פרטי הצרופה המקורית אינם תקינים.');
            const result = await transferOriginalFile(keys, company, source,
                {filename: file.filename, size: file.size, source_url: capture.url}, async offset => {
                    if (stopped()) throw new Error('העברת הצרופה הושהתה.');
                    const chunk = await requestChromeOriginal(capture.url, tab, 'chunk', {handle, offset});
                    if (!chunk.data || chunk.data.length > 700000) throw new Error('מקטע צרופה אינו תקין.');
                    const data = atob(chunk.data);
                    return Uint8Array.from(data, character => character.charCodeAt(0));
                }, offset => progress(`${original.label}: ${Math.floor(offset * 100 / file.size!)}%`),
                seconds => progress(`ממתין ${seconds} שניות למכסת הבקשות בשרת המקומי · ${original.label}`));
            if (result.upload.status !== 'ready') throw new Error('שמירת הצרופה לא הושלמה.');
            resource.upload_id = result.upload.file_id;
            summary.copied++;
        } catch (error) {
            summary.failed++;
            resource.reason = (error instanceof Error ? error.message : String(error)).slice(0, 100);
        } finally {
            if (handle) await requestChromeOriginal(capture.url, tab, 'release', {handle}).catch(() => undefined);
            capture.resources.push(resource);
        }
    }
    progress('');
    return summary;
}
