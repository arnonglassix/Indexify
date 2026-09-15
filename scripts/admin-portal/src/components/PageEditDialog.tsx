import { useEffect, useState } from 'react';
import { Icon } from './icons';
import { useI18n } from '../i18n';

export interface PageText {
    title: string;
    markdown: string;
    lang?: string;
}

interface PageEditDialogProps {
    heading: string;
    /** Fetches the page's current text, as search holds it. */
    load: () => Promise<PageText>;
    /** Saves the edit; rejects when it was not saved, which keeps the dialog open. */
    save: (fields: { title: string; markdown: string }) => Promise<void>;
    onClose: () => void;
}

/** Edits one page's title and text; the edit outlasts later crawls until reverted. */
export function PageEditDialog({ heading, load, save, onClose }: PageEditDialogProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [text, setText] = useState<PageText | null>(null);
    const [error, setError] = useState('');
    const [saving, setSaving] = useState(false);

    useEffect(() => {
        let active = true;
        load().then((value) => { if (active) setText(value); })
            .catch((err) => { if (active) setError(err instanceof Error ? err.message : String(err)); });
        return () => { active = false; };
        // Loaded once per dialog; the loader's identity changes on every render of the parent.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const submit = async () => {
        if (!text) return;
        setSaving(true);
        try {
            await save({ title: text.title, markdown: text.markdown });
            onClose();
        } catch {
            // The caller reported it; keep what was typed.
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="modal-overlay">
            <div className="modal modal-wide" role="dialog" aria-modal="true" aria-labelledby="page-edit-heading">
                <div className="modal-header">
                    <h2 id="page-edit-heading">{he ? `עריכת דף: ${heading}` : `Edit page: ${heading}`}</h2>
                    <button className="modal-close" onClick={onClose} aria-label={he ? 'סגירה' : 'Close'}><Icon name="close" size={15} /></button>
                </div>
                {error ? (
                    <div className="status-error" role="alert">{he ? 'טעינת הטקסט נכשלה: ' : 'Could not load the text: '}{error}</div>
                ) : !text ? (
                    <div className="meta" role="status">{he ? 'טוען טקסט...' : 'Loading text...'}</div>
                ) : (
                    <div>
                        <label className="label" htmlFor="search-page-edit-title">{he ? 'כותרת' : 'Title'}</label>
                        <input id="search-page-edit-title" className="input" value={text.title}
                               onChange={(e) => setText({ ...text, title: e.target.value })} />
                        <label className="label" htmlFor="search-page-edit-text" style={{ marginTop: 10 }}>
                            {he ? 'טקסט (Markdown) - זה מה שהחיפוש והעוזר יקראו' : 'Text (Markdown) - what search and the assistant read'}
                        </label>
                        <textarea id="search-page-edit-text" className="input" rows={16}
                                  style={{ width: '100%', fontFamily: 'inherit', direction: text.lang === 'he' ? 'rtl' : 'ltr' }}
                                  value={text.markdown} onChange={(e) => setText({ ...text, markdown: e.target.value })} />
                        <div className="inline" style={{ gap: 8, marginTop: 10 }}>
                            <button className="btn" disabled={saving || !text.markdown.trim()} onClick={() => { void submit(); }}>
                                {saving ? '...' : (he ? 'שמור עריכה' : 'Save edit')}
                            </button>
                            <button className="btn ghost" disabled={saving} onClick={onClose}>{he ? 'ביטול' : 'Cancel'}</button>
                        </div>
                        <div className="meta" style={{ marginTop: 6 }}>
                            {he ? 'העריכה נשמרת גם כשהאתר ייסחב שוב, עד שתבטלו אותה.' : 'The edit is kept through later crawls until reverted.'}
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
}
