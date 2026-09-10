// Collapses duplicate reads of the same endpoint.
//
// Two things caused the portal to ask the backend for the same thing repeatedly:
// several components mount together and load overlapping data (catalog status and
// the overview both poll a company's automation state), and any change to the API
// key object gives every screen's loader a new identity, so they all reload at once.
//
// `share` gives one network request per key while a request is in flight, then keeps
// the result for a short window. The window is deliberately shorter than the fastest
// polling loop (5s, see hooks/useVisiblePolling callers) so polled screens keep
// showing live data; it exists to absorb bursts, not to serve a screen from history.

const FRESH_FOR_MS = 3000;

type Entry = { at: number; value: unknown };

const settled = new Map<string, Entry>();
const inFlight = new Map<string, Promise<unknown>>();

/** Drops everything. Must be called whenever the viewer or the tenant changes, so
 *  one company's data can never be handed to the next. */
export function clearRequestCache(): void {
    settled.clear();
    inFlight.clear();
}

export function share<T>(key: string, load: () => Promise<T>): Promise<T> {
    const hit = settled.get(key);
    if (hit && Date.now() - hit.at < FRESH_FOR_MS) {
        return Promise.resolve(hit.value as T);
    }
    const running = inFlight.get(key);
    if (running) {
        return running as Promise<T>;
    }
    const request = load()
        .then(value => {
            settled.set(key, { at: Date.now(), value });
            return value;
        })
        .finally(() => {
            inFlight.delete(key);
        });
    inFlight.set(key, request);
    return request as Promise<T>;
}

/** Anything that writes invalidates the read cache: a saved change must be visible
 *  on the next read rather than after the window expires. */
export function invalidateReads(): void {
    settled.clear();
}
