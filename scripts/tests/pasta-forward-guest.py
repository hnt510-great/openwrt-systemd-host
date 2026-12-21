"""Paired TCP transfer through a rootless pasta namespace on a jumbo tap."""
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import sys
import time

PORT = 24113
BLOCKS = 512
BLOCK_SIZE = 65536
RUNS = 3
IP_MTU = 14  # Linux uapi/linux/in.h, not exposed by Python's socket module
SND_WND = 228  # offset of tcpi_snd_wnd in Linux struct tcp_info
STATS = struct.Struct('!III')


def read_exact(sock, count):
    data = bytearray()
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            raise RuntimeError('Truncated pasta stream')
        data.extend(chunk)
    return data


def payload(nonce):
    # Different data at each offset exposes duplicate or reordered chunks.
    for index in range(BLOCKS):
        yield hashlib.shake_256(nonce + struct.pack('!I', index)).digest(BLOCK_SIZE)


def serve():
    with socket.socket() as listener:
        listener.bind(('0.0.0.0', PORT))
        listener.listen()
        listener.settimeout(90)
        Path('/tmp/pasta-ready').touch()
        for _ in range(RUNS):
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(30)
                peak_window = 0
                for data in payload(read_exact(conn, 32)):
                    conn.sendall(data)
                    info = conn.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, SND_WND + 4)
                    window, = struct.unpack_from('=I', info, SND_WND)
                    peak_window = max(peak_window, window)
                # Observe the sender inside the namespace, not the LAN socket.
                conn.sendall(STATS.pack(conn.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG),
                                        conn.getsockopt(socket.IPPROTO_IP, IP_MTU), peak_window))
                # Keep the last namespace alive until pasta drains its queue.
                if read_exact(conn, 1) != b'K':
                    raise RuntimeError('Missing application acknowledgement')
        Path('/tmp/pasta-done').touch()


def client():
    mtu = int(Path('/sys/class/net/eth0/mtu').read_text())
    lowat = int(sys.argv[2])
    results = []
    for _ in range(RUNS):
        nonce = secrets.token_bytes(32)
        expected = hashlib.sha256()
        for data in payload(nonce):
            expected.update(data)
        received = hashlib.sha256()
        started = time.monotonic()
        with socket.create_connection(('192.0.2.1', PORT), timeout=30) as conn:
            conn.sendall(nonce)
            for _ in range(BLOCKS):
                received.update(read_exact(conn, BLOCK_SIZE))
            mss, tap, peak_window = STATS.unpack(read_exact(conn, STATS.size))
            if received.digest() != expected.digest():
                raise RuntimeError('Wrong payload over forwarded port')
            if not (0 < mss <= mtu - 40 and tap > mtu):
                raise RuntimeError(f'Unexpected TCP segment or MTU: {mss}, {tap}, {mtu}')
            if not 0 < peak_window <= lowat:
                raise RuntimeError(f'Unexpected forwarded window {peak_window} for TCP_NOTSENT_LOWAT {lowat}')
            conn.sendall(b'K')
            results.append(dict(bytes=BLOCK_SIZE * BLOCKS, mss=mss, tap_mtu=tap, lan_mtu=mtu,
                                seconds=round(time.monotonic() - started, 3)))
    print(json.dumps(results))


if __name__ == '__main__':
    {'serve': serve, 'client': client}[sys.argv[1]]()
