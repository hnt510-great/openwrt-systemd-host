#!/usr/bin/env python3
"""Test explicit Sunshine capture selection without fallback to unsupported modes."""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Capture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.bin = self.path / 'bin'
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'],
                        XDG_RUNTIME_DIR=str(self.path), WAYLAND_DISPLAY='wayland-stale',
                        OPENWRT_DESKTOP_LAN_ADDRESS='192.0.2.1', OPENWRT_DESKTOP_OUTPUT='HDMI-A-1',
                        USER='alice', HOME=str(self.path))
        self.tool('id', 'case "$1" in -u) echo 1000;; -un) echo alice;; esac')
        self.tool('uci', 'case "$*" in *sunshine_capture*) printf "%s" "${CAPTURE:-}";; *) echo alice;; esac')
        self.socket = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.socket.close)
        self.socket.bind(str(self.path / 'wayland-1'))
        self.tool('systemctl', 'printf "WAYLAND_DISPLAY=wayland-1\\nXDG_CURRENT_DESKTOP=GNOME\\n"')
        self.tool('gdbus', 'printf "%s\\n" "$*" >> "$HOME/portal-calls"\necho "(<uint32 6>,)"')
        self.tool('sleep', 'exit 0')
        self.tool('record', 'printf "%s %s\\n" "$WAYLAND_DISPLAY" "$XDG_CURRENT_DESKTOP" >&2\n'
                  '/usr/bin/python3 -c \'import json,sys; print(json.dumps(sys.argv[1:]))\' "$@"')

        common = self.path / 'common'
        common.write_text('')
        source = (ROOT / 'package/custom/sunshine/files/sunshine-session').read_text()
        source = source.replace('/usr/libexec/desktop-common.sh', str(common))
        source = source.replace('/sys/class/drm', str(self.path / 'drm'))
        source = source.replace('/usr/bin/sunshine', str(self.bin / 'record'))
        self.script = self.path / 'sunshine-session'
        self.script.write_text(source)

    def tool(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)
        return path

    def run_session(self, mode):
        return subprocess.run(['sh', str(self.script)], env=dict(self.env, CAPTURE=mode),
                              capture_output=True, text=True, timeout=10)

    def test_sunshine_selection_and_no_fallback(self):
        for mode, valid in [('', True), ('kms', True), ('portal', True), ('weston', False), ('auto', False), ('portal\n[bad]', False)]:
            with self.subTest(mode=mode):
                result = self.run_session(mode)
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                if valid:
                    args = json.loads(result.stdout)
                    self.assertIn('capture=' + (mode or 'portal'), args)
                    self.assertIn('bind_address=192.0.2.1', args)
                    self.assertIn('upnp=disabled', args)
        calls = (self.path / 'portal-calls').read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(call.endswith('org.freedesktop.portal.ScreenCast version') for call in calls))

    def test_sunshine_gpu_probe_workaround_is_device_specific(self):
        drm = self.path / 'drm'
        drm.mkdir()
        cases = [([], False), ([('0x8086', '0x4e61')], True),
                 ([('0x8086', '0x1234')], False), ([('0x1002', '0x4e61')], False),
                 ([('0x8086', '0x4e61'), ('0x1002', '0x73ff')], False)]
        for devices, expected in cases:
            with self.subTest(devices=devices):
                for old in drm.glob('renderD*/device/*'):
                    old.unlink()
                for index, (vendor, device) in enumerate(devices):
                    path = drm / f'renderD{128 + index}' / 'device'
                    path.mkdir(parents=True, exist_ok=True)
                    (path / 'vendor').write_text(vendor + '\n')
                    (path / 'device').write_text(device + '\n')
                result = self.run_session('kms')
                self.assertEqual(result.returncode, 0, result.stderr)
                args = json.loads(result.stdout)
                self.assertEqual('hevc_mode=1' in args, expected)
                self.assertEqual('av1_mode=1' in args, expected)

    def test_waits_for_live_plasma_socket_and_portal(self):
        (self.path / 'pending').touch()
        self.tool('systemctl', '''
            if [ ! -e "$HOME/wayland-checked" ]; then
                touch "$HOME/wayland-checked"
                printf 'WAYLAND_DISPLAY=pending\nXDG_CURRENT_DESKTOP=KDE\n'
            else
                printf 'WAYLAND_DISPLAY=%s/wayland-1\nXDG_CURRENT_DESKTOP=KDE\n' "$HOME"
            fi
        ''')
        self.tool('gdbus', '''
            printf '%s\n' "$*" >> "$HOME/portal-calls"
            [ "$DBUS_SESSION_BUS_ADDRESS" = "unix:path=$HOME/bus" ] || exit 1
            if [ ! -e "$HOME/portal-checked" ]; then
                touch "$HOME/portal-checked"
                echo '(<uint32 0>,)'
            else
                echo '(<uint32 6>,)'
            fi
        ''')
        result = self.run_session('portal')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'{self.path}/wayland-1 KDE', result.stderr)
        self.assertEqual(len((self.path / 'portal-calls').read_text().splitlines()), 2)

    def test_unready_session_does_not_launch_sunshine(self):
        self.tool('gdbus', 'exit 1')
        result = self.run_session('portal')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('timed out waiting for the ScreenCast portal', result.stderr)
        self.assertEqual(result.stdout, '')

        self.tool('systemctl', 'echo WAYLAND_DISPLAY=wayland-1')
        result = self.run_session('kms')
        self.assertEqual(result.returncode, 0, result.stderr)

        self.tool('systemctl', 'exit 0')
        result = self.run_session('kms')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('timed out waiting for the Wayland session', result.stderr)
        self.assertEqual(result.stdout, '')

    def test_session_services_restart_only_after_lan_address_changes(self):
        bus = socket.socket(socket.AF_UNIX)
        self.addCleanup(bus.close)
        bus.bind(str(self.path / 'bus'))
        link = self.path / '.config/systemd/user/graphical-session.target.wants'
        link.mkdir(parents=True)
        (link / 'app-dev.lizardbyte.app.Sunshine.service').touch()
        env_file = self.path / '1000.env'
        env_file.write_text('OPENWRT_DESKTOP_LAN_ADDRESS=192.0.2.1\n')
        self.tool('id', 'echo 1000')
        self.tool('stat', 'echo 0')
        self.tool('systemctl', 'printf "%s\\n" "$*" >> "$HOME/unit-actions"')
        self.tool('sleep', '''
            if [ ! -e "$HOME/next-address" ]; then
                touch "$HOME/next-address"
                echo OPENWRT_DESKTOP_LAN_ADDRESS=192.0.2.2 > "$HOME/1000.env"
            else
                kill -TERM "$PPID"
            fi
        ''')
        source = (ROOT / 'package/custom/openwrt-desktop/files/desktop-session-services').read_text()
        source = source.replace('/run/openwrt-desktop', str(self.path))
        source = source.replace('/usr/libexec/', str(self.path) + '/')
        source = source.replace('/usr/lib/systemd/user/', str(self.path) + '/')
        script = self.path / 'desktop-session-services'
        script.write_text(source)
        result = subprocess.run(['sh', str(script)], capture_output=True, text=True, timeout=10,
                                env=dict(self.env, WAYLAND_DISPLAY='wayland-1', XDG_CONFIG_HOME=str(self.path / '.config')))
        self.assertEqual(result.returncode, 0, result.stderr)
        actions = (self.path / 'unit-actions').read_text().splitlines()
        self.assertEqual([line for line in actions if line.endswith(' sunshine.service')], [
            '--user start sunshine.service',
            '--user stop sunshine.service',
            '--user start sunshine.service',
            '--user stop sunshine.service',
        ])


if __name__ == '__main__':
    unittest.main()
