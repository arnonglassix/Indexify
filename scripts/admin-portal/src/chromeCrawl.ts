import { scanChromeSource, type BrowserCapture, type CrawlTask } from './chromeSource';

export interface ChromeStructure {
    root_url: string; completed: boolean;
    nodes: {url: string; title: string; kind: 'folder' | 'article'}[];
    edges: {parent: string; child: string}[];
}

export interface ChromeCrawlState {
    queue: CrawlTask[]; visited: string[]; saved: number; folders: number;
    tabId?: number; state: 'paused' | 'running' | 'completed'; error?: string;
    originalsSaved?: number; originalsFailed?: number;
    sourceName?: string; discovered?: number; startedAt?: number; updatedAt?: number; heartbeatAt?: number;
    phase?: 'opening' | 'files' | 'saving' | 'waiting' | 'paused' | 'completed'; currentLabel?: string; fileProgress?: string;
    structure?: ChromeStructure; structureIncomplete?: boolean; structureOnly?: boolean;
}
export const CHROME_CRAWL_EVENT = 'indexify-chrome-crawl-progress';
export function readChromeCrawls(company: string): ChromeCrawlState[] {
    const prefix = `indexify:chrome-crawl:${company}:`;
    const result: ChromeCrawlState[] = [];
    for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        if (!key?.startsWith(prefix)) continue;
        try {
            const state = JSON.parse(localStorage.getItem(key) || 'null') as ChromeCrawlState | null;
            if (state && Array.isArray(state.queue) && Array.isArray(state.visited)
                && ['running', 'paused', 'completed'].includes(state.state)
                && Number.isFinite(state.saved) && Number.isFinite(state.folders)
                && (!state.fileProgress || typeof state.fileProgress === 'string')
                && (!state.error || typeof state.error === 'string')) {
                result.push({...state, sourceName: typeof state.sourceName === 'string' ? state.sourceName : key.slice(prefix.length).split(':https://')[0]});
            }
        } catch { /* An incomplete old local checkpoint is not a live status. */ }
    }
    return result.sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
}
export function initialChromeCrawl(url: string): ChromeCrawlState {
    return {queue: [{parentUrl: url}], visited: [], saved: 0, folders: 0, state: 'paused'};
}
export async function runChromeCrawl(options: {
    key: string; url: string; sourceName?: string; limit?: number; structureOnly?: boolean; stopped: () => boolean;
    progress: (state: ChromeCrawlState) => void;
    save: (capture: BrowserCapture, reportFile: (text: string) => void) => Promise<void | {copied: number; failed: number}>;
    saveStructure?: (structure: ChromeStructure) => Promise<unknown>;
}): Promise<void> {
    if (!navigator.locks) throw new Error('הדפדפן אינו תומך בנעילת סחיבה.');
    const limit = options.limit ?? Infinity;
    if (options.limit !== undefined && (!Number.isSafeInteger(limit) || limit < 1)) throw new Error('מגבלת בדיקת הניסיון אינה תקינה.');
    await navigator.locks.request('indexify:chrome:consist', {ifAvailable: true}, async lock => {
        if (!lock) throw new Error('כבר פועלת סחיבת Chrome בלשונית אחרת.');
        const raw = localStorage.getItem(options.key);
        const saved: ChromeCrawlState | null = raw ? JSON.parse(raw) : null;
        const state = saved?.state === 'completed' || !saved ? initialChromeCrawl(options.url) : saved;
        if (!Array.isArray(state.queue) || !Array.isArray(state.visited)) throw new Error('מצב ההתקדמות אינו תקין.');
        if (!state.structure) {
            state.structureIncomplete = state.visited.length > 0;
            state.structure = {root_url: options.url, completed: false,
                nodes: [{url: options.url, title: options.sourceName || 'מקור הידע', kind: 'folder'}], edges: []};
        }
        const structure = state.structure;
        state.structureOnly ??= !!options.structureOnly;
        structure.completed = false;
        state.state = 'running'; delete state.error;
        state.sourceName = options.sourceName;
        state.startedAt ||= Date.now();
        state.discovered ||= state.queue.length + state.visited.length;
        state.phase = 'opening'; state.fileProgress = '';
        const announce = () => window.dispatchEvent(new Event(CHROME_CRAWL_EVENT));
        const persist = () => {
            state.updatedAt = Date.now(); state.heartbeatAt = Date.now();
            localStorage.setItem(options.key, JSON.stringify(state)); options.progress({...state, queue: [...state.queue]}); announce();
        };
        persist();
        const heartbeat = window.setInterval(() => {
            state.heartbeatAt = Date.now();
            try { localStorage.setItem(options.key, JSON.stringify(state)); announce(); } catch { /* The next durable progress save reports storage failure. */ }
        }, 5000);
        let steps = 0;
        try {
            while (state.queue.length && !options.stopped() && steps < limit) {
                const task = state.queue[0];
                state.phase = 'opening'; state.currentLabel = task.label || 'דף המקור'; persist();
                const scan = await scanChromeSource(options.url, task, state.tabId);
                state.tabId = scan.tabId;
                if (options.stopped()) break;
                // Relationship discovery must run even for an already saved
                // article reached earlier through a home-page shortcut.
                const node = structure.nodes.find(node => node.url === scan.url);
                if (!node) structure.nodes.push({url: scan.url, title: scan.capture?.title || task.label || '', kind: scan.capture ? 'article' : 'folder'});
                if (task.label !== undefined && scan.url !== task.parentUrl
                    && structure.nodes.some(node => node.url === task.parentUrl && node.kind === 'folder')
                    && !structure.edges.some(edge => edge.parent === task.parentUrl && edge.child === scan.url)) {
                    structure.edges.push({parent: task.parentUrl, child: scan.url});
                }
                if (!state.visited.includes(scan.url)) {
                    // Upload ACK precedes advancing the durable queue. Repeated
                    // uploads keep the same source+URL filename after interruption.
                    if (scan.capture) {
                        state.phase = 'saving'; state.currentLabel = scan.capture.title; persist();
                        const originals = state.structureOnly ? undefined : await options.save(scan.capture, text => {
                            state.phase = text ? 'files' : 'saving'; state.fileProgress = text; persist();
                        });
                        state.originalsSaved = (state.originalsSaved || 0) + (originals?.copied || 0);
                        state.originalsFailed = (state.originalsFailed || 0) + (originals?.failed || 0);
                        state.saved++;
                    }
                    else state.folders++;
                    state.visited.push(scan.url);
                    const keys = new Set(state.queue.map(item => JSON.stringify(item)));
                    for (const child of scan.children) {
                        if (new URL(child.parentUrl).origin !== new URL(options.url).origin) throw new Error('קישור מחוץ למקור נדחה.');
                        const key = JSON.stringify(child);
                        if (!keys.has(key)) { state.queue.push(child); keys.add(key); state.discovered++; }
                    }
                    if (state.queue.length > 5000) throw new Error('עץ הידע חורג מתקרת התור.');
                }
                await options.saveStructure?.(structure);
                state.queue.shift(); steps++; state.phase = 'waiting'; state.fileProgress = ''; persist();
                if (state.queue.length && !options.stopped() && steps < limit) await new Promise(resolve => setTimeout(resolve, 4000));
            }
            state.state = state.queue.length ? 'paused' : 'completed';
            structure.completed = state.state === 'completed' && !state.structureIncomplete;
            await options.saveStructure?.(structure);
        } catch (error) {
            state.state = 'paused'; state.error = error instanceof Error ? error.message : String(error);
        } finally {
            window.clearInterval(heartbeat);
        }
        state.phase = state.state === 'completed' ? 'completed' : 'paused'; state.fileProgress = '';
        persist();
    });
}
