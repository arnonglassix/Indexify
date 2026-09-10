import { useEffect } from 'react';

// Schedule from completion so slow responses cannot accumulate interval requests.
export function useVisiblePolling(refresh: (signal: AbortSignal) => Promise<unknown>, delay: number, immediate = true) {
    useEffect(() => {
        const controller = new AbortController();
        let disposed = false;
        let pending = false;
        let timer: number | undefined;
        const schedule = () => {
            if (!disposed && !document.hidden) timer = window.setTimeout(run, delay);
        };
        const run = async () => {
            if (disposed || pending || document.hidden) return;
            pending = true;
            try {
                await refresh(controller.signal);
            } catch {
                // Callers surface errors; a failed poll must not stop future updates.
            } finally {
                pending = false;
                schedule();
            }
        };
        const onVisibility = () => {
            window.clearTimeout(timer);
            if (!document.hidden) void run();
        };
        document.addEventListener('visibilitychange', onVisibility);
        if (immediate) void run();
        else schedule();
        return () => {
            disposed = true;
            controller.abort();
            window.clearTimeout(timer);
            document.removeEventListener('visibilitychange', onVisibility);
        };
    }, [refresh, delay, immediate]);
}
