import { errorMessage } from '../errors';
import { useState, useRef, useEffect } from 'react';
import type { Company, ApiKeys } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { plainText } from '../searchResultGroups';
import { SimulationScopeSelect, type SimulationScope } from './SimulationScopeSelect';

interface AnswerPassage {
    title: string;
    url?: string;
    passage: string;
}

interface ProductCard {
    name: string;
    sku: string;
    vendor: string;
    url?: string;
    score?: string;
}

interface Message {
    id: string;
    sender: 'user' | 'bot';
    text: string;
    answers?: AnswerPassage[];
    products?: ProductCard[];
    /** The products list is one pinpointed match rather than options. */
    exact?: boolean;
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

interface FinderProduct {
    id_or_sku?: string;
    catalog_number?: string;
    name?: string;
    vendor?: string;
    url?: string;
}

/** What holycow_guided_finder returns, including older response shapes. */
interface FinderResult {
    status?: string;
    message?: string;
    answers?: { title?: string; url?: string; passage?: string }[];
    products?: FinderProduct[];
    top_candidates?: FinderProduct[];
    possible_options?: string[];
    product_name?: string;
    pinpointed_sku?: string;
    catalog_number?: string;
    vendor?: string;
    url?: string;
    confidence?: string;
    updated_known_attributes?: Record<string, string>;
    sku?: string;
    name?: string;
    title?: string;
    score?: number;
    clarification_question?: string;
    suggested_answers?: string[];
    recommended_next_question?: string;
}

const AGENT_PROMPTS = {
    information: {
        he: 'אתה סוכן מידע ושירות. ענה על שאלות מהידע של החברה, ציין מקור, ושאל שאלת הבהרה אחת אם חסר פרט הדרוש לתשובה מדויקת.',
        en: 'You are an information and support agent. Answer from company knowledge, cite a source, and ask one clarifying question when a detail is missing.',
    },
    products: {
        he: 'אתה יועץ מוצרים. שאל על הצורך, השימוש והמאפיינים החשובים לפני המלצה. השווה רק מוצרים שנמצאו והפנה לדף המוצר.',
        en: 'You are a product advisor. Ask about need, use and key requirements before recommending. Compare only found products and link to their pages.',
    },
    smart: {
        he: 'אתה סוכן חיפוש חכם. זהה אם הלקוח מחפש מוצר, דגם או תשובת ידע. אם יש כמה אפשרויות, שאל שאלה ממקדת אחת והמשך את השיחה על סמך התשובה.',
        en: 'You are a smart search agent. Identify whether the customer needs a product, model or knowledge answer. If several options fit, ask one focused question and continue from the answer.',
    },
};

interface CustomerChatSimulatorProps {
    activeCompany: Company | null;
    apiKeys: ApiKeys;
    showToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    scopes: SimulationScope[];
    scopeKey: string;
    onScopeChange: (key: string) => void;
    selectedSources?: string[];
}

function now(): string {
    return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function toProducts(rows: FinderProduct[] | undefined): ProductCard[] {
    return (rows || []).map((row) => ({
        name: row.name || row.id_or_sku || '',
        sku: row.catalog_number || row.id_or_sku || '',
        vendor: row.vendor || '',
        url: row.url,
    })).filter((row) => row.name || row.sku);
}

function toAnswers(rows: FinderResult['answers']): AnswerPassage[] {
    return (rows || [])
        .map((row) => ({ title: row.title || '', url: row.url, passage: plainText(row.passage || '') }))
        .filter((row) => row.passage || row.title);
}

export function CustomerChatSimulator({ activeCompany, apiKeys, showToast, scopes, scopeKey, onScopeChange, selectedSources }: CustomerChatSimulatorProps) {
    const { t, lang, dir } = useI18n();
    const he = lang === 'he';
    const companyName = activeCompany?.name || 'Indexify';

    // One chat for every kind of question: the same tool searches products and
    // knowledge pages together and the reply shows whatever answers it.
    const welcome = (): Message => ({
        id: 'welcome',
        sender: 'bot',
        text: he
            ? `שלום! אני הסוכן של ${companyName}. שאלו כל שאלה: מוצר, מק"ט, מחיר, שירות או הוראות.`
            : `Hello! I am ${companyName}'s agent. Ask anything: a product, a SKU, pricing, the service or instructions.`,
        timestamp: now(),
    });

    const [messages, setMessages] = useState<Message[]>(() => [welcome()]);
    const [inputText, setInputText] = useState('');
    const [loading, setLoading] = useState(false);
    const [agentChoice, setAgentChoice] = useState<keyof typeof AGENT_PROMPTS | 'custom'>('information');
    const [agentPrompt, setAgentPrompt] = useState(he ? AGENT_PROMPTS.information.he : AGENT_PROMPTS.information.en);
    const [agentMode, setAgentMode] = useState<'ai' | 'guided' | null>(null);
    const [mcpLogs, setMcpLogs] = useState<McpLogItem[]>([]);
    const [presets, setPresets] = useState<string[]>([]);
    const messagesEndRef = useRef<HTMLDivElement | null>(null);
    const companyId = activeCompany?.company_id || '';

    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, [messages]);

    // Example questions come from whatever this company crawled -- page titles are
    // questions its customers ask, product names are things they look for -- mixed in
    // one list, the same way the chat answers both.
    useEffect(() => {
        if (!companyId) return;
        let cancelled = false;
        const load = async () => {
            const [pages, products] = await Promise.all([
                api.loadCrawlerPages(apiKeys, companyId, 40).catch(() => null),
                api.loadCrawlerProducts(apiKeys, companyId, 40).catch(() => null),
            ]);
            const allowed = selectedSources ? new Set(selectedSources) : null;
            const titles = [...new Set((pages?.pages || []).filter((row) => !allowed || allowed.has(row.vendor)).map((row) => String(row.data.title || '').trim()))]
                .filter((title) => title.length >= 8 && title.length <= 70);
            const names = [...new Set((products?.products || []).filter((row) => !allowed || allowed.has(row.vendor)).map((row) => String(row.data.product_name || '').trim()))]
                .filter((name) => name.length >= 3 && name.length <= 70);
            const mixed = [...titles.slice(0, names.length ? 2 : 4), ...names.slice(0, titles.length ? 2 : 4)];
            if (!cancelled) setPresets(mixed);
        };
        void load();
        return () => { cancelled = true; };
    }, [apiKeys, companyId, selectedSources]);

    const handleSendMessage = async (textToSend?: string) => {
        const query = (textToSend || inputText).trim();
        if (!query || loading || !agentPrompt.trim()) return;

        setMessages((prev) => [...prev, { id: String(Date.now()), sender: 'user', text: query, timestamp: now() }]);
        if (!textToSend) setInputText('');
        setLoading(true);

        try {
            const history = [...messages.filter((message) => message.id !== 'welcome')
                .map((message) => ({ role: message.sender === 'user' ? 'user' as const : 'assistant' as const, text: message.text })),
                { role: 'user' as const, text: query }].slice(-12);
            const data = await api.simulateCompanyChat(apiKeys, companyId, {
                history, agent_prompt: agentPrompt,
                ...(selectedSources ? { sources: selectedSources } : {}),
            });
            const result = data.mcp_result as FinderResult;
            setAgentMode(data.agent.mode);

            setMcpLogs((prev) => [{
                time: new Date().toLocaleTimeString(),
                tool: data.mcp_tool,
                args: data.mcp_arguments,
                resultStatus: result.status || 'UNKNOWN',
                rawResult: result,
            }, ...prev]);

            const reply: Message = { id: String(Date.now() + 1), sender: 'bot', text: '', timestamp: now() };
            const answers = toAnswers(result.answers);
            switch (result.status) {
                case 'ANSWER_FOUND':
                    reply.text = he ? 'זה מה שמצאתי במידע של החברה:' : 'Here is what the company information says:';
                    reply.answers = answers;
                    reply.products = toProducts(result.products);
                    break;
                case 'EXACT_MATCH_FOUND':
                case 'EXACT_SKU_FOUND':
                    reply.text = he ? 'מצאתי את המוצר המתאים:' : 'I found the matching product:';
                    reply.exact = true;
                    reply.products = [{
                        name: result.product_name || result.name || result.title || result.pinpointed_sku || result.sku || '',
                        sku: result.pinpointed_sku || result.catalog_number || result.sku || '',
                        vendor: result.vendor || '',
                        url: result.url,
                        score: result.confidence || (result.score ? `${Math.round(result.score * 100)}%` : undefined),
                    }];
                    reply.answers = answers;
                    break;
                case 'DISAMBIGUATION_REQUIRED':
                    reply.products = toProducts(result.top_candidates || result.products);
                    reply.suggestedOptions = result.possible_options?.length ? result.possible_options : undefined;
                    reply.text = reply.suggestedOptions
                        ? (he ? 'מצאתי כמה מוצרים מתאימים. מה מתאים לך?' : 'I found a few matching products. Which fits?')
                        : (he ? 'מצאתי כמה מוצרים מתאימים. מה חשוב לך במיוחד?' : 'I found a few matching products. What matters most to you?');
                    reply.answers = answers;
                    break;
                case 'CLARIFICATION_NEEDED':
                    reply.text = result.clarification_question || result.message || (he ? 'תוכל לפרט מעט יותר?' : 'Could you tell me a bit more?');
                    reply.suggestedOptions = result.suggested_answers?.length ? result.suggested_answers : undefined;
                    break;
                case 'NO_MATCH':
                    reply.text = he ? 'לא מצאתי תשובה לשאלה הזו. אפשר לפרט יותר?' : 'I could not find an answer. Could you add detail?';
                    break;
                default:
                    reply.text = result.message || (he ? 'לא התקבלה תשובה שאפשר להציג.' : 'No answer could be shown.');
            }
            if (data.agent.mode === 'ai' && data.agent.reply) reply.text = data.agent.reply;
            setMessages((prev) => [...prev, reply]);
        } catch (err: unknown) {
            setMessages((prev) => [...prev, {
                id: String(Date.now() + 1),
                sender: 'bot',
                text: `${he ? 'שגיאה בתקשורת מול ה-MCP' : 'MCP communication error'}: ${errorMessage(err)}`,
                timestamp: now(),
            }]);
            showToast(he ? 'סימולציית השיחה נכשלה' : 'Chat simulation failed', 'error');
        } finally {
            setLoading(false);
        }
    };

    const handleClearChat = () => {
        setMessages([welcome()]);
        setAgentMode(null);
        setMcpLogs([]);
    };

    const placeholder = he ? 'שאלו כל שאלה או חפשו מוצר...' : 'Ask any question or search a product...';

    return (
        <div style={{ direction: dir, maxWidth: 1200, margin: '0 auto' }}>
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
                        {he
                            ? 'שיחה אחת לכל שאלה: הסוכן מחפש יחד במוצרים ובמקורות הידע של החברה, דרך אותו כלי MCP ש-Glassix מקבל.'
                            : 'One chat for every question: the agent searches the company\'s products and knowledge pages together, through the same MCP tool Glassix uses.'}
                    </p>
                </div>
                <button className="btn ghost" onClick={handleClearChat}>
                    {t.simulatorClearBtn}
                </button>
            </div>

            <div className="card" style={{ marginBottom: 16, display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'start' }}>
                <SimulationScopeSelect scopes={scopes} selected={scopeKey} he={he} disabled={loading}
                    onChange={(key) => { onScopeChange(key); handleClearChat(); }} />
                <label style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 220, maxWidth: 360 }}>
                    <span className="label" style={{ margin: 0 }}>{he ? 'סוכן לשיחה' : 'Conversation agent'}</span>
                    <select className="input" aria-label={he ? 'סוכן לסימולציה' : 'Simulation agent'} value={agentChoice}
                        disabled={loading} onChange={(event) => {
                            const choice = event.target.value as typeof agentChoice;
                            setAgentChoice(choice);
                            if (choice !== 'custom') setAgentPrompt(AGENT_PROMPTS[choice][he ? 'he' : 'en']);
                            handleClearChat();
                        }}>
                        <option value="information">{he ? 'סוכן מידע ושירות' : 'Information and support'}</option>
                        <option value="products">{he ? 'יועץ מוצרים' : 'Product advisor'}</option>
                        <option value="smart">{he ? 'חיפוש חכם' : 'Smart search'}</option>
                        <option value="custom">{he ? 'פרומפט מותאם' : 'Custom prompt'}</option>
                    </select>
                </label>
                <label style={{ flex: '1 1 320px', display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <span className="label" style={{ margin: 0 }}>{he ? 'הנחיות הסוכן בסימולציה' : 'Agent prompt for this simulation'}</span>
                    <textarea className="input" rows={3} maxLength={3000} value={agentPrompt} disabled={loading}
                        onChange={(event) => { setAgentPrompt(event.target.value); setAgentChoice('custom'); handleClearChat(); }} />
                </label>
                <div className="meta" style={{ flexBasis: '100%' }}>
                    {he ? 'הסימולציה משתמשת במודל ה-AI של החברה ובחיפוש MCP. הבחירה אינה משנה את הסוכן שמוגדר ב-Glassix.'
                        : 'This simulation uses the company AI model and MCP search. It does not change the agent configured in Glassix.'}
                    {agentMode === 'guided' ? (he ? ' · מודל ה-AI אינו זמין; מוצגת תשובת חיפוש מונחה.' : ' · AI unavailable; showing a guided search reply.') : null}
                </div>
            </div>

            {presets.length > 0 && (
                <div style={{ display: 'flex', gap: '8px', marginBottom: '18px', flexWrap: 'wrap', alignItems: 'center' }}>
                    <span style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)' }}>
                        {he ? 'לדוגמה:' : 'For example:'}
                    </span>
                    {presets.map((preset) => (
                        <button
                            key={preset}
                            className="btn ghost btn-xs"
                            onClick={() => { void handleSendMessage(preset); }}
                            disabled={loading || !agentPrompt.trim()}
                            style={{ padding: '6px 14px', fontSize: '12px' }}
                        >
                            {preset}
                        </button>
                    ))}
                </div>
            )}

            <div className="chat-simulator-columns">
                <div className="card" style={{ padding: 0, display: 'flex', flexDirection: 'column', height: 580, overflow: 'hidden', marginBottom: 0 }}>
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
                        <div>
                            <div style={{ fontSize: '14px', fontWeight: 800, color: 'var(--ink)' }}>
                                {t.simulatorAgentName}
                            </div>
                            <div style={{ fontSize: '11px', color: 'var(--accent-emerald)', fontWeight: 700 }}>
                                {t.simulatorConnectedStatus}
                            </div>
                        </div>
                        {activeCompany && <span className="chip">{activeCompany.name}</span>}
                    </div>

                    <div style={{ flex: 1, padding: '16px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '12px', background: '#fafbfc' }}>
                        {messages.map((m) => (
                            <div
                                key={m.id}
                                style={{
                                    alignSelf: m.sender === 'user' ? 'flex-end' : 'flex-start',
                                    maxWidth: '88%',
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

                                {m.answers?.map((answer, index) => (
                                    <div
                                        key={`${answer.url || answer.title}-${index}`}
                                        style={{
                                            background: '#ffffff',
                                            border: '1.5px solid var(--accent-pastel)',
                                            borderRadius: '12px',
                                            padding: '10px 12px',
                                            marginTop: '8px',
                                            boxShadow: 'var(--shadow-sm)',
                                            width: '100%',
                                        }}
                                    >
                                        <div style={{ fontWeight: 800, fontSize: '13px', marginBottom: '4px' }}>
                                            {answer.url
                                                ? <a href={answer.url} target="_blank" rel="noopener noreferrer">{answer.title || answer.url}</a>
                                                : answer.title}
                                        </div>
                                        <div style={{ fontSize: '12px', color: 'var(--ink-secondary)', lineHeight: 1.5, display: '-webkit-box', WebkitLineClamp: 5, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                                            {answer.passage}
                                        </div>
                                    </div>
                                ))}

                                {m.products && m.products.length > 0 && (
                                    <div style={{ width: '100%', marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
                                        {m.sender === 'bot' && m.answers?.length ? (
                                            <div className="meta">{he ? 'מוצרים קשורים:' : 'Related products:'}</div>
                                        ) : null}
                                        {m.products.map((card, index) => (
                                            <div
                                                key={`${card.sku || card.name}-${index}`}
                                                style={{
                                                    background: '#ffffff',
                                                    border: m.exact ? '1.5px solid var(--accent-emerald)' : '1px solid var(--card-border)',
                                                    borderRadius: '12px',
                                                    padding: '10px 12px',
                                                    boxShadow: 'var(--shadow-sm)',
                                                }}
                                            >
                                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                                                    <span style={{ fontWeight: 800, fontSize: '13px', color: m.exact ? 'var(--accent-emerald)' : 'var(--ink)' }}>
                                                        {card.url
                                                            ? <a href={card.url} target="_blank" rel="noopener noreferrer">{card.name}</a>
                                                            : card.name}
                                                    </span>
                                                    {card.score && <span className="chip">{card.score}</span>}
                                                </div>
                                                <div style={{ fontSize: '11px', color: '#4338ca', fontFamily: 'JetBrains Mono, monospace', direction: 'ltr' }}>
                                                    {[card.sku && `SKU: ${card.sku}`, card.vendor].filter(Boolean).join(' · ')}
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                )}

                                {m.suggestedOptions && (
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '8px' }}>
                                        {m.suggestedOptions.map((option) => (
                                            <button
                                                key={option}
                                                className="btn ghost btn-xs"
                                                onClick={() => { void handleSendMessage(option); }}
                                                style={{ fontSize: '11px' }}
                                            >
                                                {option}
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
                                {he ? 'הסוכן מחפש ב-PGVector...' : 'The agent is searching PGVector...'}
                            </div>
                        )}
                        <div ref={messagesEndRef} />
                    </div>

                    <div style={{ padding: '12px', background: '#ffffff', borderTop: '1px solid var(--card-border)', display: 'flex', gap: '8px' }}>
                        <input
                            className="input"
                            style={{ flex: 1, minWidth: 0, borderRadius: '20px' }}
                            placeholder={placeholder}
                            value={inputText}
                            onChange={(e) => setInputText(e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') void handleSendMessage(); }}
                            disabled={loading}
                        />
                        <button
                            className="btn"
                            style={{ borderRadius: '20px', padding: '8px 18px' }}
                            onClick={() => { void handleSendMessage(); }}
                            disabled={loading || !inputText.trim() || !agentPrompt.trim()}
                        >
                            {t.btnSend}
                        </button>
                    </div>
                </div>

                <div className="card" style={{ padding: 0, display: 'flex', flexDirection: 'column', height: 580, overflow: 'hidden', marginBottom: 0 }}>
                    <div style={{ padding: '14px 18px', background: '#f8fafc', borderBottom: '1px solid var(--card-border)' }}>
                        <div style={{ fontSize: '14px', fontWeight: 800, color: 'var(--ink)' }}>
                            {t.simulatorInspectorTitle}
                        </div>
                        <div style={{ fontSize: '12px', color: 'var(--muted)', marginTop: '2px' }}>
                            {he ? 'מעקב חי אחר קריאות ה-MCP והתשובה המלאה' : 'Live view of MCP calls and the full response'}
                        </div>
                    </div>

                    <div style={{ flex: 1, padding: '14px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '10px', background: '#fafbfc' }}>
                        {mcpLogs.length === 0 ? (
                            <div style={{ textAlign: 'center', padding: '60px 20px', color: 'var(--muted)', fontSize: '13px' }}>
                                {he ? 'שלחו הודעה בצ\'אט כדי לראות את קריאות ה-MCP.' : 'Send a message to see the MCP calls.'}
                            </div>
                        ) : (
                            mcpLogs.map((log, index) => (
                                <div key={index} style={{ background: '#ffffff', border: '1px solid var(--card-border)', borderRadius: '10px', padding: '12px', boxShadow: 'var(--shadow-sm)' }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                                        <code style={{ color: '#4338ca', fontWeight: 800 }}>{log.tool}</code>
                                        <span className="chip">{log.resultStatus}</span>
                                    </div>
                                    <div className="meta">{he ? 'בקשת MCP' : 'MCP request'}</div>
                                    <pre style={{ background: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '11px', color: '#334155', direction: 'ltr', overflowX: 'auto', maxHeight: '120px' }}>
                                        {JSON.stringify(log.args, null, 2)}
                                    </pre>
                                    <div className="meta">{he ? 'תשובת MCP' : 'MCP response'}</div>
                                    <pre style={{ background: '#f8fafc', padding: '8px', borderRadius: '6px', fontSize: '11px', color: '#334155', direction: 'ltr', overflowX: 'auto', maxHeight: '160px' }}>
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
