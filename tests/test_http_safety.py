"""No network requests: validate SSRF redirects, DNS pinning, and size bounds."""

import io
import socket

import pytest
from urllib3.response import HTTPResponse

from backend.core import http_safety as safety


def addresses(ip):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.2.1", "0.0.0.0", "::1", "fc00::1", "224.0.0.1"])
def test_non_public_addresses_rejected(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses(ip))
    with pytest.raises(safety.UnsafeURL):
        safety.public_address("https://target.example/path")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com", "http://user:pass@example.com", "http:///path"])
def test_non_http_or_credential_urls_rejected(url):
    with pytest.raises(safety.UnsafeURL):
        safety.public_address(url)


def fake_pools(monkeypatch, responses):
    calls = []
    class Pool:
        def __init__(self, **kwargs):
            calls.append(kwargs)
        def urlopen(self, method, path, **kwargs):
            calls[-1].update({"request_headers": kwargs["headers"], "path": path})
            return responses.pop(0)
        def close(self):
            pass
    monkeypatch.setattr(safety.urllib3, "HTTPConnectionPool", Pool)
    monkeypatch.setattr(safety.urllib3, "HTTPSConnectionPool", Pool)
    return calls


def test_connects_to_checked_ip_with_tls_hostname(monkeypatch):
    resolutions = []
    def resolve(*_, **__):
        resolutions.append(True)
        return addresses("93.184.216.34" if len(resolutions) == 1 else "127.0.0.1")
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    calls = fake_pools(monkeypatch, [HTTPResponse(body=io.BytesIO(b"ok"), status=200, preload_content=False)])
    response = safety.public_http_get("https://target.example/items")
    assert response.content == b"ok"
    assert calls[0]["host"] == "93.184.216.34"
    assert calls[0]["server_hostname"] == calls[0]["assert_hostname"] == "target.example"
    assert calls[0]["request_headers"]["Host"] == "target.example"
    assert len(resolutions) == 1


def test_private_redirect_rejected_before_connection(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *_, **__: addresses("93.184.216.34" if host == "target.example" else "127.0.0.1"))
    calls = fake_pools(monkeypatch, [HTTPResponse(status=302, headers={"Location": "http://localhost/admin"}, preload_content=False)])
    with pytest.raises(safety.UnsafeURL):
        safety.public_http_get("https://target.example")
    assert len(calls) == 1


def test_large_body_rejected(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses("93.184.216.34"))
    fake_pools(monkeypatch, [HTTPResponse(body=io.BytesIO(b"x" * 100), status=200, preload_content=False)])
    with pytest.raises(safety.UnsafeURL, match="size"):
        safety.public_http_get("https://target.example", max_bytes=10)


def test_browser_login_deadline_bounds_transport_and_prevents_late_requests(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *_, **__: addresses('93.184.216.34'))
    monkeypatch.setattr(safety.time, 'monotonic', lambda: 100.0)
    calls = fake_pools(monkeypatch, [HTTPResponse(body=io.BytesIO(b'ok'), status=200, preload_content=False)])
    safety.public_http_get('https://target.example', deadline=102.0)
    assert calls[0]['timeout'].read_timeout == 2.0
    with pytest.raises(safety.UnsafeURL, match='time'):
        safety.public_http_get('https://target.example', deadline=99.0)
    assert len(calls) == 1


def test_mixed_public_private_dns_rejected(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses("93.184.216.34") + addresses("10.0.0.1"))
    with pytest.raises(safety.UnsafeURL):
        safety.public_address("https://target.example")


def test_pipeline_fetch_and_download_block_private_targets(monkeypatch, tmp_path):
    from pipeline.crawler.fetch import fetch, download_file, RobotsCache
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses("127.0.0.1"))
    with pytest.raises(safety.UnsafeURL):
        fetch(None, "http://localhost/products")
    assert download_file(None, "http://localhost/secrets.pdf", str(tmp_path)) is None
    assert not list(tmp_path.iterdir())
    with pytest.raises(safety.UnsafeURL):
        RobotsCache().allowed(None, "http://localhost/products")


def test_browser_requests_use_guard_and_private_subresources_abort(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses("127.0.0.1"))
    class Context:
        def route(self, pattern, handler): self.handler = handler
        def route_web_socket(self, pattern, handler): self.ws_handler = handler
    class Route:
        request = SimpleNamespace(method="GET", url="http://localhost/internal", all_headers=dict, post_data=None)
        aborted = False
        def abort(self): self.aborted = True
        def fulfill(self, **_): pytest.fail("private browser request was fulfilled")
    context, route = Context(), Route()
    safety.install_browser_guard(context)
    context.handler(route)
    assert route.aborted


def test_page_preview_refuses_private_addresses_before_connecting(monkeypatch):
    from backend.services.content_preview import fetch_page_markdown

    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses("169.254.169.254"))
    calls = fake_pools(monkeypatch, [])
    with pytest.raises(ValueError):
        fetch_page_markdown("http://metadata.example/latest/meta-data/")
    assert calls == []


def test_page_preview_does_not_follow_a_redirect_into_the_local_network(monkeypatch):
    from backend.services.content_preview import fetch_page_markdown

    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *_, **__: addresses("93.184.216.34" if host == "target.example" else "10.0.0.5"))
    calls = fake_pools(monkeypatch, [HTTPResponse(status=302, headers={"Location": "http://pgvector:5432/"}, preload_content=False)])
    with pytest.raises(ValueError):
        fetch_page_markdown("https://target.example/article")
    assert len(calls) == 1


def test_page_preview_reads_a_public_page(monkeypatch):
    from backend.services.content_preview import fetch_page_markdown

    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: addresses("93.184.216.34"))
    words = " ".join(f"word{n}" for n in range(80))
    body = f"<html><head><title>Guide</title></head><body><main><h1>Guide</h1><p>{words}</p></main></body></html>"
    fake_pools(monkeypatch, [HTTPResponse(body=io.BytesIO(body.encode()), status=200, preload_content=False,
                                          headers={"Content-Type": "text/html; charset=utf-8"})])
    page = fetch_page_markdown("https://target.example/guide")
    assert page["captured"] is True and page["url"] == "https://target.example/guide"
