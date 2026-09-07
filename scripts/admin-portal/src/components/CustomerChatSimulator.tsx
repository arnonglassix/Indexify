import { errorMessage } from '../errors';
import { useState, useRef, useEffect } from 'react';
import type { Company, ApiKeys } from '../types';
import { useI18n } from '../i18n';

interface Message {
    id: string;
    sender: 'user' | 'bot';
    text: string;
    skuCard?: {
        sku: string;
        name: string;
        vendor: string;
        specs: Record<string, unknown>;
        imageUrl?: string;
        score?: string;
    };
    suggestedOptions?: string[];
    timestamp: string;
}

interface McpLogItem {
    time: string;
    tool: string;
    args: Record<string, unknown>;
    resultStatus: string;
    rawResult: unknown;
}

interface FinderResult {
    status?: string;
    sku?: string;
    name?: string;
    title?: string;
    vendor?: string;
    specs?: Record<string, unknown>;
    score?: number;
    message?: string;
    clarification_question?: string;
    suggested_answers?: string[];
    updated_known_attributes?: Record<string, string>;
}

interface CustomerChatSimulatorProps {
    activeCompany: Company | null;
    apiKeys: ApiKeys;
    showToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

const PRESET_SCENARIOS = [
    {
        titleHe: '🩺 רופא מומחה לפי תסמינים (כאב ביד)',
        titleEn: '🩺 Doctor Specialist by Symptom (Hand Pain)',
        queryHe: 'שלום, כואב לי מאוד ביד ובשורש כף היד, לאיזה רופא מומחה אני צריך לקבוע תור?',
        queryEn: 'Hello, my hand and wrist hurt severely, which specialist doctor should I book an appointment with?',
    },
    {
        titleHe: '🚗 חלקי רכב לפי תקלה (חריקות בבלמים)',
        titleEn: '🚗 Auto Parts by Issue (Brake Squeak)',
        queryHe: 'יש לי חריקות מתכת חזקות כשאני לוחץ על הברקס ברכב, מה החלקים שאני צריך להחליף?',
        queryEn: 'I hear loud metallic squeaking when braking, what spare parts do I need to replace?',
    },
    {
        titleHe: '🔒 מנעול מבודד לחשמלאים (MasterLock)',
        titleEn: '🔒 Insulated Padlock for Electricians',
        queryHe: 'אני חשמלאי ועובד על לוחות חשמל חיים, מחפש מנעול מבודד ובטיחותי',
        queryEn: 'I am an electrician working on live panels, looking for an insulated safety padlock',
    },
    {
        titleHe: '🤖 שואב רובוטי לשערות חיות מחמד',
        titleEn: '🤖 Robot Vacuum for Pet Hair',
        queryHe: 'אני מחפש שואב רובוטי שמתמודד מצוין עם שערות של כלבים ושטיחים',
        queryEn: 'Looking for a robotic vacuum cleaner that handles pet hair and carpets effectively',
    },
];

export function CustomerChatSimulator({ activeCompany, apiKeys, showToast }: CustomerChatSimulatorProps) {
    const { t, lang, dir } = useI18n();

    const [messages, setMessages] = useState<Message[]>([
        {
            id: 'welcome',
            sender: 'bot',
            text:
                lang === 'he'
                    ? 'שלום! 👋 אני סוכן ה-AI המחובר לקטלוג של ' + (activeCompany?.name || 'HOLYCOW') + '. איזה מוצר, רופא או מק״ט אתה מחפש היום?'
                    : 'Hello! 👋 I am the AI agent connected to ' + (activeCompany?.name || 'HOLYCOW') + ' catalog. What product, doctor, or part are you looking for today?',
            timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
    ]);

    const [inputText, setInputText] = useState('');
    const [loading, setLoading] = useState(false);
    const [knownAttrs, setKnownAttrs] = useState<Record<string, string>>({});
    const [mcpLogs, setMcpLogs] = useState<McpLogItem[]>([]);
    const messagesEndRef = useRef<HTMLDivElement | null>(null);

    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, [messages]);

    const handleSendMessage = async (textToSend?: string) => {
        const query = (textToSend || inputText).trim();
        if (!query || loading) return;

        const userMsg: Message = {
            id: String(Date.now()),
            sender: 'user',
            text: query,
            timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        };

        setMessages((prev) => [...prev, userMsg]);
        if (!textToSend) setInputText('');
        setLoading(true);

        const companyId = activeCompany?.company_id || 'all';

        try {
            const mcpPayload = {
                jsonrpc: '2.0',
                id: Date.now(),
                method: 'tools/call',
                params: {
                    name: 'holycow_guided_finder',
                    arguments: {
                        user_message: query,
                        company_id: companyId,
                        known_attributes: knownAttrs,
                    },
                },
            };

            const endpoint = activeCompany?.company_id ? `/mcp/${activeCompany.company_id}` : '/mcp';
            const headers: Record<string, string> = { 'Content-Type': 'application/json' };
            if (apiKeys.apiKey) headers['x-api-key'] = apiKeys.apiKey;
            if (activeCompany?.company_id) headers['x-company-id'] = activeCompany.company_id;

            const res = await fetch(endpoint, {
                method: 'POST',
                headers,
                body: JSON.stringify(mcpPayload),
            });

            if (!res.ok) {
                throw new Error(`MCP Error ${res.status}: ${res.statusText}`);
            }

            const data = await res.json();
            const rawContent = data.result?.content?.[0]?.text || '{}';
            let parsedResult: FinderResult = {};
            try {
                parsedResult = JSON.parse(rawContent);
            } catch {
                parsedResult = { message: rawContent, status: 'UNKNOWN' };
            }

            const logItem: McpLogItem = {
                time: new Date().toLocaleTimeString(),
                tool: 'holycow_guided_finder',
                args: mcpPayload.params.arguments,
                resultStatus: parsedResult.status || (parsedResult.sku ? 'EXACT_SKU_FOUND' : 'CLARIFICATION_NEEDED'),
                rawResult: parsedResult,
            };
            setMcpLogs((prev) => [logItem, ...prev]);

            if (parsedResult.updated_known_attributes) {
                setKnownAttrs(parsedResult.updated_known_attributes);
            }

            let botReplyText = '';
            let skuCardData: Message['skuCard'] | undefined = undefined;
            let optionsList: string[] = [];

            if (parsedResult.status === 'EXACT_SKU_FOUND' || parsedResult.sku) {
                botReplyText =
                    parsedResult.message ||
                    (lang === 'he' ? `מצאתי את הפריט המבוקש בדיוק גבוה!` : `Found the exact matching item!`);
                skuCardData = {
                    sku: parsedResult.sku || '',
                    name: parsedResult.name || parsedResult.title || parsedResult.sku || '',
                    vendor: parsedResult.vendor || (activeCompany ? activeCompany.name : 'Unknown'),
                    specs: parsedResult.specs || {},
                    score: parsedResult.score ? `${Math.round(parsedResult.score * 100)}%` : undefined,
                };
            } else if (parsedResult.status === 'CLARIFICATION_NEEDED') {
                botReplyText =
                    parsedResult.clarification_question ||
                    parsedResult.message ||
                    (lang === 'he' ? 'תוכל לפרט מעט יותר לגבי הצורך או הדגם?' : 'Could you specify further details?');
                optionsList = parsedResult.suggested_answers || [];
            } else {
                botReplyText = parsedResult.message || (lang === 'he' ? 'הנה מה שמצאתי עבורך:' : 'Here is what I found:');
            }

            const botMsg: Message = {
                id: String(Date.now() + 1),
                sender: 'bot',
                text: botReplyText,
                skuCard: skuCardData,
                suggestedOptions: optionsList.length > 0 ? optionsList : undefined,
                timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            };
            setMessages((prev) => [...prev, botMsg]);
        } catch (err: unknown) {
            const errorMsg: Message = {
                id: String(Date.now() + 1),
                sender: 'bot',
                text: `${lang === 'he' ? 'שגיאה בתקשורת מול ה-MCP' : 'MCP Communication Error'}: ${errorMessage(err)}`,
                timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            };
            setMessages((prev) => [...prev, errorMsg]);
            showToast('Failed to query MCP server', 'error');
        } finally {
            setLoading(false);
        }
    };

    const handleClearChat = () => {
        setMessages([
            {
                id: 'welcome',
                sender: 'bot',
                text:
                    lang === 'he'
                        ? 'שיחה אופסה! 👋 איזה מוצר, רופא או מק״ט תרצה לחפש?'
                        : 'Chat cleared! 👋 What product, doctor or part would you like to search?',
                timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            },
        ]);
        setKnownAttrs({});
        setMcpLogs([]);
    };

    const handlePresetScenario = (sc: typeof PRESET_SCENARIOS[0]) => {
        handleClearChat();
        const query = lang === 'he' ? sc.queryHe : sc.queryEn;
        handleSendMessage(query);
    };

    return (
        <div style={{ direction: dir, maxWidth: 1200, margin: '0 auto' }}>
            {/* Header Banner */}
            <div
                style={{
                    background: 'linear-gradient(135deg, #ede9fe 0%, #e0e7ff 50%, #f0f9ff 100%)',
                    borderRadius: '18px',
                    padding: '24px 28px',
                    border: '1px solid rgba(99, 102, 241, 0.2)',
                    boxShadow: '0 4px 20px rgba(99, 102, 241, 0.08)',
                    marginBottom: '20px',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '14px',
                }}
            >
                <div>
                    <h2 style={{ fontSize: '20px', fontWeight: 800, color: '#1e1b4b', margin: '0 0 6px 0' }}>
                        {t.simulatorTitle}
                    </h2>
                    <p style={{ margin: 0, fontSize: '13px', color: '#475569', lineHeight: '1.5' }}>
                        {t.simulatorSub}
                    </p>
                </div>
                <button className="btn ghost" onClick={handleClearChat}>
                    {t.simulatorClearBtn}
                </button>
            </div>

            {/* Scenario Quick Launcher */}
            <div style={{ display: 'flex', gap: '8px', marginBottom: '18px', flexWrap: 'wrap', alignItems: 'center' }}>
                <span style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)' }}>
                    {t.simulatorPresetsTitle}
                </span>
                {PRESET_SCENARIOS.map((sc, idx) => (
                    <button
                        key={idx}
                        className="btn ghost btn-xs"
                        onClick={() => handlePresetScenario(sc)}
                        style={{ padding: '6px 14px', fontSize: '12px' }}
                    >
                        {lang === 'he' ? sc.titleHe : sc.titleEn}
                    </button>
                ))}
            </div>

            {/* Split Screen: Left = Chat Window, Right = Live MCP Inspector */}
            <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr', gap: '20px' }}>
                {/* Chat Mockup Window - Light Pastel Card */}
                <div
                    className="card"
                    style={{
                        padding: 0,
                        display: 'flex',
                        flexDirection: 'column',
                        height: 580,
                        overflow: 'hidden',
                        marginBottom: 0,
                    }}
                >
                    {/* Chat Header */}
                    <div
                        style={{
                            padding: '14px 18px',
                            background: '#f8fafc',
                            borderBottom: '1px solid var(--card-border)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                        }}
                    >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <div
                                style={{
                                    width: 38,
                                    height: 38,
                                    borderRadius: '50%',
                                    background: 'var(--accent-pastel)',
                                    color: '#4338ca',
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'center',
                                    fontSize: '20px',
                                }}
                            >
                                🤖
                            </div>
                            <div>
                                <div style={{ fontSize: '14px', fontWeight: 800, color: 'var(--ink)' }}>
                                    {t.simulatorAgentName}
                                </div>
                                <div style={{ fontSize: '11px', color: 'var(--accent-emerald)', fontWeight: 700 }}>
                                    ● {t.simulatorConnectedStatus}
                                </div>
                            </div>
                        </div>
                        {activeCompany && (
                            <span className="chip">
                                {activeCompany.name}
                            </span>
                        )}
                    </div>

                    {/* Messages Body */}
                    <div style={{ flex: 1, padding: '16px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '12px', background: '#fafbfc' }}>
                        {messages.map((m) => (
                            <div
                                key={m.id}
                                style={{
                                    alignSelf: m.sender === 'user' ? 'flex-end' : 'flex-start',
                                    maxWidth: '84%',
                                    display: 'flex',
                                    flexDirection: 'column',
                                    alignItems: m.sender === 'user' ? 'flex-end' : 'flex-start',
                                }}
                            >
                                <div
                                    style={{
                                        background: m.sender === 'user' ? 'linear-gradient(135deg, #6366f1 0%, #4f46e5 100%)' : '#ffffff',
                                        color: m.sender === 'user' ? '#ffffff' : 'var(--ink)',
                                        border: m.sender === 'user' ? 'none' : '1px solid var(--card-border)',
                                        borderRadius: '14px',
                                        padding: '12px 16px',
                                        fontSize: '13px',
                                        lineHeight: '1.5',
                                        boxShadow: 'var(--shadow-sm)',
                                    }}
                                >
                                    {m.text}
                                </div>

                                {m.skuCard && (
                                    <div
                                        style={{
                                            background: '#ffffff',
                                            border: '1.5px solid var(--accent-emerald)',
                                            borderRadius: '12px',
                                            padding: '12px',
                                            marginTop: '8px',
                                            boxShadow: 'var(--shadow-sm)',
                                            width: '100%',
                                        }}
                                    >
                                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                                            <span style={{ fontWeight: 800, color: 'var(--accent-emerald)', fontSize: '13px' }}>
                                                ✓ {m.skuCard.name}
                                            </span>
                                            {m.skuCard.score && (
                                                <span className="chip" style={{ background: 'var(--accent-emerald-pastel)', color: 'var(--accent-emerald)' }}>
                                                    {m.skuCard.score}
                                                </span>
                                            )}
                                        </div>
                                        <div style={{ fontSize: '11px', color: '#4338ca', fontFamily: 'JetBrains Mono, monospace' }}>
                                            SKU: {m.skuCard.sku}
                                        </div>
                                    </div>
                                )}

                                {m.suggestedOptions && (
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '8px' }}>
                                        {m.suggestedOptions.map((opt, oIdx) => (
                                            <button
                                                key={oIdx}
                                                className="btn ghost btn-xs"
                                                onClick={() => handleSendMessage(opt)}
                                                style={{ fontSize: '11px' }}
                                            >
                                                {opt}
                                            </button>
                                        ))}
                                    </div>
                                )}

                                <span style={{ fontSize: '10px', color: 'var(--muted)', marginTop: '2px', padding: '0 4px' }}>
                                    {m.timestamp}
                                </span>
                            </div>
                        ))}
                        {loading && (
                            <div style={{ alignSelf: 'flex-start', padding: '8px 14px', background: '#ffffff', border: '1px solid var(--card-border)', borderRadius: '14px', fontSize: '12px', color: 'var(--muted)' }}>
                                ⏳ {lang === 'he' ? 'סוכן ה-AI מחפש ומנתח ב-PGVector...' : 'AI agent retrieving from PGVector...'}
                            </div>
                        )}
                        <div ref={messagesEndRef} />
                    </div>

                    {/* Chat Input Bar */}
                    <div style={{ padding: '12px', background: '#ffffff', borderTop: '1px solid var(--card-border)', display: 'flex', gap: '8px' }}>
                        <input
                            className="input"
                            style={{ flex: 1, borderRadius: '20px' }}
                            placeholder={t.simulatorInputPlaceholder}
                            value={inputText}
                            onChange={(e) => setInputText(e.target.value)}
                            onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
                            disabled={loading}
                        />
                        <button
                            className="btn"
                            style={{ borderRadius: '20px', padding: '8px 18px' }}
                            onClick={() => handleSendMessage()}
                            disabled={loading || !inputText.trim()}
                        >
                            {t.btnSend}
                        </button>
                    </div>
                </div>

                {/* Behind the Scenes MCP & Vector Inspector */}
                <div
                    className="card"
                    style={{
                        padding: 0,
                        display: 'flex',
                        flexDirection: 'column',
                        height: 580,
                        overflow: 'hidden',
                        marginBottom: 0,
                    }}
                >
                    <div style={{ padding: '14px 18px', background: '#f8fafc', borderBottom: '1px solid var(--card-border)' }}>
                        <div style={{ fontSize: '14px', fontWeight: 800, color: 'var(--ink)', display: 'flex', alignItems: 'center', gap: '8px' }}>
                            <span>🔎</span> {t.simulatorInspectorTitle}
                        </div>
                        <div style={{ fontSize: '12px', color: 'var(--muted)', marginTop: '2px' }}>
                            {lang === 'he' ? 'מעקב חי בזמן אמת אחר קריאות ה-JSON-RPC ושאילתות ה-DB' : 'Live real-time monitoring of JSON-RPC & DB queries'}
                        </div>
                    </div>

                    <div style={{ flex: 1, padding: '14px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '10px', background: '#fafbfc' }}>
                        {mcpLogs.length === 0 ? (
                            <div style={{ textAlign: 'center', padding: '60px 20px', color: 'var(--muted)', fontSize: '13px' }}>
                                <span>💬</span> {lang === 'he' ? 'שלח הודעה בצ\'אט כדי לצפות בקריאות ה-MCP והווקטורים בזמן אמת.' : 'Send a message in chat to view real-time MCP & vector queries.'}
                            </div>
                        ) : (
                            mcpLogs.map((log, lIdx) => (
                                <div key={lIdx} style={{ background: '#ffffff', border: '1px solid var(--card-border)', borderRadius: '10px', padding: '12px', boxShadow: 'var(--shadow-sm)' }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                                        <code style={{ color: '#4338ca', fontWeight: 800 }}>{log.tool}</code>
                                        <span className="chip">
                                            {log.resultStatus}
                                        </span>
                                    </div>
                                    <pre style={{ background: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '11px', color: '#334155', direction: 'ltr', overflowX: 'auto', maxHeight: '110px' }}>
                                        {JSON.stringify(log.rawResult, null, 2)}
                                    </pre>
                                </div>
                            ))
                        )}
                    </div>
                </div>
            </div>
        </div>
    );
}
