#!/usr/bin/env python3
"""Disposable KVM acceptance for component-selectable installer ISO.

Covers:
  - Static ISO checks: format_version 2 manifest, signed offline repo, public key
    only, clean base squashfs (router/ops retained, zero component/personal leaks).
  - Four VM install + cold-boot cases across BIOS/UEFI, USB/CD-ROM, ext4/btrfs/xfs:
      1. base_only (ovmf, usb, nvme, ext4) + native failsafe recovery + kernelctl check
      2. gnome_core (bios, cdrom, sata, btrfs, gnome only, no autostart -> manual start + portal/PipeWire)
      3. full_desktop (ovmf, usb, virtio, xfs, all ten components, autostart GNOME)
      4. headless_virt_containers (bios, cdrom, virtio, ext4, virtualization+containers, virsh + rootless podman, no GNOME/virt-manager)
  - LAN client DHCP, LuCI HTTPS 200, SSH password login on each case.
  - Rolling feed refresh + apk update + apk upgrade against a local HTTP mirror of
    an explicit signed test feed (--feed-root), including a second kernel for
    the base_only case. By default, installation is tested offline.
  - Same-build combined EFI image internal F2FS regression.

All evidence stays in --work outside the repository. Never touches the router.
"""
import argparse
import base64
import importlib.util
import json
from pathlib import Path
import re
import runpy
import secrets
import shlex
import shutil
import socket
import subprocess
import tempfile
import time

from installer_media import check_components
from vm_helpers import alternate_kernel, extract_base, free_port, repository_disk, start_http_server, step

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('installer_iso_vm', ROOT / 'scripts/tests/test-installer-iso-vm.py')
iso_vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iso_vm)
network = iso_vm.network


def make_answers(disk, fs, proto, ipv6, user, fullcone, password_hash, components, gnome_autostart):
    a = iso_vm.answers(disk, fs, proto, ipv6, user, fullcone, password_hash)
    if a['accounts']['user']:
        a['accounts']['user']['gnome_autostart'] = gnome_autostart
    if components is not None:
        a['components'] = components
    return a


def check_installed_packages(guest, required, forbidden, planned):
    installed = dict(line.split(maxsplit=1) for line in guest.run('apk list --installed --manifest').splitlines())
    missing = [p for p in required if p not in installed]
    leaked = [p for p in forbidden if p in installed]
    if missing:
        raise RuntimeError(f'Missing expected packages: {missing}')
    if leaked:
        raise RuntimeError(f'Unexpected/forbidden packages present: {leaked}')
    expected = dict(spec.split('=', 1) for spec in planned)
    mismatches = [f'{name}={version}' for name, version in expected.items() if installed.get(name) != version]
    if mismatches:
        raise RuntimeError(f'Installed package versions differ from the signed offline plan: {mismatches}')
    return len(installed)


def test_rolling_upgrade(guest, port, forbidden):
    guest.run(
        f'sed -i "s|^base_url=.*|base_url=http://10.0.2.2:{port}|" /etc/lan-apk-feeds.conf && '
        'lan-apk-feeds-sync && apk update && apk upgrade && kernelctl check',
        timeout=180,
    )
    installed = set(guest.run('apk list --installed --manifest | cut -d" " -f1').splitlines())
    leaked = [p for p in forbidden if p in installed]
    if leaked:
        raise RuntimeError(f'Rolling upgrade pulled back forbidden packages: {leaked}')
    return 'pass'


def test_failsafe(disk, work, firmware, bus, password, netargs):
    with tempfile.TemporaryDirectory(prefix='owrt-fs-') as runtime:
        g = iso_vm.Guest('failsafe-arm', work, Path(runtime), disk, firmware=firmware, bus=bus, password=password, netargs=netargs)
        try:
            g.run('kernelctl check && kernelctl migrate')
            g.run('grub-editenv /boot/grub/grubenv set next_entry=owrt-rescue-failsafe && sync')
        finally:
            g.close()
    serial_log = work / 'failsafe-boot.serial.log'
    with tempfile.TemporaryDirectory(prefix='owrt-fs-boot-') as runtime:
        rt = Path(runtime)
        serial = rt / 'fs.serial'
        qmp = rt / 'fs.qmp'
        args = ['qemu-system-x86_64', '-name', 'openwrt-failsafe', '-machine', 'q35,accel=kvm', '-cpu', 'host',
                '-m', '2048', '-smp', '2', '-display', 'none', '-vga', 'std', '-monitor', 'none',
                '-qmp', f'unix:{qmp},server=on,wait=off', '-no-reboot',
                '-chardev', f'socket,id=serial,path={serial},server=on,wait=off,logfile={serial_log},logappend=on',
                '-serial', 'chardev:serial']
        if firmware == 'ovmf':
            vars_fd = work / 'failsafe.vars.fd'
            code, template = iso_vm.ovmf_files()
            shutil.copyfile(template, vars_fd)
            args += ['-drive', f'if=pflash,format=raw,readonly=on,file={code}',
                     '-drive', 'if=pflash,format=raw,file=' + str(vars_fd)]
        args += ['-drive', f'if=none,id=target,format=qcow2,file={disk}',
                 '-device', 'nvme,drive=target,serial=INSTALLTARGET,bootindex=1' if bus == 'nvme' else 'virtio-blk-pci,drive=target,bootindex=1']
        proc = subprocess.Popen(args, stdout=(work / 'failsafe-boot.qemu.log').open('ab'), stderr=subprocess.STDOUT)
        sock = None
        try:
            deadline = time.monotonic() + 180
            while not serial.exists():
                if proc.poll() is not None:
                    raise RuntimeError('Failsafe QEMU exited early')
                time.sleep(.1)
            sock = socket.socket(socket.AF_UNIX)
            sock.connect(str(serial))
            sock.settimeout(1)
            buf = b''
            entered = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError('Failsafe QEMU exited')
                try:
                    buf += sock.recv(65536)
                except socket.timeout:
                    if entered:
                        sock.sendall(b'\n')
                    continue
                if b'Please press Enter' in buf and not entered:
                    sock.sendall(b'\n')
                    entered = True
                if re.search(rb'root@[^\r\n]*[#%] ', buf) or re.search(rb'\r?\n/# ', buf):
                    break
            else:
                raise TimeoutError('Failsafe shell prompt not reached: ' + buf[-1500:].decode(errors='replace'))
            sock.sendall(b'grep -qw failsafe=true /proc/cmdline && test "$(cat /proc/1/comm)" = init && mount_root && findmnt /overlay >/dev/null && touch /overlay/.failsafe-tested && sync && printf "FAILSAFE_%s\\n" OK\n')
            deadline2 = time.monotonic() + 30
            out = b''
            while time.monotonic() < deadline2 and b'FAILSAFE_OK' not in out:
                try:
                    out += sock.recv(65536)
                except socket.timeout:
                    continue
            if b'FAILSAFE_OK' not in out:
                raise RuntimeError('mount_root failed in failsafe: ' + out[-1000:].decode(errors='replace'))
        finally:
            if sock is not None:
                sock.close()
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)
    # Normal boot back to systemd PID 1 and verify marker survived
    with tempfile.TemporaryDirectory(prefix='owrt-fs-rec-') as runtime:
        g = iso_vm.Guest('failsafe-recovered', work, Path(runtime), disk, firmware=firmware, bus=bus, password=password, netargs=netargs)
        try:
            g.run('test "$(cat /proc/1/comm)" = systemd && test -f /overlay/.failsafe-tested && rm -f /overlay/.failsafe-tested && kernelctl check')
        finally:
            g.close()
    return 'pass'


def test_kernel_upgrade_and_rollback(disk, work, firmware, bus, password, netargs, repo=None):
    """Install a second kernel generation from local feed, reboot to bless it, then rollback."""
    step('install alternate kernel')
    extra = []
    if repo:
        port = free_port()
        netargs = ['-netdev', f'socket,id=lan,listen=127.0.0.1:{port}',
                   '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:e3:01:01',
                   '-netdev', 'user,id=wan,restrict=on', '-device', 'virtio-net-pci,netdev=wan']
        source = work / 'kernel-feed.raw'
        repository_disk(repo, source)
        extra = ['-drive', f'if=virtio,format=raw,readonly=on,file={source}']
    with tempfile.TemporaryDirectory(prefix='owrt-kctl-1-') as runtime:
        g = iso_vm.Guest('kctl-install', work, Path(runtime), disk, firmware=firmware, bus=bus, password=password, netargs=netargs, extra=extra)
        try:
            running = g.run('uname -r').strip()
            apk = 'apk'
            if repo:
                g.run('mkdir -p /mnt/feed && mount -o ro /dev/vdb /mnt/feed')
                apk += ' --no-network --repositories-file /dev/null --repository /mnt/feed/packages.adb'
            else:
                g.run('apk update', timeout=60)
            step('select second kernel generation')
            preferred = None
            if repo and (repo.parent / 'kernel-manifest.json').is_file():
                preferred = json.loads((repo.parent / 'kernel-manifest.json').read_text())['kernel_release']
            target_k = alternate_kernel(running, g.run(apk + " search -q 'linux-image-*'"), preferred)
            step('install and select kernel')
            g.run(f'mkdir -p /tmp/apk-cache && {apk} --cache-dir /tmp/apk-cache add linux-image-{shlex.quote(target_k)} && kernelctl list && kernelctl set-default {shlex.quote(target_k)} && sync')
        finally:
            g.close()
    step('boot alternate kernel and roll back')
    with tempfile.TemporaryDirectory(prefix='owrt-kctl-2-') as runtime:
        g = iso_vm.Guest('kctl-newboot', work, Path(runtime), disk, firmware=firmware, bus=bus, password=password, netargs=netargs)
        try:
            g.run(f'test "$(uname -r)" = {shlex.quote(target_k)}')
            g.run('for i in $(seq 1 30); do systemctl is-active openwrt-kernel-boot.service && break; sleep 1; done; kernelctl check')
            if repo:
                network.recovery_lan('alternate-kernel', g, work, work / 'base.img', port)
            g.run('kernelctl rollback && sync')
        finally:
            g.close()
    step(f'verify rollback from {target_k} to {running}')
    with tempfile.TemporaryDirectory(prefix='owrt-kctl-3-') as runtime:
        g = iso_vm.Guest('kctl-rollback', work, Path(runtime), disk, firmware=firmware, bus=bus, password=password, netargs=netargs)
        try:
            g.run(f'test "$(uname -r)" = {shlex.quote(running)} && kernelctl check')
            if repo:
                network.recovery_lan('rollback', g, work, work / 'base.img', port)
        finally:
            g.close()
    return f'pass ({running} -> {target_k} -> rollback {running})'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--iso', type=Path)
    source.add_argument('--image', type=Path, help='Test kernel upgrade and rollback on a disk image')
    p.add_argument('--work', required=True, type=Path)
    p.add_argument('--case', choices=['base_only', 'gnome_core', 'full_desktop', 'headless_virt_containers', 'all'], default='all')
    p.add_argument('--static-only', action='store_true')
    feed = p.add_mutually_exclusive_group()
    feed.add_argument('--feed-root', type=Path, help='Public fixture directory for optional upgrade tests')
    feed.add_argument('--offline-only', action='store_true', help='Test installation and first boot with no external WAN or upgrade feed')
    p.add_argument('--combined', type=Path)
    p.add_argument('--check-session-switch', action='store_true',
                   help='In full_desktop, switch the same user to Plasma and back to GNOME')
    a = p.parse_args()
    a.work = a.work.resolve()
    if a.work == ROOT or ROOT in a.work.parents:
        p.error('--work must be outside the repository')
    if a.image:
        if not a.feed_root or not (a.feed_root / 'kernel-upgrades/packages.adb').is_file() or a.static_only:
            p.error('--image requires --feed-root with a signed kernel-upgrades repository')
        a.work.mkdir(parents=True)
        raw, disk = a.work / 'base.img', a.work / 'kernel.qcow2'
        extract_base(a.image, raw)
        subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', '-F', 'raw', '-b', raw, disk], check=True)
        outcome = test_kernel_upgrade_and_rollback(disk, a.work, 'ovmf', 'virtio', None,
                                                   [], a.feed_root / 'kernel-upgrades')
        (a.work / 'receipt.json').write_text(json.dumps({'kernel_upgrade_rollback': outcome}))
        return
    a.iso = a.iso.resolve()
    a.work.mkdir(parents=True, exist_ok=True)

    receipt = {'iso': str(a.iso), 'sha256': network.sha256(a.iso), 'cases': {}}
    receipt['static'], _, _ = check_components(a.iso, a.work)
    if a.static_only:
        (a.work / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
        return

    server = None
    receipt['upgrade_tests'] = 'offline, disabled' if not a.feed_root else 'local feed'
    if a.feed_root:
        for index in ('current/native/packages.adb', 'kernel-upgrades/packages.adb'):
            if not (a.feed_root / index).is_file():
                p.error(f'Missing test index: {a.feed_root / index}')
        server = start_http_server(a.feed_root, 0)
        feed_port = server.server_port

    password = 'Vm-' + secrets.token_hex(8)
    password_hash = subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'], input=password + '\n', text=True).strip()

    cases = [
        # name, firmware, media, bus, fs, proto, ipv6, components, gnome_autostart
        ('base_only', 'ovmf', 'usb', 'nvme', 'ext4', 'dhcp', True, [], False),
        ('gnome_core', 'bios', 'cdrom', 'sata', 'btrfs', 'dhcp', True, ['gnome'], False),
        ('full_desktop', 'ovmf', 'usb', 'virtio', 'xfs', 'dhcp', True, receipt['static']['components'], True),
        ('headless_virt_containers', 'bios', 'cdrom', 'virtio', 'ext4', 'dhcp', True, ['virtualization', 'containers'], False),
    ]

    try:
        for name, firmware, media, bus, fs, proto, ipv6, comps, autostart in cases:
            if a.case not in ('all', name):
                continue
            work = a.work / name
            work.mkdir(exist_ok=True)
            disk = work / 'target.qcow2'
            if disk.exists():
                raise ValueError(f'Evidence target already exists: {disk}')
            subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', str(disk), '16G'], check=True)
            lan_port = free_port()
            net = [
                '-netdev', f'socket,id=lan,listen=127.0.0.1:{lan_port}',
                '-device', 'e1000,netdev=lan,mac=52:54:00:10:00:01',
                '-netdev', 'user,id=wan,restrict=on' if server is None else 'user,id=wan',
                '-device', 'e1000,netdev=wan,mac=52:54:00:10:00:02',
            ]
            # 1. Live installer boot & unattended component install
            with tempfile.TemporaryDirectory(prefix='owrt-comp-iso-') as runtime:
                live = iso_vm.Guest('live', work, Path(runtime), disk, a.iso, firmware, bus, netargs=net, media=media)
                try:
                    live.run('for i in $(seq 1 30); do test -e /sys/class/net/eth1/device && break; sleep 1; done; grep -qw openwrt.installer=1 /proc/cmdline; findmnt -rn -t tmpfs | grep /tmp/root; systemctl is-active openwrt-installer.target')
                    if media == 'cdrom':
                        live.run('test "$(findmnt -nro SOURCE /rom)" = /dev/loop0; test "$(cat /sys/class/block/loop0/ro)" = 1; test "$(cat /sys/class/block/loop0/loop/backing_file)" = /dev/sr0')
                    listing = json.loads(live.run('lsblk -J -b -o NAME,PATH,SIZE,TYPE,TRAN'))
                    candidates = [d['path'] for d in listing['blockdevices'] if d['type'] == 'disk' and int(d['size']) == 16 * 1024**3]
                    if len(candidates) != 1:
                        raise RuntimeError('Target disk discovery failed')
                    config = make_answers(candidates[0], fs, proto, ipv6, True, False, password_hash, comps, autostart)
                    encoded = base64.b64encode(json.dumps(config).encode()).decode()
                    live.run('umask 077; echo ' + shlex.quote(encoded) + ' | base64 -d > /tmp/answers.json; openwrt-installer --answers /tmp/answers.json --dry-run > /tmp/dry-run.json')
                    plan_command = "import json; print(json.dumps(json.load(open('/tmp/dry-run.json'))['components']))"
                    component_plan = json.loads(live.run('python3 -c ' + shlex.quote(plan_command)))
                    if set(component_plan['components']) != set(comps):
                        raise RuntimeError(f'Unexpected selected components: {component_plan["components"]}')
                    live.run('openwrt-installer --answers /tmp/answers.json', timeout=900)
                    receipt['cases'][name] = {
                        'media_boot': 'pass', 'firmware': firmware, 'media': media, 'bus': bus, 'fs': fs,
                        'components': component_plan['components'],
                        'offline_install_count': component_plan['install_count'],
                    }
                finally:
                    live.close()

            # 2. Cold boot target disk alone (media removed)
            with (tempfile.TemporaryDirectory(prefix='owrt-comp-disk-') as runtime,
                  iso_vm.installer_wan(work, runtime, a.iso, net, proto, host_feed=server is not None)
                  as (wan, boot_net)):
                installed = iso_vm.Guest('installed', work, Path(runtime), disk, firmware=firmware,
                                         bus=bus, password=password, netargs=boot_net,
                                         video='virtio' if autostart else 'std')
                client = None
                client_runtime = tempfile.TemporaryDirectory(prefix='owrt-comp-client-')
                try:
                    client_net = ['-netdev', f'socket,id=lan,connect=127.0.0.1:{lan_port}', '-device', 'e1000,netdev=lan,mac=52:54:00:10:00:99']
                    client = iso_vm.Guest('client', work, Path(client_runtime.name), None, a.iso, 'bios', netargs=client_net)
                    installed.run('test "$(cat /proc/1/comm)" = systemd')
                    installed.run('for i in $(seq 1 90); do systemctl is-active openwrt-services.service && break; sleep 2; done')
                    installed.run('for i in $(seq 1 120); do test ! -e /etc/openwrt-installer/firstboot.json && break; sleep 2; done', timeout=260)
                    installed.run('ubus list service >/dev/null && test -z "$(systemctl --failed --no-legend)"')
                    installed.run(f'test "$(findmnt -nro FSTYPE /overlay)" = {fs}; touch /overlay/.rw-probe && rm /overlay/.rw-probe; findmnt /boot; kernelctl check')
                    installed.run('! id example-user; id alice | grep -qw sudo; test "$(uci -q get passwall.@global[0].enabled)" = 0')
                    installed.run('for i in $(seq 1 30); do test "$(ubus call network.interface.wan status | jsonfilter -e @.up)" = true && exit 0; sleep 1; done; exit 1')

                    base_req = ['systemd-openwrt', 'procd', 'netifd', 'firewall4', 'dnsmasq-full', 'luci', 'luci-app-passwall', 'smartdns', 'samba4-server', 'uci-history', 'openwrt-kernel-upgrade', 'lan-apk-feeds', 'apk-transaction-guard']
                    if name == 'base_only':
                        req = base_req + ['ppp-mod-pppoe']
                        forb = ['openwrt-desktop-core', 'gnome-shell', 'gnome-remote-desktop', 'flatpak', 'openwrt-desktop-audio', 'openwrt-desktop-ime', 'sunshine', 'openwrt-appimage', 'libvirt-daemon', 'qemu-x86_64-softmmu', 'virt-manager', 'podman', 'distrobox']
                        pkg_count = check_installed_packages(installed, req, forb, component_plan['packages'])
                    elif name == 'gnome_core':
                        req = base_req + ['openwrt-desktop-core', 'gnome-shell', 'xdg-desktop-portal', 'xdg-desktop-portal-gnome', 'firefox-esr-bin', 'google-chrome-bin']
                        forb = ['openwrt-desktop-rdp', 'gnome-remote-desktop', 'flatpak', 'openwrt-flatpak', 'openwrt-desktop-audio', 'wireplumber', 'openwrt-desktop-ime', 'sunshine', 'openwrt-appimage', 'libvirt-daemon', 'qemu-x86_64-softmmu', 'virt-manager', 'podman', 'distrobox']
                        pkg_count = check_installed_packages(installed, req, forb, component_plan['packages'])
                        # Verify desktop did NOT autostart
                        installed.run('test "$(uci -q get desktop.main.enabled)" = 0 && ! pgrep -u alice -x gnome-shell')
                        # Start GNOME manually and verify session, portal, and PipeWire screen-sharing socket
                        installed.run('uci set desktop.main.enabled=1 && uci commit desktop && /etc/init.d/desktop start')
                        installed.run('for i in $(seq 1 90); do loginctl list-sessions --no-legend | grep "alice.*seat0" && pgrep -u alice -x gnome-shell && exit 0; sleep 2; done; exit 1', timeout=200)
                        installed.run(
                            'uid=$(id -u alice); su -s /bin/sh -c "'
                            'export XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus; '
                            'gdbus call --session --dest org.freedesktop.portal.Desktop --object-path /org/freedesktop/portal/desktop --method org.freedesktop.DBus.Properties.Get org.freedesktop.portal.FileChooser version >/dev/null && '
                            'gdbus call --session --dest org.freedesktop.portal.Desktop --object-path /org/freedesktop/portal/desktop --method org.freedesktop.DBus.Properties.Get org.freedesktop.portal.ScreenCast version >/dev/null && '
                            'systemctl --user is-active xdg-desktop-portal.service xdg-desktop-portal-gnome.service && '
                            'systemctl --user start pipewire.socket && systemctl --user is-active pipewire.socket'
                            '" alice',
                            timeout=60,
                        )
                        installed.screenshot('gnome.png')
                    elif name == 'full_desktop':
                        req = base_req + ['openwrt-desktop-core', 'openwrt-desktop-plasma-core',
                                          'openwrt-desktop-rdp', 'openwrt-desktop-plasma-rdp',
                                          'gnome-remote-desktop', 'openwrt-desktop-audio',
                                          'openwrt-desktop-ime', 'openwrt-desktop-ime-plasma',
                                          'sunshine', 'openwrt-flatpak', 'flatpak', 'openwrt-appimage',
                                          'libvirt-daemon', 'qemu-x86_64-softmmu', 'virt-manager',
                                          'podman', 'distrobox']
                        forb = []
                        pkg_count = check_installed_packages(installed, req, forb, component_plan['packages'])
                        installed.run('for i in $(seq 1 90); do loginctl list-sessions --no-legend | grep "alice.*seat0" && pgrep -u alice -x gnome-shell && exit 0; sleep 2; done; exit 1', timeout=200)
                        installed.run(
                            'uid=$(id -u alice); for i in $(seq 1 30); do '
                            'su -s /bin/sh -c "XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus '
                            'systemctl --user is-active openwrt-fcitx5.service pipewire.socket pipewire-pulse.socket wireplumber.service >/dev/null 2>&1" alice && exit 0; '
                            'sleep 1; done; exit 1',
                            timeout=60,
                        )
                        installed.run(
                            'uid=$(id -u alice); su -s /bin/sh -c "'
                            'export XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus; '
                            'gdbus call --session --dest org.freedesktop.portal.Flatpak --object-path /org/freedesktop/portal/Flatpak --method org.freedesktop.DBus.Properties.Get org.freedesktop.portal.Flatpak version >/dev/null'
                            '" alice',
                            timeout=30,
                        )
                        installed.run('virsh --connect qemu:///system list --all >/dev/null && podman --version >/dev/null && flatpak --version >/dev/null')
                        installed.screenshot('gnome.png')
                        if a.check_session_switch:
                            plasma = runpy.run_path(str(ROOT / 'scripts/tests/test-kde-plasma-vm.py'))
                            sessions = []
                            for session, process in (('plasma', 'plasmashell'), ('gnome', 'gnome-shell')):
                                installed.run(f'desktop-ctl switch --session {session}', timeout=120)
                                plasma['wait_desktop_ready'](installed, session)
                                installed.run(f'pgrep -u alice -x {process}')
                                installed.screenshot(f'switch-{session}.png')
                                sessions.append(session)
                            receipt['cases'][name]['session_switch'] = sessions
                    elif name == 'headless_virt_containers':
                        req = base_req + ['libvirt-daemon', 'qemu-x86_64-softmmu', 'virsh', 'virt-install', 'luci-app-qemu', 'podman', 'openwrt-podman-rootless', 'distrobox', 'luci-app-podman']
                        forb = ['openwrt-desktop-core', 'gnome-shell', 'virt-manager', 'flatpak', 'openwrt-flatpak', 'openwrt-desktop-audio', 'openwrt-desktop-ime', 'sunshine', 'openwrt-appimage']
                        pkg_count = check_installed_packages(installed, req, forb, component_plan['packages'])
                        installed.run('virsh --connect qemu:///system list --all >/dev/null && qemu-system-x86_64 --version >/dev/null && podman --version >/dev/null && distrobox --version >/dev/null')

                    receipt['cases'][name]['installed_package_count'] = pkg_count
                    receipt['cases'][name]['offline_package_versions'] = 'pass'
                    receipt['cases'][name]['lan_client'] = iso_vm.check_lan_client(name, installed, client, password, wan)
                    if server is not None:
                        receipt['cases'][name]['rolling_upgrade'] = test_rolling_upgrade(installed, feed_port, forb)
                finally:
                    if client is not None:
                        client.close(discard=True)
                    client_runtime.cleanup()
                    installed.close()

            if name == 'base_only':
                receipt['cases'][name]['failsafe'] = test_failsafe(disk, work, firmware, bus, password, net)
                if server is not None:
                    receipt['cases'][name]['kernel_upgrade_rollback'] = test_kernel_upgrade_and_rollback(disk, work, firmware, bus, password, net)

        if a.combined:
            receipt['combined_regression'] = iso_vm.combined_regression(a.combined.resolve(), a.work / 'combined')
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        (a.work / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')


if __name__ == '__main__':
    main()
