#!/usr/bin/env python3
"""Validate systemd, failsafe, PPPoE, LAN NAT and redial on a UEFI image in KVM."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import secrets
import shlex
import sys
import tempfile
import time

from vm_helpers import extract_base, free_port, start_pppoe_ac, track_link

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native_build.compat import load_script

network = load_script('test-image-network')


UNWANTED_PACKAGES = (
    'openwrt-desktop', 'gnome-shell', 'flatpak', 'openwrt-flatpak',
    'xdg-desktop-portal', 'podman', 'openwrt-podman-rootless',
    'luci-app-podman', 'distrobox', 'samba4-server', 'luci-app-samba4',
    'wsdd2', 'avahi-dbus-daemon', 'libvirt-daemon', 'qemu-x86_64-softmmu',
    'virt-manager', 'luci-app-qemu', 'video-support', 'openwrt-installer',
)


def boot_guest(name, work, runtime, base, netargs, *, desktop=False):
    return network.Guest(name, work, runtime, base, netargs, 2304 if desktop else 1024, rebootable=True)


def write_guest_text(guest, path, content):
    b64 = base64.b64encode(content.encode()).decode()
    guest.run(
        f"python3 -c \"import base64,pathlib,sys;pathlib.Path({path!r}).write_bytes(base64.b64decode(sys.argv[1]))\" {shlex.quote(b64)}"
    )


def test_coldboot_and_failsafe(base, work, runtime, *, desktop=False):
    # Kernel adoption checks the LAN carrier. Keep a NIC but prevent external traffic.
    guest = boot_guest('coldboot', work, runtime, base, ['-nic', 'user,restrict=on'], desktop=desktop)
    try:
        assert guest.run('cat /proc/1/comm') == 'systemd'
        guest.run('findmnt /overlay && touch /etc/router-overlay-write-test && rm /etc/router-overlay-write-test')
        guest.run('systemctl is-active --quiet openwrt-ubusd openwrt-procd openwrt-services sshd')
        guest.run('grep -q "^sudo:" /etc/group && test -f /etc/ssh/ssh_host_ed25519_key && /usr/sbin/sshd -t')
        # Keep a large desktop package inventory within the serial console buffers.
        inventory = guest.run('apk info | gzip -1 | base64 -w0')
        installed = set(gzip.decompress(base64.b64decode(inventory, validate=True)).decode().splitlines())
        if guest.run('uname -r').endswith('-amd64'):
            assert 'kmod' in installed and 'kmodloader-compat' not in installed
            guest.run('test ! -e /usr/sbin/kmodloader && systemctl is-active --quiet systemd-modules-load')
            guest.run("! dmesg | grep -q 'kmodloader:'")
        if desktop:
            assert 'openwrt-desktop' in installed and installed.intersection({'gnome-shell', 'plasma-workspace'})
        else:
            unwanted = sorted(set(UNWANTED_PACKAGES) & installed)
            assert not unwanted, f'Unwanted packages installed: {unwanted}'
        guest.run('for n in $(seq 1 150); do test -s /etc/openwrt-kernel/state.json && exit 0; '
                  'sleep 1; done; exit 1', timeout=180)
        guest.run('kernelctl check')
        grub = guest.run('cat /boot/grub/grub.cfg')
        assert 'failsafe=true' in grub and 'openwrt.init=' not in grub

        # Test native failsafe recovery entry
        guest.run('kernelctl migrate')
        guest.run('grub-editenv /boot/grub/grubenv set next_entry=owrt-rescue-failsafe && sync')
        guest.send_wire('systemctl reboot\n')
        guest.reconnect_after_reboot(wait_ubus=False, timeout=240)
        cmdline = guest.run('cat /proc/cmdline')
        assert 'failsafe=true' in cmdline, cmdline
        assert guest.run('cat /proc/1/comm') == 'init'
        guest.run('mount_root && findmnt /overlay && echo router-failsafe-ok > /etc/failsafe-check && sync')
        guest.send_wire('reboot\n')
        try:
            guest.reconnect_after_reboot(wait_ubus=True, timeout=90)
            failsafe_reboot = 'plain_reboot'
        except TimeoutError:
            failsafe_reboot = 'qmp_reset'
            guest.qmp_reset()
            guest.reconnect_after_reboot(wait_ubus=True, timeout=240)
        assert guest.run('cat /proc/1/comm') == 'systemd'
        assert guest.run('cat /etc/failsafe-check') == 'router-failsafe-ok'
        return {
            'status': 'passed',
            'installed_package_count': len(installed),
            'kernel': guest.run('uname -r'),
            'failsafe_reboot': failsafe_reboot,
        }
    finally:
        guest.close()


def test_pppoe_and_lan_nat(base, work, runtime, ac_apks, *, desktop=False, smoke=False):
    wan_port = free_port()
    lan_port = free_port()
    token = secrets.token_hex(24)
    guests = []
    try:
        ac = boot_guest(
            'pppoe-ac', work, runtime, base,
            ['-netdev', f'socket,id=wan,listen=127.0.0.1:{wan_port}',
             '-device', 'virtio-net-pci,netdev=wan,mac=52:54:00:ac:01:01'],
            desktop=desktop,
        )
        guests.append(ac)
        if desktop:
            network.disable_external_integrations(ac)
        ac.run('for s in dnsmasq odhcpd firewall; do [ ! -x /etc/init.d/$s ] || /etc/init.d/$s stop; done; true')
        uploaded = []
        for idx, apk in enumerate(ac_apks):
            dest = f'/tmp/ac-pkg-{idx}.apk'
            ac.upload_file(apk, dest)
            uploaded.append(dest)
        trust = '' if desktop else '--allow-untrusted '
        ac.run('mkdir -p /tmp/apk-cache && apk add --cache-dir /tmp/apk-cache --no-network ' +
               trust + ' '.join(uploaded))
        write_guest_text(ac, '/etc/config/network', """config interface 'loopback'
 option device 'lo'
 option proto 'static'
 option ipaddr '127.0.0.1'
 option netmask '255.0.0.0'
config interface 'acnet'
 option device 'eth0'
 option proto 'none'
""")
        ac.run('/etc/init.d/network restart; sleep 2; ip link set eth0 up; modprobe pppoe || true')
        start_pppoe_ac(ac, 'vm-pppoe-user', 'vm-pppoe-secret', token)

        router = boot_guest(
            'pppoe-router', work, runtime, base,
            ['-netdev', f'socket,id=lan,listen=127.0.0.1:{lan_port}',
             '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:aa:01:01',
             '-netdev', f'socket,id=wan,connect=127.0.0.1:{wan_port}',
             '-device', 'virtio-net-pci,netdev=wan,mac=52:54:00:aa:01:02'],
            desktop=desktop,
        )
        guests.append(router)
        if desktop:
            network.disable_external_integrations(router)
        assert router.run('cat /proc/1/comm') == 'systemd'
        finish_wan = track_link('ac', router, ac, 'eth1')
        write_guest_text(router, '/etc/config/network', """config interface 'loopback'
 option device 'lo'
 option proto 'static'
 option ipaddr '127.0.0.1'
 option netmask '255.0.0.0'
config device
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
 option proto 'pppoe'
 option username 'vm-pppoe-user'
 option password 'vm-pppoe-secret'
 option ipv6 '0'
 option keepalive '3 2'
""")
        router.run('/etc/init.d/network restart')
        wan_status = router.run(
            "for n in $(seq 1 45); do "
            "ubus call network.interface.wan status | grep -q '\"up\": true' && "
            "ip -4 route show default | grep -q 'pppoe-wan' && "
            "{ ubus call network.interface.wan status; exit 0; }; sleep 2; done; exit 1",
            timeout=110,
        )
        assert 'pppoe-wan' in wan_status and '198.51.100.' in wan_status
        router.run(
            "uci set dhcp.lan.interface=lan; uci set dhcp.lan.ignore=0; "
            "uci set dhcp.lan.start=100; uci set dhcp.lan.limit=20; "
            "uci add_list dhcp.@dnsmasq[0].address='/pppoe.test/198.51.100.1'; "
            "uci commit dhcp; /etc/init.d/dnsmasq restart; /etc/init.d/firewall restart"
        )
        assert router.run('curl -4 --noproxy "*" -fsS --max-time 15 http://198.51.100.1:8080/' + token) == token

        client = boot_guest(
            'pppoe-client', work, runtime, base,
            ['-netdev', f'socket,id=lan,connect=127.0.0.1:{lan_port}',
             '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:aa:02:01'],
            desktop=desktop,
        )
        guests.append(client)
        if desktop:
            network.disable_external_integrations(client)
        client.run('for s in dnsmasq odhcpd firewall; do [ ! -x /etc/init.d/$s ] || /etc/init.d/$s stop; done; true')
        finish_lan = track_link('lan', router, client)
        write_guest_text(client, '/etc/config/network', """config interface 'loopback'
 option device 'lo'
 option proto 'static'
 option ipaddr '127.0.0.1'
 option netmask '255.0.0.0'
config interface 'probe'
 option device 'eth0'
 option proto 'dhcp'
""")
        client.run('/etc/init.d/network restart')
        lease = client.run(
            "for n in $(seq 1 40); do "
            "ip -4 addr show dev eth0 | grep -q '192.0.2.1[0-9][0-9]/24' && "
            "ip -4 route | grep -q 'default via 192.0.2.1' && "
            "{ ip -4 addr show dev eth0; ip -4 route; exit 0; }; sleep 2; done; exit 1",
            timeout=100,
        )
        assert '192.0.2.' in lease
        client.run("printf 'nameserver 192.0.2.1\\n' > /tmp/test-resolv.conf && ln -sf /tmp/test-resolv.conf /etc/resolv.conf")
        dns_out = client.run('nslookup -type=A pppoe.test 192.0.2.1')
        assert '198.51.100.1' in dns_out
        assert client.run('curl -4 --noproxy "*" -fsS --max-time 20 http://pppoe.test:8080/' + token) == token

        if smoke:
            router.run('nft list chain inet fw4 srcnat_wan | grep -q masquerade')
            finish_lan()
            finish_wan()
            return {'status': 'passed', 'pppoe': True, 'lan_nat': True}

        # Verify real /usr/sbin/pppd runs unprivileged in ujail as uid 454 (ppp)
        find_pppd_cmd = (
            "for p in $(pgrep -x pppd); do "
            "if [ \"$(readlink -f /proc/$p/exe 2>/dev/null)\" = '/usr/sbin/pppd' ]; then "
            "uid=$(awk '/^Uid:/ {print $2}' /proc/$p/status); "
            "ppid=$(awk '/^PPid:/ {print $2}' /proc/$p/status); "
            "pexe=$(readlink -f /proc/$ppid/exe 2>/dev/null || true); "
            "printf '%s %s %s\\n' \"$p\" \"$uid\" \"$pexe\"; exit 0; fi; "
            "done; exit 1"
        )
        old_pid, pppd_uid_before, parent_exe_before = router.run(find_pppd_cmd).split()
        assert pppd_uid_before == '454', f'Expected pppd uid 454, got {pppd_uid_before}'
        assert parent_exe_before == '/usr/sbin/ujail', f'Expected ujail parent, got {parent_exe_before}'

        # Disconnect on AC side and verify Router redials PPPoE and restores LAN NAT
        ac.run('killall -TERM pppd')
        new_pid, pppd_uid_after, parent_exe_after = router.run(
            f"for n in $(seq 1 45); do "
            f"for p in $(pgrep -x pppd 2>/dev/null); do "
            f"if [ \"$p\" != {shlex.quote(old_pid)} ] && "
            f"[ \"$(readlink -f /proc/$p/exe 2>/dev/null)\" = '/usr/sbin/pppd' ] && "
            f"ubus call network.interface.wan status | grep -q '\"up\": true' && "
            f"ip -4 route show default | grep -q 'pppoe-wan'; then "
            f"uid=$(awk '/^Uid:/ {{print $2}}' /proc/$p/status); "
            f"ppid=$(awk '/^PPid:/ {{print $2}}' /proc/$p/status); "
            f"pexe=$(readlink -f /proc/$ppid/exe 2>/dev/null || true); "
            f"printf '%s %s %s\\n' \"$p\" \"$uid\" \"$pexe\"; exit 0; fi; "
            f"done; sleep 2; done; exit 1",
            timeout=110,
        ).split()
        assert pppd_uid_after == '454', f'Expected redialed pppd uid 454, got {pppd_uid_after}'
        assert parent_exe_after == '/usr/sbin/ujail', f'Expected ujail parent after redial, got {parent_exe_after}'
        assert client.run('curl -4 --noproxy "*" -fsS --max-time 20 http://pppoe.test:8080/' + token) == token
        router.run('nft list chain inet fw4 srcnat_wan | grep -q masquerade')
        finish_lan()
        finish_wan()
        return {
            'status': 'passed',
            'pppoe_redial': True,
            'lan_nat_after_redial': True,
            'pppd_uid_before': int(pppd_uid_before),
            'pppd_uid_after': int(pppd_uid_after),
            'pppd_parent_exe': parent_exe_after,
        }
    except BaseException:
        for guest in guests:
            try:
                guest.run('ip link; ip addr; ip route; ubus call network.interface.wan status 2>/dev/null || :; journalctl -b -n 40 --no-pager', timeout=20, check=False)
            except Exception:
                pass
        raise
    finally:
        for guest in reversed(guests):
            guest.close(discard=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--work-dir', type=Path, required=True)
    parser.add_argument('--ac-apk', type=Path, nargs='+', required=True)
    parser.add_argument('--smoke', action='store_true', help='Only dial and verify LAN forwarding')
    parser.add_argument('--desktop', action='store_true',
                        help='test a desktop image with the signed PPPoE AC packages from its repository')
    args = parser.parse_args()

    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=False)
    work.chmod(0o700)
    image = args.image.resolve()
    digest = network.sha256(image)
    receipt = {
        'schema': 1,
        'image': str(image),
        'image_sha256': digest,
        'profile': 'desktop' if args.desktop else 'router',
        'checks': {},
        'status': 'running',
        'started_at': time.time(),
    }
    result = work / 'validation.json'
    result.write_text(json.dumps(receipt, indent=2) + '\n')

    base = work / 'base.img'
    try:
        extract_base(image, base)
        with tempfile.TemporaryDirectory(prefix='owrt-router-vm-') as temporary:
            runtime = Path(temporary)
            if not args.smoke:
                receipt['checks']['coldboot_and_failsafe'] = test_coldboot_and_failsafe(
                    base, work, runtime, desktop=args.desktop)
            receipt['checks']['pppoe_ac_and_lan_nat'] = test_pppoe_and_lan_nat(
                base, work, runtime, [p.resolve() for p in args.ac_apk], desktop=args.desktop, smoke=args.smoke
            )
        assert network.sha256(image) == digest, 'Image changed during validation'
        receipt['status'] = 'passed'
    except BaseException as exc:
        receipt['status'] = 'failed'
        receipt['error'] = str(exc)
        raise
    finally:
        receipt['completed_at'] = time.time()
        result.write_text(json.dumps(receipt, indent=2) + '\n')
        for pattern in ('*.qcow2', '*.vars.fd', 'base.img'):
            for path in work.glob(pattern):
                path.unlink(missing_ok=True)
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
