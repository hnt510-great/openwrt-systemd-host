#!/usr/bin/env python3
"""Smoke check the local APK index with the native host public key."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from native_test import APK, HOST, REPO


class NativeRepository(unittest.TestCase):
    def test_signed_index(self):
        with tempfile.TemporaryDirectory() as keys:
            shutil.copyfile(HOST / 'keys/public-key.pem', Path(keys) / 'public-key.pem')
            subprocess.run([APK, 'verify', '--keys-dir', keys, REPO / 'packages.adb'], check=True)
        self.assertTrue(any(REPO.glob('*.apk')), f'No APKs under {REPO}')


if __name__ == '__main__':
    unittest.main()
