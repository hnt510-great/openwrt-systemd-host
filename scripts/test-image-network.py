#!/usr/bin/env python3
"""Boot an exact image and a LAN client on private QEMU networks; emit a receipt."""
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time

TESTS = Path(__file__).resolve().parent / 'tests'
sys.path.insert(0, str(TESTS))
from vm_helpers import GUEST_CHECKS, extract_base, free_port, ovmf_files, step, track_link

REQUIRED = {'native-init', 'router-services', 'wan-dhcp', 'lan-dhcp', 'dns',
            'routing-nat', 'luci-http', 'luci-auth', 'ubus-board'}


def command_output(data, token):
    """Decode only framed stdout/stderr, rejecting lost/interleaved bytes."""
    label = token.encode()
    chunks = re.findall(rb'^DATA_' + label + rb':([A-Za-z0-9+/=]*)$', data, re.M)
    digest = re.search(rb'^HASH_' + label + rb':([a-f0-9]{64})$', data, re.M)
    try:
        output = base64.b64decode(b''.join(chunks), validate=True)
    except ValueError as exc:
        raise RuntimeError('Guest command output was corrupted on the console') from exc
    if not digest or hashlib.sha256(output).hexdigest().encode() != digest[1]:
        raise RuntimeError('Guest command output was corrupted on the console')
    return output.decode(errors='replace').replace('\r', '')


def sha256(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


class UbusUnavailable(RuntimeError):
    """The root console is available but the management API failed its check."""


class Guest:
    def __init__(self, name, work, runtime, base, netargs, memory, *, rebootable=False):
        self.name, self.work = name, work
        self.socket = None
        self.process = None
        disk, variables = work / (name + '.qcow2'), work / (name + '.vars.fd')
        if not disk.exists():
            subprocess.run(['/usr/bin/qemu-img', 'create', '-q', '-f', 'qcow2', '-F', 'raw',
                            '-b', str(base), str(disk)], check=True)
        code, template = ovmf_files()
        if not variables.exists():
            shutil.copyfile(template, variables)
        serial = runtime / (name + '.serial')
        self.output = (work / (name + '.qemu.log')).open('ab')
        args = ['/usr/bin/qemu-system-x86_64', '-name', 'openwrt-scheduled-' + name,
            '-machine', 'q35,accel=kvm', '-cpu', 'host', '-m', str(memory), '-smp', '2',
            '-drive', 'if=pflash,format=raw,readonly=on,file=' + str(code),
            '-drive', 'if=pflash,format=raw,file=' + str(variables),
            '-drive', 'if=virtio,format=qcow2,file=' + str(disk),
            '-display', 'none', '-vga', 'std', '-monitor', 'none',
            '-chardev', f'socket,id=serial,path={serial},server=on,wait=off,logfile={work / (name + ".serial.log")},logappend=on',
            '-serial', 'chardev:serial', *netargs]
        if rebootable:
            self.qmp = runtime / (name + '.qmp')
            # Some OVMF builds stall on warm reset without a debug port.
            args += ['-debugcon', f'file:{work / (name + ".firmware.log")}',
                     '-global', 'isa-debugcon.iobase=0x402',
                     '-qmp', f'unix:{self.qmp},server=on,wait=off']
        try:
            self.process = subprocess.Popen(args, stdout=self.output, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 240
            while not serial.exists():
                self.alive()
                if time.monotonic() > deadline:
                    raise TimeoutError('Serial socket did not appear')
                time.sleep(.2)
            self.socket = socket.socket(socket.AF_UNIX)
            self.socket.connect(str(serial))
            self.socket.settimeout(1)
            self._wait_prompt(deadline)
        except BaseException:
            self.close()
            raise

    def _wait_prompt(self, deadline, wait_ubus=True, *, reboot=False):
        data = b''
        activated = False
        while time.monotonic() < deadline:
            self.alive()
            try:
                data += self.socket.recv(65536)
            except socket.timeout:
                continue
            if reboot:
                # The previous shell can print a final prompt after systemctl
                # returns. Wait for the new kernel before accepting any prompt.
                marker = re.search(rb'Linux version |Kernel command line:', data)
                if not marker:
                    continue
                data = data[marker.end():]
                reboot = False
            if b'systemd handoff failed; reboot and select OpenWrt failsafe' in data:
                step('systemd handoff failed before guest console')
                raise RuntimeError(f'{self.name}: systemd handoff failed')
            if b'Please press Enter' in data and not activated:
                self.socket.sendall(b'\n')
                activated = True
            if re.search(rb'root@[^\r\n]*[#%] ', data) or re.search(rb'\r?\n/# ', data):
                break
        else:
            raise TimeoutError(f'{self.name}: console did not reach prompt: '
                               + data[-2000:].decode(errors='replace'))
        self.prepare_console()
        self.run('test "$(id -u)" = 0', timeout=30)
        if wait_ubus:
            try:
                self.run('for n in $(seq 1 60); do ubus call system board >/dev/null 2>&1 && exit 0; '
                         'sleep 2; done; exit 1', timeout=150)
            except RuntimeError as exc:
                raise UbusUnavailable(f'{self.name}: ubus system board unavailable') from exc

    def reconnect_after_reboot(self, wait_ubus=True, timeout=240):
        deadline = time.monotonic() + timeout
        self._wait_prompt(deadline=deadline, wait_ubus=wait_ubus, reboot=True)

    def qmp_reset(self):
        with socket.socket(socket.AF_UNIX) as ctrl:
            ctrl.settimeout(10)
            ctrl.connect(str(self.qmp))
            with ctrl.makefile('rwb', buffering=0) as stream:
                json.loads(stream.readline())
                for cmd in ('qmp_capabilities', 'system_reset'):
                    stream.write(json.dumps({'execute': cmd}).encode() + b'\n')
                    while True:
                        reply = json.loads(stream.readline())
                        if 'error' in reply:
                            raise RuntimeError(str(reply['error']))
                        if 'return' in reply:
                            break

    def alive(self):
        if self.process and self.process.poll() is not None:
            raise RuntimeError(self.name + ' exited: ' + (self.work / (self.name + '.qemu.log')).read_text())

    def send_wire(self, text):
        raw = text.encode()
        for offset in range(0, len(raw), 64):
            self.socket.sendall(raw[offset:offset + 64])
            time.sleep(0.01)

    def prepare_console(self):
        # Keep printk in the kernel ring buffer. An interactive line editor or a
        # kernel message in the middle of a serial frame can corrupt its payload.
        # The login shell can consume a second input line while switching
        # shells. Have the replacement sh acknowledge the handoff itself.
        # Split the marker so echoed input cannot satisfy the handshake.
        nonce = secrets.token_hex(12)
        marker = 'READY_' + nonce
        self.send_wire("stty -echo && dmesg -n 1 && exec /bin/sh -c "
                       f"'printf \"\\nREADY_%s\\n\" \"$1\"; exec /bin/sh +i' sh {nonce}\n")
        deadline, data = time.monotonic() + 30, b''
        while time.monotonic() < deadline:
            self.alive()
            try:
                data += self.socket.recv(65536).replace(b'\r', b'')
            except socket.timeout:
                continue
            if f'\n{marker}\n'.encode() in data:
                return
        raise TimeoutError('Failed to prepare the guest console')

    def run(self, command, timeout=60, check=True):
        caller = sys._getframe(1)
        step(f'{self.name} {Path(caller.f_code.co_filename).name}:{caller.f_lineno} {caller.f_code.co_name}')
        token = secrets.token_hex(12)
        begin, end = 'BEGIN_' + token, 'END_' + token
        cmd_b64 = base64.b64encode(command.encode()).decode()
        lines = [
            f"printf '\\n{begin}\\n'",
            "umask 077",
            f": > /tmp/sc-{token}.b64",
        ]
        for i in range(0, len(cmd_b64), 120):
            lines.append(f"printf %s {shlex.quote(cmd_b64[i:i + 120])} >> /tmp/sc-{token}.b64")
        digest = hashlib.sha256(command.encode()).hexdigest()
        lines.extend([
            f"python3 -c \"import base64,hashlib,pathlib; p=pathlib.Path('/tmp/sc-{token}'); "
            f"d=base64.b64decode(p.with_suffix('.b64').read_bytes(),validate=True); "
            f"hashlib.sha256(d).hexdigest()=='{digest}' or exit(1); p.with_suffix('.sh').write_bytes(d)\" "
            f"&& /bin/sh -e /tmp/sc-{token}.sh > /tmp/sc-{token}.out 2>&1; rc=$?",
        ])
        # Re-read only the saved output if the serial stream is interrupted.
        # Replaying a package install, reboot or UCI transaction is unsafe.
        response = (
            f"python3 -c \"import base64,hashlib,pathlib;d=pathlib.Path('/tmp/sc-{token}.out').read_bytes();"
            f"b=base64.b64encode(d).decode();print();[print('DATA_{token}:'+b[i:i+76]) for i in range(0,len(b),76)];"
            f"print('HASH_{token}:'+hashlib.sha256(d).hexdigest())\"\n"
            f"printf '\\n{end}:%s\\n' \"$rc\"\n"
        )
        self.send_wire('\n'.join(lines) + '\n' + response)
        retries = 2
        data = b''
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.alive()
            try:
                data += self.socket.recv(65536).replace(b'\r', b'')
            except socket.timeout:
                continue
            match = re.search(rb'\r?\n' + end.encode() + rb':(\d+)\r?\n', data)
            if match:
                try:
                    output = command_output(data[:match.start()], token)
                except RuntimeError:
                    if not retries:
                        raise
                    step('re-read saved serial output')
                    retries -= 1
                    data = b''
                    self.send_wire(response)
                    continue
                self.send_wire(f"rm -f /tmp/sc-{token}.b64 /tmp/sc-{token}.sh /tmp/sc-{token}.out\n")
                with (self.work / (self.name + '.commands.log')).open('a') as log:
                    log.write(command + '\n' + output + '\nstatus=' + match[1].decode() + '\n')
                if not check:
                    return int(match[1]), output.strip()
                if int(match[1]):
                    step('guest exit ' + match[1].decode())
                    raise RuntimeError(self.name + ' command failed: ' + command + '\n' + output)
                return output.strip()
        raise TimeoutError(self.name + ' command timed out: ' + command + '\n' + data[-2000:].decode(errors='replace'))

    def upload_file(self, src_path, dest_path):
        b64 = base64.b64encode(Path(src_path).read_bytes()).decode()
        tmp = dest_path + '.b64'
        self.run(f'rm -f {shlex.quote(tmp)} {shlex.quote(dest_path)}')
        for i in range(0, len(b64), 2400):
            chunk = b64[i:i + 2400]
            self.run(f'printf %s {shlex.quote(chunk)} >> {shlex.quote(tmp)}')
        self.run(
            f"python3 -c \"import base64,pathlib;pathlib.Path({dest_path!r}).write_bytes(base64.b64decode(pathlib.Path({tmp!r}).read_text()))\" && rm -f {shlex.quote(tmp)}"
        )
        assert self.run(f'sha256sum {shlex.quote(dest_path)}').split()[0] == sha256(Path(src_path))

    def close(self, *, discard=False):
        # Only discard guests whose disk is never read again. Install and
        # rollback transitions still need the normal sync and poweroff path.
        if self.process and self.process.poll() is None:
            if discard:
                self.process.terminate()
            elif self.socket:
                try:
                    self.socket.sendall(b'sync; systemctl poweroff\n')
                    self.process.wait(timeout=20)
                except (OSError, subprocess.TimeoutExpired):
                    self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.socket:
            self.socket.close()
        self.output.close()


def network_config(client=False):
    # Guest-only files: source overlays and the physical router remain untouched.
    network = """config interface 'loopback'
 option device 'lo'
 option proto 'static'
 option ipaddr '127.0.0.1'
 option netmask '255.0.0.0'
"""
    network += ("""config interface 'probe'
 option device 'eth0'
 option proto 'dhcp'
""" if client else """config device
 option name 'br-lan'
 option type 'bridge'
 list ports 'eth0'
config interface 'lan'
 option device 'br-lan'
 option proto 'static'
 option ipaddr '192.0.2.1'
 option netmask '255.255.255.0'
config interface 'wan'
 option device 'eth1'
 option proto 'dhcp'
""")
    encoded = __import__('base64').b64encode(network.encode()).decode()
    return ('python3 -c "import base64,pathlib,sys;pathlib.Path(\'/etc/config/network\').write_bytes(base64.b64decode(sys.argv[1]))" '
            + shlex.quote(encoded) + '; /etc/init.d/network restart')


def disable_external_integrations(guest):
    guest.run("uci -q set passwall.@global[0].enabled=0 || :; "
              "uci -q set passwall.@global[0].enabled_acl=0 || :; "
              "uci -q set passwall.@global[0].acl_enable=0 || :; "
              "uci -q set passwall_server.@global[0].enabled=0 || :; "
              "uci -q set passwall_server.@global[0].enable=0 || :; "
              "uci -q commit passwall || :; uci -q commit passwall_server || :; "
              "for s in passwall passwall_server ddns-go acme sqm; do "
              "[ ! -x /etc/init.d/$s ] || { /etc/init.d/$s disable; /etc/init.d/$s stop; }; done; true")
    # Cancel only delayed proxy boot workers in these disposable guests.
    # A sleeping boot_func can otherwise restart proxies during DNS provisioning.
    guest.run("for pid in $(busybox pgrep -f '[S]99passwall.*boot' || :); do kill \"$pid\" || :; done; "
              "for n in $(seq 1 180); do busybox pgrep -f '[S]99passwall.*boot' > /dev/null || exit 0; "
              "sleep 1; done; exit 1", timeout=200)
    guest.run("for s in passwall passwall_server; do "
              "[ ! -x /etc/init.d/$s ] || /etc/init.d/$s stop; done; true")
    # Personal WAN integrations can time out rcS on this restricted test network.
    # Once disabled, complete normal UCI/procd startup and require every unit.
    guest.run("if ! systemctl is-active --quiet openwrt-services; then "
              "systemctl reset-failed openwrt-services; systemctl restart openwrt-services; fi; "
              "systemctl is-active --quiet openwrt-procd; systemctl is-active --quiet openwrt-services", timeout=240)
    guest.run("for unit in openwrt-kernel-boot.service libvirtd.service; do "
              "systemctl cat $unit >/dev/null 2>&1 && systemctl start --no-block $unit; done; true")


def recovery_lan(label, server, work, base, port):
    """Verify remote access after recovery without reconfiguring the system under test."""
    step('LAN after ' + label)
    with tempfile.TemporaryDirectory(prefix='owrt-recovery-') as directory:
        client = Guest('recovery-client', work, Path(directory), base, [
            '-netdev', f'socket,id=lan,connect=127.0.0.1:{port}',
            '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:e3:02:01'], 1536)
        try:
            disable_external_integrations(client)
            client.run('for s in dnsmasq odhcpd firewall; do /etc/init.d/$s stop; done')
            finish = track_link(label, server, client)
            client.run(network_config(client=True))
            gateway = client.run("for i in $(seq 1 60); do "
                                 "gw=$(ip -4 route show default dev eth0 | awk '/via/ { print $3; exit }'); "
                                 'if [ -n "$gw" ]; then echo "$gw"; exit 0; fi; sleep 1; done; exit 1', timeout=80)
            address = ipaddress.IPv4Address(gateway)
            client.run(f"""python3 - <<'PY'
import socket
with socket.create_connection(('{address}', 22), timeout=5) as ssh:
    assert ssh.makefile('rb').readline(256).startswith(b'SSH-2.0-')
PY
code=$(curl --noproxy "*" -ksSL --max-time 15 -o /tmp/recovery.html -w "%{{http_code}}" https://{address}/cgi-bin/luci/)
case "$code" in 200|403) grep -qi luci /tmp/recovery.html;; *) exit 1;; esac""")
            finish()
        finally:
            client.close(discard=True)


def boot_wan(guests, work, runtime, base, token, mode='smoke'):
    """Give the router a real WAN peer with DHCP, private DNS and controlled services."""
    step('boot isolated WAN peer')
    port = free_port()
    wan = Guest('wan', work, runtime, base, [
        '-netdev', f'socket,id=peer,listen=127.0.0.1:{port}',
        '-device', 'virtio-net-pci,netdev=peer,mac=52:54:00:ed:03:01'], 1536)
    guests.append(wan)
    disable_external_integrations(wan)
    wan.run('for s in dnsmasq odhcpd firewall network; do /etc/init.d/$s stop; done; '
            'ip link set eth0 nomaster; ip link set eth0 up; ip -4 addr flush dev eth0; '
            'ip addr add 10.203.0.2/24 dev eth0; '
            'for n in 100 101 102 103; do ip addr add 10.203.0.$n/32 dev eth0; done')
    script = (TESTS / 'wan-guest.py').read_text()
    wan.run("cat > /tmp/wan.py <<'PYWAN'\n" + script + "\nPYWAN\n"
            "dnsmasq --conf-file=/dev/null --no-resolv --no-hosts --interface=eth0 --bind-interfaces "
            "--dhcp-range=10.203.0.15,10.203.0.15,255.255.255.0,1h --dhcp-authoritative "
            "--dhcp-option=3,10.203.0.2 --dhcp-option=6,10.203.0.2 "
            "--dhcp-leasefile=/tmp/wan.leases --pid-file=/tmp/wan.pid; "
            + shlex.join(['python3', '/tmp/wan.py', mode, token]) + " </dev/null >/tmp/wan.log 2>&1 &\n"
            "for n in $(seq 1 15); do test -e /tmp/wan-ready && exit 0; sleep 1; done; cat /tmp/wan.log; exit 1")
    return wan, f'socket,id=wan,connect=127.0.0.1:{port}'


def pasta_forward(router, client, probe):
    # Set this in the disposable router VM, outside pasta's network namespace.
    # A large SO_SNDBUF alone does not guarantee a whole batch can be written.
    setting = '/proc/sys/net/ipv4/tcp_notsent_lowat'
    original = int(router.run('cat ' + setting))
    lowat = 32768
    try:
        router.run(f'echo {lowat} > {setting}')
        return pasta_transfers(router, client, probe, lowat)
    finally:
        router.run(f'echo {original} > {setting}')


def pasta_transfers(router, client, probe, lowat):
    router.run("useradd -U -m pastatest; podman-rootless-setup pastatest; "
               "cat > /tmp/pasta-probe.py <<'PYPROBE'\n" + probe + "\nPYPROBE\n"
               "chmod 644 /tmp/pasta-probe.py\n"
               "su -s /bin/sh pastatest -c 'cd /tmp && exec pasta -f --config-net -4 "
               "-i br-lan -g 192.0.2.254 -t 24113 -u none -T none -U none -- "
               "/usr/bin/python3 /tmp/pasta-probe.py serve' </dev/null >/tmp/pasta.log 2>&1 &\n"
               "for n in $(seq 1 30); do test -e /tmp/pasta-ready && exit 0; sleep 1; done; "
               "cat /tmp/pasta.log; exit 1", timeout=90)
    finish = track_link('pasta', router, client)
    transfers = json.loads(client.run(f"python3 - client {lowat} <<'PYPROBE'\n" + probe + "\nPYPROBE", timeout=150))
    router.run("for n in $(seq 1 10); do test -e /tmp/pasta-done && exit 0; sleep 1; done; exit 1")
    finish()
    return transfers


def service_connectivity(router, client, probes):
    """Check management once after the local probes on the same pair."""
    finish = track_link('services', router, client)
    client.run("""python3 - <<'PY'
import socket
with socket.create_connection(('192.0.2.1', 22), timeout=5) as ssh:
    assert ssh.makefile('rb').readline(256).startswith(b'SSH-2.0-')
PY""")
    if 'libvirt-guest-smoke.sh' in probes:
        # Socket activation of libvirt or a management client must not open
        # either management listener to the LAN. Check from outside the router.
        client.run("""python3 - <<'PY'
import socket
for port in (16509, 16514):
    try:
        with socket.create_connection(('192.0.2.1', port), timeout=5):
            raise RuntimeError('libvirt management listener accessible from LAN')
    except (ConnectionRefusedError, TimeoutError):
        pass
PY""")
    finish()


def test_image(image, work, kernel_manifest=None, guest_checks=()):
    kernel_probe = 'test-native-kernel-guest.sh'
    if kernel_manifest and kernel_probe not in guest_checks:
        guest_checks = (*guest_checks, kernel_probe)
    if kernel_probe in guest_checks and not kernel_manifest:
        raise ValueError('The kernel probe requires --kernel-manifest')
    work.mkdir(parents=True, exist_ok=False)
    work.chmod(0o700)
    image = image.resolve()
    digest = sha256(image)
    receipt = {'schema': 1, 'image': str(image), 'image_sha256': digest,
               'checks': {}, 'status': 'running', 'started_at': time.time()}
    result = work / 'validation.json'
    result.write_text(json.dumps(receipt, indent=2))
    token = secrets.token_hex(24)

    base = work / 'base.img'
    guests = []
    try:
        extract_base(image, base)
        with tempfile.TemporaryDirectory(prefix='owrt-smoke-') as temporary:
            runtime = Path(temporary)
            peer, wan = boot_wan(guests, work, runtime, base, token)
            lan_port = free_port()
            router_net = [
                 '-netdev', f'socket,id=lan,listen=127.0.0.1:{lan_port}',
                 '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:ed:01:01',
                 '-netdev', wan, '-device', 'virtio-net-pci,netdev=wan,mac=52:54:00:ed:01:02']
            step('boot router')
            router = Guest('router', work, runtime, base, router_net, 2048)
            guests.append(router)
            receipt['checks']['native-init'] = router.run('test "$(cat /proc/1/comm)" = systemd; cat /proc/1/comm') == 'systemd'
            # Disable external integrations only inside these disposable VMs.
            step('systemd and router services')
            disable_external_integrations(router)
            receipt['checks']['router-services'] = True
            finish_wan = track_link('wan', router, peer, 'eth1')
            step('WAN DHCP')
            router.run(network_config())
            router.run("for n in $(seq 1 40); do ubus call network.interface.wan status | grep -q '\"up\": true' && ip -4 addr show dev br-lan | grep -q '192.0.2.1/24' && exit 0; sleep 2; done; exit 1", timeout=100)
            router.run("uci set dhcp.lan.interface=lan; uci set dhcp.lan.ignore=0; uci set dhcp.lan.start=100; uci set dhcp.lan.limit=20; uci add_list dhcp.@dnsmasq[0].address='/scheduler.test/10.203.0.100'; uci commit dhcp; /etc/init.d/dnsmasq restart; /etc/init.d/firewall restart")
            router.run("for n in $(seq 1 30); do nslookup -type=A scheduler.test 127.0.0.1 > /tmp/scheduler-dns-ready.log 2>&1 && exit 0; sleep 1; done; cat /tmp/scheduler-dns-ready.log; exit 1", timeout=90)
            receipt['checks']['wan-dhcp'] = True
            # Verify the private WAN endpoint before requesting a LAN lease.
            assert router.run('curl --noproxy "*" -fsS --max-time 15 http://10.203.0.100:8080/' + token) == token
            # Boot the peer only after dnsmasq has checked for competing DHCP servers.
            step('boot LAN client')
            client = Guest('client', work, runtime, base,
                ['-netdev', f'socket,id=lan,connect=127.0.0.1:{lan_port}',
                 '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:ed:02:01'], 1536)
            guests.append(client)
            disable_external_integrations(client)
            client.run('for s in passwall passwall_server dnsmasq odhcpd firewall; do [ ! -x /etc/init.d/$s ] || /etc/init.d/$s stop; done; true')
            finish_lan = track_link('lan', router, client)
            step('LAN DHCP')
            client.run(network_config(client=True))
            lease = client.run("for n in $(seq 1 40); do ip -4 addr show dev eth0 | grep -q '192.0.2.1[0-9][0-9]/24' && ip -4 route | grep -q 'default via 192.0.2.1' && { ip -4 addr show dev eth0; ip -4 route; exit 0; }; sleep 2; done; exit 1", timeout=100)
            receipt['checks']['lan-dhcp'] = '192.0.2.' in lease
            # The client image normally points resolv.conf at its own dnsmasq,
            # which was stopped to turn this second router image into a client.
            # Use the DNS server actually advertised by the router's DHCP lease.
            step('DNS')
            client_status = json.loads(client.run('ubus call network.interface.probe status'))
            assert client_status['dns-server'] == ['192.0.2.1']
            client.run("printf 'nameserver 192.0.2.1\\n' > /tmp/scheduler-resolv.conf; "
                       "ln -sf /tmp/scheduler-resolv.conf /etc/resolv.conf")
            dns = client.run('nslookup -type=A scheduler.test 192.0.2.1')
            assert '10.203.0.100' in dns
            receipt['checks']['dns'] = True
            step('NAT and forwarding')
            router.run("tcpdump -nli any 'tcp port 8080' > /tmp/scheduler-flow.log 2>&1 < /dev/null & "
                       "echo $! > /tmp/scheduler-flow.pid")
            assert client.run('curl -4 --noproxy "*" -fsS --max-time 20 http://scheduler.test:8080/' + token) == token
            router.run("nft list chain inet fw4 srcnat_wan | grep -q masquerade; test \"$(cat /proc/sys/net/ipv4/ip_forward)\" = 1")
            receipt['checks']['routing-nat'] = True
            step('LuCI login and ubus')
            password = secrets.token_urlsafe(24)
            router.run('printf %s ' + shlex.quote('root:' + password + '\n') + ' | chpasswd')

            def rpc(session, obj, method, arguments):
                body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'call',
                                   'params': [session, obj, method, arguments]})
                output = client.run('curl --noproxy "*" -fsS --max-time 20 -H "Content-Type: application/json" --data ' +
                                    shlex.quote(body) + ' http://192.0.2.1/ubus')
                value = json.loads(output)
                if 'error' in value or value['result'][0] != 0:
                    raise RuntimeError('LuCI RPC failed: ' + output)
                return value['result'][1]

            session = rpc('0' * 32, 'session', 'login', {'username': 'root', 'password': password})['ubus_rpc_session']
            assert re.fullmatch('[0-9a-f]{32}', session)
            rpc(session, 'uci', 'get', {'config': 'system'})
            receipt['checks']['luci-auth'] = True
            # LuCI deliberately returns 403 for its unauthenticated login form.
            # Exercise the actual web login and follow its authenticated redirect.
            html = client.run('curl --noproxy "*" -fsSL --max-time 20 '
                '-c /tmp/scheduler-luci.cookies --data-urlencode luci_username=root '
                '--data-urlencode ' + shlex.quote('luci_password=' + password) +
                ' http://192.0.2.1/cgi-bin/luci/')
            assert 'luci' in html.lower()
            receipt['checks']['luci-http'] = True
            board = rpc(session, 'system', 'board', {})
            assert board['release']['target'] == 'x86/64'
            receipt['checks']['ubus-board'] = True
            receipt['guest_kernel'] = board['kernel']
            receipt['guest_release'] = board['release']
            assert set(receipt['checks']) == REQUIRED and all(receipt['checks'].values())
            finish_lan()
            finish_wan()
            receipt['guest_checks'] = {}
            for name in guest_checks:
                if name not in GUEST_CHECKS:
                    raise ValueError('Unknown guest check')
                probe = (TESTS / name).read_text()
                step(name)
                print('Guest check:', name, flush=True)
                started = time.monotonic()
                try:
                    if name == 'pasta-forward-guest.py':
                        receipt['pasta_transfers'] = pasta_forward(router, client, probe)
                    elif name == kernel_probe:
                        release = json.loads(kernel_manifest.read_text())['kernel_release']
                        router.run('set -- ' + shlex.quote(release) + '\n' + probe, timeout=180)
                        receipt['kernel_module_probe'] = {'release': release, 'status': 'passed'}
                    elif name.endswith('.py'):
                        router.run("python3 - <<'PYPROBE'\n" + probe + "\nPYPROBE", timeout=240)
                    else:
                        router.run("PS4='PROBE_LINE:${LINENO:-0} '; set -x\n" + probe, timeout=240)
                except RuntimeError as exc:
                    # Only export line numbers, never the command, output or shell trace.
                    lines = re.findall(r'^(?:PROBE_LINE:|  File "<stdin>", line )(\d+)', str(exc), re.M)
                    line = int(lines[-1]) if lines else 0
                    if name.endswith('.sh') and line:
                        line -= 1
                    receipt['guest_checks'][name] = {'status': 'FAIL', 'line': line}
                    step(f'{name}:{line} failed')
                else:
                    receipt['guest_checks'][name] = {'status': 'PASS'}
                receipt['guest_checks'][name]['duration'] = time.monotonic() - started
            if set(guest_checks) - {'pasta-forward-guest.py'}:
                step('shared LAN management')
                service_connectivity(router, client, guest_checks)
            assert sha256(image) == digest, 'Image changed during validation'
            receipt['network_passed'] = True
            if any(check['status'] == 'FAIL' for check in receipt['guest_checks'].values()):
                raise RuntimeError('Guest check failed: ' + json.dumps(receipt['guest_checks']))
            receipt['status'] = 'passed'
    except BaseException as error:
        os.environ.pop('OPENWRT_VM_STEPS', None)
        receipt.update(status='failed', error=str(error))
        for guest in guests:
            try:
                guest.run("ubus call service list '{\"name\":\"dnsmasq\"}'; "
                          "ss -lntup; uci show dhcp; ip -4 route; "
                          "cat /proc/sys/net/ipv4/ip_forward; nft list table inet fw4; "
                          "cat /tmp/scheduler-flow.log 2>/dev/null || :; "
                          "logread -l 100 2>/dev/null || :; "
                          "journalctl -b -n 100 --no-pager", timeout=15)
            except Exception:
                pass
        raise
    finally:
        for guest in reversed(guests):
            guest.close(discard=True)
        receipt['completed_at'] = time.time()
        result.write_text(json.dumps(receipt, indent=2) + '\n')
        # Keep logs and the receipt; test disks are disposable, including on failure.
        for pattern in ('*.qcow2', '*.vars.fd', 'base.img'):
            for path in work.glob(pattern):
                path.unlink(missing_ok=True)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path)
    parser.add_argument('--work-dir', type=Path)
    parser.add_argument('--kernel-manifest', type=Path,
                        help='Check this kernel release and build, load and unload a module in the guest')
    parser.add_argument('--guest-check', choices=GUEST_CHECKS, action='append', default=[])
    args = parser.parse_args()
    if not args.image or not args.work_dir:
        parser.error('--image and --work-dir are required')
    else:
        print(json.dumps(test_image(args.image, args.work_dir.resolve(), args.kernel_manifest, args.guest_check), indent=2))
