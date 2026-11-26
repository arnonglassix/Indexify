"""Native browser TLS through an authenticated, DNS-pinned loopback proxy."""
import base64
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import select
import socket
import threading
import time
from urllib.parse import urlsplit
import uuid

from backend.core.http_safety import public_address
from ..source_auth import origin

MAX_TUNNEL_BYTES = 64 * 1024 * 1024


class _BoundedProxyServer(ThreadingHTTPServer):
    def __init__(self, *args, **kwargs):
        self._clients = threading.BoundedSemaphore(32)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._clients.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._clients.release()
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._clients.release()

    def handle_error(self, request, client_address):
        # Browser cancellations/resets must not dump traces or request details.
        pass


def related_origins(spec):
    """Observed Sendix platform pairing, never an arbitrary subdomain wildcard."""
    if origin(spec['urls'][0]) == ('https', 'sendix.wyze1.info', 443):
        return ('https://sendix.backend.wyze1.info',)
    return ()


def backend_request(spec, url, method, kind, frame_url):
    if kind == 'document' or origin(url) not in {origin(value) for value in related_origins(spec)}:
        return False
    try:
        if origin(frame_url) != origin(spec['urls'][0]):
            return False
    except ValueError:
        return False
    path = urlsplit(url).path
    return (path.startswith('/Services/API/v4/API.asmx/') and method in {'GET', 'HEAD', 'POST', 'OPTIONS'}
            or path.startswith('/data/v4/') and method in {'GET', 'HEAD', 'OPTIONS'})


def frame_details(request):
    try:
        frame = request.frame
        return frame.url, frame.parent_frame is None
    except Exception:
        return '', True


def request_headers(spec, url, method, kind, frame_url, main_frame, headers, *, verification_origin=None):
    destination, target = origin(spec['urls'][0]), origin(url)
    public_address(url)
    sensitive = kind in {'document', 'xhr', 'fetch'} or method not in {'GET', 'HEAD', 'OPTIONS'} or bool(headers.get('authorization'))
    path = urlsplit(url).path
    verifier = (target == ('https', 'challenges.cloudflare.com', 443) and path.startswith(('/cdn-cgi/challenge-platform/', '/turnstile/'))
                or target in {('https', 'www.google.com', 443), ('https', 'www.recaptcha.net', 443)}
                and path.startswith(('/recaptcha/api2/', '/recaptcha/enterprise/')))
    try:
        verifier_frame = origin(frame_url) == target
    except ValueError:
        verifier_frame = False
    auxiliary = verifier and ((method in {'GET', 'HEAD'} and not main_frame) or (verifier_frame and not main_frame))
    backend = backend_request(spec, url, method, kind, frame_url)
    # Armed only while Byparr owns an auxiliary verification page. This cannot
    # authorize arbitrary backend navigation, account POSTs or another tenant.
    backend_verifier = False
    if verification_origin == target and target in {origin(value) for value in related_origins(spec)}:
        try:
            backend_frame = origin(frame_url) == target
        except ValueError:
            backend_frame = False
        backend_verifier = (path == '/Services/API/v4/API.asmx/GetSessionDetails'
                            and method in {'GET', 'HEAD'} and kind == 'document' and main_frame
                            or path.startswith('/cdn-cgi/challenge-platform/')
                            and (method in {'GET', 'HEAD'} or backend_frame))
    if target != destination and sensitive and not auxiliary and not backend and not backend_verifier:
        return None
    output = dict(headers)
    header = spec.get('access_header')
    if target != destination:
        denied = set() if backend else {'authorization'} | ({'cookie'} if not verifier and not backend_verifier else set())
        if header:
            denied.add(header['name'].lower())
        output = {key: value for key, value in output.items() if key.lower() not in denied}
    elif header:
        output[header['name']] = header['value']
    return output


class PublicBrowserProxy:
    """Opaque TLS forwarding preserves the browser's TLS and certificate checks.

    The target IP is checked and pinned at CONNECT, so neither a later DNS answer
    nor a redirect can access private networks. There is no TLS interception.
    """
    def __init__(self):
        self.username, self.password = 'indexify', uuid.uuid4().hex
        credential = base64.b64encode((self.username + ':' + self.password).encode()).decode()
        capacity = threading.BoundedSemaphore(24)

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def setup(self):
                super().setup()
                self.connection.settimeout(10)

            def log_message(self, *_):
                pass

            def authorized(self):
                if not hmac.compare_digest(self.headers.get('Proxy-Authorization', '').encode(), ('Basic ' + credential).encode()):
                    self.send_response(407)
                    self.send_header('Proxy-Authenticate', 'Basic realm="Indexify source browser"')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return False
                return True

            def relay(self, remote):
                sockets = (self.connection, remote)
                deadline, size = time.monotonic() + 120, 0
                for connection in sockets:
                    connection.settimeout(10)
                while time.monotonic() < deadline and size < MAX_TUNNEL_BYTES:
                    ready, _, _ = select.select(sockets, [], [], 1)
                    for source in ready:
                        data = source.recv(min(65536, MAX_TUNNEL_BYTES - size))
                        if not data:
                            return
                        size += len(data)
                        (remote if source is self.connection else self.connection).sendall(data)

            def do_CONNECT(self):
                if not self.authorized():
                    return
                if not capacity.acquire(blocking=False):
                    self.send_error(503)
                    return
                try:
                    _, address, port = public_address('https://' + self.path + '/')
                    with socket.create_connection((address, port), timeout=10) as remote:
                        self.send_response(200, 'Connection established')
                        self.end_headers()
                        self.relay(remote)
                except Exception:
                    self.close_connection = True
                finally:
                    capacity.release()
                    self.close_connection = True

            def forward_http(self):
                if not self.authorized():
                    return
                remote = None
                try:
                    parsed = urlsplit(self.path)
                    if parsed.scheme != 'http' or self.headers.get('Transfer-Encoding'):
                        self.send_error(400)
                        return
                    _, address, port = public_address(self.path)
                    length = int(self.headers.get('Content-Length', 0))
                    if not 0 <= length <= 1_000_000 or not capacity.acquire(blocking=False):
                        self.send_error(413)
                        return
                    try:
                        remote = socket.create_connection((address, port), timeout=10)
                        path = parsed.path or '/'
                        if parsed.query:
                            path += '?' + parsed.query
                        headers = {k: v for k, v in self.headers.items() if k.lower() not in {'proxy-authorization', 'proxy-connection', 'connection'}}
                        headers['Connection'] = 'close'
                        message = self.command + ' ' + path + ' HTTP/1.1\r\n' + ''.join(k + ': ' + v + '\r\n' for k, v in headers.items()) + '\r\n'
                        self.connection.settimeout(10)
                        remote.sendall(message.encode('latin-1') + self.rfile.read(length))
                        self.relay(remote)
                    finally:
                        if remote:
                            remote.close()
                        capacity.release()
                except Exception:
                    self.close_connection = True
                self.close_connection = True

            do_GET = forward_http
            do_POST = forward_http
            do_HEAD = forward_http
            do_OPTIONS = forward_http
            do_PUT = forward_http

        self.server = _BoundedProxyServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def settings(self):
        return {'server': 'http://127.0.0.1:' + str(self.server.server_port), 'username': self.username, 'password': self.password}

    def close(self):
        self.server.shutdown()
        self.server.server_close()
