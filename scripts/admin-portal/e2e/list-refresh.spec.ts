import { test, expect } from '@playwright/test';
import { IDLE_LISTS_MS, KNOWLEDGE_ACTIVE_MS, KNOWLEDGE_IDLE_MS, RUNNING_LISTS_MS, knowledgePollMs, listsAreDue } from '../src/listRefresh';

// When the live crawl screen downloads its heavy lists. No page is opened.
const base = { forced: false, loaded: true, wasRunning: false, running: false, ageMs: 0 };

test.describe('live crawl lists', () => {
    test('the first poll fetches them, and so does a refresh the person asked for', () => {
        expect(listsAreDue({ ...base, loaded: false })).toBe(true);
        expect(listsAreDue({ ...base, forced: true })).toBe(true);
    });

    test('while a crawl runs they wait for their own, longer, interval', () => {
        expect(listsAreDue({ ...base, running: true, wasRunning: true, ageMs: 2_500 })).toBe(false);
        expect(listsAreDue({ ...base, running: true, wasRunning: true, ageMs: RUNNING_LISTS_MS })).toBe(false);
        expect(listsAreDue({ ...base, running: true, wasRunning: true, ageMs: RUNNING_LISTS_MS + 1 })).toBe(true);
    });

    test('a crawl that has just ended fetches them once, at once', () => {
        expect(listsAreDue({ ...base, wasRunning: true, running: false, ageMs: 100 })).toBe(true);
        expect(listsAreDue({ ...base, wasRunning: false, running: false, ageMs: 100 })).toBe(false);
    });

    test('between crawls they are refreshed rarely', () => {
        expect(listsAreDue({ ...base, ageMs: IDLE_LISTS_MS })).toBe(false);
        expect(listsAreDue({ ...base, ageMs: IDLE_LISTS_MS + 1 })).toBe(true);
    });

    test('a running crawl downloads a quarter of what polling every 2.5 seconds did', () => {
        // Polls per minute at 2.5 s, against list downloads per minute at the running interval.
        expect(Math.round(60_000 / 2_500 / (60_000 / RUNNING_LISTS_MS))).toBe(4);
    });
});

test.describe('captured content', () => {
    test('is fetched often while a crawl adds to it or anything is still being processed', () => {
        expect(knowledgePollMs(true, [])).toBe(KNOWLEDGE_ACTIVE_MS);
        expect(knowledgePollMs(false, ['ready', 'processing'])).toBe(KNOWLEDGE_ACTIVE_MS);
        expect(knowledgePollMs(false, ['waiting_renderer'])).toBe(KNOWLEDGE_ACTIVE_MS);
        expect(knowledgePollMs(false, ['quota', 'ready'])).toBe(KNOWLEDGE_ACTIVE_MS);
    });

    test('is fetched rarely when nothing is moving', () => {
        expect(knowledgePollMs(false, [])).toBe(KNOWLEDGE_IDLE_MS);
        expect(knowledgePollMs(false, ['ready', 'failed', 'excluded', 'disabled', 'unsupported'])).toBe(KNOWLEDGE_IDLE_MS);
    });
});
