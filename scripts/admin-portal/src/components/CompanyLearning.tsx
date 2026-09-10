import { useCallback, useEffect, useState } from 'react';
import type { ApiKeys } from '../types';
import * as api from '../api';
import { errorMessage } from '../errors';
import { useI18n } from '../i18n';

export function CompanyLearning({ companyId, keys, query }: { companyId: string; keys: ApiKeys; query: string }) {
    const { lang } = useI18n();
    const [status, setStatus] = useState<api.LocalLearningStatus | null>(null);
    const [editing, setEditing] = useState(false);
    const [correctionQuery, setCorrectionQuery] = useState('');
    const [terms, setTerms] = useState('');
    const [accessory, setAccessory] = useState(false);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    const [saved, setSaved] = useState(false);
    const canManage = !!(keys.companyAdminKey || keys.superAdminKey || api.hasCatalogAccess());
    const refresh = useCallback(async () => {
        try { setStatus(await api.loadLocalLearning(keys, companyId)); setError(''); }
        catch (failure) { setError(errorMessage(failure)); }
    }, [keys, companyId]);
    useEffect(() => { if (canManage) void refresh(); }, [refresh, canManage]);
    if (!canManage) return null;

    return (
        <section className="automation-status" aria-label={lang === 'he' ? 'למידה מקומית' : 'Local learning'}>
            <div className="dashboard-toolbar">
                <div>
                    <h2 className="label">{lang === 'he' ? 'המודל המקומי' : 'Local model'}</h2>
                    {status && <p className="meta" data-testid="learning-status">{lang === 'he' ? `שאילתות שנלמדו: ${status.entries} | תיקונים: ${status.corrected_entries} | גרסה: ${status.revision}` : `Learned queries: ${status.entries} | Corrections: ${status.corrected_entries} | Version: ${status.revision}`}</p>}
                </div>
                <button className="btn ghost btn-xs" onClick={() => { setEditing(!editing); setCorrectionQuery(query); setSaved(false); }}>{lang === 'he' ? 'תיקון פירוש החיפוש' : 'Correct query interpretation'}</button>
            </div>
            {error && <p className="status-error" role="alert">{error}</p>}
            {saved && <p role="status">{lang === 'he' ? 'התיקון נשמר במודל המקומי של החברה' : 'Correction saved to the company local model'}</p>}
            {editing && <form onSubmit={async (event) => {
                event.preventDefault();
                const parsed = [...new Set(terms.split(',').map(item => item.trim()).filter(Boolean))];
                if (!parsed.length || parsed.length > 12) { setError(lang === 'he' ? 'יש להזין בין מונח אחד ל־12 מונחים' : 'Enter between 1 and 12 terms'); return; }
                setSaving(true); setSaved(false); setError('');
                try {
                    await api.correctLocalLearning(keys, companyId, { query: correctionQuery.trim(), terms: parsed, wants_accessory: accessory });
                    await refresh(); setSaved(true); setEditing(false); setTerms('');
                } catch (failure) { setError(errorMessage(failure)); }
                finally { setSaving(false); }
            }}>
                <div className="form-grid">
                    <label className="label">{lang === 'he' ? 'השאילתה לתיקון' : 'Query to correct'}<input className="input" required value={correctionQuery} onChange={event => setCorrectionQuery(event.target.value)} /></label>
                    <label className="label">{lang === 'he' ? 'מונחים מתוקנים, מופרדים בפסיקים' : 'Corrected terms, comma separated'}<input className="input" required value={terms} onChange={event => setTerms(event.target.value)} /></label>
                </div>
                <label className="inline"><input type="checkbox" checked={accessory} onChange={event => setAccessory(event.target.checked)} />{lang === 'he' ? 'בקשה לאביזר משלים' : 'Accessory request'}</label>
                <div className="inline" style={{ marginTop: 12 }}>
                    <button className="btn" disabled={saving}>{lang === 'he' ? 'שמור תיקון' : 'Save correction'}</button>
                    <button type="button" className="btn ghost" disabled={saving} onClick={() => setEditing(false)}>{lang === 'he' ? 'בטל' : 'Cancel'}</button>
                </div>
            </form>}
        </section>
    );
}
