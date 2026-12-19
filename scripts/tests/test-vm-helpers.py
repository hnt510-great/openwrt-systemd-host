#!/usr/bin/env python3
"""Check host-side VM helpers without starting a guest."""
import gzip
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock

from vm_helpers import alternate_kernel, extract_base


class VmHelpers(unittest.TestCase):
    def test_same_kernel_family(self):
        names = ('linux-image-amd64\nlinux-image-7.3.5-70-openwrt\n'
                 'linux-image-7.3.9-106-amd64\nlinux-image-7.3.9-107-amd64\n')
        self.assertEqual(alternate_kernel('7.3.9-106-amd64', names), '7.3.9-107-amd64')
        with self.assertRaisesRegex(ValueError, 'second kernel'):
            alternate_kernel('7.3.5-70-openwrt', names)

    def test_kernel_fixture_prefers_active_generation_then_newest(self):
        names = ('linux-image-7.3.8-99-amd64\nlinux-image-7.3.9-107-amd64\n'
                 'linux-image-7.3.8-105-amd64\nlinux-image-7.3.9-106-amd64\n')
        running = '7.3.9-107-amd64'
        self.assertEqual(alternate_kernel(running, names, '7.3.8-105-amd64'), '7.3.8-105-amd64')
        for preferred in (None, running, '7.3.9-108-openwrt'):
            self.assertEqual(alternate_kernel(running, names, preferred), '7.3.9-106-amd64')
        with self.assertRaisesRegex(ValueError, 'Active kernel'):
            alternate_kernel(running, names, '7.3.8-104-amd64')

    def test_apk_replay_uses_a_range_of_sizes(self):
        packages = runpy.run_path(str(Path(__file__).with_name('test-apk-transaction-vm.py')))['packages']
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            installed = [(f'tool{i}', '1') for i in range(1, 9)]
            for size, (name, version) in enumerate(installed, 1):
                (repo / f'{name}-{version}.apk').write_bytes(bytes(size))
            self.assertEqual(packages(installed, repo, 4), ['tool8', 'tool6', 'tool4', 'tool2', 'rpcd'])
            self.assertEqual(len(packages(installed, repo, 80)), 9)

    def test_apk_replay_requires_offline_evidence_from_this_boot(self):
        probe = runpy.run_path(str(Path(__file__).with_name('test-apk-transaction-vm.py')))['offline_resume']
        vm = Mock()
        offline = 'apk-resume: finishing the interrupted transaction offline from the journal\n'
        online = 'apk-resume: finishing the interrupted transaction from the configured repositories\n'
        progress = ''.join(f'({i}/81) Reinstalling tool{i}\n' for i in range(1, 82))
        vm.run.return_value = (0, offline + progress)
        self.assertTrue(probe(vm)[0])
        command = vm.run.call_args.args[0]
        self.assertIn('journalctl -b -u apk-resume.service', command)
        self.assertNotIn('tail', command)
        for result in [(0, online + progress), (0, progress), (1, offline)]:
            vm.run.return_value = result
            self.assertFalse(probe(vm)[0])

    def test_sparse_image_preserves_trailing_zeros(self):
        content = bytes(1024 * 1024) + b'data' + bytes(1024 * 1024 + 33)
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in [('image.gz', gzip.compress(content)), ('image', content)]:
                image = Path(tmp) / name
                image.write_bytes(data)
                base = Path(tmp) / (name + '.raw')
                extract_base(image, base)
                self.assertEqual(base.read_bytes(), content)
                self.assertEqual(base.stat().st_mode & 0o222, 0)


if __name__ == '__main__':
    unittest.main()
