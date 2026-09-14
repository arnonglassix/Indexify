/** Reads the crawler's tqdm progress lines out of the run log.
 *
 *  The crawler counts against pages done plus pages still queued (capped at
 *  --max-pages), so the percentage is an estimate that firms up as links are found. */

export interface CrawlProgress {
    label: string;
    percent: number;
    done: number;
    total: number;
    elapsed: string;
    /** tqdm prints "?" until it has a rate; empty then. */
    remaining: string;
    rate: string;
    files: boolean;
}

// "Crawling x:  45%|████▌     | 9/20 [02:31<03:05, 16.81s/page]"
const PROGRESS_LINE = /^(.*?):\s+(\d+)%\|[^|]*\|\s*(\d+)\/(\d+)\s*\[([^<\],]*)(?:<([^,\]]*))?,?\s*([^\]]*)\]\s*$/;

// A Hebrew word followed by digits makes the browser reorder the digits into the
// Hebrew run ("[17.01 ,02:31s/page]"). A left-to-right mark after it stops that.
const LRM = '‎';

export function parseProgressLine(line: string): CrawlProgress | null {
    const match = PROGRESS_LINE.exec(line.trimEnd());
    if (!match) return null;
    const [, label, percent, done, total, elapsed, remaining = '', rate] = match;
    return {
        label: label.trim(),
        percent: Math.min(100, Math.max(0, Number(percent))),
        done: Number(done),
        total: Number(total),
        elapsed: elapsed.trim(),
        // Nothing left to estimate once the bar is full.
        remaining: ['?', '00:00'].includes(remaining.trim()) ? '' : remaining.trim(),
        rate: rate.trim().startsWith('?') ? '' : rate.trim(),
        files: /binaries|download/i.test(label),
    };
}

export function progressUnit(progress: CrawlProgress, he: boolean): string {
    if (progress.files) return he ? 'קבצים' : 'files';
    return he ? 'דפים' : 'pages';
}

function readableProgress(progress: CrawlProgress, he: boolean): string {
    const parts = [
        `${progress.percent}%`,
        `${progress.done}/${progress.total} ${progressUnit(progress, he)}${LRM}`,
        progress.elapsed,
    ];
    if (progress.remaining) parts.push(`~${progress.remaining} ${he ? 'נותר' : 'left'}${LRM}`);
    if (progress.rate) parts.push(progress.rate);
    return `${progress.label}: ${parts.join(' · ')}`;
}

/** Rewrites progress bars as readable lines and keeps only the latest line of each
 *  bar, so the bar's line updates in place instead of scrolling. */
export function readableLog(raw: string, he: boolean): string {
    const out: string[] = [];
    let previousBar = '';
    for (const line of raw.split(/\r?\n|\r/)) {
        const progress = parseProgressLine(line);
        if (progress === null) {
            out.push(line);
            previousBar = '';
            continue;
        }
        const text = readableProgress(progress, he);
        if (progress.label === previousBar) out[out.length - 1] = text;
        else out.push(text);
        previousBar = progress.label;
    }
    return out.join('\n');
}

/** The most recent progress line in the log: the bar that is moving now. */
export function latestProgress(raw: string): CrawlProgress | null {
    let latest: CrawlProgress | null = null;
    for (const line of raw.split(/\r?\n|\r/)) {
        latest = parseProgressLine(line) ?? latest;
    }
    return latest;
}

/** Pages handled so far, from the latest page (not file) progress line. */
export function pagesDoneFromLog(raw: string): number | null {
    let done: number | null = null;
    for (const line of raw.split(/\r?\n|\r/)) {
        const progress = parseProgressLine(line);
        if (progress && !progress.files) done = progress.done;
    }
    return done;
}
