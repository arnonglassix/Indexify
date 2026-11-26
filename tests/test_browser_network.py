"""Proxy authentication, public DNS pinning and opaque native TLS forwarding."""
import base64
import socket
import socketserver
import threading

from pipeline.crawler import browser_network as network


def connect(proxy, headers=''):
    port = proxy.server.server_port
    client = socket.create_connection(('127.0.0.1', port), timeout=3)
    client.sendall(('CONNECT fixture.invalid:443 HTTP/1.1\r\nHost: fixture.invalid:443\r\n' + headers + '\r\n').encode())
    response = b''
    while b'\r\n\r\n' not in response:
        try:
            chunk = client.recv(4096)
        except ConnectionResetError:
            break  # Windows may reset a refused tunnel instead of sending EOF.
        if not chunk:
            break
        response += chunk
    return client, response


def authorization(proxy):
    token = base64.b64encode((proxy.username + ':' + proxy.password).encode()).decode()
    return 'Proxy-Authorization: Basic ' + token + '\r\n'


def test_proxy_denies_anonymous_clients_before_resolving_a_destination(monkeypatch):
    monkeypatch.setattr(network, 'public_address', lambda _: (_ for _ in ()).throw(AssertionError('DNS must not be reached')))
    proxy = network.PublicBrowserProxy()
    try:
        client, response = connect(proxy)
        assert b'407' in response
        client.close()
    finally:
        proxy.close()


def test_proxy_bounds_idle_connections_before_creating_more_threads():
    proxy = network.PublicBrowserProxy()
    clients = []
    try:
        for _ in range(32):
            client, response = connect(proxy)
            clients.append(client)
            assert b'407' in response
        # Idle authentication connections must not exhaust the browser's PID
        # budget by starting an unbounded number of proxy threads.
        try:
            extra, response = connect(proxy)
            extra.close()
            assert response == b''
        except ConnectionResetError:
            pass
    finally:
        for client in clients:
            client.close()
        proxy.close()


def test_proxy_refuses_private_dns_before_connecting(monkeypatch):
    resolve = socket.getaddrinfo
    monkeypatch.setattr(socket, 'getaddrinfo', lambda host, *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))] if host == 'fixture.invalid' else resolve(host, *args, **kwargs))
    proxy = network.PublicBrowserProxy()
    try:
        # Client -> loopback proxy must still work; the proxy must close the
        # checked private destination instead of returning CONNECT success.
        client, response = connect(proxy, authorization(proxy))
        assert b'200' not in response
        client.close()
    finally:
        proxy.close()


def test_proxy_pins_the_resolved_ip_and_forwards_tls_bytes_unchanged(monkeypatch):
    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            while data := self.request.recv(4096):
                self.request.sendall(data)
    echo = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Echo)
    threading.Thread(target=echo.serve_forever, daemon=True).start()
    resolutions = []
    def checked(url):
        resolutions.append(url)
        return 'fixture.invalid', '127.0.0.1', echo.server_address[1]
    monkeypatch.setattr(network, 'public_address', checked)
    proxy = network.PublicBrowserProxy()
    try:
        client, response = connect(proxy, authorization(proxy))
        assert b'200' in response
        payload = b'\x16\x03\x01native-browser-tls-bytes'
        client.sendall(payload)
        assert client.recv(4096) == payload
        assert resolutions == ['https://fixture.invalid:443/']
        client.close()
    finally:
        proxy.close()
        echo.shutdown(); echo.server_close()


def test_verification_frames_are_scoped_without_forwarding_account_headers(monkeypatch):
    monkeypatch.setattr(network, 'public_address', lambda _: ('fixture.invalid', '93.184.216.34', 443))
    spec = {'urls': ['https://source.invalid/'], 'access_header': {'name': 'X-Source-Access', 'value': 'fixture-private'}}
    verifier = 'https://challenges.cloudflare.com/cdn-cgi/challenge-platform/fixture'
    headers = {'authorization': 'fixture-account', 'X-Source-Access': 'fixture-private'}
    result = network.request_headers(spec, verifier, 'GET', 'document', 'about:blank', False, headers)
    assert result == {}
    assert network.request_headers(spec, verifier, 'GET', 'document', '', True, headers) is None
    assert network.request_headers(spec, verifier, 'POST', 'fetch', 'https://source.invalid/', True, {}) is None
    assert network.request_headers(spec, verifier, 'POST', 'fetch', verifier, False, {}) == {}
    assert network.request_headers(spec, 'https://other.invalid/', 'POST', 'fetch', 'https://source.invalid/', True, {}) is None
    assert network.request_headers(spec, 'https://cdn.invalid/image.png', 'GET', 'image', '', True, {'cookie': 'fixture-account'}) == {}


def test_sendix_backend_is_exact_and_does_not_receive_owner_header(monkeypatch):
    monkeypatch.setattr(network, 'public_address', lambda _: ('public.invalid', '93.184.216.34', 443))
    source = 'https://sendix.wyze1.info/'
    spec = {'urls': [source], 'access_header': {'name': 'X-Source-Access', 'value': 'fixture-private'}}
    endpoint = 'https://sendix.backend.wyze1.info/Services/API/v4/API.asmx/GetSessionDetails'
    headers = {'authorization': 'fixture-source-session', 'cookie': 'backend-only=fixture', 'X-Source-Access': 'fixture-private'}
    assert network.request_headers(spec, endpoint, 'POST', 'xhr', source, True, headers) == {
        'authorization': 'fixture-source-session', 'cookie': 'backend-only=fixture'}
    assert network.request_headers(spec, 'https://sendix.backend.wyze1.info/data/v4/0/settings/logo.png', 'GET', 'fetch', source, True, {}) == {}
    for rejected in [endpoint.replace('sendix.backend', 'other.backend'), endpoint.replace('wyze1.info', 'wyze1.info.evil.invalid'),
                     endpoint.replace('/Services/API/v4/API.asmx/', '/unrelated/')]:
        assert network.request_headers(spec, rejected, 'POST', 'xhr', source, True, headers) is None
    assert network.request_headers(spec, endpoint, 'POST', 'xhr', 'https://other.invalid/', False, headers) is None
    assert network.request_headers(spec, endpoint, 'GET', 'document', source, True, {}) is None
    assert network.request_headers({'urls': ['https://other.wyze1.info/']}, endpoint, 'POST', 'xhr', 'https://other.wyze1.info/', True, {}) is None


def test_recaptcha_frames_can_render_without_account_credentials(monkeypatch):
    monkeypatch.setattr(network, 'public_address', lambda _: ('public.invalid', '93.184.216.34', 443))
    spec = {'urls': ['https://source.invalid/']}
    target = 'https://www.google.com/recaptcha/api2/anchor'
    assert network.request_headers(spec, target, 'GET', 'document', 'https://source.invalid/', False, {'authorization': 'fixture'}) == {}
    assert network.request_headers(spec, target, 'POST', 'fetch', target, False, {}) == {}
    assert network.request_headers(spec, target, 'GET', 'document', '', True, {}) is None
    assert network.request_headers(spec, 'https://www.google.com/account/', 'GET', 'document', '', False, {}) is None


def test_backend_verification_requires_explicit_temporary_scope(monkeypatch):
    monkeypatch.setattr(network, 'public_address', lambda _: ('public.invalid', '93.184.216.34', 443))
    source = 'https://sendix.wyze1.info/'
    spec = {'urls': [source], 'access_header': {'name': 'X-Source-Access', 'value': 'fixture-private'}}
    backend = 'https://sendix.backend.wyze1.info'
    endpoint = backend + '/Services/API/v4/API.asmx/GetSessionDetails'
    headers = {'authorization': 'source-account', 'X-Source-Access': 'fixture-private'}
    scope = ('https', 'sendix.backend.wyze1.info', 443)
    assert network.request_headers(spec, endpoint, 'GET', 'document', '', True, headers) is None
    assert network.request_headers(spec, endpoint, 'GET', 'document', '', True, headers, verification_origin=scope) == {}
    assert network.request_headers(spec, backend + '/account/', 'GET', 'document', '', True, headers, verification_origin=scope) is None
    assert network.request_headers(spec, endpoint, 'POST', 'document', '', True, headers, verification_origin=scope) is None
    assert network.request_headers(spec, 'https://other.invalid/', 'GET', 'document', '', True, headers, verification_origin=('https', 'other.invalid', 443)) is None
    challenge = backend + '/cdn-cgi/challenge-platform/fixture'
    assert network.request_headers(spec, challenge, 'POST', 'fetch', endpoint, True, headers, verification_origin=scope) == {}
    assert network.request_headers(spec, challenge, 'POST', 'fetch', source, True, headers, verification_origin=scope) is None


def test_sendix_storage_retains_only_its_frontend_and_backend():
    from pipeline.crawler.source_session import scoped
    source = 'https://sendix.wyze1.info/'
    additional = network.related_origins({'urls': [source]})
    state = {'cookies': [{'name': 'frontend', 'domain': 'sendix.wyze1.info'},
                         {'name': 'backend', 'domain': 'sendix.backend.wyze1.info'},
                         {'name': 'other', 'domain': 'other.backend.wyze1.info'}],
             'origins': [{'origin': value} for value in [source.rstrip('/'), additional[0], 'https://other.backend.wyze1.info']]}
    saved = scoped(state, {'login_url': source}, additional_origins=additional)
    assert [value['name'] for value in saved['cookies']] == ['frontend', 'backend']
    assert len(saved['origins']) == 2
    assert len(scoped(state, {'login_url': source})['cookies']) == 1
