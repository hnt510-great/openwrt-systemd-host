#!/usr/bin/env python3
"""Exercise the main branch release boundary with disposable Git repositories."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))


class MainBranchCI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(PATH=os.environ['PATH'], HOME=tmp.name, GIT_CONFIG_NOSYSTEM='1',
                        GIT_ALLOW_PROTOCOL='file', GIT_AUTHOR_NAME='CI', GIT_COMMITTER_NAME='CI',
                        GIT_AUTHOR_EMAIL='ci@example.org', GIT_COMMITTER_EMAIL='ci@example.org')
        self.origin = self.root / 'origin'
        self.mirror = self.root / 'openwrt.git'
        self.candidate = self.root / 'incoming' / 'test'
        self.candidate.mkdir(parents=True)
        self.git(self.root, 'init', '-q', '-b', 'main', 'origin')
        self.git(self.origin, 'commit', '-qm', 'shared', '--allow-empty')
        self.shared = self.git(self.origin, 'rev-parse', 'HEAD')
        self.git(self.origin, 'switch', '-qc', 'openwrt_native_build')
        self.git(self.origin, 'commit', '-qm', 'native only', '--allow-empty')
        self.legacy = self.git(self.origin, 'rev-parse', 'HEAD')
        self.git(self.root, 'clone', '-q', '--bare', '--single-branch', 'origin', 'openwrt.git')
        self.git(self.origin, 'switch', '-q', 'main')
        self.git(self.origin, 'commit', '-qm', 'main only', '--allow-empty')
        self.main = self.git(self.origin, 'rev-parse', 'HEAD')
        script = (SCRIPTS / 'submit-candidate.sh').read_text()
        self.assertIn('root=/srv/openwrt-ci\n', script)
        self.submit = script.replace('root=/srv/openwrt-ci\n', 'root=$HOME\n')

    def git(self, path, *args):
        return subprocess.check_output(['git', '-C', path, *args], env=self.env, text=True).strip()

    def stage(self, sha):
        (self.candidate / 'manifest.json').write_text(json.dumps({'git_commit': sha}))
        return subprocess.run(['sh', '-c', self.submit, 'submit-candidate.sh', self.candidate, '--all'],
                              env=self.env, capture_output=True, text=True)

    def test_only_main_history_can_be_submitted(self):
        for sha in (self.shared, self.main):
            result = self.stage(sha)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.mirror, 'rev-parse', 'main'), self.main)
        self.assertEqual(self.git(self.mirror, 'rev-parse', 'openwrt_native_build'), self.legacy)
        for sha in (self.legacy, 'main', 'HEAD', '--help'):
            self.assertNotEqual(self.stage(sha).returncode, 0)

    def test_launcher_selects_main_even_when_mirror_head_is_native(self):
        self.assertEqual(self.stage(self.main).returncode, 0)
        self.assertEqual(self.git(self.mirror, 'rev-parse', 'HEAD'), self.legacy)
        prepare = runpy.run_path(str(SCRIPTS / 'jenkins-release.py'))['prepare']
        media = self.candidate / 'image-manifest.json'
        media.write_text(json.dumps(dict(repo_index_sha256='a', kernel_manifest_sha256='b',
                                         public_key_sha256='c')))
        for sha in (self.main, self.legacy):
            files = {'image-manifest.json': prepare.__globals__['LAN'].sha256(media),
                     'kernel-manifest.json': 'b'}
            (self.candidate / 'manifest.json').write_text(json.dumps(dict(
                git_commit=sha, files=files, index_sha256='a', public_key_sha256='c')))
            source = self.root / ('source-' + sha)
            with patch.dict(prepare.__globals__, CI=self.root, SOURCE=source, BUNDLE=self.root / sha), \
                    patch.dict(os.environ, self.env, clear=True):
                if sha == self.legacy:
                    with self.assertRaisesRegex(ValueError, 'mirrored main history'):
                        prepare('test', {})
                else:
                    report = {}
                    prepare('test', report)
                    self.assertEqual(report['source_branch'], 'main')
                    self.assertEqual(self.git(source, 'rev-parse', 'HEAD'), self.main)

    def test_wait_ignores_old_target_for_same_sha(self):
        wait = runpy.run_path(str(SCRIPTS / 'push-and-wait.py'))['wait']
        record = self.root / self.main / 'summary.json'
        record.parent.mkdir()
        data = dict(commit=self.main, status='success', merged=True, build_number=29,
                    duration=1, console_url='local', target='openwrt_native_build')
        record.write_text(json.dumps(data))
        with patch.dict(wait.__globals__, CHECKS=self.root), redirect_stdout(io.StringIO()), \
                patch('time.sleep', side_effect=lambda _: record.write_text(
                    json.dumps(dict(data, target='main')))) as pause:
            self.assertEqual(wait(self.main, 2), 0)
            pause.assert_called_once()


if __name__ == '__main__':
    unittest.main()
