import { errorMessage } from '../errors';
import { useState, useEffect, useCallback } from 'react';
import type { Company, ApiKeys } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';

interface CompanySecurityProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

export function CompanySecurity({ company, keys, onToast }: CompanySecurityProps) {
    const { t, lang, dir } = useI18n();
    const [ipEnabled, setIpEnabled] = useState(false);
    const [ipList, setIpList] = useState('');
    const [apiKeysInput, setApiKeysInput] = useState('');
    const [busy, setBusy] = useState(false);

    const load = useCallback(async () => {
        setBusy(true);
        try {
            const data = await api.loadCompanySecurity(keys, company.company_id);
            setIpEnabled(data.ip_allowlist_enabled);
            setIpList((data.ip_allowlist || []).join(', '));
            setApiKeysInput('');
            onToast(lang === 'he' ? 'הגדרות אבטחה נטענו בהצלחה' : 'Security settings loaded', 'success');
        } catch (err: unknown) {
            onToast(`Load failed: ${errorMessage(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    }, [keys, company.company_id, onToast, lang]);

    useEffect(() => {
        load();
    }, [load]);

    const save = async () => {
        setBusy(true);
        try {
            const data = await api.saveCompanySecurity(keys, company.company_id, {
                api_keys: apiKeysInput.trim() || null,
                ip_allowlist_enabled: ipEnabled,
                ip_allowlist: ipList.trim() || null,
            });
            setIpEnabled(data.ip_allowlist_enabled);
            setIpList((data.ip_allowlist || []).join(', '));
            setApiKeysInput('');
            onToast(lang === 'he' ? 'הגדרות אבטחה נשמרו בהצלחה' : 'Security settings saved', 'success');
        } catch (err: unknown) {
            onToast(`Save failed: ${errorMessage(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div style={{ direction: dir }}>
            <div className="section-title">
                🔐 {lang === 'he' ? `אבטחה והרשאות רשת: ${company.name}` : `Company Security: ${company.name}`}
            </div>

            <div className="card" style={{ marginBottom: 16 }}>
                <div className="label">
                    {lang === 'he' ? 'מפתחות API מורשים (מופרדים בפסיק)' : 'API Keys (comma-separated)'}
                </div>
                <input
                    className="input"
                    placeholder="hc_live_..., hc_admin_..."
                    value={apiKeysInput}
                    onChange={(e) => setApiKeysInput(e.target.value)}
                    style={{ direction: 'ltr', fontFamily: 'JetBrains Mono, monospace' }}
                />
            </div>

            <div className="card" style={{ marginBottom: 16 }}>
                <div className="inline" style={{ marginBottom: 10 }}>
                    <input
                        type="checkbox"
                        className="check"
                        checked={ipEnabled}
                        onChange={(e) => setIpEnabled(e.target.checked)}
                        id="cIpEnable"
                    />
                    <label htmlFor="cIpEnable" style={{ fontWeight: 800, color: 'var(--ink)' }}>
                        {lang === 'he' ? 'הפעל סינון כתובות IP מורשות (IP Allowlist)' : 'Enable IP Allowlist Filter'}
                    </label>
                </div>
                <div className="label">
                    {lang === 'he' ? 'כתובות IP מורשות (מופרדות בפסיק)' : 'Allowed IP Addresses (comma-separated)'}
                </div>
                <input
                    className="input"
                    placeholder="10.0.0.1, 192.168.1.0/24, ..."
                    value={ipList}
                    onChange={(e) => setIpList(e.target.value)}
                    disabled={!ipEnabled}
                    style={{ direction: 'ltr', fontFamily: 'JetBrains Mono, monospace' }}
                />
            </div>

            <div className="inline" style={{ gap: '10px' }}>
                <button className="btn" onClick={save} disabled={busy}>
                    {busy ? '...' : t.btnSave}
                </button>
                <button className="btn ghost" onClick={load} disabled={busy}>
                    {t.btnRefresh}
                </button>
            </div>
        </div>
    );
}
