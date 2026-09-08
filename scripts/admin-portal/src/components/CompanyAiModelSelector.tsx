import type { ReactNode } from 'react';
import { errorMessage } from '../errors';
import React, { useState, useEffect, useCallback } from 'react';
import type { ApiKeys, AiModelOption, AiProvider, CompanyAiConfig } from '../types';
import * as api from '../api';
import { Icon } from './icons';
import { useI18n } from '../i18n';

interface CompanyAiModelSelectorProps {
    companyId: string;
    companyName: string;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    autoHeal?: boolean;
    onAutoHealChange?: (val: boolean) => void;
    compact?: boolean;
}

const PROVIDER_METAS: Record<AiProvider, { icon: ReactNode; name: string; keyPrefix: string; placeholder: string; color: string; bg: string }> = {
    gemini: {
        icon: <Icon name="brain" size={18} />,
        name: 'Google Gemini',
        keyPrefix: 'AIzaSy',
        placeholder: 'AIzaSy... (או השאר ריק למפתח מערכת)',
        color: '#4338ca',
        bg: 'var(--accent-pastel)',
    },
    claude: {
        icon: <Icon name="theater" size={18} />,
        name: 'Anthropic Claude',
        keyPrefix: 'sk-ant',
        placeholder: 'sk-ant-... (או השאר ריק למפתח מערכת)',
        color: '#b45309',
        bg: 'var(--accent-peach-pastel)',
    },
    openai: {
        icon: <Icon name="globe" size={18} />,
        name: 'OpenAI GPT',
        keyPrefix: 'sk-',
        placeholder: 'sk-... (או השאר ריק למפתח מערכת)',
        color: '#047857',
        bg: 'var(--accent-emerald-pastel)',
    },
};

export const CompanyAiModelSelector: React.FC<CompanyAiModelSelectorProps> = ({
    companyId,
    companyName,
    keys,
    onToast,
    autoHeal,
    onAutoHealChange,
    compact = false,
}) => {
    const { lang, dir } = useI18n();

    const [models, setModels] = useState<AiModelOption[]>([]);
    const [config, setConfig] = useState<CompanyAiConfig | null>(null);
    const [selectedProvider, setSelectedProvider] = useState<AiProvider>('gemini');
    const [selectedModel, setSelectedModel] = useState<string>('gemini-3.8-flash');
    const [customApiKey, setCustomApiKey] = useState<string>('');
    const [showKey, setShowKey] = useState<boolean>(false);
    const [loading, setLoading] = useState<boolean>(false);
    const [saving, setSaving] = useState<boolean>(false);
    const [testing, setTesting] = useState<boolean>(false);
    const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);

    const loadData = useCallback(async () => {
        if (!companyId) return;
        setLoading(true);
        try {
            const [modelsRes, cfgRes] = await Promise.all([
                api.loadAiModels(keys),
                api.loadCompanyAiConfig(keys, companyId),
            ]);
            setModels(modelsRes);
            setConfig(cfgRes);
            setSelectedProvider(cfgRes.provider);
            setSelectedModel(cfgRes.model);
            setCustomApiKey(cfgRes.api_key || '');
        } catch (err: unknown) {
            console.error('Failed loading AI models/config:', err);
        } finally {
            setLoading(false);
        }
    }, [companyId, keys]);

    useEffect(() => { void loadData(); }, [loadData]);

    const availableForProvider = models.filter((m) => m.provider === selectedProvider);

    const handleProviderChange = (p: AiProvider) => {
        setSelectedProvider(p);
        const first = models.find((m) => m.provider === p);
        if (first) {
            setSelectedModel(first.model_id);
        }
        setTestResult(null);
    };

    const handleSave = async () => {
        setSaving(true);
        try {
            const saved = await api.saveCompanyAiConfig(keys, companyId, {
                provider: selectedProvider,
                model: selectedModel,
                api_key: customApiKey.trim() || null,
            });
            setConfig(saved);
            onToast(
                lang === 'he'
                    ? `הגדרות AI עודכנו: ${selectedModel} עבור ${companyName}`
                    : `AI config updated: ${selectedModel} for ${companyName}`,
                'success'
            );
        } catch (err: unknown) {
            onToast(`Save failed: ${errorMessage(err)}`, 'error');
        } finally {
            setSaving(false);
        }
    };

    const handleTest = async () => {
        setTesting(true);
        setTestResult(null);
        try {
            const res = await api.testAiConnection(keys, {
                provider: selectedProvider,
                model: selectedModel,
                api_key: customApiKey.trim() || null,
                company_id: companyId,
            });
            if (res.ok) {
                setTestResult({
                    ok: true,
                    message: lang === 'he' ? `✓ מחובר בהצלחה (${Math.round(res.latency_ms)}ms)` : `✓ Connected (${Math.round(res.latency_ms)}ms)`,
                });
            } else {
                setTestResult({
                    ok: false,
                    message: res.error || (lang === 'he' ? 'חיבור נכשל' : 'Connection failed'),
                });
            }
        } catch (err: unknown) {
            setTestResult({ ok: false, message: `Error: ${errorMessage(err)}` });
        } finally {
            setTesting(false);
        }
    };

    const currentModelMeta = models.find((m) => m.model_id === selectedModel);
    const providerMeta = PROVIDER_METAS[selectedProvider];

    return (
        <div
            className="card"
            style={{
                direction: dir,
                background: '#ffffff',
                borderRadius: '16px',
                border: '1.5px solid var(--accent-pastel)',
                padding: compact ? '18px' : '22px 26px',
                boxShadow: 'var(--shadow-sm)',
                marginBottom: '20px',
            }}
        >
            {/* 1. Header with Title & Active Status */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '18px', flexWrap: 'wrap', gap: '10px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <span style={{ fontSize: '24px' }}></span>
                    <div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                            <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 800, color: 'var(--ink)' }}>
                                {lang === 'he' ? 'הגדרת מודל AI ומפתחות לסחיבה וניתוח' : 'AI Model & Key Configuration'}
                            </h3>
                            {selectedModel.includes('3.8-flash') && (
                                <span
                                    style={{
                                        background: 'linear-gradient(135deg, #ede9fe 0%, #e0e7ff 100%)',
                                        color: '#4338ca',
                                        border: '1px solid rgba(99, 102, 241, 0.3)',
                                        borderRadius: '20px',
                                        padding: '2px 8px',
                                        fontSize: '11px',
                                        fontWeight: 800,
                                    }}
                                >
                                     {lang === 'he' ? 'הכי חדש 3.8 FLASH' : 'Latest 3.8 FLASH'}
                                </span>
                            )}
                        </div>
                        <p style={{ margin: '2px 0 0 0', fontSize: '12px', color: 'var(--muted)' }}>
                            {lang === 'he'
                                ? `בחר ספק, מודל ומפתח API עבור סחיבה חכמה, חילוץ סכמות ובוט ב${companyName}.`
                                : `Configure AI provider, model, and API key for smart crawling and bots in ${companyName}.`}
                        </p>
                    </div>
                </div>

                {config && (
                    <span className="chip" style={{ fontSize: '12px', fontWeight: 700 }}>
                        {PROVIDER_METAS[config.provider]?.icon} {config.model}
                    </span>
                )}
            </div>

            {/* UNIFIED FLOW: 1) Provider Choice -> 2) Model Dropdown -> 3) API Key */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                {/* STEP 1: בחירת ספק AI */}
                <div>
                    <label className="label" style={{ fontSize: '12px', fontWeight: 800, color: 'var(--ink)' }}>
                        1. {lang === 'he' ? 'בחירת ספק AI (Provider):' : 'Select AI Provider:'}
                    </label>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '10px', marginTop: '6px' }}>
                        {(['gemini', 'claude', 'openai'] as AiProvider[]).map((p) => {
                            const meta = PROVIDER_METAS[p];
                            const isSelected = selectedProvider === p;
                            return (
                                <button
                                    key={p}
                                    type="button"
                                    onClick={() => handleProviderChange(p)}
                                    style={{
                                        background: isSelected ? meta.bg : '#ffffff',
                                        border: isSelected ? `2px solid ${meta.color}` : '1.5px solid var(--card-border)',
                                        color: isSelected ? meta.color : 'var(--ink-secondary)',
                                        padding: '10px 14px',
                                        borderRadius: '12px',
                                        cursor: 'pointer',
                                        fontSize: '13px',
                                        fontWeight: 800,
                                        display: 'flex',
                                        alignItems: 'center',
                                        justifyContent: 'center',
                                        gap: '8px',
                                        transition: 'all 0.2s ease',
                                        boxShadow: isSelected ? '0 2px 10px rgba(0,0,0,0.06)' : 'none',
                                    }}
                                >
                                    <span style={{ fontSize: '18px' }}>{meta.icon}</span>
                                    <span>{meta.name}</span>
                                </button>
                            );
                        })}
                    </div>
                </div>

                {/* STEP 2: ואז בחירת מודל */}
                <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                        <label className="label" style={{ fontSize: '12px', fontWeight: 800, color: 'var(--ink)', margin: 0 }}>
                            2. {lang === 'he' ? 'בחירת מודל לסחיבה ולניתוח (Model Dropdown):' : 'Select AI Model (Dropdown):'}
                        </label>
                        <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                            {availableForProvider.length} {lang === 'he' ? 'דגמים זמינים' : 'models available'}
                        </span>
                    </div>
                    <select
                        className="select"
                        value={selectedModel}
                        onChange={(e) => {
                            setSelectedModel(e.target.value);
                            setTestResult(null);
                        }}
                        style={{
                            fontWeight: 700,
                            padding: '10px 14px',
                            borderRadius: '10px',
                            border: '1.5px solid var(--accent-pastel)',
                            width: '100%',
                        }}
                    >
                        {availableForProvider.map((m) => (
                            <option key={m.model_id} value={m.model_id}>
                                {m.name} ({m.badge}) {m.recommended ? '(מומלץ)' : ''}
                            </option>
                        ))}
                    </select>

                    {currentModelMeta && (
                        <div
                            style={{
                                fontSize: '12px',
                                color: '#475569',
                                background: '#f8fafc',
                                padding: '8px 12px',
                                borderRadius: '8px',
                                marginTop: '6px',
                                border: '1px solid #e2e8f0',
                            }}
                        >
                            <strong>{currentModelMeta.badge}:</strong> {currentModelMeta.description}
                        </div>
                    )}
                </div>

                {/* STEP 3: ואז מפתח API */}
                <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                        <label className="label" style={{ fontSize: '12px', fontWeight: 800, color: 'var(--ink)', margin: 0 }}>
                            3. {lang === 'he' ? `מפתח API עבור ${providerMeta.name}:` : `${providerMeta.name} API Key:`}
                        </label>
                        <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                            {customApiKey
                                ? (lang === 'he' ? 'מפתח פרטי של החברה' : 'Custom Company Key')
                                : (lang === 'he' ? 'ברירת מחדל של השרת (System Fallback)' : 'Server Environment Default')}
                        </span>
                    </div>
                    <div style={{ position: 'relative' }}>
                        <input
                            type={showKey ? 'text' : 'password'}
                            className="input"
                            placeholder={providerMeta.placeholder}
                            value={customApiKey}
                            onChange={(e) => {
                                setCustomApiKey(e.target.value);
                                setTestResult(null);
                            }}
                            style={{
                                width: '100%',
                                padding: '10px 14px',
                                paddingInlineEnd: '60px',
                                borderRadius: '10px',
                                direction: 'ltr',
                                fontFamily: 'JetBrains Mono, monospace',
                                fontSize: '13px',
                                border: '1.5px solid var(--accent-pastel)',
                            }}
                        />
                        <button
                            type="button"
                            onClick={() => setShowKey(!showKey)}
                            style={{
                                position: 'absolute',
                                top: '50%',
                                [dir === 'rtl' ? 'left' : 'right']: '12px',
                                transform: 'translateY(-50%)',
                                background: 'transparent',
                                border: 'none',
                                cursor: 'pointer',
                                fontSize: '12px',
                                fontWeight: 700,
                                color: 'var(--muted)',
                            }}
                        >
                            {showKey ? (lang === 'he' ? 'הסתר' : 'Hide') : (lang === 'he' ? 'הצג' : 'Show')}
                        </button>
                    </div>
                </div>

                {/* Optional Auto-Healing Toggle */}
                {typeof autoHeal === 'boolean' && onAutoHealChange && (
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '6px 0' }}>
                        <input
                            type="checkbox"
                            id="auto_heal_toggle_comp"
                            checked={autoHeal}
                            onChange={(e) => onAutoHealChange(e.target.checked)}
                            className="check"
                        />
                        <label htmlFor="auto_heal_toggle_comp" style={{ fontWeight: 700, color: 'var(--ink)', fontSize: '13px', cursor: 'pointer' }}>
                            {lang === 'he'
                                ? 'הפעל Auto-Healing אוטונומי בזמן סריקות שנכשלו (כיול CSS Selectors אוטומטי)'
                                : 'Enable Autonomous Auto-Healing on failed crawl runs (Self-calibrating Selectors)'}
                        </label>
                    </div>
                )}

                {/* STEP 4: כפתורי פעולה ובדיקת חיבור */}
                <div
                    style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        gap: '10px',
                        paddingTop: '10px',
                        borderTop: '1px solid var(--line)',
                    }}
                >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <button
                            type="button"
                            className="btn ghost"
                            onClick={handleTest}
                            disabled={testing}
                            style={{ padding: '8px 16px', fontSize: '13px', fontWeight: 800 }}
                        >
                            {testing ? '...' : (lang === 'he' ? 'בדוק חיבור מודל' : 'Test Connection')}
                        </button>

                        {testResult && (
                            <span
                                style={{
                                    fontSize: '12px',
                                    fontWeight: 800,
                                    color: testResult.ok ? 'var(--accent-emerald)' : 'var(--accent-rose)',
                                    background: testResult.ok ? 'var(--accent-emerald-pastel)' : 'var(--accent-rose-pastel)',
                                    padding: '5px 12px',
                                    borderRadius: '16px',
                                }}
                            >
                                {testResult.message}
                            </span>
                        )}
                    </div>

                    <button
                        type="button"
                        className="btn"
                        onClick={handleSave}
                        disabled={saving || loading}
                        style={{ padding: '8px 22px', fontSize: '13px', fontWeight: 800 }}
                    >
                        {saving ? '...' : (lang === 'he' ? 'שמור מודל לחברה' : 'Save Model Settings')}
                    </button>
                </div>
            </div>
        </div>
    );
};
