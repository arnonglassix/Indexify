import { useI18n } from '../i18n';
import { CRAWL_TYPES } from '../crawlContentTypes';

export function CrawlTypeChoices({ value, onChange, disabled = false }: { value: string[]; onChange: (value: string[]) => void; disabled?: boolean }) {
    const { lang } = useI18n();
    const labels = lang === 'he' ? ['דפי תוכן', 'PDF', 'Word, Excel ו־CSV', 'תמונות', 'סרטונים', 'מצגות'] : ['Content pages', 'PDF', 'Word, Excel & CSV', 'Images', 'Videos', 'Presentations'];
    return <div className="inline" style={{ flexWrap: 'wrap', gap: 16 }}>{CRAWL_TYPES.map((kind, n) => <label className="inline" key={kind}>
        <input className="check" type="checkbox" checked={value.includes(kind)} disabled={disabled} onChange={e => onChange(e.target.checked ? [...value, kind] : value.filter(v => v !== kind))} />{labels[n]}
    </label>)}</div>;
}
