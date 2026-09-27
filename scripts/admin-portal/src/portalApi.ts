import { portalRequest } from './api';
import type { ApiKeys } from './types';

export interface SearchMetrics { searches: number; errors: number; empty: number; empty_rate: number | null; p95_ms: number | null; days: number; empty_queries: { query: string; count: number; last_at: number }[] }
export interface OperationCompany {
    company_id: string; name: string; status: string; phase?: string;
    searchable_products?: number | null; published_products?: number; published_at?: number;
    last_crawl_at?: number; next_crawl_at?: number; last_crawl_status?: string;
    index_count?: number; backup_at?: number; backup_verified?: boolean; search?: SearchMetrics;
    alerts: { message: string; action: string }[];
    publish_hold?: import('./types').PublishHold | null;
}
export interface OperationReport { at: number; database_available: boolean; items: OperationCompany[] }
export type CaseOrigin = 'manual' | 'suggested' | 'imported' | 'titles' | 'empty';
/** A saved test question: the answer it must find (a page address or catalog number) and,
 *  optionally, key facts the AI's answer must contain, one per line. */
export interface QualityCase { id: string; query: string; expected: string; answer?: string; origin?: CaseOrigin }
export interface GradedAnswer {
    status: 'answered' | 'clarified' | 'unavailable'; reply: string; reason?: string;
    source_ok?: boolean; facts_total?: number; facts_found?: number; missing_facts?: string[];
    content_score?: number; judge_score?: number;
}
export interface EvaluatedCase extends QualityCase {
    rank: number | null; failed: boolean; latency_ms: number; score?: number; passed?: boolean;
    ai_answer?: GradedAnswer | null; results: { name: string; identifier: string; url?: string }[];
}
export interface QualityRun {
    id: string; at: number; count: number; hit_at_5: number; top_1: number; mrr: number; errors: number;
    comparable: boolean; change: number | null; cases?: EvaluatedCase[];
    score?: number; passed?: number; with_ai?: boolean; trigger?: 'manual' | 'publish';
    answer_source?: number | null; answer_score?: number | null; clarified?: number; ai_unavailable?: number;
    previous_score?: number; score_change?: number; dropped?: boolean;
}
export interface QualityJob { id: string; state: 'running' | 'done' | 'failed' | 'cancelled'; with_ai: boolean; done: number; total: number; started_at: number; run_id?: string; score?: number; error?: string }
export interface PreviewResult { rank: number; name: string; doc_type: string; url: string; identifier: string; snippet: string; expected: string }
export interface QualityPreview { query: string; results: PreviewResult[]; answer: { mode: string; reply: string; reason: string } | null }
export interface Suggestion { query: string; expected: string; answer: string; title: string; doc_type: string; origin: CaseOrigin }
/** A check run after a publish: can search find each page by its own title? */
export interface ContentCheck { at: number; questions: number; limit: number; hit: number; top1: number; mrr: number; median_ms: number; misses: string[]; previous_hit?: number; dropped?: boolean }
export interface QualityReport {
    metrics: SearchMetrics; cases: QualityCase[]; runs: QualityRun[]; content_checks?: ContentCheck[];
    job?: QualityJob | null; limit?: number; pass_score?: number;
    ai?: { available: boolean; allowed: boolean; default_prompt: string };
}
export interface Revision { id: string; domain: string; at: number; actor: string; state: string; restored_from?: string }
export interface RevisionDetail extends Revision { before: unknown; after: unknown; current: unknown; current_hash: string }
const tenant = (cid: string) => `/v1/admin/companies/${encodeURIComponent(cid)}`;
export const loadOperations = (keys: ApiKeys, cid?: string, signal?: AbortSignal) => portalRequest<OperationReport>(keys, cid ? `${tenant(cid)}/operations` : '/v1/admin/operations', 'GET', undefined, signal);
export const loadQuality = (keys: ApiKeys, cid: string) => portalRequest<QualityReport>(keys, `${tenant(cid)}/search-quality`);
const quality = (cid: string) => `${tenant(cid)}/search-quality`;
export const addExample = (keys: ApiKeys, cid: string, query: string, expected: string, answer = '', origin: CaseOrigin = 'manual') =>
    portalRequest(keys, `${quality(cid)}/cases`, 'POST', { query, expected, answer, origin });
export const updateExample = (keys: ApiKeys, cid: string, id: string, query: string, expected: string, answer: string) =>
    portalRequest(keys, `${quality(cid)}/cases/${encodeURIComponent(id)}`, 'PUT', { query, expected, answer });
export const deleteExample = (keys: ApiKeys, cid: string, id: string) => portalRequest(keys, `${quality(cid)}/cases/${encodeURIComponent(id)}`, 'DELETE');
export const importExamples = (keys: ApiKeys, cid: string, text: string) =>
    portalRequest<{ added: number; skipped: number; rows: number }>(keys, `${quality(cid)}/cases/import`, 'POST', { text });
export const evaluateQuality = (keys: ApiKeys, cid: string) => portalRequest<{ run: QualityRun }>(keys, `${quality(cid)}/evaluate`, 'POST');
export const startQualityRun = (keys: ApiKeys, cid: string, withAi: boolean, agentPrompt: string) =>
    portalRequest<{ job: QualityJob }>(keys, `${quality(cid)}/runs`, 'POST', { with_ai: withAi, agent_prompt: agentPrompt });
export const loadQualityJob = (keys: ApiKeys, cid: string, signal?: AbortSignal) =>
    portalRequest<{ job: QualityJob | null }>(keys, `${quality(cid)}/runs/current`, 'GET', undefined, signal);
export const cancelQualityRun = (keys: ApiKeys, cid: string) => portalRequest<{ job: QualityJob | null }>(keys, `${quality(cid)}/runs/cancel`, 'POST');
export const loadQualityRun = (keys: ApiKeys, cid: string, id: string) => portalRequest<{ run: QualityRun }>(keys, `${quality(cid)}/runs/${encodeURIComponent(id)}`);
export const previewQuestion = (keys: ApiKeys, cid: string, query: string, withAi: boolean, agentPrompt: string) =>
    portalRequest<QualityPreview>(keys, `${quality(cid)}/preview`, 'POST', { query, with_ai: withAi, agent_prompt: agentPrompt });
export const suggestQuestions = (keys: ApiKeys, cid: string, count: number, useAi: boolean) =>
    portalRequest<{ suggestions: Suggestion[]; source: 'ai' | 'titles' | 'none' }>(keys, `${quality(cid)}/suggest`, 'POST', { count, use_ai: useAi });
export const loadHistory = (keys: ApiKeys, cid: string) => portalRequest<{ items: Revision[] }>(keys, `${tenant(cid)}/history`);
export const loadRevision = (keys: ApiKeys, cid: string, id: string) => portalRequest<RevisionDetail>(keys, `${tenant(cid)}/history/${id}`);
export const restoreRevision = (keys: ApiKeys, cid: string, detail: RevisionDetail, target: 'before' | 'after') => portalRequest(keys, `${tenant(cid)}/history/${detail.id}/restore`, 'POST', { target, expected_hash: detail.current_hash });
