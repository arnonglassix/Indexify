import { useState } from 'react';
import { useI18n } from '../i18n';
import type { LocalSessionFailure } from '../api';

/** What the portal knows about signing in on this computer by itself. */
export type LocalAccessState = 'checking' | LocalSessionFailure | null;

interface SignInPanelProps {
    local: LocalAccessState;
    onRetryLocal: () => void;
    onCompanyLogin: (companyId: string, adminKey: string) => Promise<void>;
    onOperatorKey: (key: string) => void;
    onUserSignIn: () => void;
}

/** The one place to sign in when the portal was not signed in already: a company with
 *  its key, a person with their own account, or, folded away, the system administrator. */
export function SignInPanel({ local, onRetryLocal, onCompanyLogin, onOperatorKey, onUserSignIn }: SignInPanelProps) {
    const { t } = useI18n();
    const [company, setCompany] = useState('');
    const [key, setKey] = useState('');
    const [operatorKey, setOperatorKey] = useState('');
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const notice = local === 'checking' ? t.localChecking
        : local === 'helper_down' ? t.localHelperDown
            : local === 'server_not_ready' ? t.localServerNotReady
                : local === 'denied' ? t.localDenied : '';

    return (
        <section className="card sign-in-panel" aria-labelledby="sign-in-title">
            <h2 id="sign-in-title" className="sign-in-title">{t.signInTitle}</h2>
            <p className="meta">{t.signInSub}</p>
            {notice && (
                <p className="sign-in-notice" role="status">
                    {notice}
                    {local !== 'checking' && local !== 'denied' && (
                        <> <button type="button" className="btn ghost btn-xs" onClick={onRetryLocal}>{t.localRetry}</button></>
                    )}
                </p>
            )}
            {error && <p role="alert" className="status-error">{error}</p>}
            <form className="company-login" onSubmit={async (event) => {
                event.preventDefault();
                setBusy(true);
                setError('');
                try {
                    await onCompanyLogin(company, key);
                    setKey('');
                } catch (failure) {
                    setError(failure instanceof Error ? failure.message : String(failure));
                } finally {
                    setBusy(false);
                }
            }}>
                <label className="label" htmlFor="sign-in-company">{t.signInCompanyId}</label>
                <input id="sign-in-company" className="input" required value={company} onChange={(event) => setCompany(event.target.value)} dir="ltr" autoComplete="organization" />
                <label className="label" htmlFor="sign-in-company-key">{t.signInCompanyKey}</label>
                <input id="sign-in-company-key" className="input" type="password" required value={key} onChange={(event) => setKey(event.target.value)} dir="ltr" autoComplete="off" />
                <button className="btn" disabled={busy}>{t.signInCompanyBtn}</button>
            </form>
            <div className="inline">
                <button type="button" className="btn ghost" onClick={onUserSignIn}>{t.signInUserBtn}</button>
            </div>
            <details className="sign-in-operator">
                <summary>{t.signInOperatorSummary}</summary>
                <form className="company-login" onSubmit={(event) => {
                    event.preventDefault();
                    onOperatorKey(operatorKey);
                    setOperatorKey('');
                }}>
                    <label className="label" htmlFor="sign-in-operator-key">{t.signInOperatorKey}</label>
                    <input id="sign-in-operator-key" className="input" type="password" required value={operatorKey} onChange={(event) => setOperatorKey(event.target.value)} dir="ltr" autoComplete="off" />
                    <button className="btn">{t.signInOperatorBtn}</button>
                </form>
            </details>
        </section>
    );
}
