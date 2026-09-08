import { errorMessage } from '../errors';
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
    getAiConfig,
    saveAiConfig,
    testGeminiKey,
    diagnoseUrlWithGemini,
    applyHealedVendorRules,
    preCrawlProbeSite,
    testSiteLogin,
    applySiteRecipe,
    type AiConfigData,
    type AiDiagnosisResult,
    type SiteRecipeData,
    type AuthConfigPayload,
} from '../api';
import type { ApiKeys } from '../types';
import { CompanyAiModelSelector } from './CompanyAiModelSelector';

interface SmartAiCrawlerProps {
    currentCompanyId: string;
    onVendorUpdated?: () => void;
    companyName?: string;
    keys?: ApiKeys;
    onToast?: (msg: string, type: 'info' | 'success' | 'error') => void;
}

export const SmartAiCrawler: React.FC<SmartAiCrawlerProps> = ({
    currentCompanyId,
    onVendorUpdated,
    companyName = '',
    keys,
    onToast,
}) => {
    // Current company or global scope
    const companyScope = currentCompanyId || 'כללי';
    // Admin endpoints require auth headers; fall back to empty keys when unset.
    const resolvedKeys = useMemo<ApiKeys>(() => keys || { apiKey: '', companyEndpointKey: '', superAdminKey: '', companyAdminKey: '' }, [keys]);
    // Config State
    const [apiKey, setApiKey] = useState('');
    const [model, setModel] = useState('gemini-3.8-flash');
    const [autoHeal, setAutoHeal] = useState(true);
    const [configData, setConfigData] = useState<AiConfigData | null>(null);
    const [savingConfig, setSavingConfig] = useState(false);
    const [configSuccess, setConfigSuccess] = useState('');

    // Test Key State
    const [testingKey, setTestingKey] = useState(false);
    const [testResult, setTestResult] = useState<{ ok: boolean; message: string; latency?: number } | null>(null);

    // Pre-Crawl Probing & Calibration State
    const [probeVendor, setProbeVendor] = useState('custom_catalog');
    const [probeUrl, setProbeUrl] = useState('https://example.com/catalog');
    const [probeDomain, setProbeDomain] = useState('auto');
    const [authEnabled, setAuthEnabled] = useState(false);
    const [loginUrl, setLoginUrl] = useState('');
    const [authUsername, setAuthUsername] = useState('');
    const [authPassword, setAuthPassword] = useState('');
    const [probing, setProbing] = useState(false);
    const [probeError, setProbeError] = useState('');
    const [probeRecipe, setProbeRecipe] = useState<SiteRecipeData | null>(null);
    const [testingLogin, setTestingLogin] = useState(false);
    const [loginTestResult, setLoginTestResult] = useState<{ ok: boolean; message: string } | null>(null);
    const [applyingRecipe, setApplyingRecipe] = useState(false);
    const [recipeSuccess, setRecipeSuccess] = useState('');

    // Sandbox / Diagnostic State
    const [diagVendor, setDiagVendor] = useState('roborock');
    const [diagUrl, setDiagUrl] = useState('https://us.roborock.com/products/roborock-qrevo-s');
    const [diagnosing, setDiagnosing] = useState(false);
    const [diagnosisError, setDiagnosisError] = useState('');
    const [diagnosisResult, setDiagnosisResult] = useState<AiDiagnosisResult | null>(null);
    const [savingRules, setSavingRules] = useState(false);
    const [saveRulesSuccess, setSaveRulesSuccess] = useState('');

    const loadConfig = useCallback(async () => {
        try {
            const res = await getAiConfig(resolvedKeys);
            setConfigData(res);
            setModel(res.gemini_model || 'gemini-2.5-flash');
            setAutoHeal(res.auto_heal_enabled);
        } catch (err: unknown) {
            console.error('Failed loading AI config:', err);
        }
    }, [resolvedKeys]);

    useEffect(() => { void loadConfig(); }, [loadConfig]);

    async function handleSaveConfig(e: React.FormEvent) {
        e.preventDefault();
        setSavingConfig(true);
        setConfigSuccess('');
        try {
            await saveAiConfig(resolvedKeys, {
                gemini_api_key: apiKey || (configData?.masked_key ? '' : apiKey),
                gemini_model: model,
                auto_heal_enabled: autoHeal,
            });
            setConfigSuccess('הגדרות Gemini AI נשמרו בהצלחה!');
            setApiKey('');
            await loadConfig();
        } catch (err: unknown) {
            alert('שגיאה בשמירת הגדרות: ' + errorMessage(err));
        } finally {
            setSavingConfig(false);
        }
    }

    async function handleTestConnection() {
        setTestingKey(true);
        setTestResult(null);
        try {
            const res = await testGeminiKey(resolvedKeys, {
                gemini_api_key: apiKey || undefined,
                gemini_model: model,
            });
            if (res.ok) {
                setTestResult({
                    ok: true,
                    message: `חיבור תקין ל-Gemini! תגובה: "${res.response}"`,
                    latency: res.latency_ms,
                });
            } else {
                setTestResult({
                    ok: false,
                    message: `שגיאת חיבור: ${res.error}`,
                    latency: res.latency_ms,
                });
            }
        } catch (err: unknown) {
            setTestResult({
                ok: false,
                message: `שגיאה בבדיקת חיבור: ${errorMessage(err)}`,
            });
        } finally {
            setTestingKey(false);
        }
    }

    void handleSaveConfig;
    void handleTestConnection;
    void savingConfig;
    void configSuccess;
    void testingKey;
    void testResult;

    async function handleApplyRules() {
        if (!diagnosisResult) return;
        setSavingRules(true);
        setSaveRulesSuccess('');
        try {
            const diag = diagnosisResult.diagnosis;
            await applyHealedVendorRules(resolvedKeys, {
                vendor_name: diagnosisResult.vendor,
                start_urls: diag.recommended_start_urls,
                use_playwright: diag.use_playwright,
                product_keywords: diag.product_keywords,
                custom_selectors: diag.custom_selectors,
                company_id: currentCompanyId || undefined,
            });
            setSaveRulesSuccess('חוקי הסחיבה נשמרו לאינדקס החברה');
            onVendorUpdated?.();
            onToast?.(companyName ? `חוקים נשמרו עבור ${companyName}` : 'חוקי סחיבה נשמרו', 'success');
        } catch (err: unknown) {
            const message = err instanceof Error ? errorMessage(err) : 'שמירת חוקים נכשלה';
            onToast?.(message, 'error');
        } finally {
            setSavingRules(false);
        }
    }

    async function handleRunDiagnosis() {
        if (!diagUrl.trim()) return;
        setDiagnosing(true);
        setDiagnosisError('');
        setDiagnosisResult(null);
        setSaveRulesSuccess('');
        try {
            const res = await diagnoseUrlWithGemini(resolvedKeys, {
                vendor_name: diagVendor,
                url: diagUrl.trim(),
                gemini_api_key: apiKey || undefined,
                company_id: currentCompanyId || undefined,
            });
            setDiagnosisResult(res);
        } catch (err: unknown) {
            setDiagnosisError(errorMessage(err) || 'ניתוח הדף ע״י Gemini נכשל');
        } finally {
            setDiagnosing(false);
        }
    }

    async function handleRunProbe() {
        if (!probeUrl.trim()) return;
        setProbing(true);
        setProbeError('');
        setProbeRecipe(null);
        setRecipeSuccess('');
        setLoginTestResult(null);
        try {
            const authPayload: AuthConfigPayload | undefined = authEnabled && loginUrl.trim() ? {
                auth_mode: 'form',
                login_url: loginUrl.trim(),
                username: authUsername.trim(),
                password: authPassword.trim(),
            } : undefined;

            const res = await preCrawlProbeSite(resolvedKeys, {
                url: probeUrl.trim(),
                vendor_name: probeVendor.trim(),
                domain_type: probeDomain === 'auto' ? undefined : probeDomain,
                auth_config: authPayload,
                gemini_api_key: apiKey || undefined,
                company_id: currentCompanyId || undefined,
            });
            setProbeRecipe(res.recipe);
        } catch (err: unknown) {
            setProbeError(errorMessage(err) || 'חקירת האתר נכשלה');
        } finally {
            setProbing(false);
        }
    }

    async function handleTestLoginSubmit() {
        if (!loginUrl.trim() || !authUsername.trim()) return;
        setTestingLogin(true);
        setLoginTestResult(null);
        try {
            const res = await testSiteLogin(resolvedKeys, {
                vendor_name: probeVendor.trim(),
                auth_config: {
                    auth_mode: 'form',
                    login_url: loginUrl.trim(),
                    username: authUsername.trim(),
                    password: authPassword.trim(),
                },
            });
            setLoginTestResult({
                ok: res.ok,
                message: res.message || 'ההתחברות הצליחה!',
            });
        } catch (err: unknown) {
            setLoginTestResult({
                ok: false,
                message: `שגיאת התחברות: ${errorMessage(err)}`,
            });
        } finally {
            setTestingLogin(false);
        }
    }

    async function handleApplyProbeRecipe() {
        if (!probeRecipe) return;
        setApplyingRecipe(true);
        setRecipeSuccess('');
        try {
            await applySiteRecipe(resolvedKeys, {
                vendor_name: probeVendor.trim(),
                target_url: probeUrl.trim(),
                recipe: probeRecipe,
                company_id: currentCompanyId || undefined,
            });
            setRecipeSuccess(`מתכון הסחיבה של Gemini הוחל בהצלחה ונשמר ב-config עבור "${probeVendor}"!`);
            if (onVendorUpdated) {
                onVendorUpdated();
            }
        } catch (err: unknown) {
            alert('שגיאה בשמירת מתכון הסחיבה: ' + errorMessage(err));
        } finally {
            setApplyingRecipe(false);
        }
    }

    return (
        <div style={{ padding: '24px', maxWidth: '1200px', margin: '0 auto', direction: 'rtl' }}>
            {/* Header Banner */}
            <div
                style={{
                    background: 'linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #311042 100%)',
                    borderRadius: '16px',
                    padding: '28px',
                    color: '#fff',
                    marginBottom: '28px',
                    boxShadow: '0 10px 25px -5px rgba(0, 0, 0, 0.3)',
                    border: '1px solid rgba(255, 255, 255, 0.1)',
                }}
            >
                <div style={{ display: 'flex', alignItems: 'center', gap: '14px', marginBottom: '10px' }}>
                    <span style={{ fontSize: '32px' }}>🤖</span>
                    <h1 style={{ margin: 0, fontSize: '26px', fontWeight: 800, letterSpacing: '-0.5px' }}>
                        HOLYCOW AI Smart Crawler & Auto-Healing
                    </h1>
                    <span
                        style={{
                            background: 'rgba(99, 102, 241, 0.25)',
                            color: '#a5b4fc',
                            padding: '4px 12px',
                            borderRadius: '20px',
                            fontSize: '12px',
                            fontWeight: 700,
                            border: '1px solid rgba(99, 102, 241, 0.4)',
                        }}
                    >
                        Google Gemini 3.7 Flash
                    </span>
                    <span
                        style={{
                            background: 'rgba(16, 185, 129, 0.2)',
                            color: '#6ee7b7',
                            padding: '4px 12px',
                            borderRadius: '20px',
                            fontSize: '12px',
                            fontWeight: 700,
                            border: '1px solid rgba(16, 185, 129, 0.3)',
                        }}
                    >
                        מרחב: {companyScope}
                    </span>
                </div>
                <p style={{ margin: 0, fontSize: '15px', color: '#cbd5e1', lineHeight: '1.6', maxWidth: '850px' }}>
                    מנוע סחיבה חכם ואדפטיבי: במקרה של כישלון בסחיבת קטלוג או שינוי מבנה האתר, מודל ה-AI מפענח את ה-DOM בזמן אמת, מייצר חוקי חילוץ (CSS Selectors) ומעדכן אוטומטית את הגדרות היצרן לפעמים הבאות.
                </p>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '24px', alignItems: 'start' }}>
                {/* Panel 1: Unified AI Model & Key Configuration */}
                <CompanyAiModelSelector
                    companyId={currentCompanyId}
                    companyName={companyName || companyScope}
                    keys={keys || { apiKey: '', companyEndpointKey: '', superAdminKey: '', companyAdminKey: '' }}
                    onToast={onToast || ((msg) => alert(msg))}
                    autoHeal={autoHeal}
                    onAutoHealChange={setAutoHeal}
                />


                {/* Panel 2: Live AI Diagnostic Sandbox */}
                <div
                    style={{
                        background: '#ffffff',
                        borderRadius: '14px',
                        padding: '24px',
                        border: '1px solid #e2e8f0',
                        boxShadow: '0 4px 6px -1px rgba(0,0,0,0.05)',
                    }}
                >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '20px' }}>
                        <span style={{ fontSize: '20px' }}>🔬</span>
                        <h2 style={{ margin: 0, fontSize: '18px', fontWeight: 700, color: '#0f172a' }}>
                            מעבדת דיאגנוסטיקה חיה (AI Sandbox)
                        </h2>
                    </div>

                    <p style={{ margin: '0 0 16px 0', fontSize: '13px', color: '#64748b', lineHeight: '1.5' }}>
                        הדבק קישור לדף מוצר או קטלוג. ה-AI ינתח את ה-DOM, יזהה את השדות (שם, מק"ט, מחיר, תמונה, מפרט) וייצר כללי סחיבה אופטימליים.
                    </p>

                    <div style={{ marginBottom: '14px' }}>
                        <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#334155', marginBottom: '6px' }}>
                            שם יצרן / ספק:
                        </label>
                        <input
                            type="text"
                            value={diagVendor}
                            onChange={(e) => setDiagVendor(e.target.value)}
                            placeholder="לדוגמה: roborock, bambulab, Brady"
                            style={{
                                width: '100%',
                                padding: '10px 14px',
                                borderRadius: '8px',
                                border: '1px solid #cbd5e1',
                                fontSize: '14px',
                                boxSizing: 'border-box',
                            }}
                        />
                    </div>

                    <div style={{ marginBottom: '18px' }}>
                        <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#334155', marginBottom: '6px' }}>
                            כתובת URL לניתוח:
                        </label>
                        <input
                            type="url"
                            value={diagUrl}
                            onChange={(e) => setDiagUrl(e.target.value)}
                            placeholder="https://..."
                            style={{
                                width: '100%',
                                padding: '10px 14px',
                                borderRadius: '8px',
                                border: '1px solid #cbd5e1',
                                fontSize: '14px',
                                boxSizing: 'border-box',
                                direction: 'ltr',
                                textAlign: 'left',
                            }}
                        />
                    </div>

                    <button
                        type="button"
                        onClick={handleRunDiagnosis}
                        disabled={diagnosing || !diagUrl.trim()}
                        style={{
                            width: '100%',
                            background: 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%)',
                            color: '#fff',
                            border: 'none',
                            padding: '12px 18px',
                            borderRadius: '8px',
                            fontSize: '15px',
                            fontWeight: 700,
                            cursor: 'pointer',
                            opacity: diagnosing ? 0.7 : 1,
                            boxShadow: '0 4px 12px rgba(124, 58, 237, 0.25)',
                        }}
                    >
                        {diagnosing ? '✨ Gemini מנתח את הדף...' : '✨ נתח אתר והפק כללי סחיבה'}
                    </button>

                    {diagnosisError && (
                        <div
                            style={{
                                marginTop: '16px',
                                padding: '12px 14px',
                                borderRadius: '8px',
                                fontSize: '13px',
                                background: '#fef2f2',
                                color: '#991b1b',
                                border: '1px solid #fecaca',
                            }}
                        >
                            <strong>שגיאה בניתוח:</strong> {diagnosisError}
                        </div>
                    )}
                </div>
            </div>

            {/* Panel 3: Pre-Crawl Probing & Authentication Settings */}
            <div
                style={{
                    marginTop: '28px',
                    background: '#ffffff',
                    borderRadius: '16px',
                    padding: '28px',
                    border: '1px solid #e2e8f0',
                    boxShadow: '0 4px 6px -1px rgba(0,0,0,0.05)',
                }}
            >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <span style={{ fontSize: '24px' }}>🕷️</span>
                        <div>
                            <h2 style={{ margin: 0, fontSize: '18px', fontWeight: 800, color: '#0f172a' }}>
                                חקירה, כיול והתאמה מקדימה לפני סחיבה (AI Pre-Crawl Probe & Auth)
                            </h2>
                            <p style={{ margin: '4px 0 0 0', fontSize: '13px', color: '#64748b' }}>
                                ה-AI יסרוק את דף היעד, יזהה את סוג הקטלוג (רופאים / חלקי רכב / בטיחות / מסחר), יאתר דפדוף ומבנה כניסה, וייצר מתכון סחיבה מושלם.
                            </p>
                        </div>
                    </div>
                    <span style={{ background: '#e0e7ff', color: '#4338ca', padding: '6px 14px', borderRadius: '20px', fontSize: '12px', fontWeight: 700 }}>
                        Powered by Gemini 3.7 Flash
                    </span>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '16px', marginBottom: '16px' }}>
                    <div>
                        <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#334155', marginBottom: '6px' }}>
                            כתובת URL של האתר / קטלוג:
                        </label>
                        <input
                            type="url"
                            value={probeUrl}
                            onChange={(e) => setProbeUrl(e.target.value)}
                            placeholder="https://example.com/doctors"
                            style={{
                                width: '100%',
                                padding: '10px 14px',
                                borderRadius: '8px',
                                border: '1px solid #cbd5e1',
                                fontSize: '14px',
                                boxSizing: 'border-box',
                                direction: 'ltr',
                            }}
                        />
                    </div>

                    <div>
                        <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#334155', marginBottom: '6px' }}>
                            שם מזהה לקטלוג / יצרן:
                        </label>
                        <input
                            type="text"
                            value={probeVendor}
                            onChange={(e) => setProbeVendor(e.target.value)}
                            placeholder="לדוגמה: doctors_directory, auto_parts_il"
                            style={{
                                width: '100%',
                                padding: '10px 14px',
                                borderRadius: '8px',
                                border: '1px solid #cbd5e1',
                                fontSize: '14px',
                                boxSizing: 'border-box',
                            }}
                        />
                    </div>

                    <div>
                        <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: '#334155', marginBottom: '6px' }}>
                            תחום הקטלוג (Domain):
                        </label>
                        <select
                            value={probeDomain}
                            onChange={(e) => setProbeDomain(e.target.value)}
                            style={{
                                width: '100%',
                                padding: '10px 14px',
                                borderRadius: '8px',
                                border: '1px solid #cbd5e1',
                                fontSize: '14px',
                                boxSizing: 'border-box',
                                background: '#fff',
                            }}
                        >
                            <option value="auto">✨ זיהוי אוטומטי ע״י AI</option>
                            <option value="medical_doctors">🩺 אינדקס רופאים ורפואה (Doctors & Clinics)</option>
                            <option value="auto_parts">🚗 חלקי רכב ומוסכים (Automotive Spare Parts)</option>
                            <option value="safety_industrial">🦺 ציוד בטיחות ותעשייה (Safety & Industrial)</option>
                            <option value="ecommerce">🛒 חנות מסחר ומוצרים (Ecommerce Store)</option>
                            <option value="general">📦 כללי / B2B</option>
                        </select>
                    </div>
                </div>

                {/* Authentication / Login Section */}
                <div style={{ background: '#f8fafc', borderRadius: '12px', padding: '16px', marginBottom: '20px', border: '1px solid #e2e8f0' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: authEnabled ? '14px' : '0' }}>
                        <input
                            type="checkbox"
                            id="auth_toggle_cb"
                            checked={authEnabled}
                            onChange={(e) => setAuthEnabled(e.target.checked)}
                            style={{ width: '18px', height: '18px', cursor: 'pointer' }}
                        />
                        <label htmlFor="auth_toggle_cb" style={{ fontSize: '14px', fontWeight: 700, color: '#1e293b', cursor: 'pointer' }}>
                            🔐 אתר מוגן בסיסמה (נדרשת כניסת שם משתמש וסיסמה)
                        </label>
                    </div>

                    {authEnabled && (
                        <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr 1fr auto', gap: '12px', alignItems: 'flex-end', marginTop: '12px' }}>
                            <div>
                                <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#64748b', marginBottom: '4px' }}>
                                    URL דף התחברות (Login Page URL):
                                </label>
                                <input
                                    type="url"
                                    value={loginUrl}
                                    onChange={(e) => setLoginUrl(e.target.value)}
                                    placeholder="https://example.com/login"
                                    style={{ width: '100%', padding: '8px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px', direction: 'ltr' }}
                                />
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#64748b', marginBottom: '4px' }}>
                                    שם משתמש / אימייל:
                                </label>
                                <input
                                    type="text"
                                    value={authUsername}
                                    onChange={(e) => setAuthUsername(e.target.value)}
                                    placeholder="user@example.com"
                                    style={{ width: '100%', padding: '8px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px', direction: 'ltr' }}
                                />
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: '#64748b', marginBottom: '4px' }}>
                                    סיסמה:
                                </label>
                                <input
                                    type="password"
                                    value={authPassword}
                                    onChange={(e) => setAuthPassword(e.target.value)}
                                    placeholder="••••••••"
                                    style={{ width: '100%', padding: '8px 12px', borderRadius: '6px', border: '1px solid #cbd5e1', fontSize: '13px', direction: 'ltr' }}
                                />
                            </div>
                            <div>
                                <button
                                    type="button"
                                    onClick={handleTestLoginSubmit}
                                    disabled={testingLogin || !loginUrl.trim() || !authUsername.trim()}
                                    style={{
                                        background: '#334155',
                                        color: '#fff',
                                        border: 'none',
                                        padding: '9px 16px',
                                        borderRadius: '6px',
                                        fontSize: '13px',
                                        fontWeight: 600,
                                        cursor: 'pointer',
                                    }}
                                >
                                    {testingLogin ? 'בודק כניסה...' : '🔑 בדוק כניסה'}
                                </button>
                            </div>
                        </div>
                    )}

                    {loginTestResult && (
                        <div
                            style={{
                                marginTop: '12px',
                                padding: '10px 14px',
                                borderRadius: '6px',
                                fontSize: '13px',
                                background: loginTestResult.ok ? '#f0fdf4' : '#fef2f2',
                                color: loginTestResult.ok ? '#166534' : '#991b1b',
                                border: `1px solid ${loginTestResult.ok ? '#bbf7d0' : '#fecaca'}`,
                            }}
                        >
                            {loginTestResult.ok ? '✓ ' : '✗ '} {loginTestResult.message}
                        </div>
                    )}
                </div>

                <div style={{ display: 'flex', gap: '12px' }}>
                    <button
                        type="button"
                        onClick={handleRunProbe}
                        disabled={probing || !probeUrl.trim()}
                        style={{
                            flex: 1,
                            background: 'linear-gradient(135deg, #0284c7 0%, #2563eb 100%)',
                            color: '#fff',
                            border: 'none',
                            padding: '14px 20px',
                            borderRadius: '10px',
                            fontSize: '15px',
                            fontWeight: 800,
                            cursor: 'pointer',
                            opacity: probing ? 0.7 : 1,
                            boxShadow: '0 4px 12px rgba(37, 99, 235, 0.25)',
                        }}
                    >
                        {probing ? '🧠 Gemini חוקר ומכייל את האתר...' : '🚀 הפעל חקירת AI והפק מתכון סחיבה מותאם'}
                    </button>
                </div>

                {probeError && (
                    <div style={{ marginTop: '16px', padding: '12px 14px', borderRadius: '8px', fontSize: '13px', background: '#fef2f2', color: '#991b1b', border: '1px solid #fecaca' }}>
                        <strong>שגיאה בחקירת האתר:</strong> {probeError}
                    </div>
                )}

                {/* Recipe Results View */}
                {probeRecipe && (
                    <div style={{ marginTop: '24px', background: '#f8fafc', borderRadius: '14px', padding: '20px', border: '1px solid #e2e8f0' }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                <span style={{ fontSize: '20px' }}>📋</span>
                                <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 800, color: '#0f172a' }}>
                                    מתכון סחיבה שכויל ע״י AI עבור "{probeRecipe.vendor_name}"
                                </h3>
                            </div>
                            <span style={{ background: '#dcfce7', color: '#166534', padding: '4px 12px', borderRadius: '16px', fontSize: '12px', fontWeight: 700 }}>
                                תחום: {probeRecipe.domain_type}
                            </span>
                        </div>

                        <div style={{ background: '#fff', padding: '12px 16px', borderRadius: '8px', marginBottom: '16px', border: '1px solid #e2e8f0', fontSize: '13px', color: '#334155' }}>
                            <strong>המלצות ה-AI:</strong> {probeRecipe.ai_recommendations}
                        </div>

                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '16px' }}>
                            <div style={{ background: '#fff', padding: '14px', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
                                <div style={{ fontSize: '13px', fontWeight: 700, color: '#4338ca', marginBottom: '8px' }}>
                                    🎯 סלקטורים שנבחרו לחילוץ:
                                </div>
                                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px' }}>
                                    {Object.entries(probeRecipe.extraction_selectors || {}).map(([k, v]) => (
                                        <div key={k} style={{ display: 'flex', justifyContent: 'space-between' }}>
                                            <span style={{ fontWeight: 600, color: '#64748b' }}>{k}:</span>
                                            <code style={{ background: '#f1f5f9', padding: '2px 6px', borderRadius: '4px' }}>{v}</code>
                                        </div>
                                    ))}
                                </div>
                            </div>

                            <div style={{ background: '#fff', padding: '14px', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
                                <div style={{ fontSize: '13px', fontWeight: 700, color: '#059669', marginBottom: '8px' }}>
                                    🔗 תבניות קישורים ודפדוף:
                                </div>
                                <div style={{ fontSize: '12px', color: '#334155' }}>
                                    <div style={{ marginBottom: '4px' }}>
                                        <strong>מנגנון דפדוף:</strong> {probeRecipe.pagination_type} {probeRecipe.pagination_pattern && `(${probeRecipe.pagination_pattern})`}
                                    </div>
                                    <div style={{ marginBottom: '4px' }}>
                                        <strong>תבניות דפי פריט:</strong>
                                    </div>
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                                        {probeRecipe.product_link_patterns.map((p, idx) => (
                                            <code key={idx} style={{ background: '#f1f5f9', padding: '2px 6px', borderRadius: '4px' }}>{p}</code>
                                        ))}
                                    </div>
                                </div>
                            </div>
                        </div>

                        {probeRecipe.sample_extracted_record && (
                            <div style={{ background: '#fff', padding: '14px', borderRadius: '8px', border: '1px solid #e2e8f0', marginBottom: '16px' }}>
                                <div style={{ fontSize: '13px', fontWeight: 700, color: '#0f172a', marginBottom: '8px' }}>
                                    📦 פריט לדוגמה שחולץ מדף פריט:
                                </div>
                                <pre style={{ background: '#f8fafc', padding: '10px', borderRadius: '6px', fontSize: '12px', overflowX: 'auto', margin: 0 }}>
                                    {JSON.stringify(probeRecipe.sample_extracted_record, null, 2)}
                                </pre>
                            </div>
                        )}

                        {recipeSuccess && (
                            <div style={{ background: '#f0fdf4', color: '#166534', padding: '12px', borderRadius: '8px', fontSize: '13px', fontWeight: 700, marginBottom: '16px', border: '1px solid #bbf7d0' }}>
                                ✓ {recipeSuccess}
                            </div>
                        )}

                        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
                            <button
                                type="button"
                                onClick={handleApplyProbeRecipe}
                                disabled={applyingRecipe}
                                style={{
                                    background: '#059669',
                                    color: '#fff',
                                    border: 'none',
                                    padding: '10px 20px',
                                    borderRadius: '8px',
                                    fontSize: '14px',
                                    fontWeight: 700,
                                    cursor: 'pointer',
                                    opacity: applyingRecipe ? 0.7 : 1,
                                }}
                            >
                                {applyingRecipe ? 'שומר...' : '💾 החל ושמור מתכון זה לקטלוג'}
                            </button>
                        </div>
                    </div>
                )}
            </div>

            {/* AI Diagnosis Output Card */}
            {diagnosisResult && (
                <div
                    style={{
                        marginTop: '28px',
                        background: '#ffffff',
                        borderRadius: '16px',
                        padding: '28px',
                        border: '1px solid #e2e8f0',
                        boxShadow: '0 10px 25px -5px rgba(0, 0, 0, 0.05)',
                    }}
                >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '20px' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <span style={{ fontSize: '24px' }}>✨</span>
                            <h3 style={{ margin: 0, fontSize: '20px', fontWeight: 800, color: '#0f172a' }}>
                                תוצאות ניתוח ע״י Gemini עבור "{diagnosisResult.vendor}"
                            </h3>
                        </div>
                        <span
                            style={{
                                background: diagnosisResult.diagnosis.use_playwright ? '#fef3c7' : '#e0f2fe',
                                color: diagnosisResult.diagnosis.use_playwright ? '#92400e' : '#0369a1',
                                padding: '6px 14px',
                                borderRadius: '20px',
                                fontSize: '13px',
                                fontWeight: 700,
                            }}
                        >
                            {diagnosisResult.diagnosis.use_playwright ? '⚡ נדרש Playwright (Dynamic SPA)' : '🚀 סחיבת HTML מהירה (Requests)'}
                        </span>
                    </div>

                    {/* AI Diagnosis Reasoning */}
                    <div
                        style={{
                            background: '#f8fafc',
                            borderRadius: '10px',
                            padding: '16px',
                            marginBottom: '20px',
                            border: '1px solid #e2e8f0',
                        }}
                    >
                        <div style={{ fontSize: '12px', fontWeight: 700, color: '#64748b', textTransform: 'uppercase', marginBottom: '6px' }}>
                            אבחון מבנה האתר:
                        </div>
                        <div style={{ fontSize: '14px', color: '#1e293b', lineHeight: '1.6' }}>
                            {diagnosisResult.diagnosis.analysis}
                        </div>
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '20px', marginBottom: '24px' }}>
                        {/* CSS Selectors Generated */}
                        <div style={{ background: '#fdf4ff', borderRadius: '10px', padding: '16px', border: '1px solid #f5d0fe' }}>
                            <div style={{ fontSize: '14px', fontWeight: 700, color: '#86198f', marginBottom: '12px' }}>
                                🎯 CSS Selectors שנוצרו ע״י ה-AI:
                            </div>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13px' }}>
                                {Object.entries(diagnosisResult.diagnosis.custom_selectors || {}).map(([key, val]) => (
                                    <div key={key} style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0', borderBottom: '1px solid #fae8ff' }}>
                                        <span style={{ fontWeight: 600, color: '#701a75' }}>{key}:</span>
                                        <code style={{ background: '#fff', padding: '2px 8px', borderRadius: '4px', color: '#a21caf', fontFamily: 'monospace' }}>
                                            {String(val)}
                                        </code>
                                    </div>
                                ))}
                            </div>
                        </div>

                        {/* Extracted Sample Data */}
                        <div style={{ background: '#f0fdf4', borderRadius: '10px', padding: '16px', border: '1px solid #bbf7d0' }}>
                            <div style={{ fontSize: '14px', fontWeight: 700, color: '#166534', marginBottom: '12px' }}>
                                📦 דגימת שדות שחולצו בלייב:
                            </div>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13px' }}>
                                {Object.entries(diagnosisResult.diagnosis.sample_extracted_data || {}).map(([key, val]) => (
                                    <div key={key} style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0', borderBottom: '1px solid #dcfce7' }}>
                                        <span style={{ fontWeight: 600, color: '#14532d' }}>{key}:</span>
                                        <span style={{ color: '#166534', fontWeight: 500, maxWidth: '260px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                            {String(val || 'לא זוהה')}
                                        </span>
                                    </div>
                                ))}
                            </div>
                        </div>
                    </div>

                    {saveRulesSuccess && (
                        <div
                            style={{
                                background: '#f0fdf4',
                                color: '#15803d',
                                padding: '14px',
                                borderRadius: '10px',
                                fontSize: '14px',
                                fontWeight: 600,
                                marginBottom: '18px',
                                border: '1px solid #bbf7d0',
                            }}
                        >
                            ✓ {saveRulesSuccess}
                        </div>
                    )}

                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '12px' }}>
                        <button
                            type="button"
                            onClick={handleApplyRules}
                            disabled={savingRules}
                            style={{
                                background: '#059669',
                                color: '#fff',
                                border: 'none',
                                padding: '12px 24px',
                                borderRadius: '8px',
                                fontSize: '15px',
                                fontWeight: 700,
                                cursor: 'pointer',
                                opacity: savingRules ? 0.7 : 1,
                                boxShadow: '0 4px 12px rgba(5, 150, 105, 0.25)',
                            }}
                        >
                            {savingRules ? 'שומר חוקים...' : '💾 החל ושמור חוקי סחיבה אלו ליצרן (לפעמים הבאות)'}
                        </button>
                    </div>
                </div>
            )}
        </div>
    );
};
