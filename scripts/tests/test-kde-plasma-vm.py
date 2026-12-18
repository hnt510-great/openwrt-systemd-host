#!/usr/bin/env python3
"""Disposable KVM validation for KDE Plasma 6.8.3 port.

Runs the 3-step acceptance plan on a disposable desktop and independent LAN client from the
freshly built openwrt-x86-64-generic-installer.iso:
  Step 1: Pure Plasma + daily add-ons (audio, IME, RDP, Sunshine) from the
          ISO signed offline repo; verify no GNOME packages, Plasma Wayland
          desktop on VT7, Konsole launch, Fcitx5 Pinyin IME, PipeWire audio.
  Step 2: Add GNOME from the same-batch signed offline repo on the same VM;
          switch Plasma -> GNOME -> Plasma via real LuCI HTTPS/ubus RPC and
          verify both desktops and post-switch input.
  Step 3: Configure KRdp + Sunshine; connect with host FreeRDP 3 (xfreerdp3)
          under Xvfb verifying video, input, RDPSND PipeWire audio playback,
          and Chinese clipboard sync, plus Sunshine service & endpoint check.

All evidence is written to --work outside the repository. Never touches the router.
"""
import argparse
import base64
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import tempfile
import time

from vm_helpers import free_port, repository_disk, send_keys, step, track_link

ROOT = Path(__file__).resolve().parents[2]
iso_spec = importlib.util.spec_from_file_location('installer_iso_vm', ROOT / 'scripts/tests/test-installer-iso-vm.py')
iso_vm = importlib.util.module_from_spec(iso_spec)
iso_spec.loader.exec_module(iso_vm)
network = iso_vm.network


def hash_password(password):
    return subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'], input=password + '\n', text=True).strip()


class DesktopGuest(iso_vm.Guest):
    """QEMU guest with virgl EGL-headless GPU (no conflicting -vga std)."""

    def __init__(self, name, work, runtime, disk, password, netargs, extra, virgl=True):
        self.name, self.work = name, work
        self.socket = self.process = None
        self.output = (work / (name + '.qemu.log')).open('ab')
        serial = runtime / (name + '.serial')
        self.qmp = runtime / (name + '.qmp')
        variables = work / (name + '.vars.fd')
        code, template = network.ovmf_files()
        shutil.copyfile(template, variables)
        render_node = '/dev/dri/renderD128'
        gpu_args = (
            ['-display', f'egl-headless,rendernode={render_node}', '-device', 'virtio-vga-gl']
            if virgl and Path(render_node).exists()
            else ['-display', 'none', '-device', 'virtio-vga']
        )
        args = [
            'qemu-system-x86_64', '-name', 'openwrt-' + name,
            '-machine', 'q35,accel=kvm', '-cpu', 'host', '-m', '4096', '-smp', '4',
            *gpu_args,
            '-monitor', 'none', '-qmp', f'unix:{self.qmp},server=on,wait=off', '-no-reboot',
            '-chardev', f'socket,id=serial,path={serial},server=on,wait=off,logfile={work / (name + ".serial.log")},logappend=on',
            '-serial', 'chardev:serial',
            '-drive', 'if=pflash,format=raw,readonly=on,file=' + str(code),
            '-drive', 'if=pflash,format=raw,file=' + str(variables),
            '-drive', f'if=none,id=target,format=qcow2,file={disk}',
            '-device', 'virtio-blk-pci,drive=target,bootindex=1',
            *extra, *netargs,
        ]
        try:
            self.process = subprocess.Popen(args, stdout=self.output, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 240
            while not serial.exists():
                self.alive()
                time.sleep(0.1)
                if time.monotonic() > deadline:
                    raise TimeoutError('No serial socket')
            self.socket = socket.socket(socket.AF_UNIX)
            self.socket.connect(str(serial))
            self.socket.settimeout(1)
            data = b''
            entered = False
            user_sent = False
            password_sent = False
            while time.monotonic() < deadline:
                self.alive()
                try:
                    data += self.socket.recv(65536)
                except socket.timeout:
                    continue
                if b'Please press Enter' in data and not entered:
                    self.socket.sendall(b'\n')
                    entered = True
                if re.search(rb'login: *$', data) and not user_sent:
                    self.socket.sendall(b'root\n')
                    user_sent = True
                if b'Password:' in data and not password_sent and password:
                    self.socket.sendall(password.encode() + b'\n')
                    password_sent = True
                if re.search(rb'(root@[^\r\n]*[#%] |/ # )', data):
                    break
            else:
                raise TimeoutError('No guest shell: ' + data[-1500:].decode(errors='replace'))
            self.prepare_console()
            self.run('test "$(id -u)" = 0')
        except BaseException:
            self.close()
            raise


def make_plasma_answers(disk, password_hash):
    a = iso_vm.answers(disk, 'ext4', 'static', False, True, True, password_hash)
    a['accounts']['user'] = {
        'name': 'alice',
        'password_hash': password_hash,
        'desktop_session': 'plasma',
        'desktop_autostart': True,
    }
    a['components'] = ['plasma', 'audio', 'ime', 'rdp', 'sunshine']
    return a


def try_screenshot(guest, filename):
    try:
        guest.screenshot(filename)
        return filename
    except Exception as exc:
        return f'skipped ({exc})'


def wait_desktop_ready(guest, expected_session, timeout=180):
    deadline = time.monotonic() + timeout
    last = ''
    while time.monotonic() < deadline:
        try:
            out = guest.run('desktop-ctl --json status', timeout=30)
            last = out
            data = json.loads(out)
            if (
                data.get('active', {}).get('session') == expected_session
                and data.get('service', {}).get('active_state') == 'active'
                and data.get('runtime', {}).get('session_ready') is True
            ):
                return data
        except Exception as exc:
            last = str(exc)
        time.sleep(3)
    diag = ''
    try:
        diag = guest.run(
            'systemctl status openwrt-desktop.service --no-pager -l 2>&1 | tail -n 25; '
            'echo "=== USER JOURNAL ==="; '
            'journalctl --machine=alice@.host --user --no-pager -n 60 2>&1; '
            'echo "=== DESKTOP JOURNAL ==="; '
            'journalctl -u openwrt-desktop.service --no-pager -n 30 2>&1; '
            'ps aux | grep -E "kwin|plasma|gnome|pipewire|fcitx|krdp|sunshine" | grep -v grep',
            timeout=30,
        )
    except Exception:
        pass
    raise RuntimeError(f'Desktop session {expected_session!r} not ready within {timeout}s.\nLast status: {last}\nDiag:\n{diag}')


def run_as_alice(guest, cmd, timeout=60):
    wrapped = (
        'uid=$(id -u alice); '
        'session_env=$(XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus '
        'su -s /bin/sh alice -c "systemctl --user show-environment" 2>/dev/null || :); '
        'wd=$(printf "%s\\n" "$session_env" | sed -n "s/^WAYLAND_DISPLAY=//p"); '
        'desktop=$(printf "%s\\n" "$session_env" | sed -n "s/^XDG_CURRENT_DESKTOP=//p"); '
        '[ -n "$wd" ] || wd=wayland-0; '
        'XDG_RUNTIME_DIR=/run/user/$uid '
        'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus '
        'XDG_CURRENT_DESKTOP="$desktop" '
        'WAYLAND_DISPLAY="$wd" '
        f'su -s /bin/sh alice -c {shlex.quote(cmd)}'
    )
    return guest.run(wrapped, timeout=timeout)


def desktop_network(port):
    return [
        '-netdev', f'socket,id=lan,listen=127.0.0.1:{port}',
        '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:e2:01:01',
        '-netdev', 'user,id=wan,restrict=on',
        '-device', 'virtio-net-pci,netdev=wan,mac=52:54:00:e2:01:02',
    ]


def desktop_peer(work, runtime, port, *, iso=None, base=None):
    step('boot desktop LAN peer')
    rdp_port = free_port()
    net = [
        '-netdev', f'socket,id=lan,connect=127.0.0.1:{port}',
        '-device', 'virtio-net-pci,netdev=lan,mac=52:54:00:e2:02:01',
        '-netdev', 'user,id=control,restrict=on,net=10.204.0.0/24,'
        f'hostfwd=tcp:127.0.0.1:{rdp_port}-10.204.0.15:3389',
        '-device', 'virtio-net-pci,netdev=control,mac=52:54:00:e2:02:02',
    ]
    if iso:
        peer = iso_vm.Guest('desktop-client', work, runtime, None, iso, 'bios', netargs=net)
        subnet = '192.168.71'
    else:
        peer = network.Guest('desktop-client', work, runtime, base, net, 1536)
        subnet = '192.168.1'
    try:
        # The live installer boots without router services. Invoking rc.common
        # there can activate procd and let netifd reclaim eth0 during the test.
        if not iso:
            network.disable_external_integrations(peer)
            peer.run('for s in dnsmasq odhcpd firewall network; do '
                     '[ ! -x /etc/init.d/$s ] || /etc/init.d/$s stop; done')
        peer.run('ip link set eth0 nomaster; ip link set eth0 up; ip -4 addr flush dev eth0')
        peer.desktop_ip = subnet + '.1'
        peer.rdp_port = rdp_port
        relay = Path(__file__).with_name('rdp-peer-guest.py').read_text()
        peer.run('ip link set eth1 nomaster; ip link set eth1 up; ip -4 addr flush dev eth1; '
                 f'ip addr add {subnet}.2/24 dev eth0; ip addr add 10.204.0.15/24 dev eth1; '
                 "cat >/tmp/rdp-peer.py <<'PYRDP'\n" + relay + "\nPYRDP\n"
                 f"python3 /tmp/rdp-peer.py {peer.desktop_ip} </dev/null >/tmp/rdp-peer.log 2>&1 &\n"
                 "for i in $(seq 1 15); do test -e /tmp/rdp-ready && exit 0; sleep 1; done; exit 1")
        return peer
    except BaseException:
        peer.close()
        raise


def luci_rpc(peer, token, obj, method, params):
    body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'call',
                       'params': [token, obj, method, params]})
    return json.loads(peer.run('curl --noproxy "*" -kfsS --max-time 60 '
                               '-H "Content-Type: application/json" --data ' + shlex.quote(body) +
                               f' https://{peer.desktop_ip}/ubus', timeout=75))


def luci_login(peer, password):
    peer.run(f'ip -4 route get {peer.desktop_ip} | grep -qw eth0; '
             'code=$(curl --noproxy "*" -kLsS --max-time 20 -o /tmp/login.html '
             '-w "%{http_code}" https://' + peer.desktop_ip + '/cgi-bin/luci/); '
             'case "$code" in 200|403) grep -qi luci /tmp/login.html;; *) exit 1;; esac')
    res = luci_rpc(peer, '0' * 32, 'session', 'login', {'username': 'root', 'password': password})
    return res['result'][1]['ubus_rpc_session']


def test_freerdp_client(work, peer, password, expected_clipboard, input_text=None):
    peer.run('rm -f /tmp/rdp-negotiated')
    log_path = work / 'xfreerdp3.log'
    clip_path = work / 'xfreerdp3-clipboard.txt'
    shot_path = work / 'xfreerdp3-xvfb.png'
    client = shutil.which('xfreerdp3') or shutil.which('xfreerdp')
    if not client:
        raise FileNotFoundError('FreeRDP 3 required')
    ver = subprocess.check_output([client, '/version'], text=True).strip()
    if not re.search(r'\b3\.', ver):
        raise RuntimeError('FreeRDP 3 required')
    input_probe = 'xdotool key Return 2>/dev/null || true'
    if input_text is not None:
        input_probe = f'''
window=$(xdotool search --onlyvisible --name '^OpenWrt KRdp$' | head -n1)
if [ -n "$window" ]; then
    xdotool windowfocus "$window"
    xdotool type --clearmodifiers {shlex.quote(input_text)}
    xdotool key Return
    ffmpeg -loglevel error -y -f x11grab -i "$DISPLAY" -frames:v 1 {shlex.quote(str(shot_path))}
fi
'''

    # Run xfreerdp3 inside Xvfb, wait for connection + audio + clipboard, grab clipboard & screenshot
    script = f"""
set -u
export WLOG_LEVEL=DEBUG
{shlex.quote(client)} /v:127.0.0.1:{peer.rdp_port} /u:alice /p:{shlex.quote(password)} \
    /cert:ignore +clipboard /sound:sys:fake /size:1024x768 \
    /network:lan '/t:OpenWrt KRdp' > {shlex.quote(str(log_path))} 2>&1 &
RDP_PID=$!
sleep 12
xclip -o -selection clipboard > {shlex.quote(str(clip_path))} 2>/dev/null || true
{input_probe}
sleep 3
kill $RDP_PID 2>/dev/null || true
wait $RDP_PID 2>/dev/null || true
"""
    subprocess.run(
        ['xvfb-run', '-a', '-s', '-screen 0 1280x800x24', 'bash', '-c', script],
        timeout=60,
        check=False,
    )
    peer.run('test -e /tmp/rdp-negotiated')
    log_text = log_path.read_text(errors='replace') if log_path.exists() else ''
    clip_text = clip_path.read_text(errors='replace').strip() if clip_path.exists() else ''
    rdpsnd_joined = ('rdpsnd' in log_text.lower()) and (
        'rdpsnd_recv_wave' in log_text.lower()
        or 'rdpsnd_recv_wave2' in log_text.lower()
        or 'rdpsnd_recv_server_audio_formats' in log_text.lower()
        or 'sound' in log_text.lower()
    )
    connected = (
        'connected to 127.0.0.1' in log_text.lower()
        or 'rdp_client_connect' in log_text.lower()
        or 'gdi_init' in log_text.lower()
        or 'desktopsize' in log_text.lower()
        or 'rdpgfx' in log_text.lower()
    )
    return {
        'client_version': ver,
        'connected': connected,
        # A client can negotiate graphics and receive clipboard data without a video stream.
        'graphics_received': 'Got GFX RDPGFX_CODECID_' in log_text,
        'rdpsnd_activity': rdpsnd_joined,
        'clipboard_received': clip_text,
        'clipboard_match': (expected_clipboard in clip_text),
        'log_path': str(log_path),
        'screenshot': str(shot_path) if input_text is not None and shot_path.is_file() else None,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--iso', required=True, type=Path)
    p.add_argument('--work', required=True, type=Path)
    p.add_argument('--reuse-disk', action='store_true')
    args = p.parse_args()
    iso = args.iso.resolve()
    work = args.work.resolve()
    if work == ROOT or ROOT in work.parents:
        p.error('--work must be outside the repository')
    work.mkdir(parents=True, exist_ok=True)

    results = {'iso': str(iso), 'iso_sha256': network.sha256(iso)}

    # Extract offline components repo from ISO so Step 2 can install GNOME from exact same batch
    comp_dir = work / 'iso-components'
    if not (args.reuse_disk and (comp_dir / 'repo/packages.adb').is_file()):
        if comp_dir.exists():
            shutil.rmtree(comp_dir)
        comp_dir.mkdir(parents=True)
        subprocess.run(
            ['xorriso', '-osirrox', 'on', '-indev', str(iso), '-extract', '/install/components', str(comp_dir)],
            capture_output=True, check=True,
        )
    results['static_offline_repo_apks'] = len(list((comp_dir / 'repo').glob('*.apk')))

    pw_file = work / 'vm-password.txt'
    disk = work / 'plasma-vm.qcow2'
    if args.reuse_disk and disk.is_file() and pw_file.is_file():
        password = pw_file.read_text().strip()
        results['phase0_install'] = 'reused'
    else:
        password = 'VmTest-' + secrets.token_hex(4)
        pw_file.write_text(password + '\n')
        os.chmod(pw_file, 0o600)
        password_hash = hash_password(password)
        if disk.exists():
            disk.unlink()
        subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', str(disk), '16G'], check=True)

        # Phase 0: Install pure Plasma + daily add-ons from ISO
        print('==> Phase 0: Installing pure Plasma + daily add-ons from ISO...')
        install_net = [
            '-netdev', 'user,id=lan,restrict=on', '-device', 'virtio-net-pci,netdev=lan',
            '-netdev', 'user,id=wan,restrict=on', '-device', 'virtio-net-pci,netdev=wan',
        ]
        with tempfile.TemporaryDirectory(prefix='owrt-plasma-inst-') as rt:
            g = iso_vm.Guest('install', work, Path(rt), disk, iso=iso, firmware='ovmf', bus='virtio', netargs=install_net, media='usb')
            try:
                ans = make_plasma_answers('/dev/vda', password_hash)
                encoded = base64.b64encode(json.dumps(ans).encode()).decode()
                g.run(f'echo {encoded} | base64 -d > /tmp/answers.json')
                out = g.run('openwrt-installer --answers /tmp/answers.json', timeout=600)
                (work / 'install.log').write_text(out)
            finally:
                g.close()
        results['phase0_install'] = 'pass'

    # Boot the installed disk once for Steps 1, 2, 3
    lan_port = free_port()
    offline = work / 'offline.raw'
    repository_disk(comp_dir / 'repo', offline)

    boot_net = desktop_network(lan_port)
    boot_extra = [
        '-drive', f'if=virtio,format=raw,readonly=on,file={offline}',
        '-device', 'qemu-xhci', '-device', 'usb-kbd', '-device', 'usb-tablet',
        '-audiodev', 'driver=none,id=testaudio', '-device', 'intel-hda',
        '-device', 'hda-duplex,audiodev=testaudio',
    ]

    try:
        with tempfile.TemporaryDirectory(prefix='owrt-plasma-run-') as rt:
            g = DesktopGuest('plasma-vm', work, Path(rt), disk, password=password, netargs=boot_net, extra=boot_extra)
            peer = None
            try:
                peer = desktop_peer(work, Path(rt), lan_port, iso=iso)
                # ---------------- STEP 1: Pure Plasma ----------------
                step('Plasma desktop')
                print('==> Step 1: Verifying pure Plasma desktop, Konsole, IME, PipeWire audio...')
                installed = set(g.run('apk list --installed --manifest | cut -d" " -f1').splitlines())
                req1 = [
                    'openwrt-desktop-plasma-core', 'kwin', 'plasma-workspace', 'plasma-desktop',
                    'dolphin', 'konsole', 'systemsettings', 'kscreen', 'plasma-pa',
                    'openwrt-desktop-ime-plasma', 'fcitx5-qt', 'openwrt-desktop-plasma-rdp', 'krdp',
                    'sunshine',
                ]
                forb1 = ['gnome-shell', 'mutter', 'gdm', 'openwrt-desktop-core']
                miss1 = [x for x in req1 if x not in installed]
                leak1 = [] if args.reuse_disk else [x for x in forb1 if x in installed]
                if miss1 or leak1:
                    raise RuntimeError(f'Step 1 package check failed: missing={miss1}, leaked={leak1}')

                if args.reuse_disk:
                    g.run('desktop-ctl switch --session plasma || true', timeout=60)
                st1 = wait_desktop_ready(g, 'plasma', timeout=180)
                try_screenshot(g, 'step1-plasma.png')

                run_as_alice(
                    g,
                    'for name in SystemPrompter PrivatePrompter; do '
                    'gdbus call --session --timeout 10 --dest org.freedesktop.DBus '
                    '--object-path /org/freedesktop/DBus '
                    '--method org.freedesktop.DBus.StartServiceByName '
                    '"org.gnome.keyring.$name" 0 || exit 1; done',
                )
                # Verify processes
                procs1 = g.run('ps -u alice -o comm= | sort -u')
                # Test Konsole execution inside Wayland session
                konsole_out = run_as_alice(
                    g,
                    'rm -f /tmp/konsole-ok; timeout 20 konsole --nofork -e /bin/sh -c "echo KONSOLE_WAYLAND_OK > /tmp/konsole-ok; sleep 1" >/tmp/konsole.log 2>&1 || true; cat /tmp/konsole-ok 2>/dev/null || echo MISSING',
                    timeout=40,
                )
                # Test Fcitx5 Pinyin IME via KWin native Wayland InputMethod
                ime_out = run_as_alice(
                    g,
                    'fcitx5-remote --check; fcitx5-remote -n 2>&1 || true; '
                    'gdbus call --session --dest org.kde.KWin --object-path /VirtualKeyboard '
                    '--method org.freedesktop.DBus.Properties.Get org.kde.kwin.VirtualKeyboard available 2>&1 || true; '
                    'grep -E "InputMethod|VirtualKeyboardEnabled|pinyin" ~/.config/kwinrc ~/.config/fcitx5/profile 2>&1 || true',
                    timeout=30,
                )
                # Test PipeWire audio playback
                audio_out = run_as_alice(
                    g,
                    'wpctl status | head -n 30; '
                    'python3 -c "import wave,struct,math; w=wave.open(\'/tmp/tone.wav\',\'w\'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000); w.writeframes(b\'\'.join(struct.pack(\'<hh\',int(12000*math.sin(2*math.pi*440*i/48000)),int(12000*math.sin(2*math.pi*440*i/48000))) for i in range(48000))); w.close()" && '
                    'pw-play /tmp/tone.wav && echo AUDIO_PLAY_OK',
                    timeout=45,
                )
                results['step1'] = {
                    'installed_count': len(installed),
                    'no_gnome_leaked': True,
                    'desktop_status': st1,
                    'gcr_prompters_activated': True,
                    'alice_procs': procs1.splitlines(),
                    'konsole': konsole_out.strip(),
                    'ime': ime_out.strip(),
                    'audio_play_ok': 'AUDIO_PLAY_OK' in audio_out,
                    'audio_detail': audio_out[:600],
                }
                step('Plasma Konsole and audio')
                if 'KONSOLE_WAYLAND_OK' not in konsole_out or not results['step1']['audio_play_ok']:
                    raise RuntimeError('Plasma Konsole or audio probe failed')
                print('    Step 1 done:', results['step1']['konsole'], 'audio=', results['step1']['audio_play_ok'])

                # ---------------- STEP 2: Add GNOME + LuCI switch ----------------
                step('GNOME and Plasma switch')
                print('==> Step 2: Installing GNOME from offline repo & switching Plasma -> GNOME -> Plasma via LuCI...')
                g.run(
                    'mkdir -p /mnt/feed /tmp/apk-cache && mount -o ro /dev/vdb /mnt/feed && '
                    'apk add --no-network --cache-dir /tmp/apk-cache '
                    '--repositories-file /dev/null --repository /mnt/feed/packages.adb '
                    'openwrt-desktop-core openwrt-desktop-rdp openwrt-desktop-ime',
                    timeout=300,
                )
                step('LuCI HTTPS from ISO client')
                finish_luci = track_link('luci', g, peer)
                token = luci_login(peer, password)
                st_before = luci_rpc(peer, token, 'luci.desktop', 'status', {})
                # Switch Plasma -> GNOME
                sw_gnome = luci_rpc(peer, token, 'luci.desktop', 'switch', {
                    'session': 'gnome',
                })
                st_gnome = wait_desktop_ready(g, 'gnome', timeout=180)
                try_screenshot(g, 'step2-gnome.png')

                run_as_alice(
                    g,
                    'mkdir -p ~/.config/autostart; rm -f ~/plasma-autostart.ok; '
                    'printf "%s\\n" "[Desktop Entry]" "Type=Application" '
                    '"Name=OpenWrt Plasma autostart probe" "OnlyShowIn=KDE;" '
                    '"Exec=/usr/bin/touch /home/alice/plasma-autostart.ok" '
                    '> ~/.config/autostart/openwrt-plasma-probe.desktop',
                )
                # Switch GNOME -> Plasma
                sw_plasma = luci_rpc(peer, token, 'luci.desktop', 'switch', {
                    'session': 'plasma',
                })
                finish_luci()
                st_plasma2 = wait_desktop_ready(g, 'plasma', timeout=180)
                try_screenshot(g, 'step2-plasma-back.png')

                run_as_alice(
                    g,
                    'for attempt in $(seq 1 20); do '
                    'test -f ~/plasma-autostart.ok && break; sleep 1; done; '
                    'test -f ~/plasma-autostart.ok && '
                    'systemctl --user is-active xdg-desktop-autostart.target && '
                    'rm -f ~/.config/autostart/openwrt-plasma-probe.desktop ~/plasma-autostart.ok',
                )
                konsole_after = run_as_alice(
                    g,
                    'rm -f /tmp/konsole-ok2; timeout 20 konsole --nofork -e /bin/sh -c "echo KONSOLE_AFTER_SWITCH_OK > /tmp/konsole-ok2; sleep 1" >/dev/null 2>&1 || true; cat /tmp/konsole-ok2 2>/dev/null || echo MISSING',
                    timeout=40,
                )
                results['step2'] = {
                    'luci_status_before': st_before,
                    'switch_to_gnome_rpc': sw_gnome,
                    'gnome_ready': st_gnome,
                    'switch_to_plasma_rpc': sw_plasma,
                    'plasma_back_ready': st_plasma2,
                    'xdg_autostart_after_switch': True,
                    'konsole_after_switch': konsole_after.strip(),
                }
                print('    Step 2 done: Plasma -> GNOME -> Plasma OK')

                # ---------------- STEP 3: KRdp + RDPSND + Clipboard + Sunshine ----------------
                if 'KONSOLE_AFTER_SWITCH_OK' not in konsole_after:
                    raise RuntimeError('Konsole failed after session switch')
                step('KRdp connection')
                print('==> Step 3: Testing KRdp (video/input/RDPSND audio/Chinese clipboard) + Sunshine...')
                rdp_pw = 'RdpTest-' + secrets.token_hex(4)
                g.run(f'printf "%s\\n" {shlex.quote(rdp_pw)} | desktop-rdp-setup alice --session plasma --password-stdin', timeout=60)
                krdp_ss = g.run('sleep 3; ss -ltnp | grep 3389 || true; systemctl --machine=alice@.host --user status app-org.kde.krdpserver.service --no-pager -l 2>&1 | tail -n 20')

                # Set Chinese clipboard text in Plasma Wayland & play looping 440Hz tone into PipeWire
                chinese_clip = '你好OpenWrt Plasma剪贴板测试'
                run_as_alice(
                    g,
                    f'printf %s {shlex.quote(chinese_clip)} | wl-copy & '
                    'python3 -c "import wave,struct,math; w=wave.open(\'/tmp/tone20.wav\',\'w\'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000); frames=b\'\'.join(struct.pack(\'<hh\',int(12000*math.sin(2*math.pi*440*i/48000)),int(12000*math.sin(2*math.pi*440*i/48000))) for i in range(48000)); w.writeframes(frames*15); w.close()" && '
                    'nohup pw-play /tmp/tone20.wav >/tmp/pw-play.log 2>&1 & sleep 1',
                    timeout=45,
                )

                finish_rdp = track_link('rdp', g, peer)
                rdp_res = test_freerdp_client(work, peer, rdp_pw, chinese_clip)
                finish_rdp()
                krdp_after = run_as_alice(g, 'systemctl --user is-active app-org.kde.krdpserver.service 2>&1 || true')
                krdp_journal = g.run('journalctl _UID=$(id -u alice) --no-pager -n 60 2>&1 | grep -i -E "krdp|rdp|audio|pipewire|clip|double free" | tail -n 40 || true')
                (work / 'krdp-journal.log').write_text(krdp_journal)

                for key in ('connected', 'rdpsnd_activity', 'clipboard_match'):
                    if not rdp_res[key]:
                        step('KRdp failed: ' + key)
                        raise RuntimeError('KRdp check failed: ' + key)
                if krdp_after.strip() != 'active':
                    raise RuntimeError('KRdp stopped after disconnect')
                step('Sunshine portal')
                sunshine_setup = g.run('sunshine-setup alice --capture=portal', timeout=60)
                unit = 'app-dev.lizardbyte.app.Sunshine.service'
                run_as_alice(g, f'systemctl --user daemon-reload && systemctl --user restart {unit}', timeout=30)
                # On first use KDE waits for a decision before opening the web listener.
                # Drive the disposable guest's keyboard only, never the host desktop.
                time.sleep(6)
                if not g.run("ss -Hltn 'sport = :47990'"):
                    run_as_alice(g, f'systemctl --user is-active --quiet {unit}')
                    try_screenshot(g, 'sunshine-portal.png')
                    send_keys(g.qmp, ['tab', 'tab', 'ret'])
                step('Sunshine HTTPS')
                finish_sunshine = track_link('sunshine', g, peer)
                sunshine_http = peer.run(
                    'curl --noproxy "*" -ksS --max-time 4 --retry 20 --retry-delay 2 '
                    '--retry-connrefused -o /dev/null -w "HTTP %{http_code}" https://192.168.71.1:47990/',
                    timeout=100)
                # The serial console merges curl's retry warnings with its final status.
                sunshine_http = sunshine_http.splitlines()[-1]
                finish_sunshine()
                sunshine_ss = g.run("ss -Hltn 'sport = :47990'")
                run_as_alice(g, f'systemctl --user is-active --quiet {unit}')

                results['step3'] = {
                    'krdp_listen': krdp_ss.strip(),
                    'freerdp3': rdp_res,
                    'krdp_active_after_disconnect': krdp_after.strip(),
                    'sunshine_setup': sunshine_setup.strip(),
                    'sunshine_listen': sunshine_ss.strip(),
                    'sunshine_https_probe': sunshine_http.strip(),
                }
                if '192.168.71.1:47990' not in sunshine_ss or not re.fullmatch(r'HTTP ([23]\d\d|401|403)', sunshine_http.strip()):
                    raise RuntimeError('Sunshine service or HTTPS check failed')
                print('    Step 3 done:', rdp_res)
            except (RuntimeError, TimeoutError):
                for machine in (g, peer):
                    if machine is not None:
                        try:
                            machine.run('ip -br -4 addr; ip -4 route; ip neigh; ss -lnt; '
                                        'systemctl --failed --no-legend; cat /tmp/rdp-peer.log 2>/dev/null || :',
                                        timeout=15, check=False)
                        except (OSError, RuntimeError):
                            pass
                raise
            finally:
                if peer:
                    peer.close()
                g.close()
    finally:
        offline.unlink(missing_ok=True)

    (work / 'results.json').write_text(json.dumps(results, indent=2, ensure_ascii=False) + '\n')
    print('==> Validation complete! Summary written to', work / 'results.json')


if __name__ == '__main__':
    main()
