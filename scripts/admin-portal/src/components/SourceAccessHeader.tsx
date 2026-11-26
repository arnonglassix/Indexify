import type { CompanyIndex } from '../types';

export const ACCESS_HEADER_NAME = 'X-Indexify-Access';

function randomValue(): string {
    const bytes = new Uint8Array(24);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function hostOf(url: string): string {
    try { return new URL(url).hostname; } catch { return ''; }
}

/** The site owner's way past their own firewall: a secret header they let through
 *  (e.g. a Cloudflare WAF skip rule). Sent only to the source's own site; like a
 *  password, the saved value is never shown again. */
export function SourceAccessHeader({ value, onChange, startUrl, disabled, he }: {
    value: CompanyIndex['access_header']; onChange: (value: CompanyIndex['access_header']) => void;
    startUrl: string; disabled: boolean; he: boolean;
}) {
    const enabled = !!value;
    const name = value?.name || ACCESS_HEADER_NAME;
    const host = hostOf(startUrl);
    const secret = value?.value || '';
    const rule = `(http.host eq "${host}" and any(http.request.headers["${name.toLowerCase()}"][*] eq "${secret || (he ? '<הערך הסודי>' : '<secret value>')}"))`;
    const instructions = he
        ? `שלום, כדי ש-Indexify יוכל לקרוא את מרכז הידע ב-${host}, נא להוסיף ב-Cloudflare חוק:\nSecurity → WAF → Custom rules → Create rule\nביטוי (Edit expression):\n${rule}\nפעולה: Skip — לסמן את כל הרכיבים (All remaining custom rules, Rate limiting rules, Managed rules, Super Bot Fight Mode, Browser Integrity Check, Security Level).\nאם מופעל Bot Fight Mode החינמי, חוק אינו עוקף אותו ויש לכבות אותו.\nאת הערך הסודי יש לשמור בסוד.\nתודה!`
        : `Hello, so Indexify can read the knowledge base at ${host}, please add a Cloudflare rule:\nSecurity → WAF → Custom rules → Create rule\nExpression:\n${rule}\nAction: Skip — select all components (All remaining custom rules, Rate limiting rules, Managed rules, Super Bot Fight Mode, Browser Integrity Check, Security Level).\nThe free Bot Fight Mode cannot be skipped by a rule; it must be turned off.\nKeep the secret value private.\nThank you!`;
    return <fieldset className="access-fieldset section" disabled={disabled} data-testid="source-access-header">
        <legend>{he ? 'גישה מאושרת על ידי בעל האתר' : 'Access granted by the site owner'}</legend>
        <label className="inline"><input type="checkbox" checked={enabled}
            onChange={e => onChange(e.target.checked ? { name: ACCESS_HEADER_NAME, value: randomValue() } : null)} />
            {he ? 'האתר מוגן (למשל Cloudflare) ובעל האתר מאשר גישה לסורק' : 'The site is protected (e.g. Cloudflare) and its owner allows the crawler'}</label>
        {enabled && <>
            <p className="meta">{he
                ? 'הסורק ישלח כותרת סודית רק לאתר של המקור. מנהל האתר מוסיף חוק שמאפשר בקשות עם הכותרת. Indexify לא עוקף אימות אבטחה.'
                : 'The crawler sends a secret header only to this source\'s site. The site administrator adds a rule that lets requests carrying it through. Indexify does not bypass security checks.'}</p>
            <label className="section">{he ? 'ערך סודי' : 'Secret value'}
                <span className="inline">
                    <input className="input" value={secret} dir="ltr" autoComplete="off" spellCheck={false}
                        placeholder={value?.value_set ? (he ? 'ערך שמור — השאירו ריק כדי לשמור אותו' : 'Saved — leave blank to keep it') : ''}
                        onChange={e => onChange({ ...value, name, value: e.target.value })} />
                    <button type="button" className="btn" onClick={() => onChange({ ...value, name, value: randomValue() })}>
                        {he ? 'צור ערך חדש' : 'New value'}</button>
                </span></label>
            <details><summary>{he ? 'הוראות למנהל האתר' : 'Instructions for the site administrator'}</summary>
                {!secret && value?.value_set ? <p className="meta">{he
                    ? 'הערך השמור אינו מוצג. כדי לשלוח הוראות חדשות, צרו ערך חדש ושמרו.'
                    : 'The saved value is not shown. To send new instructions, create a new value and save.'}</p> : null}
                <textarea className="input" readOnly rows={7} dir={he ? 'rtl' : 'ltr'} value={instructions} aria-label={he ? 'הוראות למנהל האתר' : 'Administrator instructions'} />
                <button type="button" className="btn" onClick={() => void navigator.clipboard?.writeText(instructions)}>
                    {he ? 'העתק הוראות' : 'Copy instructions'}</button>
                <details><summary>{he ? 'שם הכותרת' : 'Header name'}</summary>
                    <input className="input" value={name} dir="ltr" onChange={e => onChange({ ...value, name: e.target.value, value: secret })} />
                </details>
            </details>
        </>}
    </fieldset>;
}
