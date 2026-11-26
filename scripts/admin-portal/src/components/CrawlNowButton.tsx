import { useCallback, useState } from 'react';
import type { ApiKeys } from '../types';
import * as api from '../api';
import { errorMessage } from '../errors';
import { fill, useI18n } from '../i18n';
import { isChromeKnowledgeSource } from '../chromeSource';

interface CrawlNowButtonProps {
    keys: ApiKeys;
    companyId: string;
    onToast: (message: string, type: 'info' | 'success' | 'error') => void;
    /** Runs after the crawl was queued: refresh what shows its state, or open the live crawl. */
    onStarted?: () => unknown;
    className?: string;
    disabled?: boolean;
    title?: string;
}

/** The one button that starts a crawl of the whole company. Which indexes it takes is decided
 *  by each index (enabled or not); choosing sources for one run is the live crawl screen. */
export function CrawlNowButton({ keys, companyId, onToast, onStarted, className = 'btn', disabled = false, title }: CrawlNowButtonProps) {
    const { t } = useI18n();
    const [starting, setStarting] = useState(false);
    const start = useCallback(async () => {
        setStarting(true);
        try {
            const definitions = await api.loadCrawlerVendors(keys, companyId);
            if (definitions.vendors.some(source => source.kind === 'content' && isChromeKnowledgeSource(source.start_urls?.[0] || ''))) {
                onToast('לחברה יש מקור המחובר דרך Chrome. בחרו אותו במסך סחיבה חיה והפעילו משם.', 'info');
                return;
            }
            const result = await api.triggerCompanyCrawl(keys, companyId);
            onToast(result.message, 'success');
            await onStarted?.();
        } catch (failure) {
            onToast(fill(t.toastCrawlStartFailed, { error: errorMessage(failure) }), 'error');
        } finally {
            setStarting(false);
        }
    }, [keys, companyId, onToast, onStarted, t]);
    return (
        <button type="button" className={className} onClick={() => { void start(); }} disabled={starting || disabled} title={title}>
            {starting ? t.crawlNowBusy : t.crawlNow}
        </button>
    );
}
