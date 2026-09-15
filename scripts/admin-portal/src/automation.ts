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

export function formatTime(epoch: number | null | undefined, lang: string): string {
    if (!epoch) return lang === 'he' ? 'טרם התקבל' : 'Not yet available';
    return new Date(epoch * 1000).toLocaleString(lang === 'he' ? 'he-IL' : 'en-US', { hour12: false });
}
