#!/usr/bin/env python3
"""Check the existing disk image and, when selected, its installer ISO."""
import json
import os
from pathlib import Path
import sys
import unittest

from native_test import IMAGES, ROOT, WORK

sys.path.insert(0, str(ROOT / 'scripts'))
from native_build.hashing import sha256_file


class NativeMedia(unittest.TestCase):
    def test_selected_outputs(self):
        frozen = os.getenv('OPENWRT_FROZEN')
        effective = IMAGES / 'effective.config' if frozen else WORK / 'tmp/.effective.config'
        profile = Path(os.environ.get('OPENWRT_TEST_CONFIG', effective))
        selected = set(profile.read_text().splitlines())
        actual = set(effective.read_text().splitlines())
        # Router, router-dev and desktop differ in the installed compiler and ISO.
        for symbol in ('CONFIG_PACKAGE_gcc=y', 'CONFIG_INSTALLER_ISO_IMAGES=y'):
            self.assertEqual(symbol in selected, symbol in actual, f'{profile} differs from {effective} for {symbol}')
        manifest = IMAGES / 'openwrt-x86-64-generic-squashfs-combined-efi.manifest.json'
        if frozen:
            manifest = IMAGES / 'image-manifest.json'
        data = json.loads(manifest.read_text())
        if frozen:
            bundle = json.loads((IMAGES / 'manifest.json').read_text())
            self.assertEqual(data['repo_index_sha256'], bundle['index_sha256'])
            self.assertEqual(data['kernel_manifest_sha256'], bundle['files']['kernel-manifest.json'])
            self.assertEqual(data['public_key_sha256'], bundle['public_key_sha256'])
        self.assertEqual(data['config_sha256'], sha256_file(effective))
        self.assertEqual(sha256_file(IMAGES / Path(data['image_path']).name), data['image_sha256'])
        if 'CONFIG_INSTALLER_ISO_IMAGES=y' in selected:
            iso = data['installer_iso']
            self.assertEqual(sha256_file(IMAGES / Path(iso['path']).name), iso['sha256'])


if __name__ == '__main__':
    unittest.main()
