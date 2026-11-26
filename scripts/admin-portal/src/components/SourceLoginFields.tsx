import type { CompanyIndex } from '../types';

export function SourceLoginFields({ value, onChange, startUrl, disabled, he }: {
    value: CompanyIndex['auth_config']; onChange: (value: CompanyIndex['auth_config']) => void;
    startUrl: string; disabled: boolean; he: boolean;
}) {
    const enabled = !!value && value.enabled !== false && value.auth_mode !== 'none';
    const update = (field: string, text: string) => onChange({ ...value, [field]: text });
    return <fieldset className="access-fieldset section" disabled={disabled}>
        <legend>{he ? 'כניסה לאתר המקור' : 'Source website sign-in'}</legend>
        <label className="inline"><input type="checkbox" checked={enabled}
            onChange={e => onChange(e.target.checked ? { enabled: true, auth_mode: 'form', login_url: startUrl, username: '', password: '' } : null)} />
            {he ? 'נדרשים שם משתמש וסיסמה' : 'Username and password required'}</label>
        {enabled && <>
            <p className="meta">{he ? 'הסחיבה תתחבר באתר לפני קריאת התוכן ותשמור מצב התחברות לשימוש חוזר במקור זה. שמירת הפרטים אינה מפעילה סחיבה. אם נדרש קוד נוסף או אימות אנושי, הסחיבה תיעצר ותוצג הודעה.' : 'The crawl signs into the source and reuses its saved session. Saving does not start a crawl. Additional codes or human verification stop the crawl with a message.'}</p>
            <label className="section">{he ? 'שם משתמש באתר' : 'Website username'}
                <input className="input" value={value?.username || ''} autoComplete="off" dir="ltr"
                    onChange={e => update('username', e.target.value)} /></label>
            <label className="section">{he ? 'סיסמה באתר' : 'Website password'}
                <input className="input" type="password" value={value?.password || ''} autoComplete="new-password" dir="ltr"
                    placeholder={value?.password_set ? (he ? 'סיסמה שמורה — השאירו ריק כדי לשמור אותה' : 'Saved — leave blank to keep it') : ''}
                    onChange={e => update('password', e.target.value)} /></label>
            <details><summary>{he ? 'פרטי התחברות מתקדמים' : 'Advanced sign-in settings'}</summary>
                <label className="section">{he ? 'כתובת עמוד הכניסה' : 'Login page URL'}
                    <input className="input" value={value?.login_url || ''} dir="ltr" placeholder={startUrl}
                        onChange={e => update('login_url', e.target.value)} /></label>
                {([
                    ['username_selector', he ? 'בורר שדה המשתמש' : 'Username selector'],
                    ['password_selector', he ? 'בורר שדה הסיסמה' : 'Password selector'],
                    ['submit_selector', he ? 'בורר כפתור הכניסה' : 'Sign-in button selector'],
                    ['success_indicator', he ? 'בורר סימן להצלחת ההתחברות' : 'Successful login selector'],
                ] as const).map(([key, label]) => <label className="section" key={key}>{label}
                    <input className="input" value={value?.[key] || ''} dir="ltr" onChange={e => update(key, e.target.value)} /></label>)}
            </details>
        </>}
    </fieldset>;
}
