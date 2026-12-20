#!/usr/bin/env python3
"""Exercise APK event dispatch without touching installed services."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from native_test import ROOT


class ApkHooks(unittest.TestCase):
    def test_retry_only_failed_management_during_boot(self):
        files = ROOT / 'package/custom/apk-transaction-guard/files'
        service = (files / 'apk-resume.service').read_text()
        self.assertIn('ExecStartPost=/usr/libexec/apk-resume-boot\n', service)
        with tempfile.TemporaryDirectory() as tmp:
            systemctl = Path(tmp) / 'systemctl'
            systemctl.write_text('''#!/bin/sh
case "$1" in
    is-active) test "$3" != "$INACTIVE" ;;
    list-jobs) printf '%s\\n' "$JOBS" ;;
    *) echo "$@" >>"$CALLS"; exit "$STATUS" ;;
esac
''')
            systemctl.chmod(0o755)
            calls = Path(tmp) / 'calls'
            boot = '  31 multi-user.target start waiting'
            for unit, jobs, status, retry in (
                    ('', boot, 0, False),
                    ('openwrt-ubusd.service', '', 0, False),
                    ('openwrt-procd.service', '  33 multi-user.target stop waiting', 0, False),
                    ('openwrt-ubusd.service', boot, 0, True),
                    ('openwrt-procd.service', boot, 0, True),
                    ('openwrt-ubusd.service', boot, 1, True)):
                with self.subTest(unit=unit, jobs=jobs, status=status):
                    calls.write_text('')
                    env = dict(os.environ, PATH=tmp + os.pathsep + os.environ['PATH'],
                               JOBS=jobs, INACTIVE=unit, CALLS=str(calls), STATUS=str(status))
                    result = subprocess.run(['sh', files / 'apk-resume-boot'], env=env, capture_output=True)
                    self.assertEqual(result.returncode, status)
                    expected = []
                    if retry:
                        expected.append('reset-failed openwrt-ubusd.service openwrt-procd.service')
                        if not status:
                            expected.append('--no-block --job-mode=fail start multi-user.target')
                    self.assertEqual(calls.read_text().splitlines(), expected)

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
