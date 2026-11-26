// How the automation's states and events are named on every screen that shows them.
const phases: Record<string, [string, string]> = {
    queued: ['ממתין בתור', 'Queued'],
    crawling: ['אוסף מוצרים', 'Collecting products'],
    healing: ['מתקן מקור', 'Repairing source'],
    validating: ['בודק איכות', 'Checking quality'],
    ingesting: ['טוען לחיפוש', 'Loading search index'],
    publishing: ['מפרסם קטלוג', 'Publishing catalog'],
    interrupted: ['הריצה נקטעה', 'Interrupted'],
    quality_failed: ['בדיקת האיכות נכשלה', 'Quality check failed'],
    publish_held: ['ממתין לאישור פרסום', 'Waiting for publish approval'],
    failed: ['הריצה נכשלה', 'Failed'],
    completed: ['הושלם', 'Completed'],
    success: ['הושלם', 'Completed'],
    cancelled: ['בוטל', 'Cancelled'],
    stopping: ['עוצר', 'Stopping'],
    idle: ['אין ריצה פעילה', 'Idle'],
};

export function phaseLabel(phase: string | null | undefined, lang: string): string {
    const labels = phases[phase || 'idle'];
    return labels ? labels[lang === 'he' ? 0 : 1] : String(phase);
}

// An automation job event in words; an event not listed here is shown as it is.
const events: Record<string, [string, string]> = {
    queued: ['נכנס לתור', 'Queued'],
    crawling: ['סחיבה התחילה', 'Crawl started'],
    finished: ['הסחיבה הסתיימה', 'Crawl finished'],
    ingesting: ['טוען לחיפוש', 'Loading into search'],
    ready: ['נכנס לחיפוש', 'In search'],
    ingest_failed: ['הטעינה לחיפוש נכשלה', 'Loading into search failed'],
    quality_failed: ['איכות הקטלוג נמוכה מדי', 'Catalog quality too low'],
    blocked: ['נחסם', 'Blocked'],
    interrupted: ['נקטע', 'Interrupted'],
    healing: ['תיקון אוטומטי', 'Self-healing'],
    heal_recrawl: ['סחיבה חוזרת אחרי תיקון', 'Re-crawl after healing'],
    watchdog_kill: ['סחיבה תקועה נעצרה', 'Stuck crawl stopped'],
    watchdog_retry_scheduled: ['נקבע ניסיון חוזר', 'Retry scheduled'],
    calibration_notes_checked: ['הערות הכיול נבדקו', 'Calibration notes checked'],
    search_quality_checked: ['איכות החיפוש נבדקה', 'Search quality checked'],
    search_quality_dropped: ['איכות החיפוש ירדה', 'Search quality dropped'],
    publish_held: ['הפרסום עוכב לאישור', 'Held for approval'],
    publish_approved: ['הפרסום אושר', 'Publish approved'],
    publish_discarded: ['הסחיבה נדחתה', 'Crawl discarded'],
};

export function eventLabel(event: string, lang: string): string {
    const labels = events[event];
    return labels ? labels[lang === 'he' ? 0 : 1] : event;
}

// What an ingest did to the searchable data: [key in its `changes`, Hebrew, English].
export const CHANGE_LABELS: [string, string, string][] = [
    ['added', 'נוספו', 'Added'],
    ['updated', 'עודכנו', 'Updated'],
    ['removed', 'הוסרו', 'Removed'],
    ['unchanged', 'ללא שינוי', 'Unchanged'],
    ['repeated_sections_dropped', 'כפילויות שסוננו', 'Duplicates filtered'],
];

// The server writes some of its own messages in English (it also writes for logs and
// for other clients); the ones a person meets on a screen are said here in their words.
const serverMessages: [RegExp, [string, string]][] = [
    [/^No valid products or pages to ingest$/i, ['לא נאסף תוכן תקין להעברה לחיפוש.', 'No valid products or pages to ingest']],
    [/^Worker restarted before this job completed/i, ['השרת הופעל מחדש לפני שהריצה הסתיימה. אפשר להפעיל אותה שוב.', 'The server restarted before this run finished. You can start it again.']],
];

export function serverMessage(message: string, lang: string): string {
    const found = serverMessages.find(([pattern]) => pattern.test(message));
    return found ? found[1][lang === 'he' ? 0 : 1] : message;
}

// A company's state as the status screens name it.
const companyStates: Record<string, [string, string]> = {
    healthy: ['תקין', 'Healthy'],
    attention: ['דורש בדיקה', 'Needs attention'],
    unavailable: ['המידע אינו זמין', 'Unavailable'],
};

export function companyStatusLabel(status: string, lang: string): string {
    const labels = companyStates[status];
    return labels ? labels[lang === 'he' ? 0 : 1] : status;
}
