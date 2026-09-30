import { HEBREW_ERRORS, KIND_ONLY } from './errorCatalog';

export function errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : String(error);
}

/** A refusal or failure from the server: what to show, and what it was. */
export class ApiError extends Error {
    status: number;
    code: string;
    constructor(message: string, status: number, code: string) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
        this.code = code;
    }
}

let language: 'he' | 'en' = 'he';
/** Set by the app whenever the person changes the language of the interface. */
export function setErrorLanguage(lang: 'he' | 'en') { language = lang; }

// What kind of failure a status is, for an answer that has no body of ours: a proxy's page,
// a server older than the shared error shape.
const KIND_BY_STATUS: Record<number, string> = {
    400: 'bad_request', 401: 'unauthorized', 403: 'forbidden', 404: 'not_found', 409: 'conflict',
    413: 'too_large', 422: 'invalid_request', 429: 'rate_limited', 502: 'upstream_failed', 503: 'unavailable',
};
const HEBREW_LETTER = /[֐-׿]/;
const GENERIC_SERVER_TEXT = /^internal server error$/i;

interface Envelope { detail?: unknown; error?: unknown }

/** The error for a failed response. `body` is the parsed JSON, or null when it was not JSON. */
export function apiError(status: number, body: unknown, fallbackText = ''): ApiError {
    const parsed: Envelope = body && typeof body === 'object' ? body as Envelope : {};
    const envelope = parsed.error && typeof parsed.error === 'object'
        ? parsed.error as { code?: unknown; message?: unknown } : null;
    const sentence =
        (typeof envelope?.message === 'string' && envelope.message)
        || (typeof parsed.error === 'string' && parsed.error)
        || (typeof parsed.detail === 'string' && parsed.detail)
        || fallbackText;
    const code = (typeof envelope?.code === 'string' && envelope.code)
        || KIND_BY_STATUS[status] || (status >= 500 ? 'server_error' : 'bad_request');
    // Not a refusal at all: an operation that answered 200 and reported that it did not succeed.
    const words = status >= 400 && language === 'he' ? HEBREW_ERRORS[code] : undefined;
    // A sentence already in Hebrew is the server's own choice of words; keep it.
    if (!words || HEBREW_LETTER.test(sentence)) return new ApiError(sentence || `HTTP ${status}`, status, code);
    // A kind of failure is followed by the reason the server gave, so the reason is not lost.
    const reason = KIND_ONLY.has(code) && !GENERIC_SERVER_TEXT.test(sentence) ? (sentence || `HTTP ${status}`) : '';
    return new ApiError(reason ? `${words} (${reason})` : words, status, code);
}

/** A request that never reached the server (offline, the service stopped) said in the person's
 *  language. An aborted request and anything else pass through unchanged. */
export function networkFailure(error: unknown): unknown {
    if (error instanceof TypeError) {
        return new ApiError(language === 'he' ? HEBREW_ERRORS.network : 'Cannot reach the server. Check that the service is running and try again.', 0, 'network');
    }
    return error;
}
