/** The one way the portal writes a moment in time. `epoch` is in seconds. */
export interface DateTimeOptions {
    /** What to show when there is no moment (default a dash). */
    empty?: string;
    /** Month, day and minutes only, for a value that is always recent. */
    short?: boolean;
}

export function formatDateTime(epoch: number | null | undefined, lang: string, options: DateTimeOptions = {}): string {
    if (!epoch) return options.empty ?? '—';
    const locale = lang === 'he' ? 'he-IL' : 'en-US';
    const date = new Date(epoch * 1000);
    return options.short
        ? date.toLocaleString(locale, { hour12: false, month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
        : date.toLocaleString(locale, { hour12: false });
}

/** For screens that only exist in Hebrew (the operations and quality screens). */
export function displayDate(at?: number | null) {
    return formatDateTime(at, 'he');
}
