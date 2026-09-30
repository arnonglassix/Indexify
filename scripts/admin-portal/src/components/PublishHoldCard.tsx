import { useState } from 'react';
import type { ApiKeys, PublishHold } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';
import { formatDateTime } from '../formatting';

// [Hebrew, English] for each measure a held crawl can have fallen on.
const MEASURES: Record<string, [string, string]> = {
    products: ['מוצרים', 'Products'],
    pages: ['דפים', 'Pages'],
    coverage: ['כיסוי מק"ט (%)', 'Part-number coverage (%)'],
};

interface PublishHoldCardProps {
    hold: PublishHold;
    companyId: string;
    keys: ApiKeys;
    onDone: () => unknown;
    onToast?: (msg: string, type: 'info' | 'success' | 'error') => void;
    onCrawlAgain?: () => unknown;
}

/** A crawl kept out of search because it came back much weaker than what search has,
 *  with what fell per source and the choice of what to do with it. */
export function PublishHoldCard({ hold, companyId, keys, onDone, onToast, onCrawlAgain }: PublishHoldCardProps) {
    const { lang } = useI18n();
    const he = lang === 'he';
    const [busy, setBusy] = useState<'' | 'publish' | 'discard'>('');
    const [error, setError] = useState('');

    const act = async (kind: 'publish' | 'discard') => {
        if (kind === 'publish' && !window.confirm(he
            ? 'לפרסם את הסחיבה למרות הירידה? היא תחליף את מה שיש בחיפוש עכשיו.'
            : 'Publish this crawl despite the drop? It replaces what search has now.')) return;
        setBusy(kind);
        setError('');
        try {
            if (kind === 'publish') await api.publishHeldCrawl(keys, companyId);
            else await api.discardHeldCrawl(keys, companyId);
            onToast?.(kind === 'publish'
                ? (he ? 'הסחיבה פורסמה לחיפוש' : 'Crawl published to search')
                : (he ? 'הסחיבה נדחתה, והחיפוש נשאר כמו שהיה' : 'Crawl discarded; search is unchanged'), 'success');
            await onDone();
        } catch (err) {
            const message = err instanceof Error ? err.message : String(err);
            setError(message);
            onToast?.(message, 'error');
        } finally {
            setBusy('');
        }
    };

    return (
        <div className="card publish-hold" data-testid="publish-hold">
            <div className="label">{he ? 'הסחיבה האחרונה ממתינה לאישור' : 'The latest crawl is waiting for approval'}</div>
            <p className="meta">{he
                ? `הסחיבה החזירה הרבה פחות ממה שיש בחיפוש עכשיו (ירידה של ${hold.threshold_pct}% ומעלה), בדרך כלל סימן שהאתר שינה מבנה. החיפוש ממשיך עם הגרסה הקודמת עד שתחליטו.`
                : `The crawl came back with much less than search has now (a drop of ${hold.threshold_pct}% or more), usually a sign the site changed its layout. Search keeps the previous version until you decide.`}</p>
            <div className="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th>{he ? 'מקור' : 'Source'}</th>
                            <th>{he ? 'מדד' : 'Measure'}</th>
                            <th>{he ? 'בחיפוש' : 'In search'}</th>
                            <th>{he ? 'בסחיבה' : 'Crawled'}</th>
                            <th>{he ? 'ירידה' : 'Drop'}</th>
                        </tr>
                    </thead>
                    <tbody>
                        {hold.findings.map((finding, index) => (
                            <tr key={`${finding.vendor}-${finding.metric}-${index}`}>
                                <td><bdi>{finding.vendor}</bdi></td>
                                <td>{MEASURES[finding.metric]?.[he ? 0 : 1] ?? finding.metric}</td>
                                <td><bdi>{finding.before.toLocaleString()}</bdi></td>
                                <td><bdi>{finding.after.toLocaleString()}</bdi></td>
                                <td><bdi>{finding.metric === 'coverage' ? `${finding.drop_pct} ${he ? 'נק׳' : 'pts'}` : `${finding.drop_pct}%`}</bdi></td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
            <div className="meta">{he ? 'נסחב: ' : 'Crawled: '}{formatDateTime(hold.held_at, lang)}</div>
            {error && <p role="alert" className="status-error">{error}</p>}
            {api.can('publish') ? (
                <div className="inline publish-hold-actions">
                    <button className="btn" disabled={!!busy} onClick={() => void act('publish')}>
                        {busy === 'publish' ? '...' : (he ? 'פרסם בכל זאת' : 'Publish anyway')}
                    </button>
                    <button className="btn ghost" disabled={!!busy} onClick={() => void act('discard')}>
                        {busy === 'discard' ? '...' : (he ? 'דחה והשאר את החיפוש' : 'Discard, keep search')}
                    </button>
                    {onCrawlAgain && api.can('crawl') ? (
                        <button className="btn ghost" disabled={!!busy} onClick={() => void onCrawlAgain()}>
                            {he ? 'סחוב שוב' : 'Crawl again'}
                        </button>
                    ) : null}
                </div>
            ) : (
                <p className="meta">{he ? 'אישור או דחייה שמורים למי שיש לו הרשאת פרסום.' : 'Approving or discarding needs the publish permission.'}</p>
            )}
        </div>
    );
}
