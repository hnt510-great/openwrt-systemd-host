#!/usr/bin/env python3
"""Boot a native desktop image and exercise Plasma and the installed Qt SDK."""

import argparse
import base64
import json
from pathlib import Path
import runpy
import secrets
import shlex
import subprocess
import tempfile
import time

from vm_helpers import extract_base, send_keys, step, track_link

HERE = Path(__file__).resolve().parent
PLASMA = runpy.run_path(str(HERE / 'test-kde-plasma-vm.py'))


def test_desktop(guest, work):
    status = PLASMA['wait_desktop_ready'](guest, 'plasma')
    restarts = PLASMA['run_as_alice'](guest, 'systemctl --user show '
                                     '-p NRestarts --value plasma-plasmashell.service')
    if restarts != '0':
        raise RuntimeError(f'plasmashell restarted during session startup: {restarts}')
    guest.run('for attempt in $(seq 1 30); do pgrep -x ksplashqml >/dev/null || break; sleep 1; done')
    guest.screenshot('plasma.png')
    installed = set(guest.run(
        "apk list --installed --manifest | cut -d ' ' -f1"
    ).splitlines())
    required = {
        'openwrt-desktop-plasma', 'openwrt-desktop-plasma-rdp', 'luci-app-desktop',
        'konsole', 'dolphin', 'qt6base-dev', 'qt6quick-dev', 'qt6waylandclient-dev',
        'qt6charts-dev', 'qt6multimedia-dev', 'qt6speech-dev', 'qt6svg-dev',
    }
    forbidden = {'cmake-bin', 'sddm', 'gdm'}
    if 'openwrt-desktop' in installed:
        required.update({'gnome-shell', 'mutter', 'openwrt-desktop-core'})
    else:
        forbidden.update({'gnome-shell', 'mutter', 'openwrt-desktop-core'})
    if required - installed or forbidden & installed:
        raise RuntimeError(
            f'Missing {sorted(required - installed)}, unexpected {sorted(forbidden & installed)}'
        )
    output = guest.run('loginctl seat-status seat0; ps w; df -h /')
    (work / 'desktop-processes.log').write_text(output + '\n')
    return status


def test_local_apps(guest):
    run_as_user = PLASMA['run_as_alice']
    marker = secrets.token_hex(6)
    shell = 'tty > "$HOME/m8-pts"; read -r marker; printf "%s\\n" "$marker" > "$HOME/m8-input"'
    run_as_user(guest, 'QT_QPA_PLATFORM=wayland nohup konsole --nofork -e /bin/sh -c '
                + shlex.quote(shell) + ' >/tmp/m8-konsole.log 2>&1 &')
    guest.run('sleep 3; test -s /home/alice/m8-pts')
    guest.screenshot('konsole.png')
    send_keys(guest.qmp, [*marker, 'ret'])
    guest.run('sleep 1; test "$(cat /home/alice/m8-input)" = ' + shlex.quote(marker)
              + ' && grep -E "^/dev/pts/[0-9]+$" /home/alice/m8-pts')

    for application in ('dolphin', 'systemsettings'):
        run_as_user(guest, f'QT_QPA_PLATFORM=wayland nohup {application} >/tmp/m8-{application}.log 2>&1 &')
        guest.run(f'sleep 6; pgrep -x {application}; cat /tmp/m8-{application}.log')
        guest.screenshot(application + '.png')
    return {'konsole_input': marker}


def test_qt_sdk(guest, work):
    run_as_user = PLASMA['run_as_alice']
    probe = base64.b64encode((HERE / 'test-qt6-native-guest.sh').read_bytes()).decode()
    guest.run(f'printf %s {shlex.quote(probe)} | base64 -d > /tmp/m8-qt-sdk.sh && chmod 0644 /tmp/m8-qt-sdk.sh')
    command = ('QT_QPA_PLATFORM=wayland M8_QML_READY="$HOME/m8-qml-ready" /bin/sh /tmp/m8-qt-sdk.sh; '
               'echo "$?" > "$HOME/m8-qt-status"')
    run_as_user(guest, 'nohup /bin/sh -c ' + shlex.quote(command) + ' >/tmp/m8-qt-sdk.log 2>&1 &')
    guest.run('while ! test -s /home/alice/m8-qml-ready; do '
              'if test -e /home/alice/m8-qt-status; then cat /tmp/m8-qt-sdk.log; exit 1; fi; sleep 1; done',
              timeout=300)
    guest.screenshot('qml.png')
    send_keys(guest.qmp, 'm')
    output = guest.run('while ! test -s /home/alice/m8-qt-status; do sleep 1; done; '
                       'cat /tmp/m8-qt-sdk.log; test "$(cat /home/alice/m8-qt-status)" = 0', timeout=120)
    (work / 'qt-sdk.log').write_text(output + '\n')
    return 'passed'


def test_lock_screen(guest, password):
    run_as_user = PLASMA['run_as_alice']
    screensaver = ('gdbus call --session --dest org.freedesktop.ScreenSaver '
                   '--object-path /ScreenSaver --method org.freedesktop.ScreenSaver.')
    run_as_user(guest, screensaver + 'Lock')
    time.sleep(3)
    run_as_user(guest, screensaver + 'GetActive | grep true')
    guest.screenshot('locked.png')
    send_keys(guest.qmp, ['shift'])
    time.sleep(1)
    send_keys(guest.qmp, [*password, 'ret'])
    time.sleep(3)
    run_as_user(guest, screensaver + 'GetActive | grep false')
    guest.screenshot('unlocked.png')
    return 'passed'


def test_chinese_input(guest):
    run_as_user = PLASMA['run_as_alice']
    shell = 'read -r text; printf "%s\\n" "$text" > "$HOME/m8-ime-input"'
    run_as_user(guest, 'QT_QPA_PLATFORM=wayland nohup konsole --nofork -e /bin/sh -c '
                + shlex.quote(shell) + ' >/tmp/m8-ime.log 2>&1 &')
    time.sleep(3)
    run_as_user(guest, 'fcitx5-remote --check && fcitx5-remote -o && fcitx5-remote -s pinyin')
    send_keys(guest.qmp, [*'nihao'])
    guest.screenshot('pinyin-candidates.png')
    send_keys(guest.qmp, ['spc', 'ret'])
    output = guest.run('sleep 1; grep -Fx 你好 /home/alice/m8-ime-input')
    run_as_user(guest, 'fcitx5-remote -c')
    return output


def test_virt_manager(guest):
    run_as_user = PLASMA['run_as_alice']
    run_as_user(guest, 'virsh -c qemu:///system list --all')
    run_as_user(guest, 'GDK_BACKEND=wayland nohup virt-manager --no-fork --connect qemu:///system '
                '>/tmp/m8-virt-manager.log 2>&1 &')
    time.sleep(5)
    run_as_user(guest, 'busctl --user status org.virt-manager.virt-manager')
    guest.screenshot('virt-manager.png')
    send_keys(guest.qmp, [('ctrl', 'n')])
    time.sleep(1)
    guest.screenshot('virt-manager-after-input.png')
    send_keys(guest.qmp, ['esc'])
    return 'screenshots captured'


def test_appimage(guest):
    run_as_user = PLASMA['run_as_alice']
    run_as_user(guest, 'GDK_BACKEND=wayland APPIMAGE_TEST_RESULT="$HOME/m8-appimage-input" '
                'APPIMAGE_TEST_TIMEOUT=20 nohup /mnt/m8-fixtures/M8-Probe.AppImage '
                '>/tmp/m8-appimage.log 2>&1 &')
    time.sleep(4)
    guest.screenshot('appimage.png')
    send_keys(guest.qmp, ['spc'])
    return guest.run('sleep 1; cat /tmp/m8-appimage.log; '
                     'grep -x APPIMAGE_PROBE_FUSE=1 /tmp/m8-appimage.log && '
                     'grep -x APPIMAGE_PROBE_BACKEND=GdkWaylandDisplay /tmp/m8-appimage.log && '
                     'grep -x 12 /home/alice/m8-appimage-input')


def test_flatpak_portal(guest):
    run_as_user = PLASMA['run_as_alice']
    run_as_user(guest, '/mnt/m8-fixtures/install-flatpak-fixture.sh', timeout=150)
    run_as_user(guest, 'nohup flatpak run --user --env=GTK_USE_PORTAL=1 '
                '--env=FONTCONFIG_FILE=/usr/share/fontconfig/fonts.conf org.openwrt.M7Portal '
                '"$HOME/m8-portal-private" >/tmp/m8-flatpak-portal.log 2>&1 &')
    time.sleep(5)
    guest.screenshot('kde-file-chooser.png')
    service = run_as_user(guest, 'cat /tmp/m8-flatpak-portal.log; '
                          'busctl --user status org.freedesktop.impl.portal.desktop.kde')
    send_keys(guest.qmp, ['ret'])
    output = guest.run('sleep 3; cat /tmp/m8-flatpak-portal.log; '
                       'grep -x UNAUTHORIZED_FILE_HIDDEN=true /tmp/m8-flatpak-portal.log && '
                       'grep -Fx flatpak-portal-grant-passed /home/alice/Documents/flatpak-authorized.txt')
    return {'service': service, 'output': output}


def start_rdp(guest):
    run_as_user = PLASMA['run_as_alice']
    password = 'RdpTest-' + secrets.token_hex(8)
    guest.run(f'printf "%s\\n" {shlex.quote(password)} | desktop-rdp-setup alice --session plasma --password-stdin')
    PLASMA['wait_desktop_ready'](guest, 'plasma')
    run_as_user(guest, 'systemctl --user restart app-org.kde.krdpserver.service')
    guest.run('for attempt in $(seq 1 35); do '
              'if ss -ltnp | grep -E ":3389 .*krdpserver"; then exit 0; fi; sleep 1; done; '
              'ss -ltnp; journalctl --no-pager -b _UID=1000 -n 100; exit 1', timeout=60)
    marker = 'OpenWrt Plasma 剪贴板 ' + secrets.token_hex(6)
    run_as_user(guest, f'printf %s {shlex.quote(marker)} | wl-copy')
    return password, marker


def smoke_rdp(guest, work, peer):
    password, marker = start_rdp(guest)
    finish = track_link('rdp', guest, peer)
    result = PLASMA['test_freerdp_client'](work, peer, password, marker)
    for field in ('connected', 'graphics_received', 'clipboard_match'):
        if not result[field]:
            step('KRdp failed ' + field)
            raise RuntimeError(f'KRdp session missing {field}')
    finish()
    return result


def test_audio_and_rdp(guest, work, peer):
    run_as_user = PLASMA['run_as_alice']
    guest.run('desktop-audio-setup alice')
    tone = (
        'import math, struct, wave; '
        'frames = b"".join(struct.pack("<h", int(8192 * math.sin(2 * math.pi * 440 * i / 48000))) '
        'for i in range(48000)); '
        'audio = wave.open("/tmp/m8-tone.wav", "wb"); '
        'audio.setparams((1, 2, 48000, 0, "NONE", "not compressed")); '
        'audio.writeframes(frames * 20); audio.close()'
    )
    output = run_as_user(guest, 'python3 -c ' + shlex.quote(tone)
                         + ' && wpctl status && timeout 30 pw-play /tmp/m8-tone.wav', timeout=45)
    (work / 'pipewire.log').write_text(output + '\n')
    password, marker = start_rdp(guest)
    results = {}
    for attempt in ('initial', 'reconnect'):
        attempt_dir = work / ('rdp-' + attempt)
        attempt_dir.mkdir()
        input_text = secrets.token_hex(6)
        output_path = '$HOME/m8-rdp-' + attempt
        shell = f'read -r marker; printf "%s\\n" "$marker" > "{output_path}"; sleep 3'
        run_as_user(guest, 'QT_QPA_PLATFORM=wayland nohup konsole --nofork -e /bin/sh -c '
                    + shlex.quote(shell) + ' >/tmp/m8-rdp-konsole.log 2>&1 &')
        # Keep the Wayland selection unchanged across connections.
        run_as_user(guest, f'test "$(wl-paste -n)" = {shlex.quote(marker)} || exit 1; '
                    'nohup pw-play /tmp/m8-tone.wav >/tmp/m8-rdp-audio.log 2>&1 &')
        finish_rdp = track_link('rdp' if attempt == 'initial' else 'rdp-reconnect', guest, peer)
        result = PLASMA['test_freerdp_client'](attempt_dir, peer, password, marker, input_text)
        finish_rdp()
        log = (attempt_dir / 'xfreerdp3.log').read_text(errors='replace').lower()
        if not (result['connected'] and result['screenshot'] and result['clipboard_match']
                and 'rdpsnd_recv_wave' in log):
            raise RuntimeError(f'Incomplete KRdp client result for {attempt}, see {attempt_dir}')
        guest.run(f'test "$(cat /home/alice/m8-rdp-{attempt})" = {shlex.quote(input_text)}')
        result['konsole_input'] = input_text
        results[attempt] = result
    return results


def test_luci_restart(guest, peer, password):
    login = PLASMA['luci_login']
    rpc = PLASMA['luci_rpc']
    finish_luci = track_link('luci', guest, peer)
    session = login(peer, password)
    status = rpc(peer, session, 'luci.desktop', 'status', {})['result']
    if status[0] != 0 or status[1]['active']['session'] != 'plasma' or not status[1]['runtime']['session_ready']:
        raise RuntimeError('LuCI did not report a running Plasma session')
    restart = rpc(peer, session, 'luci.desktop', 'action', {'verb': 'restart'})['result']
    if restart[0] != 0 or not restart[1]['ok']:
        raise RuntimeError(f'LuCI failed to restart Plasma: {restart}')
    finish_luci()
    return PLASMA['wait_desktop_ready'](guest, 'plasma')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--smoke', action='store_true', help='Check Plasma startup and one remote session')
    parser.add_argument('--fixtures', type=Path, help='read-only ext4 disk with graphical test fixtures')
    args = parser.parse_args()
    image = args.image.resolve(strict=True)
    work = args.work.resolve()
    work.mkdir(parents=True)
    fixture_disk = args.fixtures or work.parent / 'm8-application-fixtures' / 'fixtures.ext4'
    password = 'plasmatest' + secrets.token_hex(8)
    lan_port = PLASMA['free_port']()
    with tempfile.TemporaryDirectory(prefix='openwrt-m8-') as path:
        runtime = Path(path)
        backing = runtime / 'openwrt.img'
        disk = runtime / 'overlay.qcow2'
        extract_base(image, backing)
        subprocess.run([
            'qemu-img', 'create', '-q', '-f', 'qcow2', '-F', 'raw',
            '-b', str(backing), str(disk),
        ], check=True)
        netargs = PLASMA['desktop_network'](lan_port)
        extra = [
            '-device', 'qemu-xhci', '-device', 'usb-kbd', '-device', 'usb-tablet',
            '-audiodev', 'driver=none,id=testaudio', '-device', 'intel-hda',
            '-device', 'hda-duplex,audiodev=testaudio',
        ]
        fixture_tests = ()
        if not args.smoke and fixture_disk.is_file():
            extra.extend([
                '-drive', f'if=none,id=fixtures,format=raw,readonly=on,file={fixture_disk.resolve()}',
                '-device', 'virtio-blk-pci,drive=fixtures',
            ])
            fixture_tests = (('appimage', test_appimage, ()), ('flatpak_portal', test_flatpak_portal, ()))
        guest = PLASMA['DesktopGuest']('m8-plasma', work, runtime, disk, None, netargs, extra, virgl=False)
        peer = None
        try:
            peer = PLASMA['desktop_peer'](work, runtime, lan_port, base=backing)
            guest.run('useradd -U -u 1000 -m alice && '
                      f'printf "%s\\n" {shlex.quote("alice:" + password)} | chpasswd && '
                      f'printf "%s\\n" {shlex.quote("root:" + password)} | chpasswd && '
                      'virt-manager-setup alice && uci set desktop.main.session=plasma && desktop-setup alice', timeout=90)
            if args.smoke:
                step('Plasma startup and RDP')
                PLASMA['wait_desktop_ready'](guest, 'plasma')
                results = {'rdp': smoke_rdp(guest, work, peer)}
                (work / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
                return
            results = {'desktop': test_desktop(guest, work)}
            failed = []
            if fixture_tests:
                guest.run('install -d -m 0755 /mnt/m8-fixtures && mount -t ext4 -o ro /dev/vdb /mnt/m8-fixtures')
            for name, check, arguments in (
                ('local_apps', test_local_apps, ()),
                ('qt_sdk', test_qt_sdk, (work,)),
                ('lock_screen', test_lock_screen, (password,)),
                ('chinese_input', test_chinese_input, ()),
                ('virt_manager', test_virt_manager, ()),
                *fixture_tests,
                ('rdp', test_audio_and_rdp, (work, peer)),
                ('luci_restart', test_luci_restart, (peer, password)),
            ):
                try:
                    step('Plasma ' + name)
                    results[name] = check(guest, *arguments)
                except Exception as error:
                    failed.append(name)
                    results[name] = {'error': str(error)}
                (work / 'results.json').write_text(json.dumps(results, indent=2, ensure_ascii=False) + '\n')
        except (RuntimeError, TimeoutError):
            diagnostics = guest.run(
                'journalctl --no-pager -b -u openwrt-keyring-setup-1000.service; '
                'journalctl --no-pager -b _UID=1000 -n 100; '
                'command -v gdbus || :; ls -l /home/alice/.local/share/keyrings || :; '
                'systemctl --no-pager --failed; true', timeout=30,
            )
            (work / 'desktop-failure.log').write_text(diagnostics + '\n')
            raise
        finally:
            if peer:
                peer.close(discard=True)
            guest.close(discard=True)
    (work / 'results.json').write_text(json.dumps(results, indent=2, ensure_ascii=False) + '\n')
    if failed:
        step('Plasma failed: ' + ', '.join(failed))
        raise RuntimeError(f'Some desktop checks failed, see {work / "results.json"}')
    print('Passed native Plasma desktop, Konsole input, Qt SDK and KRdp client checks')


if __name__ == '__main__':
    main()
