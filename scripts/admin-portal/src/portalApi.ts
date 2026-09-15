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
export interface QualityCase { id: string; query: string; expected: string }
export interface EvaluatedCase extends QualityCase { rank: number | null; failed: boolean; latency_ms: number; results: { name: string; identifier: string }[] }
export interface QualityRun { id: string; at: number; count: number; hit_at_5: number; top_1: number; mrr: number; errors: number; comparable: boolean; change: number | null; cases: EvaluatedCase[] }
/** A check run after a publish: can search find each page by its own title? */
export interface ContentCheck { at: number; questions: number; limit: number; hit: number; top1: number; mrr: number; median_ms: number; misses: string[]; previous_hit?: number; dropped?: boolean }
export interface QualityReport { metrics: SearchMetrics; cases: QualityCase[]; runs: QualityRun[]; content_checks?: ContentCheck[] }
export interface Revision { id: string; domain: string; at: number; actor: string; state: string; restored_from?: string }
export interface RevisionDetail extends Revision { before: unknown; after: unknown; current: unknown; current_hash: string }
const tenant = (cid: string) => `/v1/admin/companies/${encodeURIComponent(cid)}`;
export const loadOperations = (keys: ApiKeys, cid?: string, signal?: AbortSignal) => portalRequest<OperationReport>(keys, cid ? `${tenant(cid)}/operations` : '/v1/admin/operations', 'GET', undefined, signal);
export const loadQuality = (keys: ApiKeys, cid: string) => portalRequest<QualityReport>(keys, `${tenant(cid)}/search-quality`);
export const addExample = (keys: ApiKeys, cid: string, query: string, expected: string) => portalRequest(keys, `${tenant(cid)}/search-quality/cases`, 'POST', { query, expected });
export const deleteExample = (keys: ApiKeys, cid: string, id: string) => portalRequest(keys, `${tenant(cid)}/search-quality/cases/${id}`, 'DELETE');
export const evaluateQuality = (keys: ApiKeys, cid: string) => portalRequest<{ run: QualityRun }>(keys, `${tenant(cid)}/search-quality/evaluate`, 'POST');
export const loadHistory = (keys: ApiKeys, cid: string) => portalRequest<{ items: Revision[] }>(keys, `${tenant(cid)}/history`);
export const loadRevision = (keys: ApiKeys, cid: string, id: string) => portalRequest<RevisionDetail>(keys, `${tenant(cid)}/history/${id}`);
export const restoreRevision = (keys: ApiKeys, cid: string, detail: RevisionDetail, target: 'before' | 'after') => portalRequest(keys, `${tenant(cid)}/history/${detail.id}/restore`, 'POST', { target, expected_hash: detail.current_hash });
