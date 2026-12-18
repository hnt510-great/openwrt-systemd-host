"""Originate the RDP TCP connection in the LAN VM and verify X.224 negotiation.

The host supplies the graphical FreeRDP session over a separate, restricted
control interface. Only the client VM has a route to the desktop's LAN.
"""
from pathlib import Path
from select import select
import socket
import socketserver
import sys


def read_exact(source, size):
    data = bytearray()
    while len(data) < size:
        chunk = source.recv(size - len(data))
        if not chunk:
            raise ValueError('Truncated X.224 message')
        data.extend(chunk)
    return data


def forward_negotiation(source, target, kind):
    # Do not read ahead into the TLS exchange when handing off the stream.
    header = read_exact(source, 4)
    if header[:2] != b'\x03\x00':
        raise ValueError('Expected a TPKT header')
    size = int.from_bytes(header[2:], 'big') - 4
    if size < 7:
        raise ValueError('Short X.224 message')
    message = read_exact(source, size)
    if message[1] != kind:
        raise ValueError('Unexpected X.224 message')
    target.sendall(header + message)


class Session(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(30)
        with socket.create_connection((sys.argv[1], 3389), timeout=30) as desktop:
            forward_negotiation(self.request, desktop, 0xe0)
            forward_negotiation(desktop, self.request, 0xd0)
            Path('/tmp/rdp-negotiated').touch()
            peers = {self.request: desktop, desktop: self.request}
            while True:
                ready, _, _ = select(list(peers), [], [], 45)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    peers[source].sendall(data)


if __name__ == '__main__':
    with socketserver.ThreadingTCPServer(('10.204.0.15', 3389), Session) as server:
        Path('/tmp/rdp-ready').touch()
        server.serve_forever()
