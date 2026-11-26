import { useEffect, useState } from 'react';
import { CHROME_CRAWL_EVENT, readChromeCrawls, type ChromeCrawlState } from '../chromeCrawl';
import { formatDateTime } from '../formatting';
import { useI18n } from '../i18n';
import * as api from '../api';

export function ChromeCrawlDetails({state}: {state: ChromeCrawlState}) {
    const {lang} = useI18n();
    const he = lang === 'he';
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => { const timer = window.setInterval(() => setNow(Date.now()), 3000); return () => window.clearInterval(timer); }, []);
    const stale = state.state === 'running' && !!state.heartbeatAt && now - state.heartbeatAt > 25000;
    const labels = he ? {opening: 'ממתין לדף המקור', files: 'מעביר צרופה מקורית', saving: 'שומר פריט ידע', waiting: 'ממתין לפריט הבא', paused: 'מושהה — התור נשמר', completed: 'התור הסתיים — כיסוי המקור טרם אומת'}
        : {opening: 'Opening source page', files: 'Copying original file', saving: 'Saving knowledge', waiting: 'Waiting for next item', paused: 'Paused; queue retained', completed: 'Queue finished; source coverage unverified'};
    const phase = stale ? labels.paused : labels[state.phase || (state.state === 'running' ? 'opening' : state.state)];
    const percent = /:\s*(\d{1,3})%$/.exec(state.fileProgress || '');
    return <div className="section" data-testid="chrome-crawl-details">
        <p><strong>{phase}</strong>{state.currentLabel ? ` · ${state.currentLabel}` : ''}</p>
        <p className="meta">{he ? `התגלו ${state.discovered ?? state.visited.length + state.queue.length} פריטי ידע וניווט · נבדקו ${state.visited.length} · ממתינים ${state.queue.length}`
            : `${state.discovered ?? state.visited.length + state.queue.length} discovered; ${state.visited.length} checked; ${state.queue.length} pending`}</p>
        {state.fileProgress ? <>
            <p>{stale ? (he ? 'התקדמות אחרונה: ' : 'Last file progress: ') : ''}{state.fileProgress}</p>
            {!stale ? <progress aria-label={he ? 'התקדמות העברת צרופה' : 'Attachment transfer progress'} max={100} value={percent ? Math.min(100, Number(percent[1])) : undefined} style={{width: '100%', maxWidth: 480}} /> : null}
        </> : state.state === 'running' && !stale ? <progress aria-label={he ? 'פעילות סחיבת Chrome' : 'Chrome crawl activity'} style={{width: '100%', maxWidth: 480}} /> : null}
        <p className="meta">{he ? 'עדכון התקדמות אחרון: ' : 'Last progress: '}{formatDateTime(state.updatedAt ? state.updatedAt / 1000 : null, lang, {short: true})}</p>
        <p className="meta">{he ? 'מספר הפריטים הכולל במקור עדיין לא אומת. מונה שנשמר אינו הוכחה שהמיגרציה מלאה.' : 'Total source inventory is not verified. Saved counts do not prove a complete migration.'}</p>
    </div>;
}

export function ChromeCrawlMonitor({companyId, onOpen}: {companyId: string; onOpen: (source?: string) => void}) {
    const {lang} = useI18n();
    const [states, setStates] = useState<ChromeCrawlState[]>([]);
    useEffect(() => {
        const refresh = () => setStates(readChromeCrawls(companyId).filter(state => api.can('crawl', state.sourceName)).slice(0, 2));
        refresh();
        const timer = window.setInterval(refresh, 3000);
        window.addEventListener(CHROME_CRAWL_EVENT, refresh); window.addEventListener('storage', refresh);
        return () => { window.clearInterval(timer); window.removeEventListener(CHROME_CRAWL_EVENT, refresh); window.removeEventListener('storage', refresh); };
    }, [companyId]);
    if (!states.length) return null;
    return <section className="card section" aria-label={lang === 'he' ? 'מצב סחיבת Chrome' : 'Chrome crawl status'}>
        {states.map((state, index) => <div key={state.sourceName || index}>
            <strong>{lang === 'he' ? 'סבב סחיבת Chrome' : 'Chrome collection round'} · {state.sourceName}</strong>
            <p>{lang === 'he' ? state.structureOnly ? `${state.saved} מאמרים מופו · עדכון מבנה בלבד; הקבצים הקיימים נשמרים` : `${state.saved} דפי מידע נשמרו בסבב · ${state.originalsSaved || 0} קבצים מקוריים · ${state.originalsFailed || 0} צרופות לא הועתקו`
                : `${state.saved} pages; ${state.originalsSaved || 0} originals; ${state.originalsFailed || 0} files not copied`}</p>
            <ChromeCrawlDetails state={state} />
            {state.error ? <p role="alert" className="status-error">{state.error}</p> : null}
        </div>)}
        <p className="meta">{lang === 'he' ? 'המעבר ממסך הסחיבה משהה את העבודה לאחר הפעולה הנוכחית. אפשר להמשיך מהתור השמור.' : 'Leaving the collection screen pauses after the current action. Resume the saved queue.'}</p>
        <button className="btn ghost" onClick={() => onOpen(states[0]?.sourceName)}>{lang === 'he' ? 'להמשך ולפרטים' : 'Continue and view details'}</button>
    </section>;
}
