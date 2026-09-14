import { errorMessage } from '../errors';
import { useState, useEffect, useRef } from 'react';
import type { Company, ApiKeys, TabId, DataType } from '../types';
import * as api from '../api';
import { Icon } from './icons';
import { useI18n } from '../i18n';

interface CompanyFormProps {
    companies: Company[];
    keys: ApiKeys;
    onRefresh: () => void;
    onOpenWorkspace: (id: string, tab?: TabId) => void;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    loading: boolean;
    onNavigateTab?: (tab: TabId) => void;
}

const DOMAIN_OPTIONS = [
    {
        id: 'medical_doctors',
        icon: <Icon name="stethoscope" size={18} />,
        nameHe: 'אינדקס רופאים ומרפאות',
        nameEn: 'Medical Doctors & Clinics',
        descHe: 'אבחון תסמינים (למשל: "כואב לי ביד" -> כירורג כף יד) והתאמת רופא מומחה.',
        descEn: 'Symptom triage ("hand hurts" -> Orthopedic Specialist) and doctor matching.',
        defaultVendors: 'assuta, clalit, maccabi, meuhedet',
    },
    {
        id: 'auto_parts',
        icon: <Icon name="car" size={18} />,
        nameHe: 'חלקי רכב ומוסכים',
        nameEn: 'Automotive Spare Parts',
        descHe: 'אבחון תקלות רכב (למשל: "חריקות בבלימה" -> רפידות וצלחות בלם) והתאמת מק"ט.',
        descEn: 'Car issue diagnostic ("brake squeak" -> brake pads) and exact part matching.',
        defaultVendors: 'bosch, brembo, valeo, denso',
    },
    {
        id: 'safety_industrial',
        icon: <Icon name="vest" size={18} />,
        nameHe: 'בטיחות ותעשייה',
        nameEn: 'Safety Equipment & PPE',
        descHe: 'התאמת ציוד מגן לסיכוני עבודה (למשל: "עבודה בגובה" -> רתמות, קסדות ובולמי נפילה).',
        descEn: 'Hazard-to-PPE matching ("working at height" -> harnesses, helmets).',
        defaultVendors: 'gamida, 3m, brady, honeywell',
    },
    {
        id: 'ecommerce',
        icon: <Icon name="cart" size={18} />,
        nameHe: 'חנות מסחר ומוצרים',
        nameEn: 'Retail & Consumer Goods',
        descHe: 'חיפוש סמנטי של שואבים, מחשבים, אלקטרוניקה ומוצרי צריכה.',
        descEn: 'Semantic search for electronics, appliances, and retail consumer goods.',
        defaultVendors: 'roborock, dyson, xiaomi, apple',
    },
    {
        id: 'general',
        icon: <Icon name="package" size={18} />,
        nameHe: 'אינדקס כללי / B2B',
        nameEn: 'Universal Multi-Domain',
        descHe: 'אינדקס כללי לכל סוגי המוצרים והישויות.',
        descEn: 'Universal index for all types of catalog products and entities.',
        defaultVendors: 'general_vendor',
    },
];

const ALL_DATA_TYPES: DataType[] = ['catalog', 'content'];

const DATA_TYPE_OPTIONS: { id: DataType; icon: string; nameHe: string; nameEn: string; descHe: string; descEn: string }[] = [
    {
        id: 'catalog',
        icon: 'indexes',
        nameHe: 'קטלוג מוצרים',
        nameEn: 'Product catalog',
        descHe: 'סחיבת מוצרים עם מק"ט, מפרט ותמונות מאתרי ספקים.',
        descEn: 'Crawl products with SKUs, specs and images from vendor sites.',
    },
    {
        id: 'content',
        icon: 'link',
        nameHe: 'מקורות מידע',
        nameEn: 'Content sources',
        descHe: 'שמירת דפי תוכן כמלל מלא: מרכז עזרה, מחירים, תנאים ומדריכים.',
        descEn: 'Keep content pages as full text: help centre, pricing, terms and guides.',
    },
];

function slugify(text: string): string {
    return text
        .toString()
        .toLowerCase()
        .trim()
        .replace(/\s+/g, '_')
        .replace(/[^\w-]+/g, '')
        .replace(/--+/g, '_');
}

export function CompanyForm({
    companies,
    keys,
    onRefresh,
    onOpenWorkspace,
    onToast,
    loading,
}: CompanyFormProps) {
    const { t, lang, dir } = useI18n();
    const initialRefresh = useRef(onRefresh);
    useEffect(() => { initialRefresh.current(); }, []);
    const [activeStudioTab, setActiveStudioTab] = useState<'wizard' | 'endpoints' | 'addIndex' | 'list' | 'features'>('wizard');

    // Form State
    const [companyId, setCompanyId] = useState('');
    const [name, setName] = useState('');
    const [domainType, setDomainType] = useState('general');
    const [description, setDescription] = useState('');
    const [vendors, setVendors] = useState('');
    const [, setAdminKeys] = useState('');
    const [active, setActive] = useState(true);
    const [dataTypes, setDataTypes] = useState<DataType[]>(ALL_DATA_TYPES);
    const [saving, setSaving] = useState(false);

    // At least one kind stays selected: a company with neither has nothing to search.
    const toggleDataType = (kind: DataType) => {
        setDataTypes((prev) => prev.includes(kind)
            ? (prev.length > 1 ? prev.filter((item) => item !== kind) : prev)
            : ALL_DATA_TYPES.filter((item) => item === kind || prev.includes(item)));
    };

    // Endpoints & Ingest State
    const [endpointsData, setEndpointsData] = useState<api.CompanyEndpointsResponse | null>(null);
    const [jsonInput, setJsonInput] = useState('');
    const [ingesting, setIngesting] = useState(false);
    const [ingestSuccess, setIngestSuccess] = useState('');
    const [generatingKey, setGeneratingKey] = useState(false);
    const [activeApiKey, setActiveApiKey] = useState('');

    // Feature Flags State
    const [featuresCompanyId, setFeaturesCompanyId] = useState('');
    const [features, setFeatures] = useState<{
        crawling_enabled: boolean;
        smart_ai_enabled: boolean;
        vector_search_enabled: boolean;
        glassix_mcp_enabled: boolean;
        auth_crawling_enabled: boolean;
        auto_healing_enabled: boolean;
    }>({
        crawling_enabled: true,
        smart_ai_enabled: true,
        vector_search_enabled: true,
        glassix_mcp_enabled: true,
        auth_crawling_enabled: true,
        auto_healing_enabled: true,
    });
    const [loadingFeatures, setLoadingFeatures] = useState(false);
    const [savingFeatures, setSavingFeatures] = useState(false);

    const loadFeaturesForCompany = async (cid: string) => {
        if (!cid) return;
        setFeaturesCompanyId(cid);
        setLoadingFeatures(true);
        try {
            const res = await api.loadCompanyFeatures(keys, cid);
            if (res.features) {
                setFeatures(res.features);
            }
        } catch (err: unknown) {
            console.error('Failed loading features:', err);
        } finally {
            setLoadingFeatures(false);
        }
    };

    const handleSaveFeatures = async () => {
        if (!featuresCompanyId) return;
        setSavingFeatures(true);
        try {
            await api.saveCompanyFeatures(keys, featuresCompanyId, features);
            onToast(
                lang === 'he' ? `אפשרויות עודכנו בהצלחה עבור ${featuresCompanyId}` : `Features saved for ${featuresCompanyId}`,
                'success'
            );
        } catch (err: unknown) {
            onToast(`Failed: ${errorMessage(err)}`, 'error');
        } finally {
            setSavingFeatures(false);
        }
    };

    const selectCompany = (c: Company) => {
        setCompanyId(c.company_id);
        setName(c.name);
        setDomainType(c.domain_type || 'general');
        setDescription(c.description || '');
        setVendors((c.vendors || []).join(','));
        setAdminKeys('');
        setActive(c.active);
        setDataTypes(c.data_types?.length ? c.data_types : ALL_DATA_TYPES);
        setActiveApiKey('');
        loadEndpointsForCompany(c.company_id);
        loadFeaturesForCompany(c.company_id);
    };


    const clearForm = () => {
        setCompanyId('');
        setName('');
        setDomainType('general');
        setDescription('');
        setVendors('');
        setAdminKeys('');
        setActive(true);
        setDataTypes(ALL_DATA_TYPES);
        setEndpointsData(null);
        setIngestSuccess('');
        setActiveApiKey('');
    };

    const handleNameChange = (val: string) => {
        setName(val);
        if (!companyId || companyId === slugify(name)) {
            setCompanyId(slugify(val));
        }
    };

    const handleSelectDomainPreset = (domain: typeof DOMAIN_OPTIONS[0]) => {
        setDomainType(domain.id);
        if (!vendors.trim()) {
            setVendors(domain.defaultVendors);
        }
    };

    async function loadEndpointsForCompany(id: string) {
        if (!id.trim()) return;
        try {
            const res = await api.loadCompanyEndpoints(keys, id.trim());
            setEndpointsData(res);
            const fromGlassix = res?.glassix_config?.headers?.['x-api-key'];
            if (fromGlassix && fromGlassix !== '<company live key hc_live_...>') {
                setActiveApiKey(fromGlassix);
            }
        } catch (err: unknown) {
            console.error('Failed to load endpoints:', err);
        }
    }

    const handleGenerateApiKey = async (type: 'live' | 'admin' = 'live') => {
        const cid = companyId.trim();
        if (!cid) {
            onToast(lang === 'he' ? 'אנא בחר או שמור חברה תחילה' : 'Please select or save a company first', 'error');
            return;
        }
        setGeneratingKey(true);
        try {
            const res = await api.generateCompanyApiKey(keys, cid, type);
            setActiveApiKey(res.api_key);
            onToast(
                lang === 'he'
                    ? `מפתח API חדש הונפק בהצלחה: ${res.api_key}`
                    : `New API key generated: ${res.api_key}`,
                'success'
            );
            onRefresh();
            await loadEndpointsForCompany(cid);
        } catch (err: unknown) {
            onToast(`Error: ${errorMessage(err)}`, 'error');
        } finally {
            setGeneratingKey(false);
        }
    };


    const save = async () => {
        if (!name.trim()) {
            onToast(lang === 'he' ? 'חובה להזין שם חברה' : 'Company name is required', 'error');
            return;
        }
        setSaving(true);
        try {
            const data = await api.saveCompany(keys, {
                company_id: companyId.trim() || null,
                name: name.trim(),
                domain_type: domainType,
                description: description.trim() || undefined,
                active,
                data_types: dataTypes,
            });
            const cid = data.company.company_id;
            setCompanyId(cid);
            onToast(lang === 'he' ? `חברה "${cid}" נשמרה בהצלחה` : `Company "${cid}" saved successfully`, 'success');
            onRefresh();
            await loadEndpointsForCompany(cid);
            setActiveStudioTab('endpoints');
        } catch (err) {
            onToast(`Error: ${err instanceof Error ? errorMessage(err) : String(err)}`, 'error');
        } finally {
            setSaving(false);
        }
    };

    const remove = async () => {
        const id = companyId.trim();
        if (!id) return;
        if (!window.confirm(lang === 'he' ? `האם למחוק את "${id}"?` : `Delete "${id}"?`)) return;
        setSaving(true);
        try {
            await api.deleteCompany(keys, id);
            onToast(lang === 'he' ? `החברה "${id}" נמחקה` : `Company "${id}" deleted`, 'success');
            clearForm();
            onRefresh();
        } catch (err) {
            onToast(`Error: ${err instanceof Error ? errorMessage(err) : String(err)}`, 'error');
        } finally {
            setSaving(false);
        }
    };

    const handleDirectIngest = async () => {
        const cid = companyId.trim();
        if (!cid) {
            alert(lang === 'he' ? 'אנא בחר חברה תחילה' : 'Please select a company first');
            return;
        }
        if (!jsonInput.trim()) {
            alert(lang === 'he' ? 'אנא הזן פריטים בפורמט JSON' : 'Please enter JSON items');
            return;
        }
        setIngesting(true);
        setIngestSuccess('');
        try {
            let parsed = JSON.parse(jsonInput.trim());
            if (!Array.isArray(parsed)) {
                parsed = [parsed];
            }
            const res = await api.ingestCompanyCatalog(keys, cid, parsed);
            setIngestSuccess(lang === 'he' ? `✓ הוזנו בהצלחה ${res.ingested_count} פריטים!` : `✓ Successfully ingested ${res.ingested_count} items!`);
            setJsonInput('');
        } catch (err: unknown) {
            alert('Error:' + errorMessage(err));
        } finally {
            setIngesting(false);
        }
    };

    const copyToClipboard = (text: string, label: string) => {
        navigator.clipboard.writeText(text);
        onToast(`${t.copiedToast} (${label})`, 'success');
    };

    const busy = saving || loading;
    const currentDomainInfo = DOMAIN_OPTIONS.find((d) => d.id === domainType) || DOMAIN_OPTIONS[4];

    return (
        <div style={{ direction: dir, padding: '10px 0' }}>
            {/* Top Studio Header - Pastel Gradient */}
            <div
                style={{
                    background: 'linear-gradient(135deg, #ede9fe 0%, #e0e7ff 50%, #f0f9ff 100%)',
                    borderRadius: '18px',
                    padding: '24px 28px',
                    border: '1px solid rgba(99, 102, 241, 0.2)',
                    boxShadow: '0 4px 20px rgba(99, 102, 241, 0.08)',
                    marginBottom: '20px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    flexWrap: 'wrap',
                    gap: '16px',
                }}
            >
                <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                                                <h1 style={{ margin: 0, fontSize: '22px', fontWeight: 800, color: '#1e1b4b' }}>
                            {t.studioTitle}
                        </h1>
                        <span
                            style={{
                                background: 'var(--accent-pastel)',
                                border: '1px solid rgba(99, 102, 241, 0.3)',
                                color: '#4338ca',
                                fontSize: '11px',
                                fontWeight: 800,
                                padding: '3px 10px',
                                borderRadius: '20px',
                            }}
                        >
                            Multi-Tenant Isolated
                        </span>
                    </div>
                    <p style={{ margin: '6px 0 0 0', fontSize: '13px', color: '#475569' }}>
                        {t.studioSub}
                    </p>
                </div>

                <div style={{ display: 'flex', gap: '8px' }}>
                    <button
                        className="btn"
                        onClick={() => {
                            clearForm();
                            setActiveStudioTab('wizard');
                        }}
                    >
                        {t.newCompanyBtn}
                    </button>
                    <button className="btn ghost" onClick={onRefresh} disabled={busy}>
                        {loading ? '...' : t.refreshBtn}
                    </button>
                </div>
            </div>

            {/* Studio Navigation Bar */}
            <div
                style={{
                    display: 'flex',
                    gap: '8px',
                    marginBottom: '20px',
                    borderBottom: '1px solid var(--line)',
                    paddingBottom: '12px',
                    flexWrap: 'wrap',
                }}
            >
                {[
                    { id: 'wizard', icon: <Icon name="wand" size={18} />, label: t.studioTabWizard },
                    { id: 'endpoints', icon: <Icon name="link" size={18} />, label: t.studioTabEndpoints },
                    { id: 'features', icon: <Icon name="sliders" size={18} />, label: lang === 'he' ? 'אפשרויות מופעלות' : 'Capabilities & Features' },
                    { id: 'list', icon: <Icon name="clipboard" size={18} />, label: `${t.studioTabList} (${companies.length})` },
                ].map((tab) => (

                    <button
                        key={tab.id}
                        onClick={() => setActiveStudioTab(tab.id as typeof activeStudioTab)}
                        style={{
                            background: activeStudioTab === tab.id ? 'var(--accent-pastel)' : '#ffffff',
                            border: activeStudioTab === tab.id ? '1.5px solid var(--accent)' : '1px solid var(--card-border)',
                            color: activeStudioTab === tab.id ? '#4338ca' : 'var(--ink-secondary)',
                            padding: '10px 18px',
                            borderRadius: '10px',
                            cursor: 'pointer',
                            fontSize: '13px',
                            fontWeight: 700,
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                            transition: 'all 0.2s',
                            boxShadow: 'var(--shadow-sm)',
                        }}
                    >
                        <span>{tab.icon}</span>
                        {tab.label}
                    </button>
                ))}
            </div>

            {/* TAB 1: Company Creation Wizard */}
            {activeStudioTab === 'wizard' && (
                <div className="card" style={{ marginBottom: '20px' }}>
                    <div style={{ marginBottom: '18px' }}>
                        <h2 style={{ fontSize: '16px', fontWeight: 800, color: 'var(--ink)', margin: '0 0 4px 0' }}>
                            {companyId ? `${name || companyId}` : (lang === 'he' ? 'הגדרת זהות החברה ותחום הפעילות' : 'Company Identity & Domain')}
                        </h2>
                        <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted)' }}>
                            {lang === 'he' ? 'בחר את תחום הפעילות להפעלת מודל ההבנה הסמנטית המתאים.' : 'Select business domain to enable tailored semantic understanding.'}
                        </p>
                    </div>

                    {/* Domain Preset Cards */}
                    <div style={{ marginBottom: '20px' }}>
                        <label className="label">{t.domainSelectorLabel}</label>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '10px' }}>
                            {DOMAIN_OPTIONS.map((d) => {
                                const isSelected = domainType === d.id;
                                return (
                                    <div
                                        key={d.id}
                                        onClick={() => handleSelectDomainPreset(d)}
                                        style={{
                                            background: isSelected ? 'var(--accent-pastel)' : '#ffffff',
                                            border: isSelected ? '2px solid var(--accent)' : '1px solid var(--card-border)',
                                            borderRadius: '12px',
                                            padding: '12px 14px',
                                            cursor: 'pointer',
                                            transition: 'all 0.2s',
                                            boxShadow: 'var(--shadow-sm)',
                                        }}
                                    >
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                                            <span style={{ fontSize: '20px' }}>{d.icon}</span>
                                            <span style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)' }}>
                                                {lang === 'he' ? d.nameHe : d.nameEn}
                                            </span>
                                        </div>
                                        <div style={{ fontSize: '11px', color: '#4338ca', fontWeight: 700, marginBottom: '6px' }}>
                                            {lang === 'he' ? d.nameEn : d.nameHe}
                                        </div>
                                        <div style={{ fontSize: '11px', color: 'var(--muted)', lineHeight: '1.4' }}>
                                            {lang === 'he' ? d.descHe : d.descEn}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    </div>

                    {/* Data types: a product catalog, content sources, or both */}
                    <div style={{ marginBottom: '20px' }}>
                        <label className="label">{lang === 'he' ? 'סוגי המידע שהחברה סוחבת' : 'Data this company collects'}</label>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '10px' }}>
                            {DATA_TYPE_OPTIONS.map((option) => {
                                const checked = dataTypes.includes(option.id);
                                const last = checked && dataTypes.length === 1;
                                return (
                                    <label
                                        key={option.id}
                                        title={last ? (lang === 'he' ? 'חובה להשאיר לפחות סוג מידע אחד' : 'At least one data type must stay selected') : undefined}
                                        style={{
                                            display: 'flex',
                                            gap: '10px',
                                            alignItems: 'flex-start',
                                            background: checked ? 'var(--accent-pastel)' : '#ffffff',
                                            border: checked ? '2px solid var(--accent)' : '1px solid var(--card-border)',
                                            borderRadius: '12px',
                                            padding: '12px 14px',
                                            cursor: last ? 'default' : 'pointer',
                                            boxShadow: 'var(--shadow-sm)',
                                        }}
                                    >
                                        <input
                                            type="checkbox"
                                            className="check"
                                            checked={checked}
                                            disabled={last}
                                            aria-label={lang === 'he' ? option.nameHe : option.nameEn}
                                            onChange={() => toggleDataType(option.id)}
                                            style={{ marginTop: '2px' }}
                                        />
                                        <span>
                                            <span style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                                                <Icon name={option.icon} size={18} />
                                                <span style={{ fontSize: '13px', fontWeight: 800, color: 'var(--ink)' }}>
                                                    {lang === 'he' ? option.nameHe : option.nameEn}
                                                </span>
                                            </span>
                                            <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted)', lineHeight: '1.4' }}>
                                                {lang === 'he' ? option.descHe : option.descEn}
                                            </span>
                                        </span>
                                    </label>
                                );
                            })}
                        </div>
                        <p style={{ margin: '8px 0 0 0', fontSize: '12px', color: 'var(--muted)' }}>
                            {lang === 'he'
                                ? 'אפשר לבחור סוג אחד או את שניהם. החיפוש וה-MCP עונים רק מהסוגים שנבחרו; אינדקסים של סוג שכובה נשמרים ולא נסחבים.'
                                : 'Choose one type or both. Search and MCP answer only from the chosen types; indexes of a switched-off type are kept but not crawled.'}
                        </p>
                    </div>

                    {/* Inputs Form */}
                    <div className="form-grid" style={{ marginBottom: '16px' }}>
                        <div>
                            <div className="label">{t.companyNameLabel}</div>
                            <input
                                className="input"
                                placeholder={lang === 'he' ? 'לדוגמה: מרכזים רפואיים אסותא' : 'e.g. Assuta Medical Center'}
                                value={name}
                                onChange={(e) => handleNameChange(e.target.value)}
                            />
                        </div>
                        <div>
                            <div className="label">{t.companySlugLabel}</div>
                            <input
                                className="input"
                                placeholder="auto-generated-slug"
                                value={companyId}
                                onChange={(e) => setCompanyId(slugify(e.target.value))}
                                style={{ direction: 'ltr', fontFamily: 'JetBrains Mono, monospace' }}
                            />
                        </div>
                        <div>
                            <div className="label">{t.descriptionLabel}</div>
                            <input
                                className="input"
                                placeholder={lang === 'he' ? 'לדוגמה: אינדקס רופאים ומומחים' : 'e.g. Specialists and clinics index'}
                                value={description}
                                onChange={(e) => setDescription(e.target.value)}
                            />
                        </div>
                    </div>

                    <div className="inline" style={{ marginTop: '14px', marginBottom: '14px' }}>
                        <input
                            type="checkbox"
                            className="check"
                            checked={active}
                            onChange={(e) => setActive(e.target.checked)}
                            id="activeCheck"
                        />
                        <label htmlFor="activeCheck" style={{ fontWeight: 700, color: 'var(--ink)', cursor: 'pointer' }}>
                            {t.activeTenantLabel}
                        </label>
                    </div>

                    <div className="inline" style={{ marginTop: '16px', gap: '10px' }}>
                        <button className="btn" onClick={save} disabled={busy}>
                            {saving ? '...' : t.saveAndGenerateBtn}
                        </button>
                        {companyId && (
                            <button className="btn danger" onClick={remove} disabled={busy}>
                                {t.deleteCompanyBtn}
                            </button>
                        )}
                        <button className="btn ghost" onClick={clearForm}>
                            {t.resetFormBtn}
                        </button>
                    </div>
                </div>
            )}

            {/* TAB 2: Generated Endpoints & URLs */}
            {activeStudioTab === 'endpoints' && (
                <div className="card" style={{ marginBottom: '20px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
                        <div>
                            <h2 style={{ fontSize: '17px', fontWeight: 800, color: 'var(--ink)', margin: '0 0 4px 0' }}>
                                 {t.endpointsTitle}: {name || companyId || ''}
                            </h2>
                            <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted)' }}>
                                {t.endpointsSub}
                            </p>
                        </div>
                        {companyId && (
                            <span className="chip">
                                {currentDomainInfo.icon} {lang === 'he' ? currentDomainInfo.nameHe : currentDomainInfo.nameEn}
                            </span>
                        )}
                    </div>

                    {!companyId ? (
                        <div style={{ textAlign: 'center', padding: '30px', color: 'var(--muted)' }}>
                            {lang === 'he' ? 'אנא שמור או בחר חברה תחילה כדי לצפות בכתובות שלה.' : 'Please select or save a company first to view endpoints.'}
                        </div>
                    ) : (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                            {/* 1. Glassix MCP Endpoint Card */}
                            <div
                                style={{
                                    background: '#ffffff',
                                    borderRadius: '12px',
                                    padding: '16px',
                                    border: '1.5px solid var(--accent-pastel)',
                                    boxShadow: 'var(--shadow-sm)',
                                }}
                            >
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                                                                <span style={{ fontWeight: 800, color: 'var(--ink)', fontSize: '14px' }}>
                                            {t.endpointsMcpTitle}
                                        </span>
                                    </div>
                                    <button
                                        className="btn btn-xs"
                                        onClick={() =>
                                            copyToClipboard(
                                                endpointsData?.endpoints.glassix_mcp_url || `http://localhost:8777/mcp/${companyId}`,
                                                'Glassix MCP'
                                            )
                                        }
                                    >
                                        {t.copyMcpBtn}
                                    </button>
                                </div>
                                <code
                                    style={{
                                        display: 'block',
                                        background: '#f8fafc',
                                        padding: '10px 14px',
                                        borderRadius: '8px',
                                        color: '#4338ca',
                                        fontFamily: 'JetBrains Mono, monospace',
                                        fontSize: '13px',
                                        direction: 'ltr',
                                        border: '1px solid #e2e8f0',
                                    }}
                                >
                                    {endpointsData?.endpoints.glassix_mcp_url || `http://localhost:8777/mcp/${companyId}`}
                                </code>
                            </div>

                            {/* 2. Search API Endpoint Card */}
                            <div
                                style={{
                                    background: '#ffffff',
                                    borderRadius: '12px',
                                    padding: '16px',
                                    border: '1.5px solid var(--accent-cyan-pastel)',
                                    boxShadow: 'var(--shadow-sm)',
                                }}
                            >
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                                                                <span style={{ fontWeight: 800, color: 'var(--ink)', fontSize: '14px' }}>
                                            {t.endpointsSearchTitle}
                                        </span>
                                    </div>
                                    <button
                                        className="btn btn-xs ghost"
                                        onClick={() =>
                                            copyToClipboard(
                                                endpointsData?.endpoints.search_api_url || `http://localhost:8777/v1/search?company_id=${companyId}`,
                                                'Search API'
                                            )
                                        }
                                    >
                                        {t.copySearchBtn}
                                    </button>
                                </div>
                                <code
                                    style={{
                                        display: 'block',
                                        background: '#f8fafc',
                                        padding: '10px 14px',
                                        borderRadius: '8px',
                                        color: '#0284c7',
                                        fontFamily: 'JetBrains Mono, monospace',
                                        fontSize: '13px',
                                        direction: 'ltr',
                                        border: '1px solid #e2e8f0',
                                    }}
                                >
                                    {endpointsData?.endpoints.search_api_url || `http://localhost:8777/v1/search?company_id=${companyId}`}
                                </code>
                            </div>

                            {/* 3. Catalog Ingestion Endpoint Card */}
                            <div
                                style={{
                                    background: '#ffffff',
                                    borderRadius: '12px',
                                    padding: '16px',
                                    border: '1.5px solid var(--accent-emerald-pastel)',
                                    boxShadow: 'var(--shadow-sm)',
                                }}
                            >
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                                                                <span style={{ fontWeight: 800, color: 'var(--ink)', fontSize: '14px' }}>
                                            {t.endpointsIngestTitle}
                                        </span>
                                    </div>
                                    <button
                                        className="btn btn-xs ghost"
                                        onClick={() =>
                                            copyToClipboard(
                                                endpointsData?.endpoints.catalog_ingest_url || `http://localhost:8777/v1/catalogs/ingest?company_id=${companyId}`,
                                                'Catalog Ingest'
                                            )
                                        }
                                    >
                                        {t.copyIngestBtn}
                                    </button>
                                </div>
                                <code
                                    style={{
                                        display: 'block',
                                        background: '#f8fafc',
                                        padding: '10px 14px',
                                        borderRadius: '8px',
                                        color: '#059669',
                                        fontFamily: 'JetBrains Mono, monospace',
                                        fontSize: '13px',
                                        direction: 'ltr',
                                        border: '1px solid #e2e8f0',
                                    }}
                                >
                                    {endpointsData?.endpoints.catalog_ingest_url || `http://localhost:8777/v1/catalogs/ingest?company_id=${companyId}`}
                                </code>
                            </div>

                            {/* 4. Auto-Generated API Key Card */}
                            <div
                                style={{
                                    background: '#ffffff',
                                    borderRadius: '12px',
                                    padding: '16px',
                                    border: '1.5px solid var(--accent-peach-pastel)',
                                    boxShadow: 'var(--shadow-sm)',
                                }}
                            >
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '8px' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                                                                <span style={{ fontWeight: 800, color: 'var(--ink)', fontSize: '14px' }}>
                                            {t.endpointsApiKeyTitle}
                                        </span>
                                    </div>
                                    <div style={{ display: 'flex', gap: '6px' }}>
                                        <button
                                            className="btn btn-xs"
                                            onClick={() => handleGenerateApiKey('live')}
                                            disabled={generatingKey}
                                            style={{ background: 'linear-gradient(135deg, #f59e0b 0%, #d97706 100%)' }}
                                        >
                                            {generatingKey ? '...' : (lang === 'he' ? 'הנפק מפתח נוסף' : 'Generate Key')}
                                        </button>
                                        <button
                                            className="btn btn-xs ghost"
                                            onClick={() =>
                                                copyToClipboard(
                                                    activeApiKey || (endpointsData?.glassix_config?.headers?.['x-api-key'] || 'hc_live_demo'),
                                                    'API Key'
                                                )
                                            }
                                        >
                                            {t.copyApiKeyBtn}
                                        </button>
                                    </div>
                                </div>
                                <code
                                    style={{
                                        display: 'block',
                                        background: '#f8fafc',
                                        padding: '10px 14px',
                                        borderRadius: '8px',
                                        color: '#b45309',
                                        fontFamily: 'JetBrains Mono, monospace',
                                        fontSize: '13px',
                                        direction: 'ltr',
                                        border: '1px solid #e2e8f0',
                                    }}
                                >
                                    {activeApiKey || (endpointsData?.glassix_config?.headers?.['x-api-key'] || 'hc_live_auto_generated')}
                                </code>
                            </div>
                        </div>
                    )}

                </div>
            )}

            {/* TAB 3: How to Add Index to Company */}
            {activeStudioTab === 'addIndex' && (
                <div className="card" style={{ marginBottom: '20px' }}>
                    <div style={{ marginBottom: '18px' }}>
                        <h2 style={{ fontSize: '17px', fontWeight: 800, color: 'var(--ink)', margin: '0 0 4px 0' }}>
                             {t.addIndexTitle} ({name || companyId})
                        </h2>
                        <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted)' }}>
                            {t.addIndexSub}
                        </p>
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '20px' }}>
                        {/* Option 1: AI Web Crawler */}
                        <div
                            style={{
                                background: '#ffffff',
                                borderRadius: '14px',
                                padding: '18px',
                                border: '1.5px solid var(--accent-pastel)',
                                display: 'flex',
                                flexDirection: 'column',
                                justifyContent: 'space-between',
                                boxShadow: 'var(--shadow-sm)',
                            }}
                        >
                            <div>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                                                                        <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: 'var(--ink)' }}>
                                        {t.optionAiCrawlerTitle}
                                    </h3>
                                </div>
                                <p style={{ fontSize: '13px', color: 'var(--muted)', lineHeight: '1.5' }}>
                                    {t.optionAiCrawlerDesc}
                                </p>
                            </div>
                            <button
                                className="btn"
                                onClick={() => {
                                    const id = companyId.trim();
                                    if (id) {
                                        onOpenWorkspace(id, 'companyIndexes');
                                        return;
                                    }
                                    onToast(
                                        lang === 'he'
                                            ? 'שמרו או בחרו חברה ואז פתחו אינדקסים מתוך מרחב החברה'
                                            : 'Save or select a company, then open Indexes from its workspace',
                                        'error'
                                    );
                                }}
                                style={{ marginTop: '12px' }}
                            >
                                {t.optionAiCrawlerBtn}
                            </button>
                        </div>

                        {/* Option 2: Direct JSONL Ingestion */}
                        <div
                            style={{
                                background: '#ffffff',
                                borderRadius: '14px',
                                padding: '18px',
                                border: '1.5px solid var(--accent-emerald-pastel)',
                                boxShadow: 'var(--shadow-sm)',
                            }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                                                                <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: 'var(--ink)' }}>
                                    {t.optionDirectUploadTitle}
                                </h3>
                            </div>
                            <p style={{ fontSize: '13px', color: 'var(--muted)', lineHeight: '1.5' }}>
                                {t.optionDirectUploadDesc}
                            </p>

                            <textarea
                                className="input"
                                rows={4}
                                placeholder={t.directUploadPlaceholder}
                                value={jsonInput}
                                onChange={(e) => setJsonInput(e.target.value)}
                                style={{ direction: 'ltr', fontFamily: 'JetBrains Mono, monospace', fontSize: '12px', marginTop: '8px' }}
                            />

                            {ingestSuccess && (
                                <div style={{ color: 'var(--accent-emerald)', fontSize: '13px', fontWeight: 700, marginTop: '8px' }}>
                                    {ingestSuccess}
                                </div>
                            )}

                            <button
                                className="btn"
                                onClick={handleDirectIngest}
                                disabled={ingesting || !jsonInput.trim()}
                                style={{ marginTop: '12px', background: 'linear-gradient(135deg, #10b981 0%, #059669 100%)' }}
                            >
                                {ingesting ? '...' : t.optionDirectUploadBtn}
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* TAB 4: Companies List Table */}
            {activeStudioTab === 'list' && (
                <div className="card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                        <div className="label" style={{ margin: 0, fontSize: '13px' }}>
                            {t.studioTabList} ({companies.length})
                        </div>
                    </div>

                    {companies.length === 0 ? (
                        <div style={{ textAlign: 'center', padding: '40px', color: 'var(--muted)' }}>
                            {lang === 'he' ? 'לא נמצאו חברות במערכת.' : 'No companies found.'}
                        </div>
                    ) : (
                        <div style={{ overflowX: 'auto' }}>
                            <table>
                                <thead>
                                    <tr>
                                        <th>{lang === 'he' ? 'תחום' : 'Domain'}</th>
                                        <th>{lang === 'he' ? 'מזהה חברה (Slug)' : 'Slug ID'}</th>
                                        <th>{lang === 'he' ? 'שם חברה' : 'Company Name'}</th>
                                        <th>{lang === 'he' ? 'ספקים מורשים' : 'Vendors'}</th>
                                        <th>Glassix MCP</th>
                                        <th>{t.colStatus}</th>
                                        <th>{t.colActions}</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {companies.map((c) => {
                                        const dInfo = DOMAIN_OPTIONS.find((d) => d.id === c.domain_type) || DOMAIN_OPTIONS[4];
                                        return (
                                            <tr key={c.company_id} className="clickable-row" onClick={() => selectCompany(c)}>
                                                <td>
                                                    <span style={{ fontSize: '18px' }} title={lang === 'he' ? dInfo.nameHe : dInfo.nameEn}>
                                                        {dInfo.icon}
                                                    </span>
                                                </td>
                                                <td>
                                                    <code style={{ color: '#4338ca' }}>{c.company_id}</code>
                                                </td>
                                                <td style={{ fontWeight: 800, color: 'var(--ink)' }}>{c.name}</td>
                                                <td>
                                                    {(c.vendors || []).map((v) => (
                                                        <span key={v} className="chip">
                                                            {v}
                                                        </span>
                                                    ))}
                                                </td>
                                                <td>
                                                    <button
                                                        className="btn ghost btn-xs"
                                                        onClick={(e) => {
                                                            e.stopPropagation();
                                                            copyToClipboard(
                                                                `http://localhost:8777/mcp/${c.company_id}`,
                                                                'Glassix MCP'
                                                            );
                                                        }}
                                                    >
                                                        {t.copyMcpBtn}
                                                    </button>
                                                </td>
                                                <td>
                                                    <span className={`cc-status ${c.active ? 'active' : 'inactive'}`}>
                                                        {c.active ? t.active : t.inactive}
                                                    </span>
                                                </td>
                                                <td>
                                                    <button
                                                        className="btn btn-xs"
                                                        onClick={(e) => {
                                                            e.stopPropagation();
                                                            onOpenWorkspace(c.company_id);
                                                        }}
                                                    >
                                                        {t.openWorkspaceBtn}
                                                    </button>
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    )}
                </div>
            )}



            {/* TAB 5: FEATURES & CAPABILITIES */}

            {activeStudioTab === 'features' && (
                <div className="card" style={{ background: '#ffffff', borderRadius: '16px', border: '1.5px solid var(--accent-pastel)', padding: '24px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                                        <div>
                                <h2 style={{ margin: 0, fontSize: '18px', fontWeight: 800, color: 'var(--ink)' }}>
                                    {lang === 'he' ? 'אפשרויות ויכולות מופעלות לכל חברה' : 'Company Capabilities & Feature Toggles'}
                                </h2>
                                <p style={{ margin: '3px 0 0 0', fontSize: '13px', color: 'var(--muted)' }}>
                                    {lang === 'he'
                                        ? 'קבע אילו יכולות מערכת פעילות ומורשות עבור כל חברה (בידוד והרשאות מלאות).'
                                        : 'Configure which system capabilities are enabled per tenant.'}
                                </p>
                            </div>
                        </div>

                        {/* Select Company Dropdown */}
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                            <label className="label" style={{ margin: 0, fontSize: '12px', fontWeight: 800 }}>
                                {lang === 'he' ? 'בחר חברה:' : 'Select Company:'}
                            </label>
                            <select
                                className="select"
                                value={featuresCompanyId || companyId || (companies[0]?.company_id || '')}
                                onChange={(e) => loadFeaturesForCompany(e.target.value)}
                                style={{ fontWeight: 700, minWidth: '180px' }}
                            >
                                {companies.map((c) => (
                                    <option key={c.company_id} value={c.company_id}>
                                        {c.name} ({c.company_id})
                                    </option>
                                ))}
                            </select>
                        </div>
                    </div>

                    {/* Features Grid */}
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '16px', marginBottom: '24px' }}>
                        {[
                            {
                                key: 'crawling_enabled',
                                icon: <Icon name="crawl" size={18} />,
                                titleHe: 'סחיבה אוטונומית (Autonomous Crawling)',
                                titleEn: 'Autonomous Web Crawling',
                                descHe: 'הפעלת מנוע הזחלנים האוטונומי לסריקת אתרי ספקים ואיסוף קטלוגים.',
                                descEn: 'Enable crawler engine to fetch vendor product catalogs.',
                            },
                            {
                                key: 'smart_ai_enabled',
                                icon: <Icon name="brain" size={18} />,
                                titleHe: 'מנוע AI וכיול אתרים (Smart AI Engine)',
                                titleEn: 'Smart AI & Reasoning',
                                descHe: 'שימוש במודלי שפה (Gemini 3.8 Flash / Claude / GPT) לפענוח DOM והבנת שאילתות.',
                                descEn: 'Enable LLM models for DOM parsing, triage, and intent reasoning.',
                            },
                            {
                                key: 'vector_search_enabled',
                                icon: <Icon name="search" size={18} />,
                                titleHe: 'חיפוש סמנטי ב-PGVector (Vector Search)',
                                titleEn: 'PGVector Semantic Search',
                                descHe: 'ביצוע חיפושים היברידיים וסמנטיים מבוססי Embeddings במחיצה הייעודית.',
                                descEn: 'Enable semantic embeddings and vector similarity queries per tenant partition.',
                            },
                            {
                                key: 'glassix_mcp_enabled',
                                icon: <Icon name="robot" size={18} />,
                                titleHe: 'מחבר Glassix MCP Bot (MCP Connector)',
                                titleEn: 'Glassix MCP Connector',
                                descHe: 'Glassix מתחבר ל-MCP שלנו ושואל את הקטלוג של החברה. אנחנו לא מתחברים החוצה ל-Glassix לצ׳אט.',
                                descEn: 'Glassix connects to our MCP and reads this company catalog. We do not connect out to Glassix for chat.',
                            },
                            {
                                key: 'auth_crawling_enabled',
                                icon: <Icon name="lock" size={18} />,
                                titleHe: 'סחיבת אתרים מאובטחים (Protected Sites)',
                                titleEn: 'Protected Sites / Auth Crawling',
                                descHe: 'אישור כניסה עם שם משתמש וסיסמה לאתרים סגורים וסחיבת קטלוגים מוגנים.',
                                descEn: 'Allow login credentials probing and session cookie crawling.',
                            },
                            {
                                key: 'auto_healing_enabled',
                                icon: <Icon name="tools" size={18} />,
                                titleHe: 'כיול וריפוי עצמי (Auto-Healing Selectors)',
                                titleEn: 'Auto-Healing Selectors',
                                descHe: 'זיהוי ועדכון אוטומטי של סלקטורים שנשברו עקב שינוי עיצוב באתר היצרן.',
                                descEn: 'Automatically repair broken CSS/XPath selectors upon layout changes.',
                            },
                        ].map((item) => {
                            const isChecked = features[item.key as keyof typeof features] ?? true;
                            return (
                                <div
                                    key={item.key}
                                    style={{
                                        background: isChecked ? 'var(--accent-pastel)' : '#f8fafc',
                                        border: isChecked ? '1.5px solid var(--accent)' : '1px solid #e2e8f0',
                                        borderRadius: '14px',
                                        padding: '16px',
                                        display: 'flex',
                                        flexDirection: 'column',
                                        justifyContent: 'space-between',
                                        transition: 'all 0.2s',
                                    }}
                                >
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '8px' }}>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                            <span style={{ fontSize: '22px' }}>{item.icon}</span>
                                            <strong style={{ fontSize: '14px', color: 'var(--ink)' }}>
                                                {lang === 'he' ? item.titleHe : item.titleEn}
                                            </strong>
                                        </div>
                                        <input
                                            type="checkbox"
                                            checked={isChecked}
                                            onChange={(e) =>
                                                setFeatures((prev) => ({
                                                    ...prev,
                                                    [item.key]: e.target.checked,
                                                }))
                                            }
                                            style={{ width: '20px', height: '20px', cursor: 'pointer', accentColor: 'var(--accent)' }}
                                        />
                                    </div>
                                    <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)', lineHeight: '1.4' }}>
                                        {lang === 'he' ? item.descHe : item.descEn}
                                    </p>
                                </div>
                            );
                        })}
                    </div>

                    {/* Action Bar */}
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderTop: '1px solid var(--line)', paddingTop: '16px' }}>
                        <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                            {loadingFeatures ? 'טוען הגדרות...' : (lang === 'he' ? 'שינויים נשמרים ישירות במחיצת החברה' : 'Saved directly to tenant partition')}
                        </span>
                        <button
                            type="button"
                            className="btn"
                            onClick={handleSaveFeatures}
                            disabled={savingFeatures || loadingFeatures}
                            style={{ padding: '8px 24px', fontSize: '13px', fontWeight: 800 }}
                        >
                            {savingFeatures ? 'שומר...' : (lang === 'he' ? 'שמור אפשרויות לחברה' : 'Save Company Features')}
                        </button>
                    </div>
                </div>
            )}
        </div>
    );
}
