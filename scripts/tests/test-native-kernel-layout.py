#!/usr/bin/env python3
"""Kernel layout tests. M11_TEST_V1 enables the real signed migration matrix."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('native_kernel_track', ROOT / 'scripts/native-kernel-track.py')
TRACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TRACK)


class LayoutTests(unittest.TestCase):
    def test_backend_and_manifest_precedence(self):
        cmd = ['make', '-n', 'images', 'NATIVE_WORK_DIR=isolated',
               'NATIVE_CONFIG=configs/x86-64-native-router.config']
        result = subprocess.check_output(cmd, cwd=ROOT, text=True)
        self.assertIn(str(ROOT / 'isolated/kernel' / TRACK.MANIFEST_NAME), result)
        result = subprocess.check_output(cmd + ['NATIVE_KERNEL_MANIFEST=outside/custom.json'], cwd=ROOT,
                                         env=dict(os.environ, NATIVE_KERNEL_MANIFEST='env.json'), text=True)
        self.assertIn(str(ROOT / 'outside/custom.json'), result)
        self.assertNotEqual(subprocess.run(['make', '-n', 'images', 'NATIVE_KERNEL_BACKEND=other'],
                                          cwd=ROOT, capture_output=True).returncode, 0)

    def test_amd64_directory_follows_selected_config(self):
        with tempfile.TemporaryDirectory() as td:
            config = Path(td) / 'selected'
            config.write_text('CONFIG_NATIVE_AMD64_KERNEL=y\n')
            cmd = ['make', '-n', 'images', 'NATIVE_WORK_DIR=isolated', f'NATIVE_CONFIG={config}']
            self.assertIn(str(ROOT / 'isolated/kernel-amd64' / TRACK.MANIFEST_NAME),
                          subprocess.check_output(cmd, cwd=ROOT, text=True))
            self.assertIn(str(ROOT / 'custom' / TRACK.MANIFEST_NAME),
                          subprocess.check_output(cmd + ['NATIVE_KERNEL_DIR=custom'], cwd=ROOT, text=True))

    def test_phase_uses_parent_fifo(self):
        with tempfile.TemporaryDirectory() as td:
            fifo = Path(td) / 'jobs'
            auth = '--jobserver-auth=fifo:' + str(fifo)
            env = {}
            with patch.dict(os.environ, NATIVE_KERNEL_JOBSERVER=auth):
                self.assertEqual(TRACK.phase_parallelism(env, 4), ['-j4'])
                os.mkfifo(fifo)
                self.assertEqual(TRACK.phase_parallelism(env, 4), [])
                self.assertEqual(env['MAKEFLAGS'], '-j ' + auth)

    def test_interrupted_batch_restores_committed_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / TRACK.MANIFEST_NAME
            pending = path.with_name(path.name + '.pending')
            candidate = path.with_name(path.name + '.candidate')
            repo = root / 'repo'
            for first in (True, False):
                pending.write_text(json.dumps({'repo': str(repo)}))
                candidate.write_text('first' if first else 'second')
                with patch.object(TRACK, 'verify_assets', side_effect=lambda r, p, *a: p.read_text()), \
                        patch.object(TRACK, 'sync_track1_to_unified_repo') as sync:
                    with self.assertRaisesRegex(RuntimeError, 'Resume'):
                        TRACK.recover_assets(ROOT, path, None, None, None, root)
                    TRACK.recover_assets(ROOT, path, None, None, None, repo)
                    sync.assert_called_once_with(ROOT, 'first', repo, None, None)
                self.assertEqual(path.read_text(), 'first')
                self.assertFalse(pending.exists())

    def test_missing_host_tool(self):
        with tempfile.TemporaryDirectory() as td:
            host = Path(td)
            (host / 'native-host-manifest.json').write_text('{"tools":{}}')
            with self.assertRaisesRegex(RuntimeError, 'grub-mkimage'):
                TRACK.kernel_host_inputs(host)

    def test_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'manifest.json'
            path.write_text('{"schema_version":2,"asset_dir":"../escape"}')
            with self.assertRaises(ValueError):
                TRACK.resolve_assets(path)

    @unittest.skipUnless(os.environ.get('M11_TEST_V1'), 'set M11_TEST_V1 to trusted legacy TOPDIR')
    def test_migrate_once_and_reject_corruption(self):
        old = Path(os.environ['M11_TEST_V1']).resolve()
        with tempfile.TemporaryDirectory(dir=ROOT / 'build_dir') as td:
            out = Path(td)
            path = out / TRACK.MANIFEST_NAME
            args = ['--migrate-from', str(old), '--output-dir', td]
            with self.assertRaisesRegex(ValueError, 'overlap'):
                TRACK.main(args + ['--output-dir', str(old / 'test-overlap')])
            TRACK.main(args)
            self.assertFalse((out / 'scripts').exists())
            self.assertFalse((out / 'build_dir').exists())
            before = path.stat().st_mtime_ns
            TRACK.main(args)
            self.assertEqual(before, path.stat().st_mtime_ns)
            original = json.loads((old / TRACK.MANIFEST_NAME).read_text())
            copied = TRACK.resolve_assets(path)
            for key in ('packages', 'kernel_inputs_sha256', 'sequence', 'kbuild_tools'):
                self.assertEqual(original[key], copied[key])
            host = TRACK.native_root.native_host_root(ROOT)
            pub = host / 'keys/public-key.pem'
            apk = host / 'staging_dir/host/bin/apk'
            root = out / copied['asset_dir']
            files = ['phase.config', 'linux.config', 'kernel.release', 'grub/boot.img', 'bzImage',
                     'packages/packages.adb', 'packages/' + original['packages']['kernel']['filename']]
            for name in files + (['vmlinux'] if 'vmlinux' in copied['files'] else []):
                with self.subTest(asset=name):
                    item = root / name
                    length = item.stat().st_size
                    with item.open('ab') as stream:
                        stream.write(b'x')
                    try:
                        with self.assertRaises((RuntimeError, ValueError, subprocess.CalledProcessError)):
                            TRACK.verify_assets(ROOT, path, pub, apk)
                    finally:
                        os.truncate(item, length)
            TRACK.verify_assets(ROOT, path, pub, apk)


if __name__ == '__main__':
    unittest.main()
