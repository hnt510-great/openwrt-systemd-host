#!/usr/bin/env python3
"""Exercise listener validation and the GNOME session environment without a VM."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / 'package/custom/openwrt-desktop/files'


class DesktopRdpConfiguration(unittest.TestCase):
    def test_listener_boundaries(self):
        script = '. "$1"; logger() { :; }; desktop_validate_rdp "$2"'
        for port, valid in [('3389', True), ('1024', True), ('65535', True),
                            ('1023', False), ('65536', False), ('', False),
                            ('3389;touch bad', False), ('-1', False)]:
            with self.subTest(port=port):
                result = subprocess.run(['sh', '-c', script, 'test',
                                         str(FILES / 'desktop-common.sh'), port],
                                        capture_output=True)
                self.assertEqual(result.returncode == 0, valid)

    def test_display_mode_validation(self):
        script = '. "$1"; logger() { :; }; desktop_validate_mode "$2"'
        for mode, valid in [('preferred', True), ('1280x720', True),
                            ('1920x1080@60', True), ('1280x720@0', False),
                            ('1280x720@241', False), ('0x720', False),
                            ('1280x720\n[rdp]', False), ('1280x720;bad', False)]:
            with self.subTest(mode=mode):
                result = subprocess.run(['sh', '-c', script, 'test',
                                         str(FILES / 'desktop-common.sh'), mode],
                                        capture_output=True)
                self.assertEqual(result.returncode == 0, valid)

    def test_gnome_session_sanitizes_inherited_environment_and_requires_keyring(self):
        import socket
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            binary = tmp / 'bin'
            binary.mkdir()
            launch = binary / 'gnome-session'
            recording = tmp / 'session.json'
            launch.write_text('#!/usr/bin/env python3\nimport json,os,sys\n'
                              'with open(os.environ["SESSION_OUTPUT"], "w") as output:\n'
                              '    json.dump([sys.argv[1:], dict(os.environ)], output)\n')
            launch.chmod(0o755)
            for name, body in [('systemctl', 'exit 0'),
                               ('id', 'echo 1000'),
                               ('keyring', 'exit "${KEYRING_FAILURE:-0}"')]:
                path = binary / name
                path.write_text('#!/bin/sh\n' + body + '\n')
                path.chmod(0o755)
            # A real Unix socket satisfies the launcher readiness condition,
            # while all service operations are isolated by the PATH stubs.
            bus = socket.socket(socket.AF_UNIX)
            self.addCleanup(bus.close)
            bus.bind(str(tmp / 'bus'))
            sessions_dir = tmp / 'sessions.d'
            sessions_dir.mkdir()
            (sessions_dir / 'gnome').write_text(
                (FILES / 'sessions.d/gnome').read_text()
                .replace('/usr/bin/gnome-session', str(launch))
                .replace('/usr/libexec/desktop-keyring-unlock', str(binary / 'keyring')))
            common = tmp / 'desktop-common.sh'
            common.write_text(
                (FILES / 'desktop-common.sh').read_text()
                .replace('DESKTOP_SESSIONS_DIR=/usr/libexec/openwrt-desktop/sessions.d',
                         f'DESKTOP_SESSIONS_DIR={sessions_dir}')
                .replace('DESKTOP_SESSION_REQUIRE_ROOT=1', 'DESKTOP_SESSION_REQUIRE_ROOT=0'))
            user_setup = binary / 'user-setup'
            user_setup.write_text('#!/bin/sh\nexit 0\n')
            user_setup.chmod(0o755)
            script = (FILES / 'desktop-session').read_text()
            script = script.replace('/usr/libexec/desktop-common.sh', str(common))
            script = script.replace('/usr/libexec/desktop-user-setup', str(user_setup))
            path = tmp / 'session'
            path.write_text(script)
            base_env = dict(os.environ, PATH=str(binary) + ':' + os.environ['PATH'],
                            HOME=str(tmp), USER='alice', XDG_RUNTIME_DIR=str(tmp),
                            XDG_CONFIG_HOME=str(tmp / '.config'),
                            XDG_DATA_HOME=str(tmp / '.local/share'),
                            DBUS_SESSION_BUS_ADDRESS=f'unix:path={tmp}/bus',
                            OPENWRT_DESKTOP_SESSION='gnome', SESSION_OUTPUT=str(recording))
            for failure, module, cache in [('1', 'fcitx', 'old-module'),
                                           ('0', 'fcitx', 'old-module'),
                                           ('0', 'legacy', '/obsolete/cache')]:
                with self.subTest(keyring_failure=failure, module=module):
                    inherited = dict(WAYLAND_SOCKET='9999', GTK_IM_MODULE=module,
                                     GTK_IM_MODULE_FILE=cache, LIBSEAT_BACKEND='seatd')
                    recording.unlink(missing_ok=True)
                    result = subprocess.run(['sh', str(path)],
                                            env=dict(base_env, KEYRING_FAILURE=failure, **inherited),
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, failure == '0', result.stderr)
                    if failure == '1':
                        self.assertFalse(recording.exists(), 'GNOME started after keyring failure')
                    else:
                        args, actual = json.loads(recording.read_text())
                        self.assertEqual(args, ['--session=gnome'])
                        self.assertEqual(actual['XDG_CURRENT_DESKTOP'], 'GNOME')
                        self.assertEqual(actual['XDG_SESSION_TYPE'], 'wayland')
                        for name in inherited:
                            self.assertNotIn(name, actual)

    def test_credential_password_stays_on_stdin(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            binary = tmp / 'bin'
            binary.mkdir()
            tool = binary / 'grdctl'
            tool.write_text('#!/usr/bin/env python3\nimport json,os,sys\n'
                            'if sys.argv[1:3]==["rdp","set-credentials"]:\n'
                            ' open(os.environ["CREDENTIAL_CAPTURE"],"w").write('
                            'json.dumps([sys.argv[1:],sys.stdin.read()]))\n')
            tool.chmod(0o755)
            for name, body in [('id', 'case "$1" in -u) echo 1000;; -un) echo alice;; esac'),
                               ('uci', 'echo 3389'), ('gsettings', 'exit 0'), ('gdbus', 'exit 1')]:
                tool = binary / name
                tool.write_text('#!/bin/sh\n' + body + '\n')
                tool.chmod(0o755)
            capture = tmp / 'capture.json'
            env = dict(os.environ, PATH=str(binary) + ':' + os.environ['PATH'],
                       HOME=str(tmp),
                       XDG_CONFIG_HOME=str(tmp / '.config'),
                       XDG_DATA_HOME=str(tmp / '.local/share'),
                       XDG_RUNTIME_DIR=str(tmp),
                       DBUS_SESSION_BUS_ADDRESS=f'unix:path={tmp}/bus',
                       USER='alice', CREDENTIAL_CAPTURE=str(capture))
            fixture = 'fixture-only-password'
            script = tmp / 'configure'
            script.write_text(
                (FILES / 'desktop-rdp-configure').read_text()
                .replace('/sbin/uci', str(binary / 'uci'))
                .replace('/run/user/$(id -u)', str(tmp)))
            subprocess.run(['sh', str(script)],
                           input=fixture + '\n', text=True, env=env,
                           capture_output=True, check=True)
            args, data = json.loads(capture.read_text())
            self.assertEqual(args, ['rdp', 'set-credentials', 'alice'])
            self.assertEqual(data, fixture + '\n')
            self.assertNotIn(fixture, args)


if __name__ == '__main__':
    unittest.main()
