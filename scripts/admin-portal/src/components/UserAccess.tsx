import { useState } from 'react';
import * as api from '../api';
import { useI18n } from '../i18n';

export function UserSignIn({ onSignIn, onOperator }: { onSignIn: (session: api.PortalSession) => Promise<void>; onOperator: () => Promise<void> }) {
    const he = useI18n().lang === 'he';
    const [company, setCompany] = useState(() => window.location.hash.split('/')[2] || '');
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    return <main className="user-sign-in card"><h1>{he ? 'כניסה למרחב החברה' : 'Sign in to your company'}</h1><p>{he ? 'היכנסו עם המשתמש שהוגדר עבורכם. אין צורך במפתחות גישה.' : 'Use your company account. No API keys are needed.'}</p>
        {error && <p role="alert" className="status-error">{error}</p>}
        <form onSubmit={async e => { e.preventDefault(); setBusy(true); setError(''); try { const session = await api.signInUser(company.trim(), email.trim(), password); setPassword(''); await onSignIn(session); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); } }}>
            <label className="label">{he ? 'מזהה החברה' : 'Company ID'}<input className="input" required autoComplete="organization" value={company} onChange={e => setCompany(e.target.value)} /></label>
            <label className="label">{he ? 'דוא״ל' : 'Email'}<input className="input" required type="email" autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} /></label>
            <label className="label">{he ? 'סיסמה' : 'Password'}<input className="input" required type="password" autoComplete="current-password" maxLength={128} value={password} onChange={e => setPassword(e.target.value)} /></label>
            <button className="btn" disabled={busy}>{busy ? '…' : he ? 'כניסה' : 'Sign in'}</button>
        </form>
        <p className="meta">{he ? 'אין משתמש או נשכחה הסיסמה? מנהל החברה יכול להוסיף משתמש או לאפס סיסמה במסך הצוות.' : 'Need an account or password reset? Contact your company administrator.'}</p>
        {['localhost', '127.0.0.1'].includes(window.location.hostname) && <button className="btn ghost" disabled={busy} onClick={() => void onOperator().catch(e => setError(String(e.message)))}>{he ? 'כניסת מנהל במחשב זה' : 'Local computer administrator'}</button>}
    </main>;
}

export function UserAccountBar({ session, onLogout }: { session: api.PortalSession; onLogout: () => Promise<void> }) {
    const he = useI18n().lang === 'he';
    const [editing, setEditing] = useState(false);
    const [current, setCurrent] = useState('');
    const [next, setNext] = useState('');
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const roles = { owner: 'בעלים', admin: 'מנהל', catalog_editor: 'עורך קטלוג', viewer: 'צופה' };
    return <><header className="topbar"><strong>Indexify · {session.user.full_name}</strong><span>{he ? roles[session.user.role] : session.user.role} · {session.user.company_id}</span><div className="inline"><button className="btn ghost" onClick={() => setEditing(true)}>{he ? 'שינוי סיסמה' : 'Change password'}</button><button className="btn ghost" disabled={busy} onClick={async () => { setBusy(true); try { await onLogout(); } catch (e) { setError(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); } }}>{he ? 'יציאה' : 'Sign out'}</button></div></header>
        {error && !editing && <p role="alert">{error}</p>}
        {editing && <div className="modal-overlay"><div className="modal" role="dialog" aria-modal="true" aria-label={he ? 'שינוי סיסמה' : 'Change password'}><h2>{he ? 'שינוי סיסמה' : 'Change password'}</h2>{error && <p role="alert">{error}</p>}<form onSubmit={async e => { e.preventDefault(); setBusy(true); setError(''); try { await api.changeUserPassword(current, next); await onLogout(); } catch (e) { setError(String(e instanceof Error ? e.message : e)); } finally { setBusy(false); } }}><label className="label">{he ? 'סיסמה נוכחית' : 'Current password'}<input className="input" type="password" required autoComplete="current-password" value={current} onChange={e => setCurrent(e.target.value)} /></label><label className="label">{he ? 'סיסמה חדשה — לפחות 10 תווים' : 'New password — at least 10 characters'}<input className="input" type="password" minLength={10} maxLength={128} required autoComplete="new-password" value={next} onChange={e => setNext(e.target.value)} /></label><p>{he ? 'לאחר השינוי תתבקשו להיכנס מחדש. כניסות קודמות יבוטלו.' : 'You will sign in again after changing your password. Previous sessions will be revoked.'}</p><div className="inline"><button className="btn" disabled={busy}>{he ? 'עדכן סיסמה' : 'Update password'}</button><button type="button" className="btn ghost" onClick={() => setEditing(false)} disabled={busy}>{he ? 'ביטול' : 'Cancel'}</button></div></form></div></div>}
    </>;
}
