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
}

export const CompanyCrawlScheduler: React.FC<CompanyCrawlSchedulerProps> = ({
    companyId,
    companyName,
    keys,
    onToast,
}) => {
    const { lang, dir } = useI18n();

    const [schedule, setSchedule] = useState<CompanyCrawlSchedule | null>(null);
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
    const [triggering, setTriggering] = useState(false);
    const [lastTriggerMsg, setLastTriggerMsg] = useState<string | null>(null);

    const loadSchedule = useCallback(async () => {
        if (!companyId) return;
        setLoading(true);
        try {
            const data = await api.loadCompanyCrawlSchedule(keys, companyId);
            setSchedule(data);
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
            const updated = await api.saveCompanyCrawlSchedule(keys, companyId, {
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
            setSchedule(updated);
            onToast(
                lang === 'he'
                    ? `תזמון סחיבה עודכן בהצלחה עבור ${companyName}`
                    : `Crawl schedule saved for ${companyName}`,
                'success'
            );
        } catch (err: unknown) {
            onToast(`Failed saving schedule: ${errorMessage(err)}`, 'error');
        } finally {
            setSaving(false);
        }
    };

    const handleTriggerNow = async () => {
        setTriggering(true);
        setLastTriggerMsg(null);
        try {
            const res = await api.triggerCompanyCrawl(keys, companyId);
            setLastTriggerMsg(res.message);
            onToast(res.message, 'success');
            await loadSchedule();
        } catch (err: unknown) {
            onToast(`Trigger failed: ${errorMessage(err)}`, 'error');
        } finally {
            setTriggering(false);
        }
    };

    const formatEpoch = (epoch?: number | null) => {
        if (!epoch) return lang === 'he' ? 'טרם נקבע' : 'Not scheduled';
        const d = new Date(epoch * 1000);
        return d.toLocaleString(lang === 'he' ? 'he-IL' : 'en-US', {
            hour12: false,
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
        });
    };

    return (
        <div
            className="card"
            style={{
                direction: dir,
                background: '#ffffff',
                borderRadius: '16px',
                border: '1.5px solid var(--accent-pastel)',
                padding: '22px 26px',
                boxShadow: 'var(--shadow-sm)',
                marginBottom: '20px',
            }}
        >
            {/* Header with Title & Active Status */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '18px', flexWrap: 'wrap', gap: '10px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                        <div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 800, color: 'var(--ink)' }}>
                                {lang === 'he' ? 'תזמון וטריגרים לסחיבה אוטונומית' : 'Crawl Scheduling & Time Triggers'}
                            </h3>
                            <span
                                style={{
                                    background: enabled ? 'var(--accent-emerald-pastel)' : '#f1f5f9',
                                    color: enabled ? 'var(--accent-emerald)' : '#64748b',
                                    border: enabled ? '1px solid rgba(5, 150, 105, 0.3)' : '1px solid #cbd5e1',
                                    borderRadius: '20px',
                                    padding: '3px 10px',
                                    fontSize: '11px',
                                    fontWeight: 800,
                                }}
                            >
                                {enabled ? (lang === 'he' ? '● מתוזמן ופעיל' : '● Scheduled Active') : (lang === 'he' ? '○ ידני בלבד' : '○ Manual Only')}
                            </span>
                        </div>
                        <p style={{ margin: '3px 0 0 0', fontSize: '12px', color: 'var(--muted)' }}>
                            {lang === 'he'
                                ? `הגדר מתי ואיך יופעל מנוע הסחיבה האוטונומי עבור ${companyName} לעדכון קטלוגים ואינדקסים.`
                                : `Configure scheduled crawl triggers for ${companyName} to auto-refresh catalog and indexes.`}
                        </p>
                    </div>
                </div>

                {/* Quick Trigger Now Button */}
                <button
                    type="button"
                    className="btn ghost"
                    onClick={handleTriggerNow}
                    disabled={triggering}
                    style={{
                        padding: '8px 18px',
                        fontSize: '13px',
                        fontWeight: 800,
                        borderColor: 'var(--accent-indigo)',
                        color: 'var(--accent-indigo)',
                    }}
                >
                    {triggering ? 'מפעיל סחיבה...' : (lang === 'he' ? 'הפעל סחיבה מיידית עכשיו' : 'Trigger Crawl Now')}
                </button>
            </div>

            {lastTriggerMsg && (
                <div
                    style={{
                        background: 'var(--accent-emerald-pastel)',
                        color: 'var(--accent-emerald)',
                        border: '1px solid rgba(5, 150, 105, 0.25)',
                        padding: '10px 14px',
                        borderRadius: '10px',
                        fontSize: '13px',
                        fontWeight: 700,
                        marginBottom: '16px',
                    }}
                >
                    ✓ {lastTriggerMsg}
                </div>
            )}

            {/* Toggle Enable/Disable Scheduled Crawling */}
            <div
                style={{
                    background: '#f8fafc',
                    borderRadius: '12px',
                    padding: '12px 16px',
                    marginBottom: '16px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    border: '1px solid #e2e8f0',
                }}
            >
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <input
                        type="checkbox"
                        id="sched_enabled_toggle"
                        checked={enabled}
                        onChange={(e) => setEnabled(e.target.checked)}
                        style={{ width: '18px', height: '18px', cursor: 'pointer' }}
                    />
                    <label htmlFor="sched_enabled_toggle" style={{ fontWeight: 800, color: 'var(--ink)', fontSize: '13px', cursor: 'pointer' }}>
                        {lang === 'he' ? 'הפעל תזמון סחיבה אוטומטי (Enable Scheduled Crawl)' : 'Enable Scheduled Crawl'}
                    </label>
                </div>

                <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
                    {enabled ? (lang === 'he' ? 'הזחלן ירוץ לפי הטריגר שנקבע' : 'Crawler runs at configured schedule') : (lang === 'he' ? 'הסחיבה תופעל רק בלחיצה ידנית' : 'Manual triggers only')}
                </div>
            </div>

            {/* Trigger Configuration Grid */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px', marginBottom: '16px' }}>
                {/* 1. Trigger Type */}
                <div>
                    <label className="label" style={{ fontSize: '12px', fontWeight: 800 }}>
                        {lang === 'he' ? '1. תדירות טריגר (Trigger Type):' : '1. Trigger Type:'}
                    </label>
                    <select
                        className="select"
                        value={triggerType}
                        onChange={(e) => setTriggerType(e.target.value as CompanyCrawlSchedule['trigger_type'])}
                        style={{ fontWeight: 700, width: '100%', borderRadius: '10px' }}
                    >
                        <option value="daily">{lang === 'he' ? 'יומי בשעה קבועה (Daily)' : 'Daily at fixed time'}</option>
                        <option value="interval">{lang === 'he' ? 'מרווח שעות קבוע (Interval)' : 'Fixed interval hours'}</option>
                        <option value="weekly">{lang === 'he' ? 'שבועי (ימי עבודה)' : 'Weekly (Workdays)'}</option>
                    </select>
                </div>

                {/* 2. Time / Interval */}
                {triggerType === 'daily' || triggerType === 'weekly' ? (
                    <div>
                        <label className="label" style={{ fontSize: '12px', fontWeight: 800 }}>
                            {lang === 'he' ? '2. שעת סחיבה ביום (24 שעות):' : '2. Time of Day (24h):'}
                        </label>
                        <div className="inline" dir="ltr" role="group" aria-label={lang === 'he' ? 'שעת סחיבה ביום — 24 שעות' : 'Time of day — 24 hours'} style={{ gap: 6 }}>
                            <select
                                className="select"
                                aria-label={lang === 'he' ? 'שעה (00–23)' : 'Hour (00–23)'}
                                value={timeOfDay.split(':')[0]}
                                onChange={(e) => setTimeOfDay(e.target.value + ':' + (timeOfDay.split(':')[1] || '00'))}
                                style={{ flex: 1, fontWeight: 700, borderRadius: '10px' }}
                            >
                                {Array.from({ length: 24 }, (_, hour) => String(hour).padStart(2, '0')).map((hour) => (
                                    <option key={hour} value={hour}>{hour}</option>
                                ))}
                            </select>
                            <span aria-hidden="true">:</span>
                            <select
                                className="select"
                                aria-label={lang === 'he' ? 'דקות (00–59)' : 'Minute (00–59)'}
                                value={timeOfDay.split(':')[1]}
                                onChange={(e) => setTimeOfDay((timeOfDay.split(':')[0] || '00') + ':' + e.target.value)}
                                style={{ flex: 1, fontWeight: 700, borderRadius: '10px' }}
                            >
                                {Array.from({ length: 60 }, (_, minute) => String(minute).padStart(2, '0')).map((minute) => (
                                    <option key={minute} value={minute}>{minute}</option>
                                ))}
                            </select>
                        </div>
                    </div>
                ) : (
                    <div>
                        <label className="label" style={{ fontSize: '12px', fontWeight: 800 }}>
                            {lang === 'he' ? '2. מרווח הרצה (Hours):' : '2. Interval (Hours):'}
                        </label>
                        <select
                            className="select"
                            value={intervalHours}
                            onChange={(e) => setIntervalHours(Number(e.target.value))}
                            style={{ fontWeight: 700, width: '100%', borderRadius: '10px' }}
                        >
                            <option value={6}>כל 6 שעות (4 פעמים ביום)</option>
                            <option value={12}>כל 12 שעות (פעמיים ביום)</option>
                            <option value={24}>כל 24 שעות (פעם ביום)</option>
                            <option value={48}>כל 48 שעות (פעם ביומיים)</option>
                        </select>
                    </div>
                )}

                {/* 3. Crawl Mode */}
                <div>
                    <label className="label" style={{ fontSize: '12px', fontWeight: 800 }}>
                        {lang === 'he' ? '3. מצב סחיבה (Execution Mode):' : '3. Execution Mode:'}
                    </label>
                    <select
                        className="select"
                        value={mode}
                        onChange={(e) => setMode(e.target.value as CompanyCrawlSchedule['mode'])}
                        style={{ fontWeight: 700, width: '100%', borderRadius: '10px' }}
                    >
                        <option value="crawl-sync">{lang === 'he' ? 'סחיבה + אינדוקס ל-PGVector (הקטלוג זמין ל-MCP)' : 'Crawl + PGVector ingest (catalog ready for MCP)'}</option>
                        <option value="crawl">{lang === 'he' ? 'סחיבה בלבד לקטלוג מקומי' : 'Crawl only to local catalog'}</option>
                    </select>
                </div>

                {/* 4. Page Limits */}
                <div>
                    <label className="label" style={{ fontSize: '12px', fontWeight: 800 }}>
                        {lang === 'he' ? '4. מקסימום דפים לעצירה:' : '4. Max Pages Limit:'}
                    </label>
                    <input
                        type="number"
                        className="input"
                        value={maxPages}
                        onChange={(e) => setMaxPages(Number(e.target.value))}
                        style={{ fontWeight: 700, width: '100%', borderRadius: '10px' }}
                        min={50}
                        max={10000}
                    />
                </div>
            </div>

            {/* Run Info & Schedule Status Bar */}
            <div
                style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
                    gap: '12px',
                    background: 'linear-gradient(135deg, #f8fafc 0%, #ede9fe 100%)',
                    borderRadius: '12px',
                    padding: '14px 18px',
                    marginBottom: '16px',
                    border: '1px solid rgba(99, 102, 241, 0.2)',
                }}
            >
                <div>
                    <span style={{ fontSize: '11px', color: '#64748b', fontWeight: 700, display: 'block' }}>
                        {lang === 'he' ? 'מועד ריצה הבאה (Next Run):' : 'Next Run:'}
                    </span>
                    <strong style={{ fontSize: '13px', color: '#4338ca' }}>
                        {enabled ? formatEpoch(schedule?.next_run_at) : (lang === 'he' ? 'תזמון כבוי' : 'Disabled')}
                    </strong>
                </div>

                <div>
                    <span style={{ fontSize: '11px', color: '#64748b', fontWeight: 700, display: 'block' }}>
                        {lang === 'he' ? 'ריצה אחרונה (Last Run):' : 'Last Run:'}
                    </span>
                    <span style={{ fontSize: '13px', color: '#1e293b', fontWeight: 700 }}>
                        {schedule?.last_run_at ? formatEpoch(schedule.last_run_at) : (lang === 'he' ? 'טרם רץ' : 'Never')}
                    </span>
                </div>

                <div>
                    <span style={{ fontSize: '11px', color: '#64748b', fontWeight: 700, display: 'block' }}>
                        {lang === 'he' ? 'סטטוס ביצוע אחרון:' : 'Last Execution Status:'}
                    </span>
                    <span
                        style={{
                            fontSize: '12px',
                            fontWeight: 800,
                            color: schedule?.last_run_status?.includes('success') ? 'var(--accent-emerald)' : '#4338ca',
                        }}
                    >
                        {schedule?.last_run_status || 'idle'}
                    </span>
                </div>
            </div>

            {/* Save Button */}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
                <button
                    type="button"
                    className="btn"
                    onClick={handleSave}
                    disabled={saving || loading}
                    style={{ padding: '8px 24px', fontSize: '13px', fontWeight: 800 }}
                >
                    {saving ? 'שומר...' : (lang === 'he' ? 'שמור תזמון סחיבה' : 'Save Crawl Schedule')}
                </button>
            </div>
        </div>
    );
};
