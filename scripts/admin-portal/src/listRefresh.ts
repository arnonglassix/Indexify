// The live crawl screen shows every page and product a crawl has captured. For a site of
// 11,000 pages one download of those lists is close to a megabyte, so they are not fetched
// on every poll of the crawl's state and log (which drive the progress bar).
export const RUNNING_LISTS_MS = 10_000;
export const IDLE_LISTS_MS = 30_000;

export interface ListRefresh {
    /** The person asked for a refresh. */
    forced: boolean;
    /** The lists have been fetched at least once for this company. */
    loaded: boolean;
    /** The crawl was running at the previous poll, and is now. */
    wasRunning: boolean;
    running: boolean;
    /** Milliseconds since the lists were last fetched. */
    ageMs: number;
}

/** Whether the lists should be fetched now: when asked, when never fetched, when a crawl has
 *  just ended (the final result), or when they are older than the crawl state calls for. */
export function listsAreDue({ forced, loaded, wasRunning, running, ageMs }: ListRefresh): boolean {
    if (forced || !loaded) return true;
    if (wasRunning && !running) return true;
    return ageMs > (running ? RUNNING_LISTS_MS : IDLE_LISTS_MS);
}

// The captured-content table (pages, documents, media, presentations) is fetched whole: for a
// site of 5,000 media items that is over 3 MB. While a crawl adds to it, or anything is still
// being decoded or converted, it is fetched often; otherwise it can only change by someone's
// action, which refreshes it at once.
export const KNOWLEDGE_ACTIVE_MS = 10_000;
export const KNOWLEDGE_IDLE_MS = 30_000;
const IN_PROGRESS = new Set(['pending', 'processing', 'waiting_renderer', 'quota']);

/** How long to wait before fetching the captured content again. `statuses` are those of its items. */
export function knowledgePollMs(crawling: boolean, statuses: readonly string[]): number {
    return crawling || statuses.some(status => IN_PROGRESS.has(status)) ? KNOWLEDGE_ACTIVE_MS : KNOWLEDGE_IDLE_MS;
}
