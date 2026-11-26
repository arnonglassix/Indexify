"""One shape for every error the API returns, and a stable code for the ones a person reads.

Routers raise `HTTPException(status, "English sentence")` in a hundred places. The body
keeps FastAPI's own `detail` (existing callers read it) and gains

    "error": {"code": "company_not_found", "message": "Company not found", "status": 404}

The portal shows its own words for a code, in the language the person chose, and falls
back to `message` when it has none. A sentence a router builds at run time ("Failed to
fetch <url>: ...") has no code of its own and gets the one for its status, so the
portal still says what kind of failure it was.

To give a new sentence a code, add it to KNOWN below and its Hebrew to the portal's
`errorCatalog.ts`. The two are checked against each other by tests/test_error_envelope.py.
"""

import logging
from typing import Any, Dict

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("holycow.errors")

# The code of an error with no sentence of its own, by status.
STATUS_CODES: Dict[int, str] = {
    400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
    409: "conflict", 413: "too_large", 422: "invalid_request", 429: "rate_limited",
    502: "upstream_failed", 503: "unavailable",
}

# Sentences the routers raise word for word, and what each means.
KNOWN: Dict[str, str] = {
    "Invalid company_id": "invalid_company_id",
    "company_id is required": "company_required",
    "Company not found": "company_not_found",
    "Company is inactive": "company_inactive",
    "Company scope does not match user session": "scope_mismatch_session",
    "Company scope does not match credentials": "scope_mismatch_credentials",
    "Conflicting company scopes": "scope_conflict",
    "Valid credentials are required": "credentials_required",
    "Administrator credentials are required": "admin_required",
    "Operator credentials are required": "operator_required",
    "Operator credentials required": "operator_required",
    "Extra crawler arguments require operator credentials": "operator_required",
    "Custom catalog paths require operator credentials": "operator_required",
    "Only the operator can create companies": "operator_only_create",
    "Only the operator can delete companies": "operator_only_delete",
    "Client address is not allowed": "ip_not_allowed",
    "Client address is not allowed for this company": "ip_not_allowed",
    "User sessions cannot reveal API keys": "keys_hidden_from_users",
    "Your access does not cover this source": "source_not_allowed",
    "Your role does not permit this action": "role_not_allowed",
    "Too many requests": "rate_limited",
    "User session expired. Sign in again.": "session_expired",
    "Cross-site sign-in is not allowed": "cross_site_blocked",
    "Session verification required. Refresh the page.": "session_verification",
    "Catalog file not found": "catalog_file_not_found",
    "No valid products or pages to ingest": "no_collectable_content",
    "Local source browser is unavailable": "source_browser_unavailable",
    "Source browser is cooling down": "source_browser_cooldown",
    "Source browser access is unavailable": "source_browser_forbidden",
    "Source browser source not found": "source_browser_not_found",
    "Source browser command not found": "source_browser_command_not_found",
    "Page not found": "page_not_found",
    "Product not found": "product_not_found",
    "User not found": "user_not_found",
    "An index name and a start URL are required": "index_fields_required",
    "Choose at least one valid source": "choose_source",
    "A customer question is required": "question_required",
    "The latest turn must be from the customer": "invalid_request",
    "vendors must be a list": "invalid_request",
    "'items' must be a list of product/catalog objects": "invalid_request",
    "doc_ids must contain between 1 and 100 identifiers": "invalid_request",
    "The calibrated index could not be found to attach the note": "index_missing",
    "Vector search is temporarily unavailable": "vector_unavailable",
}

# Sentences that continue after a fixed beginning.
KNOWN_PREFIXES = (
    ("Open a company", "open_company_first"),
    ("Invalid URL scheme", "invalid_url"),
    ("Vector database is unavailable", "vector_unavailable"),
)


def all_codes() -> set:
    """Every code the server can send."""
    return set(KNOWN.values()) | {code for _, code in KNOWN_PREFIXES} | set(STATUS_CODES.values()) | {"server_error"}


def code_for(status: int, detail: Any) -> str:
    """The code of an error: that of its sentence when the sentence is known, else its status."""
    if isinstance(detail, str):
        if detail in KNOWN:
            return KNOWN[detail]
        for prefix, code in KNOWN_PREFIXES:
            if detail.startswith(prefix):
                return code
    if status in STATUS_CODES:
        return STATUS_CODES[status]
    return "server_error" if status >= 500 else "bad_request"


def _summary(detail: Any) -> str:
    """The sentence of an error. A validation failure lists what was wrong, field by field."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts = []
        for item in detail[:5]:
            if isinstance(item, dict):
                where = ".".join(str(p) for p in (item.get("loc") or ())[1:])
                parts.append(f"{where}: {item.get('msg', '')}".strip(": "))
        return "; ".join(part for part in parts if part)[:300]
    return "" if detail is None else str(detail)[:300]


def envelope(status: int, detail: Any) -> Dict[str, Any]:
    """The body of an error response: FastAPI's `detail` as it was, and the shared `error`."""
    return {
        "detail": detail,
        "error": {"code": code_for(status, detail), "message": _summary(detail), "status": status},
    }


def install(app: FastAPI) -> None:
    """Answer every failure with the envelope, including a request that fails validation and
    one that raises something nobody expected (which used to be a plain-text 500)."""

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(envelope(exc.status_code, exc.detail), status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # The default answer repeats each value that failed, and a failed login would repeat
        # the password it was given; what was wrong and where is enough.
        problems = [{key: value for key, value in problem.items() if key != "input"} for problem in exc.errors()]
        return JSONResponse(envelope(422, jsonable_encoder(problems)), status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(envelope(500, "Internal server error"), status_code=500)
