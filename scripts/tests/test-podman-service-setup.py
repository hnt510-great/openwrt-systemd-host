#!/usr/bin/env python3
"""Check dedicated-account enrollment without creating real accounts."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / 'package/custom/openwrt-podman-rootless/files/podman-service-setup'


class ServiceAccountTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = self.root / 'calls'
        self.home = self.root / 'containers'
        self.script = self.root / 'setup'
        self.script.write_text(HELPER.read_text()
                               .replace('/usr/sbin/', f'{self.root}/')
                               .replace('/run/systemd/system', str(self.root))
                               .replace('home=/home/', f'home={self.root}/'))
        self.tool('id', 'case "$*" in "-u") echo 0;; "-u containers") echo 1001;; '
                  '*) test "$EXISTS" = yes;; esac')
        self.tool('useradd', 'mkdir "$HOME/containers"')
        self.tool('podman-rootless-setup', 'exit "${ENROLL:-0}"')
        self.tool('loginctl', 'echo "${LINGER:-yes}"')
        self.tool('systemctl', ':')
        self.tool('nologin', 'exit 1')

    def tool(self, name, body):
        path = self.root / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "$HOME/calls"\n{body}\n')
        path.chmod(0o755)

    def setup_account(self, **options):
        env = dict(options, PATH=f'{self.root}:/usr/bin:/bin', HOME=str(self.root))
        return subprocess.run(['/bin/sh', str(self.script)], env=env, capture_output=True, text=True)

    def test_new_account(self):
        result = self.setup_account()
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.log.read_text()
        self.assertIn(f'useradd -U -m -d {self.home} -s {self.root}/nologin containers', log)
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertIn('podman-rootless-setup containers', log)
        self.assertIn('systemctl start user@1001.service podman-rootless-stop@1001.service', log)

    def test_no_takeover(self):
        self.assertNotEqual(self.setup_account(EXISTS='yes').returncode, 0)
        self.home.symlink_to(self.root / 'missing')
        self.assertNotEqual(self.setup_account().returncode, 0)
        self.assertNotIn('useradd', self.log.read_text())

    def test_failed_enrollment(self):
        self.assertNotEqual(self.setup_account(ENROLL='1').returncode, 0)
        self.assertNotIn('systemctl', self.log.read_text())

    def test_missing_linger(self):
        self.assertNotEqual(self.setup_account(LINGER='no').returncode, 0)
        self.assertNotIn('systemctl', self.log.read_text())


if __name__ == '__main__':
    unittest.main()
