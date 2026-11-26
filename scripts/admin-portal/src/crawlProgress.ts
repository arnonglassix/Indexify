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

const AUTH_MESSAGES: Record<string, [string, string]> = {
    automatic_browser: ['מנסה חיבור אוטומטי בדפדפן המקומי…', 'Trying the automatic local browser…'],
    manual_required: ['נדרשת כניסה ידנית. חלון המקור נפתח במחשב; השלימו כניסה ופתחו מאמר, ואז לחצו בדוק ושמור חיבור.', 'Manual sign-in required. Complete sign-in and open an article, then verify and save the connection.'],
    content_verified: ['הגישה לתוכן דרך הדפדפן המקומי אומתה', 'Local browser content access verified'],
    connecting: ['מתחבר למקור הידע…', 'Connecting to the knowledge source…'],
    submitting: ['פרטי הכניסה נשלחו; ממתין לאימות…', 'Credentials submitted; waiting for verification…'],
    authenticated: ['הכניסה למקור אומתה בהצלחה', 'Source sign-in verified successfully'],
    reused: ['החיבור השמור למקור אומת בהצלחה', 'Saved source session verified successfully'],
    failed: ['ההתחברות למקור נכשלה. בדקו פרטי כניסה או צורך באימות נוסף.', 'Source sign-in failed. Check credentials or additional verification.'],
    blocked: ['האתר מציג אימות אבטחה של Cloudflare. הכניסה לא אומתה; נדרש אישור גישה ממנהל האתר או מקור ייבוא מורשה.', 'Cloudflare security verification blocked access. Sign-in is unverified; site authorization or an authorized import source is required.'],
};

// The kinds pipeline/crawler/access.classify_block reports. A challenge keeps the
// general "blocked" wording above.
const BLOCK_MESSAGES: Record<string, [string, string]> = {
    waf_rule: ['חוק אבטחה של Cloudflare באתר חוסם את הסורק (שגיאה 1020). רק מנהל האתר יכול לאשר גישה — ראו "גישה מאושרת על ידי בעל האתר" בהגדרות המקור.', 'A Cloudflare security rule blocks the crawler (error 1020). Only the site administrator can allow access — see "Access granted by the site owner" in the source settings.'],
    browser_signature: ['Cloudflare חוסם את הסורק לפי סוג הדפדפן (שגיאה 1010). רק מנהל האתר יכול לאשר גישה.', 'Cloudflare blocks the crawler by its browser signature (error 1010). Only the site administrator can allow access.'],
    ip_or_country: ['Cloudflare חוסם את כתובת השרת או את המדינה שלו. רק מנהל האתר יכול לאשר גישה.', 'Cloudflare blocks the server\'s address or country. Only the site administrator can allow access.'],
    forbidden: ['האתר מסרב לגישה (HTTP 403). נדרש אישור גישה מצד מנהל האתר.', 'The site refuses access (HTTP 403). The site administrator must allow access.'],
};

interface AuthEvent { state: string; block?: string; ray_id?: string }

function authEvent(line: string): AuthEvent | null {
    try {
        const value = JSON.parse(line);
        return value.event === 'source_auth' && Object.hasOwn(AUTH_MESSAGES, value.state) ? value : null;
    } catch { return null; }
}

export function latestAuthentication(raw: string, he: boolean): { state: string; message: string; rayId?: string } | null {
    let event: AuthEvent | null = null;
    for (const line of raw.split(/\r?\n|\r/)) event = authEvent(line) ?? event;
    if (!event) return null;
    const block = event.state === 'blocked' && event.block && Object.hasOwn(BLOCK_MESSAGES, event.block) ? BLOCK_MESSAGES[event.block] : null;
    const rayId = event.state === 'blocked' && /^[0-9a-f]{16}$/.test(event.ray_id || '') ? event.ray_id : undefined;
    const message = (block || AUTH_MESSAGES[event.state])[he ? 0 : 1];
    return { state: event.state, message: rayId ? `${message} (Ray ID: ${rayId})` : message, rayId };
}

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
        if (authEvent(line)) {
            out.push(latestAuthentication(line, he)!.message);
            previousBar = '';
            continue;
        }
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
