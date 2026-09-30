import { errorMessage } from '../errors';
import React, { useState, useEffect, useCallback } from 'react';
import type { ApiKeys, CompanyCrawlSchedule } from '../types';
import * as api from '../api';
import { useI18n } from '../i18n';

interface CompanyCrawlSchedulerProps {
    companyId: string;
    companyName: string;
    keys: ApiKeys;
    onToast: (msg: string, type: 'info' | 'success' | 'error') => void;
    /** Called after the schedule was saved, so the screen around it can show the new next run. */
    onSaved?: () => void;
}

/** When the company is crawled by itself. Starting a crawl now, and when the last and the
 *  next one are, belong to the company status around this card; this only sets the schedule. */
export const CompanyCrawlScheduler: React.FC<CompanyCrawlSchedulerProps> = ({
    companyId,
    companyName,
    keys,
    onToast,
    onSaved,
}) => {
    const { lang } = useI18n();
    const he = lang === 'he';

    const [enabled, setEnabled] = useState(false);
    const [triggerType, setTriggerType] = useState<'daily' | 'interval' | 'weekly' | 'custom'>('daily');
    const [timeOfDay, setTimeOfDay] = useState('02:00');
    const [intervalHours, setIntervalHours] = useState(24);
    const [mode, setMode] = useState<'crawl' | 'crawl-sync'>('crawl-sync');
    const [maxPages, setMaxPages] = useState(1200);
    const [maxDepth, setMaxDepth] = useState(4);
    const [forcePlaywright, setForcePlaywright] = useState(false);

    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);

    const loadSchedule = useCallback(async () => {
        if (!companyId) return;
        setLoading(true);
        try {
            const data = await api.loadCompanyCrawlSchedule(keys, companyId);
            setEnabled(data.schedule_enabled);
            setTriggerType(data.trigger_type || 'daily');
            setTimeOfDay(data.time_of_day || '02:00');
            setIntervalHours(data.interval_hours || 24);
            setMode(data.mode || 'crawl-sync');
            setMaxPages(data.max_pages || 1200);
            setMaxDepth(data.max_depth || 4);
            setForcePlaywright(data.force_playwright || false);
        } catch (err: unknown) {
            console.error('Failed loading crawl schedule:', err);
        } finally {
            setLoading(false);
        }
    }, [companyId, keys]);

    useEffect(() => { void loadSchedule(); }, [loadSchedule]);

    const handleSave = async () => {
        setSaving(true);
        try {
            await api.saveCompanyCrawlSchedule(keys, companyId, {
                schedule_enabled: enabled,
                trigger_type: triggerType,
                time_of_day: timeOfDay,
                interval_hours: intervalHours,
                mode,
                max_pages: maxPages,
                max_depth: maxDepth,
                force_playwright: forcePlaywright,
                sync_to_glassix: mode === 'crawl-sync',
            });
            onToast(he ? `תזמון הסחיבה של ${companyName} נשמר` : `Crawl schedule saved for ${companyName}`, 'success');
            onSaved?.();
        } catch (err: unknown) {
            onToast((he ? 'שמירת התזמון נכשלה: ' : 'Could not save the schedule: ') + errorMessage(err), 'error');
        } finally {
            setSaving(false);
        }
    };

    return (
        <section className="card schedule-card" aria-label={he ? 'תזמון סחיבה' : 'Crawl schedule'}>
            <div className="dashboard-toolbar">
                <div>
                    <h2 className="schedule-title">{he ? 'תזמון סחיבה אוטומטית' : 'Scheduled crawl'}</h2>
                    <p className="meta">
                        {he
                            ? `מתי ואיך הקטלוג והאינדקסים של ${companyName} מתעדכנים לבד.`
                            : `When and how the catalog and indexes of ${companyName} refresh by themselves.`}
                    </p>
                </div>
                <span className={`chip ${enabled ? 'ok' : ''}`}>{enabled ? (he ? 'מתוזמן ופעיל' : 'Scheduled') : (he ? 'ידני בלבד' : 'Manual only')}</span>
            </div>

            <label className="inline" htmlFor="sched_enabled_toggle">
                <input className="check" type="checkbox" id="sched_enabled_toggle" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
                <strong>{he ? 'הפעל סחיבה אוטומטית' : 'Run crawls automatically'}</strong>
                <span className="meta">{enabled ? (he ? 'הסחיבה תרוץ לפי התזמון שנקבע.' : 'Crawls run on the schedule below.') : (he ? 'הסחיבה תופעל רק ידנית.' : 'Crawls start only by hand.')}</span>
            </label>

            <div className="schedule-grid">
                <label className="label">{he ? 'תדירות' : 'Frequency'}
                    <select className="select" value={triggerType} onChange={(e) => setTriggerType(e.target.value as CompanyCrawlSchedule['trigger_type'])}>
                        <option value="daily">{he ? 'יומי בשעה קבועה' : 'Daily at a fixed time'}</option>
                        <option value="interval">{he ? 'כל מספר שעות' : 'Every few hours'}</option>
                        <option value="weekly">{he ? 'שבועי (ימי עבודה)' : 'Weekly (workdays)'}</option>
                    </select>
                </label>

                {triggerType === 'daily' || triggerType === 'weekly' ? (
                    <div>
                        <span className="label">{he ? 'שעה ביום (24 שעות)' : 'Time of day (24h)'}</span>
                        <div className="inline" dir="ltr" role="group" aria-label={he ? 'שעה ביום, 24 שעות' : 'Time of day, 24 hours'}>
                            <select className="select" aria-label={he ? 'שעה' : 'Hour'} value={timeOfDay.split(':')[0]}
                                onChange={(e) => setTimeOfDay(e.target.value + ':' + (timeOfDay.split(':')[1] || '00'))}>
                                {Array.from({ length: 24 }, (_, hour) => String(hour).padStart(2, '0')).map((hour) => <option key={hour} value={hour}>{hour}</option>)}
                            </select>
                            <span aria-hidden="true">:</span>
                            <select className="select" aria-label={he ? 'דקות' : 'Minute'} value={timeOfDay.split(':')[1]}
                                onChange={(e) => setTimeOfDay((timeOfDay.split(':')[0] || '00') + ':' + e.target.value)}>
                                {Array.from({ length: 60 }, (_, minute) => String(minute).padStart(2, '0')).map((minute) => <option key={minute} value={minute}>{minute}</option>)}
                            </select>
                        </div>
                    </div>
                ) : (
                    <label className="label">{he ? 'מרווח בין ריצות' : 'Interval between runs'}
                        <select className="select" value={intervalHours} onChange={(e) => setIntervalHours(Number(e.target.value))}>
                            <option value={6}>{he ? 'כל 6 שעות' : 'Every 6 hours'}</option>
                            <option value={12}>{he ? 'כל 12 שעות' : 'Every 12 hours'}</option>
                            <option value={24}>{he ? 'כל 24 שעות' : 'Every 24 hours'}</option>
                            <option value={48}>{he ? 'כל 48 שעות' : 'Every 48 hours'}</option>
                        </select>
                    </label>
                )}

                <label className="label">{he ? 'מה עושים בסיום' : 'When it finishes'}
                    <select className="select" value={mode} onChange={(e) => setMode(e.target.value as CompanyCrawlSchedule['mode'])}>
                        <option value="crawl-sync">{he ? 'סחיבה וטעינה לחיפוש (הקטלוג זמין ל-MCP)' : 'Crawl and load into search (catalog ready for MCP)'}</option>
                        <option value="crawl">{he ? 'סחיבה בלבד, לקטלוג המקומי' : 'Crawl only, to the local catalog'}</option>
                    </select>
                </label>

                <label className="label">{he ? 'מקסימום דפים בריצה' : 'Most pages per run'}
                    <input type="number" className="input" value={maxPages} min={50} max={10000} onChange={(e) => setMaxPages(Number(e.target.value))} />
                </label>
            </div>

            <div className="inline schedule-actions">
                <button type="button" className="btn" onClick={handleSave} disabled={saving || loading}>
                    {saving ? (he ? 'שומר…' : 'Saving…') : (he ? 'שמור תזמון' : 'Save schedule')}
                </button>
            </div>
        </section>
    );
};
