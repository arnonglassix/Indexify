import { errorMessage } from '../errors';
import { useState, useEffect, useCallback } from 'react';
import type { ApiKeys } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { PageHeader } from './PageHeader';

interface GlobalSecurityProps {
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

export function GlobalSecurity({ keys, onToast }: GlobalSecurityProps) {
    const { t, lang, dir } = useI18n();
    const [enabled, setEnabled] = useState(false);
    const [ipList, setIpList] = useState('');
    const [busy, setBusy] = useState(false);

    const load = useCallback(async () => {
        setBusy(true);
        try {
            const data = await api.loadGlobalSecurity(keys);
            setEnabled(data.ip_allowlist_enabled);
            setIpList((data.ip_allowlist || []).join(','));
            onToast(
                lang === 'he'
                    ? `אבטחה גלובלית נטענה. כתובת IP של הלקוח: ${data.client_ip || 'לא ידוע'}`
                    : `Global security loaded. Client IP: ${data.client_ip || 'unknown'}`,
                'success'
            );
        } catch (err: unknown) {
            onToast(`Load failed: ${errorMessage(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    }, [keys, onToast, lang]);

    useEffect(() => {
        load();
    }, [load]);

    const save = async () => {
        setBusy(true);
        try {
            const data = await api.saveGlobalSecurity(keys, {
                ip_allowlist_enabled: enabled,
                ip_allowlist: ipList.trim() || null,
            });
            setEnabled(data.ip_allowlist_enabled);
            setIpList((data.ip_allowlist || []).join(','));
            onToast(lang === 'he' ? 'הגדרות אבטחה גלובליות נשמרו' : 'Global security settings saved', 'success');
        } catch (err: unknown) {
            onToast(`Save failed: ${errorMessage(err)}`, 'error');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div style={{ direction: dir }}>
            <PageHeader title={lang === 'he' ? 'אבטחה גלובלית' : 'Global security'} subtitle={lang === 'he' ? 'הגבלות גישה שחלות על כל החברות.' : 'Access limits that apply to every company.'} />
            <div className="card" style={{ marginBottom: 16 }}>
                <div className="inline" style={{ marginBottom: 10 }}>
                    <input
                        type="checkbox"
                        className="check"
                        checked={enabled}
                        onChange={(e) => setEnabled(e.target.checked)}
                        id="gIpEnable"
                    />
                    <label htmlFor="gIpEnable" style={{ fontWeight: 800, color: 'var(--ink)' }}>
                        {lang === 'he' ? 'הפעל סינון כתובות IP גלובלי (Global IP Allowlist)' : 'Enable Global IP Allowlist'}
                    </label>
                </div>
                <div className="label">
                    {lang === 'he' ? 'כתובות IP מורשות ברמת השרת (מופרדות בפסיק)' : 'Allowed IPs (comma-separated)'}
                </div>
                <input
                    className="input"
                    placeholder="10.0.0.1, 192.168.1.0/24, ..."
                    value={ipList}
                    onChange={(e) => setIpList(e.target.value)}
                    disabled={!enabled}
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
