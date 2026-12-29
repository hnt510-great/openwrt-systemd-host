#!/usr/bin/env python3
"""Small end-to-end checks of selection, execution and Jenkins results."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

spec = importlib.util.spec_from_file_location('runner', Path(__file__).with_name('run-host-tests.py'))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class HostRunner(unittest.TestCase):
    def test_inventory_and_isolation(self):
        self.assertEqual(runner.verify_inventory(), [])
        suites = runner.resolve_suites(['all', 'native,luci'], False)
        commit = runner.selected_tests(suites, 'commit')
        artifact = runner.selected_tests(suites, 'artifact')
        names = [name for _, name in commit + artifact]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn('test-uci-history.py', names)
        for groups in (runner.OPTIONAL, runner.NON_HOST_TESTS):
            for excluded in groups.values():
                self.assertTrue(set(names).isdisjoint(excluded))

    def test_profile_media(self):
        for profile, path in runner.PROFILES.items():
            config = set(path.read_text().splitlines())
            iso = 'CONFIG_INSTALLER_ISO_IMAGES=y' in config
            keyring = bool({'CONFIG_PACKAGE_gnome-keyring=y', 'CONFIG_PACKAGE_gnome-keyring=m'} & config)
            for apk_only in (True, False):
                with self.subTest(profile=profile, apk_only=apk_only):
                    tests = runner.selected_tests(runner.ACTIVE_SUITES, 'artifact', config, apk_only)
                    names = {name for _, name in tests}
                    self.assertIn('test-native-repository.py', names)
                    self.assertEqual('test-installer-artifacts.py' in names, iso and not apk_only)
                    self.assertEqual('test-native-media.py' in names, not apk_only)
                    self.assertEqual('test-gnome-keyring.py' in names, keyring)

    def test_full_profile_preview(self):
        for gate, checks in [('artifact', ('test-installer-artifacts.py', 'test-gnome-keyring.py')),
                             ('vm', ('[vm] plasma', '[vm] iso', '[vm] components',
                                     '[guest] test-native-kernel-guest.sh'))]:
            with self.subTest(gate=gate):
                result = subprocess.run([sys.executable, '-B', runner.__file__, '--gate', gate,
                                         '--profile', 'full', '--list'], text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = {line.strip() for line in result.stdout.splitlines()}
                for check in checks:
                    self.assertIn(check, lines)

    def test_skips_and_xml(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runner, 'TESTS_DIR', Path(tmp)):
            def run(name, source):
                (Path(tmp) / name).write_text(source)
                result = runner.run_one('test', name, 5)
                runner.enforce_required(result)
                return result

            source = """import unittest
class Cases(unittest.TestCase):
    def test_optional(self):
        self.skipTest('host whiptail absent')
    def test_required(self):
        pass
unittest.main()
"""
            results = [run('test-openwrt-installer.py', source),
                       run('test-required.py', source),
                       run('test-empty.py', 'import unittest; unittest.main()'),
                       run('test-bad.sh', r"printf 'bad <&>\001'; exit 7"),
                       run('test-ok.sh', 'exit 0')]
            self.assertEqual([r['status'] for r in results], ['PARTIAL', 'FAIL', 'FAIL', 'FAIL', 'PASS'])
            report = Path(tmp) / 'reports/results.xml'
            runner.write_junit(report, results, 1.0)
            xml = ET.parse(report).getroot()
            self.assertEqual(xml.get('failures'), '3')
            self.assertEqual(xml.get('skipped'), '1')
            self.assertEqual(xml.find("testcase[@name='test-bad.sh']/failure").text, 'bad <&>')

    def test_timeout(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runner, 'TESTS_DIR', Path(tmp)):
            (Path(tmp) / 'slow.sh').write_text('sleep 10')
            result = runner.run_one('test', 'slow.sh', 0.1)
            self.assertEqual(result['returncode'], 124)
            self.assertIn('TIMEOUT', result['output'])


if __name__ == '__main__':
    unittest.main()
