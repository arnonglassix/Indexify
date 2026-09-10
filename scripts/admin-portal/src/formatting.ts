export function displayDate(at?: number | null) {
    return at ? new Date(at * 1000).toLocaleString('he-IL') : '—';
}
