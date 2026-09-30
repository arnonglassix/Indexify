"""Every failure has one shape, and the portal has words for every code the server can send."""

import re
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.core import errors
from tests.test_admin_security import ADMIN, LIVE, tenants  # noqa: F401  (fixture)

CATALOG = Path(__file__).resolve().parent.parent / "scripts" / "admin-portal" / "src" / "errorCatalog.ts"


class Body(BaseModel):
    company_id: str
    limit: int


@pytest.fixture
def client():
    app = FastAPI()
    errors.install(app)

    @app.get("/known")
    def known():
        raise HTTPException(status_code=404, detail="Company not found")

    @app.get("/built-at-run-time")
    def built():
        raise HTTPException(status_code=400, detail="Failed to fetch https://example.test: timed out")

    @app.get("/prefixed")
    def prefixed():
        raise HTTPException(status_code=400, detail="Open a company to upload files")

    @app.get("/limited")
    def limited():
        raise HTTPException(status_code=429, detail="Too many requests", headers={"Retry-After": "7"})

    @app.get("/structured")
    def structured():
        raise HTTPException(status_code=409, detail={"reason": "stale", "current": 3})

    @app.post("/validated")
    def validated(body: Body):
        return body

    @app.get("/broken")
    def broken():
        raise RuntimeError("secret internals")

    return TestClient(app, raise_server_exceptions=False)


def test_a_known_sentence_has_its_own_code_and_detail_is_unchanged(client):
    response = client.get("/known")
    assert response.status_code == 404
    body = response.json()
    assert body["detail"] == "Company not found"
    assert body["error"] == {"code": "company_not_found", "message": "Company not found", "status": 404}


def test_a_sentence_built_at_run_time_gets_the_code_of_its_status(client):
    body = client.get("/built-at-run-time").json()
    assert body["error"]["code"] == "bad_request"
    assert "timed out" in body["error"]["message"]


def test_a_sentence_with_a_fixed_beginning_is_recognised(client):
    assert client.get("/prefixed").json()["error"]["code"] == "open_company_first"


def test_headers_of_the_refusal_survive(client):
    response = client.get("/limited")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "7"
    assert response.json()["error"]["code"] == "rate_limited"


def test_a_structured_detail_is_kept_as_it_was(client):
    body = client.get("/structured").json()
    assert body["detail"] == {"reason": "stale", "current": 3}
    assert body["error"]["code"] == "conflict"


def test_a_request_that_fails_validation_says_which_field(client):
    response = client.post("/validated", json={"company_id": "alpha", "limit": "many"})
    assert response.status_code == 422
    body = response.json()
    assert isinstance(body["detail"], list) and body["detail"][0]["loc"][-1] == "limit"
    assert body["error"]["code"] == "invalid_request"
    assert body["error"]["message"].startswith("limit:")
    assert "many" not in response.text   # the value that failed is not repeated


def test_an_unexpected_error_is_json_and_does_not_leak_its_message(client):
    response = client.get("/broken")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "server_error"
    assert "secret internals" not in response.text


def test_the_real_application_answers_a_stranger_with_the_shared_shape(tenants):
    client, _ = tenants
    response = client.get("/v1/admin/companies")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "credentials_required"


def test_the_real_application_names_the_reason_for_a_refusal(tenants):
    client, _ = tenants
    response = client.get("/v1/admin/companies/beta/security", headers=ADMIN)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "scope_mismatch_credentials"
    assert client.get("/v1/admin/companies/alpha/security", headers=LIVE).json()["error"]["code"] in {
        "admin_required", "forbidden", "role_not_allowed"}


def portal_codes():
    text = CATALOG.read_text(encoding="utf-8")
    block = text[text.index("HEBREW_ERRORS"):text.index("export const KIND_ONLY")]
    return set(re.findall(r"^\s{4}([a-z_]+):", block, re.M))


def test_the_portal_has_words_for_every_code_the_server_can_send():
    sent = errors.all_codes()
    assert not sent - portal_codes(), f"no Hebrew text for: {sorted(sent - portal_codes())}"


def test_the_portal_keeps_no_text_for_a_code_the_server_no_longer_sends():
    sent = errors.all_codes()
    # "network" is raised by the portal itself when a request never reaches the server.
    assert not portal_codes() - sent - {"network"}, f"unused: {sorted(portal_codes() - sent - {'network'})}"


def test_every_known_sentence_is_a_sentence_a_router_really_raises():
    """A sentence in KNOWN that no router raises any more is dead: it would never get its code."""
    root = Path(__file__).resolve().parent.parent / "backend"
    source = "\n".join(path.read_text(encoding="utf-8") for path in root.rglob("*.py") if path.name != "errors.py")
    missing = [sentence for sentence in [*errors.KNOWN, *(prefix for prefix, _ in errors.KNOWN_PREFIXES)] if sentence not in source]
    assert not missing, f"no router raises: {missing}"
