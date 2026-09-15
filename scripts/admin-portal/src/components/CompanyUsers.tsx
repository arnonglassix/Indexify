import { errorMessage } from '../errors';
import React, { useState, useEffect, useCallback } from 'react';
import type { Company, ApiKeys, CompanyUser, UserAction } from '../types';
import * as api from '../api';
import { Icon } from './icons';
import { useI18n } from '../i18n';

interface CompanyUsersProps {
    company: Company;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
}

const ROLE_DEFINITIONS = [
    {
        id: 'owner',
        icon: <Icon name="crown" size={18} />,
        nameHe: 'בעלים (Owner)',
        nameEn: 'Owner',
        badgeColor: '#b45309',
        badgeBg: 'var(--accent-peach-pastel)',
        descHe: 'שליטה מלאה במרחב החברה, ניהול משתמשים, מפתחות API ואינדקס.',
        descEn: 'Full workspace control, manage users, API keys, and catalogs.',
    },
    {
        id: 'admin',
        icon: <Icon name="shield" size={18} />,
        nameHe: 'מנהל מערכת (Admin)',
        nameEn: 'Admin',
        badgeColor: '#4338ca',
        badgeBg: 'var(--accent-pastel)',
        descHe: 'ניהול משתמשים, סחיבת קטלוגים, בדיקות ודוחות.',
        descEn: 'Manage team users, crawl catalogs, tests, and analytics.',
    },
    {
        id: 'catalog_editor',
        icon: <Icon name="edit" size={18} />,
        nameHe: 'עורך קטלוג (Editor)',
        nameEn: 'Catalog Editor',
        badgeColor: '#047857',
        badgeBg: 'var(--accent-emerald-pastel)',
        descHe: 'הזנת מוצרים, עריכת קטלוג, הרצת זחלנים ואינדקס.',
        descEn: 'Ingest products, edit catalog, launch crawlers, and sync index.',
    },
    {
        id: 'viewer',
        icon: <Icon name="eye" size={18} />,
        nameHe: 'צופה (Viewer)',
        nameEn: 'Viewer',
        badgeColor: '#475569',
        badgeBg: '#f1f5f9',
        descHe: 'צפייה בתוצאות חיפוש וסימולטור בוט בלבד, ללא יכולת שינוי.',
        descEn: 'Read-only access to catalog search and chat simulation.',
    },
];

// What a user may be allowed to change; matches backend/services/permissions.py.
const ACTION_DEFINITIONS: { id: UserAction; he: string; en: string }[] = [
    { id: 'curate', he: 'עריכה והסרה של דפים ומוצרים', en: 'Edit and remove pages and products' },
    { id: 'upload', he: 'העלאת קבצים', en: 'Upload files' },
    { id: 'crawl', he: 'הפעלה ועצירה של סחיבה', en: 'Start and stop crawls' },
    { id: 'sources', he: 'הגדרת מקורות, אינדקסים וכיול', en: 'Set up sources, indexes and calibration' },
    { id: 'publish', he: 'פרסום לחיפוש ואישור סחיבה מעוכבת', en: 'Publish to search and approve held crawls' },
    { id: 'quality', he: 'בדיקות איכות החיפוש', en: 'Search quality checks' },
];
const ALL_ACTIONS = ACTION_DEFINITIONS.map((item) => item.id);
const ROLE_ACTIONS: Record<CompanyUser['role'], UserAction[]> = {
    owner: ALL_ACTIONS, admin: ALL_ACTIONS, catalog_editor: ALL_ACTIONS, viewer: [],
};

export const CompanyUsers: React.FC<CompanyUsersProps> = ({ company, keys, onToast }) => {
    const { t, lang, dir } = useI18n();
    const [users, setUsers] = useState<CompanyUser[]>([]);
    const [loading, setLoading] = useState(false);
    const [showModal, setShowModal] = useState(false);
    const [editingUser, setEditingUser] = useState<CompanyUser | null>(null);

    // Form State
    const [email, setEmail] = useState('');
    const [fullName, setFullName] = useState('');
    const [password, setPassword] = useState('');
    const [role, setRole] = useState<'owner' | 'admin' | 'catalog_editor' | 'viewer'>('catalog_editor');
    const [saving, setSaving] = useState(false);
    // Per-user access: the role's actions or the user's own, and optionally only some sources.
    const [customActions, setCustomActions] = useState(false);
    const [actions, setActions] = useState<UserAction[]>(ALL_ACTIONS);
    const [limitSources, setLimitSources] = useState(false);
    const [sources, setSources] = useState<string[]>([]);
    const [sourceNames, setSourceNames] = useState<string[] | null>(null);
    const he = lang === 'he';

    useEffect(() => {
        if (!showModal) return;
        setSourceNames(null);
        api.loadVendorDefinitions(keys, company.company_id)
            .then((data) => setSourceNames(((data.vendors || []) as { name?: string }[]).map((row) => String(row.name || '')).filter(Boolean)))
            .catch(() => setSourceNames([]));
    }, [showModal, keys, company.company_id]);

    const openForm = (user: CompanyUser | null) => {
        setEditingUser(user);
        setEmail(user?.email || '');
        setFullName(user?.full_name || '');
        setPassword('');
        setRole(user?.role || 'catalog_editor');
        setCustomActions(!!user?.permissions);
        setActions(user?.permissions || (user ? ROLE_ACTIONS[user.role] : ALL_ACTIONS));
        setLimitSources(!!user?.sources);
        setSources(user?.sources || []);
        setShowModal(true);
    };

    // Search filter
    const [searchQuery, setSearchQuery] = useState('');

    const loadUsers = useCallback(async () => {
        setLoading(true);
        try {
            const res = await api.loadCompanyUsers(keys, company.company_id);
            setUsers(res.users || []);
        } catch (err: unknown) {
            onToast(`Error: ${errorMessage(err)}`, 'error');
        } finally {
            setLoading(false);
        }
    }, [company.company_id, keys, onToast]);

    useEffect(() => { void loadUsers(); }, [loadUsers]);

    async function handleCreateUser(e: React.FormEvent) {
        e.preventDefault();
        if (!email.trim() || (!editingUser && password.length < 10)) {
            alert(lang === 'he' ? 'אנא הזן אימייל וסיסמה' : 'Please enter email and password');
            return;
        }
        setSaving(true);
        // Owners and admins always have full access, so nothing of their own is kept.
        const fullAccess = role === 'owner' || role === 'admin';
        const access = {
            permissions: fullAccess || !customActions ? null : actions,
            sources: fullAccess || !limitSources ? null : sources,
        };
        try {
            if (editingUser) await api.updateCompanyUser(keys, company.company_id, editingUser.user_id, {
                full_name: fullName.trim(), role, ...access, ...(password ? { password } : {}),
            });
            else await api.createCompanyUser(keys, company.company_id, {
                email: email.trim(),
                full_name: fullName.trim() || email.split('@')[0],
                password,
                role,
                active: true,
                ...access,
            });
            onToast(lang === 'he' ? `פרטי המשתמש ${email} נשמרו` : `User ${email} saved`, 'success');
            setShowModal(false);
            setEditingUser(null);
            setEmail('');
            setFullName('');
            setPassword('');
            setRole('catalog_editor');
            setCustomActions(false);
            setLimitSources(false);
            setSources([]);
            await loadUsers();
        } catch (err: unknown) {
            alert(`Error: ${errorMessage(err)}`);
        } finally {
            setSaving(false);
        }
    }

    async function handleToggleActive(user: CompanyUser) {
        try {
            await api.updateCompanyUser(keys, company.company_id, user.user_id, {
                active: !user.active,
            });
            onToast(
                lang === 'he'
                    ? `המשתמש ${user.email} ${!user.active ? 'הופעל' : 'הושבת'} בהצלחה!`
                    : `User ${user.email} status updated!`,
                'success'
            );
            await loadUsers();
        } catch (err: unknown) {
            onToast(`Error: ${errorMessage(err)}`, 'error');
        }
    }

    async function handleDeleteUser(user: CompanyUser) {
        if (!window.confirm(lang === 'he' ? `למחוק את ${user.email}?` : `Delete ${user.email}?`)) return;
        try {
            await api.deleteCompanyUser(keys, company.company_id, user.user_id);
            onToast(lang === 'he' ? `המשתמש ${user.email} נמחק` : `User ${user.email} deleted`, 'success');
            await loadUsers();
        } catch (err: unknown) {
            onToast(`Error: ${errorMessage(err)}`, 'error');
        }
    }

    const filteredUsers = users.filter(
        (u) =>
            u.email.toLowerCase().includes(searchQuery.toLowerCase()) ||
            u.full_name.toLowerCase().includes(searchQuery.toLowerCase())
    );

    // A user's own permissions and sources, in a word, under their role.
    const accessSummary = (u: CompanyUser) => {
        if (u.role === 'owner' || u.role === 'admin') return null;
        const parts: string[] = [];
        if (u.permissions) parts.push(he ? `הרשאות מותאמות: ${u.permissions.length}` : `Custom permissions: ${u.permissions.length}`);
        if (u.sources) parts.push(he ? `מוגבל ל-${u.sources.length} מקורות` : `Limited to ${u.sources.length} sources`);
        return parts.length ? <div className="meta">{parts.join(' · ')}</div> : null;
    };

    return (
        <div style={{ direction: dir, padding: '10px 0' }}>
            <div className="card" style={{ marginBottom: 18 }}>
                <h2>{lang === 'he' ? 'כניסה עצמאית לחברה' : 'Company sign-in'}</h2>
                <p>{lang === 'he' ? 'הוסיפו משתמש בתפקיד מנהל או בעלים לניהול עצמאי של האינדקסים והצוות. שתפו עם העובדים את הקישור הזה:' : 'Create an owner or admin account for independent catalog and team management. Share this link with your team:'}</p>
                <a href={`${window.location.origin}/portal/#/login/${encodeURIComponent(company.company_id)}`} target="_blank" rel="noreferrer">{`${window.location.origin}/portal/#/login/${company.company_id}`}</a>
            </div>
            {/* Header Banner - Pastel Gradient */}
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
                            {t.teamTitle} ({company.name})
                        </h1>
                        <span
                            style={{
                                background: 'var(--accent-emerald-pastel)',
                                border: '1px solid rgba(5, 150, 105, 0.25)',
                                color: 'var(--accent-emerald)',
                                fontSize: '11px',
                                fontWeight: 800,
                                padding: '3px 10px',
                                borderRadius: '20px',
                            }}
                        >
                            {company.company_id}
                        </span>
                    </div>
                    <p style={{ margin: '6px 0 0 0', fontSize: '13px', color: '#475569' }}>
                        {t.teamSub}
                    </p>
                </div>

                <div style={{ display: 'flex', gap: '10px' }}>
                    <button className="btn" onClick={() => openForm(null)}>
                        {t.addUserBtn}
                    </button>
                    <button className="btn ghost" onClick={loadUsers} disabled={loading}>
                        {loading ? '...' : t.refreshBtn}
                    </button>
                </div>
            </div>

            {/* Role Explanation Cards */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', marginBottom: '20px' }}>
                {ROLE_DEFINITIONS.map((r) => (
                    <div
                        key={r.id}
                        style={{
                            background: '#ffffff',
                            borderRadius: '12px',
                            padding: '14px',
                            border: `1px solid var(--card-border)`,
                            boxShadow: 'var(--shadow-sm)',
                        }}
                    >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                            <span style={{ fontSize: '18px' }}>{r.icon}</span>
                            <span style={{ fontWeight: 800, color: r.badgeColor, fontSize: '13px' }}>
                                {lang === 'he' ? r.nameHe : r.nameEn}
                            </span>
                        </div>
                        <div style={{ fontSize: '12px', color: 'var(--muted)', lineHeight: '1.4' }}>
                            {lang === 'he' ? r.descHe : r.descEn}
                        </div>
                    </div>
                ))}
            </div>

            {/* Users Table Card */}
            <div className="card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap', gap: '12px' }}>
                    <div className="label" style={{ margin: 0, fontSize: '14px' }}>
                        {t.teamTitle} ({filteredUsers.length})
                    </div>
                    <input
                        className="input"
                        placeholder={t.searchUserPlaceholder}
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        style={{ maxWidth: '300px' }}
                    />
                </div>

                {filteredUsers.length === 0 ? (
                    <div style={{ textAlign: 'center', padding: '40px', color: 'var(--muted)' }}>
                        {searchQuery ? (lang === 'he' ? 'לא נמצאו משתמשים התואמים לחיפוש.' : 'No users match your query.') : (lang === 'he' ? 'אין עדיין משתמשים במרחב החברה.' : 'No users in this company yet.')}
                    </div>
                ) : (
                    <div style={{ overflowX: 'auto' }}>
                        <table>
                            <thead>
                                <tr>
                                    <th>{t.colUser}</th>
                                    <th>{t.colEmail}</th>
                                    <th>{t.colRole}</th>
                                    <th>{t.colStatus}</th>
                                    <th>{t.colJoined}</th>
                                    <th>{t.colLastLogin}</th>
                                    <th>{t.colActions}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {filteredUsers.map((u) => {
                                    const rInfo = ROLE_DEFINITIONS.find((r) => r.id === u.role) || ROLE_DEFINITIONS[3];
                                    return (
                                        <tr key={u.user_id}>
                                            <td style={{ fontWeight: 800, color: 'var(--ink)' }}>
                                                {u.full_name}
                                            </td>
                                            <td>
                                                <code style={{ color: '#4338ca' }}>{u.email}</code>
                                            </td>
                                            <td>
                                                <span
                                                    style={{
                                                        background: rInfo.badgeBg,
                                                        color: rInfo.badgeColor,
                                                        border: `1px solid ${rInfo.badgeColor}35`,
                                                        padding: '3px 10px',
                                                        borderRadius: '16px',
                                                        fontSize: '11px',
                                                        fontWeight: 800,
                                                        display: 'inline-flex',
                                                        alignItems: 'center',
                                                        gap: '6px',
                                                    }}
                                                >
                                                    <span>{rInfo.icon}</span>
                                                    <span>{lang === 'he' ? rInfo.nameHe : rInfo.nameEn}</span>
                                                </span>
                                                {accessSummary(u)}
                                            </td>
                                            <td>
                                                <span className={`cc-status ${u.active ? 'active' : 'inactive'}`}>
                                                    {u.active ? t.active : t.inactive}
                                                </span>
                                            </td>
                                            <td style={{ color: 'var(--muted)', fontSize: '12px' }}>
                                                {u.created_at ? new Date(u.created_at * 1000).toLocaleDateString(lang === 'he' ? 'he-IL' : 'en-US') : '-'}
                                            </td>
                                            <td style={{ color: 'var(--muted)', fontSize: '12px' }}>
                                                {u.last_login_at ? new Date(u.last_login_at * 1000).toLocaleString(lang === 'he' ? 'he-IL' : 'en-US') : (lang === 'he' ? 'טרם התחבר' : 'Never')}
                                            </td>
                                            <td>
                                                <div style={{ display: 'flex', gap: '6px' }}>
                                                    <button className="btn ghost btn-xs" onClick={() => openForm(u)}>{lang === 'he' ? 'עריכת הרשאות וסיסמה' : 'Edit role and password'}</button>
                                                    <button
                                                        className="btn ghost btn-xs"
                                                        onClick={() => handleToggleActive(u)}
                                                    >
                                                        {u.active ? t.deactivateBtn : t.activateBtn}
                                                    </button>
                                                    <button
                                                        className="btn danger btn-xs"
                                                        onClick={() => handleDeleteUser(u)}
                                                    >
                                                        {t.deleteBtn}
                                                    </button>
                                                </div>
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>

            {/* Add User Modal */}
            {showModal && (
                <div className="modal-overlay" onClick={() => setShowModal(false)}>
                    <div className="modal" role="dialog" aria-modal="true" aria-label={lang === 'he' ? 'פרטי משתמש' : 'User details'} onClick={(e) => e.stopPropagation()} style={{ maxWidth: '520px' }}>
                        <div className="modal-header">
                            <h2 style={{ fontSize: '18px', fontWeight: 800, color: 'var(--ink)' }}>
                                {editingUser ? (lang === 'he' ? 'עדכון משתמש' : 'Update user') : t.addUserBtn} - {company.name}
                            </h2>
                            <button className="modal-close" onClick={() => setShowModal(false)}>
                                <Icon name="close" size={15} />
                            </button>
                        </div>
                        <div className="modal-body">
                            <p className="modal-hint">
                                {lang === 'he' ? `המשתמש יקבל גישה מבודדת למרחב החברה הנוכחית (${company.company_id}).` : `User will receive scoped access strictly to ${company.company_id}.`}
                            </p>

                            <form onSubmit={handleCreateUser}>
                                <div style={{ marginBottom: '14px' }}>
                                    <label className="label">{lang === 'he' ? 'כתובת אימייל (Username) *' : 'Email Address *'}</label>
                                    <input
                                        type="email"
                                        aria-label={lang === 'he' ? 'דוא״ל המשתמש' : 'User email'}
                                        readOnly={!!editingUser}
                                        className="input"
                                        placeholder="user@company.com"
                                        value={email}
                                        onChange={(e) => setEmail(e.target.value)}
                                        required
                                        style={{ direction: 'ltr' }}
                                    />
                                </div>

                                <div style={{ marginBottom: '14px' }}>
                                    <label className="label">{lang === 'he' ? 'שם מלא *' : 'Full Name *'}</label>
                                    <input
                                        type="text"
                                        aria-label={lang === 'he' ? 'שם המשתמש המלא' : 'User full name'}
                                        className="input"
                                        placeholder={lang === 'he' ? 'ישראל ישראלי' : 'John Doe'}
                                        value={fullName}
                                        onChange={(e) => setFullName(e.target.value)}
                                        required
                                    />
                                </div>

                                <div style={{ marginBottom: '14px' }}>
                                    <label className="label">{lang === 'he' ? 'סיסמה מאובטחת *' : 'Secure Password *'}</label>
                                    <input
                                        type="password"
                                        aria-label={lang === 'he' ? 'סיסמת המשתמש' : 'User password'}
                                        className="input"
                                        placeholder="••••••••••••"
                                        value={password}
                                        onChange={(e) => setPassword(e.target.value)}
                                        required={!editingUser}
                                        minLength={10}
                                        maxLength={128}
                                        style={{ direction: 'ltr' }}
                                    />
                                    <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '4px' }}>
                                        {editingUser ? (lang === 'he' ? 'השאירו ריק כדי לשמור את הסיסמה. שינוי הרשאה או סיסמה יבטל כניסות קודמות.' : 'Leave blank to keep the password. Role or password changes revoke previous sessions.') : (lang === 'he' ? 'יש לבחור סיסמה באורך 10 תווים לפחות. המשתמש יוכל להחליף אותה לאחר הכניסה.' : 'Choose at least 10 characters. Users can change their password after signing in.')}
                                    </div>
                                </div>

                                <div style={{ marginBottom: '18px' }}>
                                    <label className="label">{t.colRole}:</label>
                                    <select
                                        className="select"
                                        aria-label={lang === 'he' ? 'תפקיד המשתמש' : 'User role'}
                                        value={role}
                                        onChange={(e) => setRole(e.target.value as CompanyUser['role'])}
                                    >
                                        <option value="owner" disabled={api.userRole() === 'admin'}>{t.roleOwner}</option>
                                        <option value="admin">{t.roleAdmin}</option>
                                        <option value="catalog_editor">{t.roleEditor}</option>
                                        <option value="viewer">{t.roleViewer}</option>
                                    </select>
                                </div>

                                {role !== 'owner' && role !== 'admin' && (
                                    <fieldset className="access-fieldset" style={{ marginBottom: '18px' }}>
                                        <legend className="label">{he ? 'מה המשתמש יכול לשנות' : 'What this user may change'}</legend>
                                        <label className="inline">
                                            <input
                                                type="checkbox"
                                                checked={customActions}
                                                onChange={(e) => { setCustomActions(e.target.checked); if (e.target.checked) setActions(ROLE_ACTIONS[role]); }}
                                            />
                                            {he ? 'הרשאות מותאמות למשתמש, במקום ברירת המחדל של התפקיד' : 'Custom permissions, instead of the role defaults'}
                                        </label>
                                        <div className="access-grid">
                                            {ACTION_DEFINITIONS.map((item) => (
                                                <label key={item.id} className="inline">
                                                    <input
                                                        type="checkbox"
                                                        disabled={!customActions}
                                                        checked={(customActions ? actions : ROLE_ACTIONS[role]).includes(item.id)}
                                                        onChange={(e) => setActions((prev) => e.target.checked ? [...prev, item.id] : prev.filter((id) => id !== item.id))}
                                                    />
                                                    {he ? item.he : item.en}
                                                </label>
                                            ))}
                                        </div>
                                        <label className="inline" style={{ marginTop: 12 }}>
                                            <input type="checkbox" checked={limitSources} onChange={(e) => setLimitSources(e.target.checked)} />
                                            {he ? 'הגבל למקורות ואינדקסים מסוימים' : 'Limit to some sources and indexes'}
                                        </label>
                                        {limitSources && sourceNames === null && (
                                            <div className="meta" role="status">{he ? 'טוען את מקורות החברה…' : 'Loading the company sources…'}</div>
                                        )}
                                        {limitSources && sourceNames !== null && (sourceNames.length ? (
                                            <div className="access-grid">
                                                {sourceNames.map((name) => (
                                                    <label key={name} className="inline">
                                                        <input
                                                            type="checkbox"
                                                            checked={sources.includes(name)}
                                                            onChange={(e) => setSources((prev) => e.target.checked ? [...prev, name] : prev.filter((item) => item !== name))}
                                                        />
                                                        <bdi>{name}</bdi>
                                                    </label>
                                                ))}
                                            </div>
                                        ) : (
                                            <div className="meta">{he ? 'אין עדיין מקורות או אינדקסים בחברה.' : 'The company has no sources or indexes yet.'}</div>
                                        ))}
                                        {limitSources && (
                                            <div className="meta" style={{ marginTop: 6 }}>{he
                                                ? 'משתמש שמוגבל למקורות לא יכול לסחוב את כל החברה או לאשר פרסום.'
                                                : 'A user limited to some sources cannot crawl the whole company or approve publishing.'}</div>
                                        )}
                                    </fieldset>
                                )}

                                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
                                    <button type="button" className="btn ghost" onClick={() => setShowModal(false)}>
                                        {lang === 'he' ? 'ביטול' : 'Cancel'}
                                    </button>
                                    <button type="submit" className="btn" disabled={saving}>
                                        {saving ? '...' : editingUser ? (lang === 'he' ? 'שמור שינויים' : 'Save changes') : (lang === 'he' ? 'צור משתמש במרחב' : 'Create Member')}
                                    </button>
                                </div>
                            </form>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
};
