"""Public HTTP requests with DNS pinning, redirect checks, and bounded bodies."""

import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit

import requests
import urllib3


class UnsafeURL(ValueError):
    pass


def public_address(url: str) -> tuple[str, str, int]:
    try:
        parsed = urlsplit(str(url))
        host = (parsed.hostname or "").encode("idna").decode("ascii")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except (ValueError, UnicodeError) as exc:
        raise UnsafeURL("Invalid public URL") from exc
    if parsed.scheme not in {"http", "https"} or not host or parsed.username is not None or parsed.password is not None:
        raise UnsafeURL("Only public HTTP or HTTPS URLs without credentials are allowed")
    try:
        addresses = [record[4][0] for record in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except OSError as exc:
        raise UnsafeURL("The URL hostname could not be resolved") from exc
    if not addresses:
        raise UnsafeURL("The URL hostname has no public address")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise UnsafeURL("Private, local, and reserved network addresses are not allowed")
    return host, addresses[0], port


def public_http_request(method: str, url: str, *, headers=None, cookies=None, data=None,
                        timeout: float = 20, session=None, max_bytes: int = 4_000_000, follow_redirects: bool = True,
                        output=None, deadline=None, origin_headers=None):
    """Pin the connection to the validated IP while preserving TLS SNI and Host.

    origin_headers maps "scheme://host:port" to headers added only on a hop to that
    exact origin (a site owner's access header); they never follow a redirect away.
    A session may carry them as its origin_headers attribute."""
    client = session or requests.Session()
    if origin_headers is None:
        origin_headers = getattr(client, "origin_headers", None)
    current = str(url).strip()
    method = method.upper()
    supplied_headers = dict(headers or {})
    deadline = deadline if deadline is not None else time.monotonic() + max(60, timeout * 10)
    for hop in range(5):
        host, address, port = public_address(current)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise UnsafeURL("Response exceeded the total download time")
        request_timeout = min(timeout, remaining)
        parsed = urlsplit(current)
        prepared = client.prepare_request(requests.Request(method, current, headers=supplied_headers, cookies=cookies, data=data))
        request_headers = dict(prepared.headers)
        host_header = f"[{host}]" if ":" in host else host
        default_port = 443 if parsed.scheme == "https" else 80
        request_headers["Host"] = host_header if port == default_port else f"{host_header}:{port}"
        for name, value in ((origin_headers or {}).get(f"{parsed.scheme}://{host}:{port}") or {}).items():
            request_headers[name] = value
        pool_kwargs = {"host": address, "port": port, "timeout": urllib3.Timeout(connect=min(5, request_timeout), read=request_timeout), "retries": False}
        pool = (urllib3.HTTPSConnectionPool(**pool_kwargs, server_hostname=host, assert_hostname=host, cert_reqs="CERT_REQUIRED")
                if parsed.scheme == "https" else urllib3.HTTPConnectionPool(**pool_kwargs))
        raw = None
        try:
            raw = pool.urlopen(method, prepared.path_url, headers=request_headers, body=prepared.body,
                               redirect=False, preload_content=False)
            response = requests.Response()
            response.status_code = raw.status
            response.headers = requests.structures.CaseInsensitiveDict(raw.headers)
            response.url = current
            response.request = prepared
            response.raw = raw
            requests.cookies.extract_cookies_to_jar(client.cookies, prepared, raw)
            if follow_redirects and raw.status in {301, 302, 303, 307, 308} and raw.headers.get("Location"):
                if hop == 4:
                    raise UnsafeURL("Too many redirects")
                destination = urljoin(current, raw.headers["Location"])
                next_parts = urlsplit(destination)
                if (next_parts.scheme, next_parts.netloc) != (parsed.scheme, parsed.netloc):
                    if method not in {"GET", "HEAD"} and raw.status in {307, 308}:
                        raise UnsafeURL("Cannot forward form data to another origin")
                    cookies = None
                    supplied_headers = {k: v for k, v in supplied_headers.items() if k.lower() not in {"authorization", "cookie"}}
                if raw.status == 303 or (raw.status in {301, 302} and method == "POST"):
                    method, data = "GET", None
                current = destination
                continue
            chunks, size = [], 0
            for chunk in raw.stream(65536, decode_content=True):
                if time.monotonic() > deadline:
                    raise UnsafeURL("Response exceeded the total download time")
                size += len(chunk)
                if size > max_bytes:
                    raise UnsafeURL("Response exceeds the permitted size")
                if output is not None:
                    output.write(chunk)
                else:
                    chunks.append(chunk)
            response._content = b"".join(chunks)
            response._content_consumed = True
            response.encoding = requests.utils.get_encoding_from_headers(response.headers)
            return response
        finally:
            if raw is not None:
                raw.close()
            pool.close()
    raise UnsafeURL("Too many redirects")


def public_http_get(url: str, **kwargs):
    return public_http_request("GET", url, **kwargs)


def install_browser_guard(context) -> None:
    """Browser requests use the same pinned transport, including scripts and forms."""
    if not hasattr(context, "route_web_socket"):
        raise RuntimeError("Guarded browser networking requires Playwright 1.48 or newer")

    def handle(route):
        try:
            deadline = getattr(context, '_request_deadline', None)
            if not isinstance(deadline, (int, float)):
                deadline = None
            response = public_http_request(route.request.method, route.request.url,
                                           headers=route.request.all_headers(), data=route.request.post_data,
                                           follow_redirects=False, max_bytes=8_000_000, deadline=deadline,
                                           origin_headers=getattr(context, '_origin_headers', None) or {})
            headers = {key: value for key, value in response.headers.items()
                       if key.lower() not in {"content-encoding", "content-length", "transfer-encoding"}}
            cookie_headers = response.raw.headers.getlist("Set-Cookie")
            if cookie_headers:
                headers["set-cookie"] = "\n".join(cookie_headers)
            route.fulfill(status=response.status_code, headers=headers, body=response.content)
        except Exception:
            route.abort()

    context.route("**/*", handle)
    context.route_web_socket("**/*", lambda connection: connection.close())
