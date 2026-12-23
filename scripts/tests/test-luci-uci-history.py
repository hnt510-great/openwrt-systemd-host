#!/usr/bin/env python3
"""Run the actual ucode backend with a stub CLI, preserving the command boundary."""
import json
from pathlib import Path
import unittest

from luci_backend import LuciBackendTest
from native_test import in_native

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'package/custom/luci-app-uci-history/root/usr/share/rpcd/ucode/luci.uci-history'


class BackendTest(LuciBackendTest):
    def setUp(self):
        self.setup_backend(SOURCE, '/usr/sbin/uci-history', large_size=1_100_000,
                           error_code=3, error_message='Conflict')

    def test_fixed_methods_and_argv(self):
        for method in ('status', 'log'):
            self.assertTrue(self.call(method)['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'log', '--limit', '100'])
        self.assertTrue(self.call('diff', revision='12', format='unified', config='network')['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'diff', '12', '--format', 'unified', '--config', 'network'])
        self.assertTrue(self.call('restore', revision='12', configs=['network', 'dhcp'], timeout=90, dry_run=True)['ok'])
        self.assertEqual(json.loads(self.calls.read_text()), ['--json', 'restore', '12', '--config', 'network', '--config', 'dhcp', '--timeout', '90', '--dry-run'])
        for method in ('confirm', 'abort'):
            self.assertTrue(self.call(method, id='a' * 32)['ok'])
            self.assertEqual(json.loads(self.calls.read_text()), ['--json', method, '--id', 'a' * 32])

    def test_reject_injection_and_empty_restore(self):
        for revision in ('1;reboot', '1\n', '-1', '$(id)', '1' * 17, None):
            self.assertFalse(self.call('diff', revision=revision, format='uci', config='')['ok'])
        for configs in ([], ['network;id'], ['network\n'], ['--show-secrets'], 'network', [None], ['a'] * 129):
            self.assertFalse(self.call('restore', revision='1', configs=configs, timeout=90, dry_run=False)['ok'])
        for timeout in (0, 86401, '90'):
            self.assertFalse(self.call('restore', revision='1', configs=['network'], timeout=timeout, dry_run=False)['ok'])
        self.assertFalse(self.call('confirm', id='bad')['ok'])
        self.assertFalse(self.calls.exists())

    def test_cap_invalid_and_failure(self):
        self.check_cli_failures(3)

    def test_acl_separates_write(self):
        acl = json.loads((SOURCE.parent.parent / 'acl.d/luci-app-uci-history.json').read_text())['luci-app-uci-history']
        self.assertEqual(acl['read']['ubus']['luci.uci-history'], ['status', 'log', 'diff'])
        self.assertEqual(acl['write']['ubus']['luci.uci-history'], ['restore', 'confirm', 'abort'])


if __name__ == '__main__':
    in_native('ucode', 'ucode-mod-fs', inputs=('package/custom/luci-app-uci-history',))
    unittest.main()
