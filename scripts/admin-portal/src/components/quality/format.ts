import type { QualityCase, QualityRun } from '../../portalApi';

export const percent = (value: number | null | undefined) => value == null ? '—' : `${Math.round(value * 10) / 10}%`;

/** A run recorded before scores existed is summarised by its top-five rate. */
export const runScore = (run: QualityRun) => run.score ?? run.hit_at_5;

export const isAddress = (value: string) => /^https?:\/\//i.test(value.trim());

export function kindLabel(docType: string, he: boolean) {
    if (docType === 'page') return he ? 'דף' : 'Page';
    if (docType === 'media') return he ? 'מדיה' : 'Media';
    return he ? 'מוצר' : 'Product';
}

export function originLabel(origin: string | undefined, he: boolean) {
    switch (origin) {
        case 'suggested': return he ? 'הוצע ע״י AI' : 'Suggested by AI';
        case 'imported': return he ? 'יובא מקובץ' : 'Imported';
        case 'titles': return he ? 'מכותרת' : 'From a title';
        case 'empty': return he ? 'מחיפוש ללא תוצאה' : 'From an empty search';
        default: return he ? 'ידני' : 'Manual';
    }
}

/** A spreadsheet of the saved questions, in the columns the import reads back. The BOM
 *  makes Excel open the Hebrew as UTF-8. */
export function downloadCases(cases: QualityCase[], companyId: string, he: boolean) {
    const cell = (value: string) => `"${value.replace(/"/g, '""')}"`;
    const header = he ? ['שאלה', 'תשובה צפויה', 'עובדות מפתח'] : ['question', 'expected', 'key facts'];
    const rows = cases.map(c => [c.query, c.expected, (c.answer || '').split('\n').filter(Boolean).join(' | ')]);
    const text = '﻿' + [header, ...rows].map(row => row.map(cell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `quality-${companyId}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
}
