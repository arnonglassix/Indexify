import { test, expect } from '@playwright/test';
import { apiError, networkFailure, setErrorLanguage } from '../src/errors';
import { HEBREW_ERRORS } from '../src/errorCatalog';

// How the portal words an error from the server. No page is opened.
test.describe('error wording', () => {
    test.beforeEach(() => setErrorLanguage('he'));

    test('a code the server sent is said in Hebrew, whatever its English sentence', () => {
        const error = apiError(404, { detail: 'Company not found', error: { code: 'company_not_found', message: 'Company not found', status: 404 } });
        expect(error.message).toBe(HEBREW_ERRORS.company_not_found);
        expect(error).toMatchObject({ status: 404, code: 'company_not_found' });
    });

    test('a failure with no sentence of its own says its kind and keeps the reason', () => {
        const error = apiError(400, { error: { code: 'bad_request', message: 'Failed to fetch https://example.test: timed out' } });
        expect(error.message).toBe(`${HEBREW_ERRORS.bad_request} (Failed to fetch https://example.test: timed out)`);
    });

    test('the generic server sentence is not repeated after the Hebrew', () => {
        const error = apiError(500, { detail: 'Internal server error', error: { code: 'server_error', message: 'Internal server error', status: 500 } });
        expect(error.message).toBe(HEBREW_ERRORS.server_error);
    });

    test('a sentence already in Hebrew is kept as the server wrote it', () => {
        const error = apiError(409, { detail: 'ההגדרות השתנו בינתיים', error: { code: 'conflict', message: 'ההגדרות השתנו בינתיים', status: 409 } });
        expect(error.message).toBe('ההגדרות השתנו בינתיים');
    });

    test('an answer with no body of ours is worded by its status', () => {
        expect(apiError(502, null).message).toBe(`${HEBREW_ERRORS.upstream_failed} (HTTP 502)`);
        expect(apiError(404, { detail: 'Not Found' }).code).toBe('not_found');
        expect(apiError(503, '<html>').code).toBe('unavailable');
    });

    test('a validation failure lists the fields instead of printing an object', () => {
        const error = apiError(422, { detail: [{ loc: ['body', 'limit'], msg: 'x' }], error: { code: 'invalid_request', message: 'limit: x', status: 422 } });
        expect(error.message).toBe(`${HEBREW_ERRORS.invalid_request} (limit: x)`);
    });

    test('an operation that answered 200 and said it failed keeps its own sentence', () => {
        expect(apiError(200, { ok: false, error: 'Nothing to crawl' }, 'HTTP 200').message).toBe('Nothing to crawl');
    });

    test('in English the server sentence is shown as it is', () => {
        setErrorLanguage('en');
        const error = apiError(403, { error: { code: 'role_not_allowed', message: 'Your role does not permit this action' } });
        expect(error.message).toBe('Your role does not permit this action');
        expect(networkFailure(new TypeError('Failed to fetch'))).toMatchObject({ code: 'network' });
    });

    test('a request that never reached the server is said in Hebrew; an abort passes through', () => {
        expect(networkFailure(new TypeError('Failed to fetch'))).toMatchObject({ message: HEBREW_ERRORS.network, status: 0, code: 'network' });
        const abort = new DOMException('aborted', 'AbortError');
        expect(networkFailure(abort)).toBe(abort);
    });

    test('an unknown code falls back to the sentence', () => {
        expect(apiError(400, { error: { code: 'something_new', message: 'Something new' } }).message).toBe('Something new');
    });
});
