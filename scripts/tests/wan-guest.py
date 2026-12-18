"""Private WAN endpoints running inside the third OpenWrt guest."""
import base64
from functools import partial
from pathlib import Path
import socket
import socketserver
import sys
import threading

PROXY1 = '10.203.0.101'
PROXY2 = '10.203.0.102'
TARGET_ONLY_PROXY = '10.203.0.104'


def wan_response(token, stream_in, stream_out):
    first = stream_in.readline(8192).decode('ascii', errors='replace').split()
    total = 0
    while total < 65536:
        line = stream_in.readline(8192)
        total += len(line)
        if line in (b'\r\n', b'\n', b''):
            break
    found = len(first) == 3 and first[0] == 'GET' and first[1] == '/' + token
    body = token.encode() if found else b'Not found'
    status = '200 OK' if found else '404 Not Found'
    stream_out.write((f'HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n'
                             'Connection: close\r\n\r\n').encode() + body)
    stream_out.flush()


def socks_response(label, token, stream_in, stream_out):
    """Answer SOCKS5 CONNECT locally, including destinations with no HTTP listener."""
    def read(count):
        data = stream_in.read(count)
        if len(data) != count:
            raise SystemExit(0)
        return data

    version, methods = read(2)
    read(methods)
    if version != 5:
        return
    stream_out.write(b'\x05\x00')
    stream_out.flush()
    _, command, _, kind = read(4)
    if kind == 1:
        target = socket.inet_ntoa(read(4))
    elif kind == 3:
        target = read(read(1)[0]).decode(errors='replace')
    elif kind == 4:
        target = socket.inet_ntop(socket.AF_INET6, read(16))
    else:
        return
    port = int.from_bytes(read(2), 'big')
    if command != 1:
        stream_out.write(b'\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00')
        stream_out.flush()
        return
    stream_out.write(b'\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00')
    stream_out.flush()
    first = stream_in.readline(8192).decode('ascii', errors='replace').split()
    while True:
        line = stream_in.readline(8192)
        if line in (b'\r\n', b'\n', b''):
            break
    path = first[1] if len(first) == 3 else ''
    body = f'{label}:{target}:{port}{path}'.encode()
    if token and path != '/' + token and not path.startswith('/check'):
        body = b'proxied:unknown'
    stream_out.write((f'HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n'
                      'Connection: close\r\n\r\n').encode() + body)
    stream_out.flush()


def subscription(stream_in, stream_out):
    req_line = stream_in.readline(8192).decode('ascii', errors='replace').split()
    path = req_line[1] if len(req_line) >= 2 else '/'
    ua = ''
    while True:
        line = stream_in.readline(8192)
        if line in (b'\r\n', b'\n', b''):
            break
        decoded = line.decode('ascii', errors='replace').strip()
        if decoded.lower().startswith('user-agent:'):
            ua = decoded.split(':', 1)[1].strip()
    Path('/tmp/last-ua').write_text(ua)
    mode = Path('/tmp/mock-mode').read_text().strip()

    extra_headers = ''
    status = '200 OK'
    if path == '/sub-yaml':
        extra_headers = 'Subscription-Userinfo: upload=100; download=200; total=10000; expire=1900000000\r\n'
        if mode == 'init-b64':
            body = base64.b64encode(f'socks5://{PROXY1}:1080#P1-Primary\n'.encode())
        elif mode == 'html':
            body = b'<!DOCTYPE html><html><title>502</title></html>'
        elif mode == 'empty':
            body = b''
        elif mode == 'v2-rename':
            body = (
                f"proxies:\n"
                f"  - name: 'P1-Renamed'\n    type: socks5\n    server: {PROXY1}\n    port: 1080\n"
                f"  - name: 'P2-Backup'\n    type: socks5\n    server: {PROXY2}\n    port: 1080\n"
            ).encode()
        else:
            body = (
                f"proxies:\n"
                f"  - name: 'P1-Primary'\n    type: socks5\n    server: {PROXY1}\n    port: 1080\n"
                f"  - name: 'Bad-XHTTP'\n    type: vless\n    server: 1.2.3.4\n    port: 443\n"
                f"    uuid: 11111111-1111-1111-1111-111111111111\n    network: xhttp\n"
                f"  - name: 'Trial-Excluded'\n    type: socks5\n    server: {PROXY2}\n    port: 1080\n"
            ).encode()
    elif path == '/rulelist':
        if mode == 'bad-list':
            body = b'<!DOCTYPE html><html><title>Error</title></html>'
        else:
            body = f'{TARGET_ONLY_PROXY}/32\n||proxy.example.test\n'.encode()
    elif path == '/generate_204':
        status = '204 No Content'
        body = b''
    else:
        body = b'ok'
    resp = (f'HTTP/1.1 {status}\r\n{extra_headers}Content-Length: {len(body)}\r\n'
            'Connection: close\r\n\r\n').encode() + body
    stream_out.write(resp)
    stream_out.flush()


def listen(address, port, responder):
    class Handler(socketserver.StreamRequestHandler):
        timeout = 20

        def handle(self):
            # A forwarded LAN request must have been masqueraded by the router.
            if self.client_address[0] != '10.203.0.15':
                raise ValueError('Unexpected WAN source')
            responder(self.rfile, self.wfile)

    server = socketserver.ThreadingTCPServer((address, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


if __name__ == '__main__':
    mode, token = sys.argv[1:]
    listen('10.203.0.100', 8080, partial(wan_response, token))
    if mode == 'daed':
        listen(PROXY1, 1080, partial(socks_response, 'proxied', token))
    elif mode == 'daed-client':
        listen(PROXY1, 1080, partial(socks_response, 'proxy1', None))
        listen(PROXY2, 1080, partial(socks_response, 'proxy2', None))
        Path('/tmp/mock-mode').write_text('v1')
        listen('10.203.0.103', 8080, subscription)
    Path('/tmp/wan-ready').touch()
    threading.Event().wait()
