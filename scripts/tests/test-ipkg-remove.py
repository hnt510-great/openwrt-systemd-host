#!/usr/bin/env python3
"""ipkg-remove must match the APK package name, not just a digit after the dash."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

TREE = Path(__file__).resolve().parents[2]
APK = TREE / 'staging_dir/host/bin/apk'
SCRIPT = TREE / 'scripts/ipkg-remove'


@unittest.skipUnless(APK.is_file(), 'host apk tool not built')
class IpkgRemoveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ipkg-remove-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'root'
        self.root.mkdir()

    def package(self, name, version):
        path = Path(self.temp.name) / f'{name}-{version}.apk'
        subprocess.run([
            str(APK), 'mkpkg', '-I', f'name:{name}', '-I', f'version:{version}',
            '-I', 'arch:x86_64', '-I', 'description:test', '-F', str(self.root),
            '-o', str(path),
        ], check=True, stdout=subprocess.DEVNULL)
        return path

    def run_remove(self, source, files):
        env = {**os.environ, 'PATH': str(APK.parent) + os.pathsep + os.environ['PATH']}
        return subprocess.run(['bash', str(SCRIPT), source, *map(str, files)],
                              check=True, capture_output=True, text=True, env=env)

    def test_digit_prefixed_sibling_kmods_survive(self):
        own = self.package('kmod', '34.3-r1')
        ninep = self.package('kmod-9pnet', '1000.91.7.3.7-r1')
        acpi = self.package('kmod-acpi-video', '1000.91.7.3.7-r1')
        result = self.run_remove('kmod', [own, ninep, acpi])
        self.assertIn(f"removed '{own}'", result.stdout)
        self.assertFalse(own.exists())
        self.assertTrue(ninep.exists())
        self.assertTrue(acpi.exists())

    def test_abi_suffixed_package_is_removed_by_name(self):
        own = self.package('libfoo-1.2', '1.0-r1')
        other = self.package('libfoo-1.3', '1.0-r1')
        result = self.run_remove('libfoo-1.2', [own, other])
        self.assertIn(f"removed '{own}'", result.stdout)
        self.assertFalse(own.exists())
        self.assertTrue(other.exists())


if __name__ == '__main__':
    unittest.main()
