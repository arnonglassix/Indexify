import { useCallback } from 'react';
import type { ApiKeys } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';

type Toast = (msg: string, type: 'info' | 'success' | 'error') => void;

/** Removes, restores, edits or reverts a page or product, says what happened, and lets
 *  the screen refresh what it shows. Rejects when the change was not saved, so an open
 *  editor can stay open with what was typed. */
export function useCuration(keys: ApiKeys, companyId: string, onToast: Toast, afterChange?: () => unknown) {
    const { lang } = useI18n();
    return useCallback(async (request: api.CurationRequest) => {
        const he = lang === 'he';
        try {
            const result = await api.curateItem(keys, companyId, request);
            const done = {
                remove: he ? 'הוסר מהחיפוש' : 'Removed from search',
                restore: he ? 'שוחזר לחיפוש' : 'Restored to search',
                edit: he ? 'העריכה נשמרה' : 'Edit saved',
                revert: he ? 'העריכה בוטלה' : 'Edit reverted',
            }[request.action];
            if (result.deferred) onToast(`${done}. ${result.message || ''}`, 'info');
            else if (result.published === false) onToast(`${done}, ${he ? 'אך עדכון החיפוש נכשל' : 'but updating search failed'}: ${result.ingest?.error || ''}`, 'error');
            else onToast(done, 'success');
            await afterChange?.();
        } catch (err) {
            onToast(err instanceof Error ? err.message : String(err), 'error');
            throw err;
        }
    }, [keys, companyId, onToast, afterChange, lang]);
}
