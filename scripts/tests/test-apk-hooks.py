#!/usr/bin/env python3
"""Exercise APK event dispatch without touching installed services."""
import os
import subprocess
import unittest

from native_test import ROOT


class ApkHooks(unittest.TestCase):
    def test_event_dispatch(self):
        for hook, program, calls in (
            ('lan-apk-feeds/files/lan-apk-feeds.hook', 'lan-apk-feeds-sync',
             {'post-commit': 'lan-apk-feeds-sync'}),
            ('uci-history/files/apk.hook', 'uci-history',
             {'pre-commit': 'uci-history --json hint --event apk',
              'post-commit': 'uci-history --json snapshot --source apk'}),
        ):
            source = (ROOT / 'package/custom' / hook).read_text()
            executable = f'/usr/sbin/{program}'
            self.assertIn(executable, source)
            stubbed = source.replace(executable, f'echo {program}')
            for offline in ('', '/offline'):
                for event in ('pre-commit', 'post-commit', 'post-commit', 'unknown'):
                    with self.subTest(hook=hook, offline=offline, event=event):
                        result = subprocess.run(['sh', '-c', stubbed, hook, event],
                                                env=dict(os.environ, IPKG_INSTROOT=offline),
                                                check=True, capture_output=True, text=True)
                        self.assertEqual(result.stdout.strip(), '' if offline else calls.get(event, ''))


if __name__ == '__main__':
    unittest.main()
