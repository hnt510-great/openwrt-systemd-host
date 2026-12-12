#!/usr/bin/env python3
import hashlib
import os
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
        self.prune()
        self.assertTrue(self.upper.exists())
        layer.finish(self.ticket, True)
        self.prune()
        self.assertTrue(self.upper.exists())
        self.begin(self.ticket)
        layer.finish(self.ticket, False)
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

    def test_wrong_producer_and_symlink(self):
        (self.repo / 'one.apk').write_bytes(b'changed')
        self.assertIn('mismatch', self.prune())
        self.upper.rmdir()
        self.upper.symlink_to(self.repo)
        self.assertIn('unsafe', self.prune())
        self.assertTrue((self.repo / 'one.apk').exists())


if __name__ == '__main__':
    unittest.main()
