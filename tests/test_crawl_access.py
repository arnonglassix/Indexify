"""Blocked sources are named, never solved; the owner's access header reaches only their site."""

import io
import socket

import pytest
from urllib3.response import HTTPResponse

from backend.core import http_safety as safety
from pipeline.crawler.access import SourceAccessError, classify_block, ray_id
from pipeline.source_auth import normalize_access_header, public_source

SENDIX_CHALLENGE = """<html><head><title>Just a moment...</title></head><body>
<h1>sendix.wyze1.info</h1><h2>Performing security verification</h2>
<p>This website uses a security service to protect against malicious bots.</p>
<p>Verification successful. Waiting for sendix.wyze1.info to respond</p>
<div>Ray ID: <code>a542df7c4b5fe8f3</code></div>
<div>Performance and Security by <a href="https://www.cloudflare.com">Cloudflare</a></div></body></html>"""


def cloudflare_error(code):
    return f"<html><body><h1>Error {code}</h1><p>Access denied</p><p>Cloudflare Ray ID: <strong>8f00aa11bb22cc33</strong></p></body></html>"


@pytest.mark.parametrize("code,kind", [("1020", "waf_rule"), ("1010", "browser_signature"),
                                       ("1009", "ip_or_country"), ("1006", "ip_or_country"), ("1015", "rate_limited")])
def test_cloudflare_error_pages_are_classified(code, kind):
    block = classify_block(403, cloudflare_error(code), {"Server": "cloudflare"})
    assert block == {"kind": kind, "ray_id": "8f00aa11bb22cc33", "status": 403}


def test_the_sendix_verification_page_is_a_challenge_with_its_ray_id():
    assert classify_block(200, SENDIX_CHALLENGE) == {"kind": "challenge", "ray_id": "a542df7c4b5fe8f3", "status": 200}
    assert classify_block(403, SENDIX_CHALLENGE, {"cf-ray": "a542df7c4b5fe8f3-TLV"})["kind"] == "challenge"


def test_turnstile_page_is_a_challenge():
    body = '<html><body>Cloudflare <div class="cf-turnstile"></div><script src="https://challenges.cloudflare.com/x.js"></script></body></html>'
    assert classify_block(403, body)["kind"] == "challenge"


def test_plain_errors_and_articles_about_cloudflare_are_not_blocks():
    article = "<html><body><article>How we configured Cloudflare error 1020 rules for our shop " + "word " * 1500 + "</article></body></html>"
    assert classify_block(404, "<html>Not found</html>") is None
    assert classify_block(200, article) is None
    assert classify_block(403, "<html>Forbidden</html>") is None
    assert classify_block(403, "<html>Forbidden</html>", {"CF-RAY": "0123456789abcdef-AMS"}) == {
        "kind": "forbidden", "ray_id": "0123456789abcdef", "status": 403}
    assert classify_block(429, "", {})["kind"] == "rate_limited"


def test_ray_id_prefers_the_header():
    assert ray_id("Ray ID: 1111111111111111", {"cf-ray": "2222222222222222-TLV"}) == "2222222222222222"
    assert ray_id("no id here") == ""


def test_access_error_names_the_block_and_ray_id():
    error = SourceAccessError("waf_rule", "8f00aa11bb22cc33")
    assert error.kind == "waf_rule" and "1020" in str(error) and "8f00aa11bb22cc33" in str(error)
    assert SourceAccessError("unknown").kind == "challenge"


SECRET = "s3cr3t-Value-0123456789"


def test_access_header_is_scoped_to_the_source_origin_and_hidden_from_the_portal():
    value = normalize_access_header({"name": "X-Indexify-Access", "value": SECRET}, ["https://Sendix.wyze1.info/#/"])
    assert value == {"name": "X-Indexify-Access", "value": SECRET, "origin": "https://sendix.wyze1.info:443"}
    shown = public_source({"name": "s", "access_header": dict(value)})
    assert shown["access_header"] == {"name": "X-Indexify-Access", "origin": "https://sendix.wyze1.info:443", "value_set": True}
    assert SECRET not in str(shown)


def test_a_blank_value_keeps_the_saved_one_only_for_the_same_header_and_site():
    saved = normalize_access_header({"name": "X-Indexify-Access", "value": SECRET}, ["https://a.example/"])
    assert normalize_access_header({"name": "X-Indexify-Access", "value": ""}, ["https://a.example/docs"], saved)["value"] == SECRET
    with pytest.raises(ValueError):
        normalize_access_header({"name": "X-Indexify-Access", "value": ""}, ["https://b.example/"], saved)
    with pytest.raises(ValueError):
        normalize_access_header({"name": "X-Other", "value": ""}, ["https://a.example/"], saved)


@pytest.mark.parametrize("name,secret", [("Authorization", SECRET), ("X-Bad Name", SECRET), ("X-Ok", "short"),
                                         ("X-Ok", "has a space in it 12345")])
def test_invalid_access_headers_are_refused(name, secret):
    with pytest.raises(ValueError):
        normalize_access_header({"name": name, "value": secret}, ["https://a.example/"])


def test_no_access_header_without_a_name():
    assert normalize_access_header(None, ["https://a.example/"]) is None
    assert normalize_access_header({"name": " ", "value": SECRET}, ["https://a.example/"]) is None


def pools(monkeypatch, responses):
    calls = []

    class Pool:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        def urlopen(self, method, path, **kwargs):
            calls[-1]["request_headers"] = kwargs["headers"]
            return responses.pop(0)

        def close(self):
            pass
    monkeypatch.setattr(safety.urllib3, "HTTPConnectionPool", Pool)
    monkeypatch.setattr(safety.urllib3, "HTTPSConnectionPool", Pool)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])
    return calls


def test_the_access_header_is_sent_to_its_origin_and_not_after_a_redirect_away(monkeypatch):
    calls = pools(monkeypatch, [
        HTTPResponse(body=io.BytesIO(b""), status=302, headers={"Location": "https://cdn.example/file"}, preload_content=False),
        HTTPResponse(body=io.BytesIO(b"ok"), status=200, preload_content=False),
    ])
    headers = {"https://sendix.wyze1.info:443": {"X-Indexify-Access": SECRET}}
    response = safety.public_http_get("https://sendix.wyze1.info/kb", origin_headers=headers)
    assert response.content == b"ok"
    assert calls[0]["request_headers"]["X-Indexify-Access"] == SECRET
    assert "X-Indexify-Access" not in calls[1]["request_headers"]


def test_a_session_carries_the_access_header(monkeypatch):
    import requests
    calls = pools(monkeypatch, [HTTPResponse(body=io.BytesIO(b"ok"), status=200, preload_content=False),
                                HTTPResponse(body=io.BytesIO(b"ok"), status=200, preload_content=False)])
    session = requests.Session()
    session.origin_headers = {"https://a.example:443": {"X-Indexify-Access": SECRET}}
    safety.public_http_get("https://a.example/x", session=session)
    safety.public_http_get("https://other.example/x", session=session)
    assert calls[0]["request_headers"]["X-Indexify-Access"] == SECRET
    assert "X-Indexify-Access" not in calls[1]["request_headers"]
