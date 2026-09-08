import { errorMessage } from '../errors';
import React, { useState, useEffect, useCallback } from 'react';
import type { Company, ApiKeys, CompanyUser } from '../types';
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

export const CompanyUsers: React.FC<CompanyUsersProps> = ({ company, keys, onToast }) => {
    const { t, lang, dir } = useI18n();
    const [users, setUsers] = useState<CompanyUser[]>([]);
    const [loading, setLoading] = useState(false);
    const [showModal, setShowModal] = useState(false);

    // Form State
    const [email, setEmail] = useState('');
    const [fullName, setFullName] = useState('');
    const [password, setPassword] = useState('');
    const [role, setRole] = useState<'owner' | 'admin' | 'catalog_editor' | 'viewer'>('catalog_editor');
    const [saving, setSaving] = useState(false);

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
        if (!email.trim() || !password.trim()) {
            alert(lang === 'he' ? 'אנא הזן אימייל וסיסמה' : 'Please enter email and password');
            return;
        }
        setSaving(true);
        try {
            await api.createCompanyUser(keys, company.company_id, {
                email: email.trim(),
                full_name: fullName.trim() || email.split('@')[0],
                password: password.trim(),
                role,
                active: true,
            });
            onToast(lang === 'he' ? `המשתמש ${email} נוסף בהצלחה!` : `User ${email} added successfully!`, 'success');
            setShowModal(false);
            setEmail('');
            setFullName('');
            setPassword('');
            setRole('catalog_editor');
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

    return (
        <div style={{ direction: dir, padding: '10px 0' }}>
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
                        <span style={{ fontSize: '28px' }}></span>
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
                    <button className="btn" onClick={() => setShowModal(true)}>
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
                        <span></span> {searchQuery ? (lang === 'he' ? 'לא נמצאו משתמשים התואמים לחיפוש.' : 'No users match your query.') : (lang === 'he' ? 'אין עדיין משתמשים במרחב החברה.' : 'No users in this company yet.')}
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
                    <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '520px' }}>
                        <div className="modal-header">
                            <h2 style={{ fontSize: '18px', fontWeight: 800, color: 'var(--ink)' }}>
                                {t.addUserBtn} - {company.name}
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
                                        className="input"
                                        placeholder="••••••••••••"
                                        value={password}
                                        onChange={(e) => setPassword(e.target.value)}
                                        required
                                        style={{ direction: 'ltr' }}
                                    />
                                    <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '4px' }}>
                                        {lang === 'he' ? 'הסיסמה תוצפן עם Salt ייחודי בתקן PBKDF2-HMAC-SHA256.' : 'Password hashed via OWASP PBKDF2-HMAC-SHA256 with 16-byte salt.'}
                                    </div>
                                </div>

                                <div style={{ marginBottom: '18px' }}>
                                    <label className="label">{t.colRole}:</label>
                                    <select
                                        className="select"
                                        value={role}
                                        onChange={(e) => setRole(e.target.value as CompanyUser['role'])}
                                    >
                                        <option value="owner">{t.roleOwner}</option>
                                        <option value="admin">{t.roleAdmin}</option>
                                        <option value="catalog_editor">{t.roleEditor}</option>
                                        <option value="viewer">{t.roleViewer}</option>
                                    </select>
                                </div>

                                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
                                    <button type="button" className="btn ghost" onClick={() => setShowModal(false)}>
                                        {lang === 'he' ? 'ביטול' : 'Cancel'}
                                    </button>
                                    <button type="submit" className="btn" disabled={saving}>
                                        {saving ? '...' : (lang === 'he' ? 'צור משתמש במרחב' : 'Create Member')}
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
