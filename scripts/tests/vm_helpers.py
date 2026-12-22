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


GUEST_CHECKS = ('pasta-forward-guest.py', 'test-native-kernel-guest.sh', 'systemd-guest-smoke.sh',
                'boot-readiness-guest.py', 'libvirt-guest-smoke.sh',
                'test-libvirt-secondary-drivers.py',
                'virt-manager-smoke.sh', 'virtio-spice-smoke.py', 'desktop-kernel-smoke.py')


def step(label):
    """Only static step names go to the agent. Never write commands or guest text."""
    if output := os.environ.get('OPENWRT_VM_STEPS'):
        with open(output, 'a') as stream:
            stream.write(label + '\n')


def serial_control(console, request, connect):
    """Handle reboot and key requests, leaving shell commands to the VM driver."""
    reboot = request.get('reboot')
    if reboot or 'reboot_keys' in request:
        console.sendline('sync; systemctl reboot')
        console.expect(r'Rebooting|Restarting system|GNU GRUB', timeout=120)
        if not reboot:
            console.expect('highlighted entry will be executed automatically', timeout=60)
            console.send(request['reboot_keys'])
        connect()
        return {'ready': True}
    if 'keys' in request:
        console.send(request['keys'])
        return {'keys_sent': True}
    return None


def serial_command(console, command, timeout):
    """Read one command's output and full exit status without waiting for a new shell prompt."""
    # A prompt can be lost among boot messages. Never retry the command itself,
    # since it may already have changed the guest's package database.
    tag = os.urandom(8).hex()
    console.sendline(f"printf '\\nBEGIN_{tag}\\n'; {command}; printf '\\nEND_{tag}:%s\\n' \"$?\"")
    console.expect(rf'\nBEGIN_{tag}\r*\n(.*?)\r*\nEND_{tag}:(\d+)\r*\n', timeout=timeout)
    return console.match[1], int(console.match[2])


def track_link(label, server, peer, interface='eth0'):
    """Sample both ends around the protocol assertions, using only guest serial consoles."""
    def sample(guest, nic):
        result = guest.run(
            f'cd /sys/class/net/{nic}/statistics && cat /proc/sys/kernel/random/boot_id rx_bytes tx_bytes'
        )
        boot, rx, tx = result.split()
        return boot, int(rx), int(tx)

    ends = [(server, interface), (peer, 'eth0')]
    start = [sample(*end) for end in ends]
    if start[0][0] == start[1][0]:
        raise RuntimeError(f'{label} requires independent VM boots')

    def finish():
        pair = []
        for end, (boot, rx, tx) in zip(ends, start):
            after, received, sent = sample(*end)
            if boot != after or received <= rx or sent <= tx:
                raise RuntimeError(f'{label} failed to exchange traffic between the same two VMs')
            pair.append(dict(boot_id=boot, rx=received - rx, tx=sent - tx))
        if output := os.environ.get('OPENWRT_VM_LINKS'):
            with open(output, 'a') as stream:
                stream.write(json.dumps([label, pair]) + '\n')
        return pair

    return finish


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


def start_wan_http(guest, address, token):
    guest.run('mkdir -p /tmp/ac-www && printf %s ' + shlex.quote(token) + ' > /tmp/ac-www/' + token)
    guest.run(f'python3 -m http.server 8080 --bind {address} --directory /tmp/ac-www '
              '>/tmp/ac-http.log 2>&1 < /dev/null &')


def start_pppoe_ac(guest, username, password, token, executable='pppoe-server'):
    guest.run(f"""mkdir -p /etc/ppp
cat > /etc/ppp/pppoe-server-options <<'OPTS'
require-pap
lcp-echo-interval 3
lcp-echo-failure 3
ms-dns 198.51.100.1
noipdefault
default-asyncmap
mtu 1492
mru 1492
OPTS
cat > /etc/ppp/pap-secrets <<'PAP'
"{username}" * "{password}" *
PAP
chmod 600 /etc/ppp/pap-secrets
ip addr replace 198.51.100.1/32 dev lo""")
    start_wan_http(guest, '198.51.100.1', token)
    guest.run(f'{executable} -k -I eth0 -L 198.51.100.1 -R 198.51.100.10 -N 10 -C router-test-ac -S isp-test')
    guest.run('pgrep -x pppoe-server')


def start_http_server(docroot, port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(docroot))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def extract_base(image: Path, base: Path):
    shared = os.environ.get('OPENWRT_VM_SHARED_IMAGE')
    if shared and image.resolve() == Path(shared):
        base.symlink_to('/tmp/owrt-base.raw')
        return
    decompress_base(image, base)


def decompress_base(image: Path, base: Path):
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


def alternate_kernel(running, packages, preferred=None):
    """Prefer the active release, then the newest other generation of this family."""
    family = running.rsplit('-', 1)[-1]
    choices = []
    for package in packages.splitlines():
        match = re.fullmatch(r'linux-image-(\d+\.\d+\.\d+-\d+-(amd64|openwrt))', package.strip())
        if match and match[2] == family and match[1] != running:
            choices.append(match[1])
    if preferred and preferred != running and preferred.endswith('-' + family):
        if preferred not in choices:
            raise ValueError('Active kernel generation missing from the signed upgrade fixture')
        return preferred
    if choices:
        return max(choices, key=lambda release: int(release.split('-')[1]))
    raise ValueError(f'Upgrade fixture needs a second kernel generation for {running}')
