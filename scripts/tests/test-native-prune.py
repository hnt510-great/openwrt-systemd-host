#!/usr/bin/env python3
import hashlib
import os
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import native_overlay as layer


class TestOverlay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.repo = self.work / 'repo'
        self.repo.mkdir()
        self.source = 'package/feeds/packages/acl'
        self.state = self.work / 'pkg-state/acl'
        self.overlay = self.state / 'overlay'
        self.upper = self.overlay / 'upper'
        self.upper.mkdir(parents=True)
        self.ticket = self.work / 'tmp/.overlay-test'
        self.ticket.mkdir(parents=True)
        (self.repo / 'one.apk').write_bytes(b'package')
        layer.write(self.repo / '.repo-producers.json', {'packages': {'acl': {
            'track': 'userspace', 'source': self.source, 'filename': 'one.apk',
            'sha256': hashlib.sha256(b'package').hexdigest()}}})
        layer.write(self.overlay / 'tool-sources.json', dict(mode='ro-overlay', root_generation_id='A'))
        for name in ('published.stamp', 'flags.stamp', 'configured.seen', 'signed-build.json'):
            (self.state / name).touch()
        (self.state / 'flags.stamp').write_text('profile=default')

    def begin(self, ticket):
        with patch.dict(os.environ, NATIVE_OVERLAY_SOURCE=self.source, NATIVE_OVERLAY_TICKET=str(ticket)):
            layer.begin(self.state, self.repo, 'A')

    def prune(self, preview=False):
        return subprocess.check_output(['make', 'native-prune', f'NATIVE_WORK_DIR={self.work}',
                                        f'NATIVE_REPO_DIR={self.repo}', f'NATIVE_DRY_RUN={int(preview)}'],
                                       cwd=ROOT, text=True)

    def test_preview_and_legacy_cleanup(self):
        preview = self.prune(True)
        self.assertTrue(self.upper.exists())
        self.assertIn(str(self.upper), preview)
        self.assertEqual(preview, self.prune())
        self.assertFalse(self.upper.exists())
        self.assertTrue((self.state / 'signed-build.json').exists())
        self.assertIn('candidate bytes 0', self.prune())

    def test_failure_keep_and_retry(self):
        self.begin(self.ticket)
        with layer.locked(self.ticket):
            self.assertIn('active task', self.prune())
        self.assertTrue(self.upper.exists())
        layer.finish(self.ticket, True)
        self.prune()
        self.assertTrue(self.upper.exists())
        retry = self.ticket.with_name('.overlay-retry')
        retry.mkdir()
        self.begin(retry)
        layer.finish(retry, False)
        self.assertFalse(self.upper.exists())
        self.assertTrue((self.overlay / 'tool-sources.json').is_file())

    def test_concurrent_attempt_and_stale_ticket(self):
        other = self.ticket.with_name('.overlay-other')
        other.mkdir()
        with layer.locked(self.ticket):
            self.begin(self.ticket)
            with self.assertRaises(BlockingIOError):
                self.begin(other)
        self.begin(other)
        with self.assertRaises(ValueError):
            layer.finish(self.ticket, False)
        self.assertTrue(self.upper.exists())

    def test_deep_requires_owned_objects_and_preserves_ledger(self):
        install = self.work / 'staging_dir/pkginfo/acl.default.install'
        install.parent.mkdir(parents=True)
        install.touch()
        for version in ('1', '2'):
            pkg = self.work / 'build_dir' / ('acl-' + version)
            pkg.mkdir(parents=True)
            (pkg / '.built').touch()
            (self.ticket / 'objects').write_text(
                f'acl\n{version}\n{self.state}\n{pkg}\n{pkg}\n{install}\n\nacl\n')
            layer.register(self.ticket, self.source, True)
        unknown = self.work / 'build_dir/acl-0'
        unknown.mkdir()
        self.prune()
        self.assertFalse((self.work / 'build_dir/acl-1').exists())
        self.assertTrue(pkg.is_dir())
        cmd = ['make', 'native-prune-deep', f'NATIVE_WORK_DIR={self.work}', f'NATIVE_REPO_DIR={self.repo}']
        preview = subprocess.check_output(cmd + ['NATIVE_DRY_RUN=1'], cwd=ROOT)
        self.assertTrue(pkg.is_dir())
        self.assertEqual(preview, subprocess.check_output(cmd, cwd=ROOT))
        self.assertFalse(pkg.exists())
        self.assertFalse(install.exists())
        self.assertTrue(unknown.is_dir())
        self.assertTrue((self.repo / 'one.apk').exists())
        self.assertTrue((self.state / 'signed-build.json').exists())
        self.assertIn(b'candidate bytes 0', subprocess.check_output(cmd, cwd=ROOT))

    def test_kernel_batch_does_not_claim_userspace_objects(self):
        prune = runpy.run_path(str(ROOT / 'scripts/native-prune.py'))
        board = self.work / 'build_dir/linux-x86_64'
        linux = board / 'kernel-phase'
        kernel = self.work / 'kernel'
        cache = kernel / 'cache'
        for directory in (linux, cache, board / 'base-files', board / 'grub-none'):
            directory.mkdir(parents=True)
        manifest = kernel / 'kernel-manifest.json'
        record = dict(work=str(self.work), linux=str(linux), cache=str(cache), manifest='ok',
                      inodes={str(p): [p.stat().st_dev, p.stat().st_ino] for p in (linux, cache)})
        track = dict(sha256_file=lambda p: 'ok', verify_assets=lambda *args: {'schema_version': 2})
        with patch('runpy.run_path', return_value=track):
            from unittest.mock import Mock
            track['native_root'] = Mock()
            track['native_root'].native_host_root.return_value = self.work
            layer.write(kernel / 'objects.json', record)
            objects = list(prune['kernel_objects'](self.work, kernel, manifest))
            self.assertEqual([p for p, _, _ in objects], [linux, cache])
            layer.write(kernel / 'objects.json', dict(record, linux=str(board)))
            with self.assertRaisesRegex(ValueError, 'layout'):
                list(prune['kernel_objects'](self.work, kernel, manifest))
            track['verify_assets'] = lambda *args: {'schema_version': 3}
            modern = board / 'amd64-phase'
            modern.mkdir()
            record['inodes'][str(modern)] = [modern.stat().st_dev, modern.stat().st_ino]
            layer.write(kernel / 'objects.json', dict(record, linux=str(modern)))
            objects = list(prune['kernel_objects'](self.work, kernel, manifest))
            self.assertEqual([p for p, _, _ in objects], [modern, cache])

    def test_clean_protects_nested_and_separate_assets(self):
        kernel = self.work / 'kernel'
        kernel.mkdir()
        manifest = self.work / 'other/active.json'
        manifest.parent.mkdir()
        manifest.touch()
        assets = manifest.parent / 'assets'
        assets.mkdir()
        (kernel / 'config').touch()
        images = self.work.parent / self.work.name / 'images'
        images.mkdir()
        cmd = ['make', 'clean', f'NATIVE_WORK_DIR={self.work}', f'NATIVE_KERNEL_DIR={kernel}',
               f'NATIVE_IMAGES_DIR={images}', f'NATIVE_KERNEL_MANIFEST={manifest}']
        subprocess.check_output(cmd + ['-n'], cwd=ROOT)
        self.assertTrue(images.exists())
        subprocess.check_output(cmd, cwd=ROOT)
        self.assertFalse(images.exists())
        self.assertTrue(manifest.exists())
        self.assertTrue(assets.exists())
        self.assertTrue((kernel / 'config').exists())

    def test_wrong_producer_and_symlink(self):
        (self.repo / 'one.apk').write_bytes(b'changed')
        self.assertIn('mismatch', self.prune())
        self.upper.rmdir()
        self.upper.symlink_to(self.repo)
        self.assertIn('unsafe', self.prune())
        self.assertTrue((self.repo / 'one.apk').exists())


if __name__ == '__main__':
    unittest.main()
