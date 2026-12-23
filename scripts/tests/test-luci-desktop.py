#!/usr/bin/env python3
"""Run the actual luci.desktop ucode backend with a stub desktop-ctl CLI."""
import json
from pathlib import Path
import unittest

from luci_backend import LuciBackendTest
from native_test import in_native

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'package/custom/luci-app-desktop/root/usr/share/rpcd/ucode/luci.desktop'


class LuciDesktopBackendTest(LuciBackendTest):
    def setUp(self):
        self.setup_backend(SOURCE, '/usr/sbin/desktop-ctl', large_size=600_000,
                           error_code=2, error_message='Unavailable')

    def test_valid_methods_and_argv(self):
        self.assertTrue(self.call('status')['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'status'])

        self.assertTrue(self.call('logs', lines=50)['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'logs', '--lines', '50'])

        for verb in ('start', 'stop', 'restart', 'reload'):
            self.assertTrue(self.call('action', verb=verb)['ok'])
            self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'action', verb])

        self.assertTrue(self.call('switch', session='plasma-wayland_1')['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'switch', '--session', 'plasma-wayland_1'])

        self.assertTrue(self.call('sync_boot')['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'sync-boot'])

        self.assertTrue(self.call('sync_sunshine')['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'sync-sunshine'])

    def test_rejects_injection_and_invalid_arguments(self):
        for verb in ('enable', 'disable', 'restart;id', '', None, 'start\n'):
            self.assertFalse(self.call('action', verb=verb)['ok'])
        for session in ('', '../gnome', 'gnome;id', '-bad', 'Upper', 'a' * 33, None):
            self.assertFalse(self.call('switch', session=session)['ok'])
        for lines in (0, -5, 201, '100'):
            self.assertFalse(self.call('logs', lines=lines)['ok'])
        self.assertFalse(self.calls.exists())

    def test_cap_invalid_and_error(self):
        self.check_cli_failures(2)

    def test_acl_separates_read_and_write(self):
        acl = json.loads((SOURCE.parent.parent / 'acl.d/luci-app-desktop.json').read_text())['luci-app-desktop']
        self.assertEqual(acl['read']['ubus']['luci.desktop'], ['status', 'logs'])
        self.assertEqual(acl['write']['ubus']['luci.desktop'], ['action', 'switch', 'sync_boot', 'sync_sunshine'])
        self.assertNotIn('file', acl['read'])
        self.assertNotIn('file', acl['write'])


if __name__ == '__main__':
    in_native('ucode', 'ucode-mod-fs', inputs=('package/custom/luci-app-desktop',))
    unittest.main()
