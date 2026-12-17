"""Host-only helpers shared by disposable VM drivers."""
import functools
import gzip
import http.server
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import threading
import time


GUEST_CHECKS = ('systemd-guest-smoke.sh', 'boot-readiness-guest.py', 'libvirt-guest-smoke.sh',
                'test-libvirt-secondary-drivers.py',
                'virt-manager-smoke.sh', 'virtio-spice-smoke.py', 'desktop-kernel-smoke.py')


def step(label):
    """Only static step names go to the agent. Never write commands or guest text."""
    if output := os.environ.get('OPENWRT_VM_STEPS'):
        with open(output, 'a') as stream:
            stream.write(label + '\n')


def send_keys(qmp, characters):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(str(qmp))
        with connection.makefile('rwb') as stream:
            json.loads(stream.readline())
            commands = [{'execute': 'qmp_capabilities'}]
            commands.extend({
                'execute': 'send-key',
                'arguments': {
                    'keys': [{'type': 'qcode', 'data': code}
                             for code in (key if isinstance(key, tuple) else (key,))],
                    'hold-time': 50,
                },
            } for key in characters)
            for command in commands:
                stream.write(json.dumps(command).encode() + b'\n')
                stream.flush()
                while True:
                    reply = json.loads(stream.readline())
                    if 'error' in reply:
                        raise RuntimeError(reply['error'])
                    if 'return' in reply:
                        break
                time.sleep(0.08)


def repository_disk(repo, disk):
    size = sum(p.stat().st_size for p in repo.rglob('*') if p.is_file())
    with disk.open('xb') as stream:
        stream.truncate(max(2 << 30, size + max(256 << 20, size // 5)))
    subprocess.run(['mkfs.ext4', '-q', '-L', 'apkfeeds', '-d', str(repo), str(disk)], check=True)


def ovmf_files():
    for directory in (Path('/usr/share/OVMF'), Path('/usr/share/edk2/ovmf')):
        for suffix in ('_4M', ''):
            code, variables = (directory / f'OVMF_{name}{suffix}.fd' for name in ('CODE', 'VARS'))
            if code.is_file() and variables.is_file():
                return code, variables
    raise FileNotFoundError('OVMF CODE and VARS raw firmware files are required')


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def start_http_server(docroot, port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(docroot))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def extract_base(image: Path, base: Path):
    opener = gzip.open if image.suffix == '.gz' else open
    with opener(image, 'rb') as source, base.open('wb') as target:
        zero = bytes(1024 * 1024)
        while chunk := source.read(1024 * 1024):
            if chunk == zero[:len(chunk)]:
                target.seek(len(chunk), 1)
            else:
                target.write(chunk)
        target.truncate()
    base.chmod(0o400)


def gql(router, query, variables=None, token=None):
    body = json.dumps({'query': query, 'variables': variables or {}})
    headers = '-H "Content-Type: application/json"'
    if token:
        headers += ' -H ' + shlex.quote('Authorization: Bearer ' + token)
    output = router.run('curl --noproxy "*" -fsS --max-time 30 ' + headers + ' --data ' +
                        shlex.quote(body) + ' http://127.0.0.1:2023/graphql', timeout=60)
    value = json.loads(output)
    if value.get('errors'):
        raise RuntimeError('GraphQL error: ' + output)
    return value['data']


def alternate_kernel(running, packages):
    """Choose a second release from the same kernel family as the running VM."""
    family = running.rsplit('-', 1)[-1]
    for package in packages.splitlines():
        match = re.fullmatch(r'linux-image-(\d+\.\d+\.\d+-\d+-(amd64|openwrt))', package.strip())
        if match and match[2] == family and match[1] != running:
            return match[1]
    raise ValueError(f'Upgrade fixture needs a second kernel generation for {running}')
