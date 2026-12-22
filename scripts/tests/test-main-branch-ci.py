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

    def test_docs_only_review_uses_the_whole_candidate_diff(self):
        schedule = runpy.run_path(str(SCRIPTS / 'jenkins-push.py'))['schedule_review']

        def commit():
            self.git(self.origin, 'add', '-A')
            self.git(self.origin, 'commit', '-qm', 'docs: update notes')
            return self.git(self.origin, 'rev-parse', 'HEAD')

        def scheduled(base, sha):
            report = dict(build_number=1)
            with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, self.env, clear=True), \
                    patch.dict(schedule.__globals__, QUEUE=Path(tmp)), redirect_stdout(io.StringIO()):
                schedule(self.origin, base, sha, report)
                ticket = Path(tmp) / f'1-{sha}.json'
                self.assertEqual(ticket.exists(), report['review']['queued'])
            return report['review']

        docs = self.origin / 'docs'
        docs.mkdir()
        note = docs / 'release notes.md'
        note.write_text('notes')
        first = commit()
        self.assertEqual(scheduled(self.main, first)['skipped'], 'docs-only')
        note.rename(self.origin / 'README')
        second = commit()
        self.assertEqual(scheduled(first, second)['skipped'], 'docs-only')
        config = docs / 'example.json'
        config.write_text('{}')
        third = commit()
        (self.origin / 'README').write_text('updated')
        fourth = commit()
        self.assertTrue(scheduled(second, fourth)['queued'])
        self.assertEqual(scheduled(third, fourth)['skipped'], 'docs-only')
        config.rename(note)
        fifth = commit()
        self.assertTrue(scheduled(fourth, fifth)['queued'])
        note.chmod(0o755)
        self.assertTrue(scheduled(fifth, commit())['queued'])

    def test_review_header_precedes_git_diff(self):
        from jenkins_review import prepare

        (self.origin / 'example.txt').write_text('change\n')
        self.git(self.origin, 'add', 'example.txt')
        self.git(self.origin, 'commit', '-qm', 'add example')
        sha = self.git(self.origin, 'rev-parse', 'HEAD')
        work = prepare(self.origin, self.main, sha)
        header = f'main {self.main}\ncandidate {sha}\n'.encode()
        diff = subprocess.check_output(['git', 'diff', self.main, sha], cwd=self.origin, env=self.env)
        self.assertEqual((work / 'changes.diff').read_bytes(), header + diff)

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


class ReviewTest(unittest.TestCase):
    def test_background_queue_pins_revision_and_keeps_ci_result(self):
        worker = runpy.run_path(str(SCRIPTS / 'jenkins-push.py'))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sha, base = 'a' * 40, 'b' * 40
            (root / sha).mkdir()
            summary = root / sha / 'summary.json'
            summary.write_text('{"merged":true}')
            report = dict(build_number=123)
            queue = root / 'queue'
            with patch.dict(worker['review_next'].__globals__, QUEUE=queue, CHECKS=root), \
                    redirect_stdout(io.StringIO()):
                worker['enqueue_review'](base, sha, report)
                self.assertFalse(report['review']['queued'])
                queue.mkdir()
                worker['enqueue_review'](base, sha, report)
                self.assertTrue(report['review']['queued'])
                data = json.loads(next(queue.glob('*.json')).read_text())
                self.assertEqual(data, dict(commit=sha, base=base, build_number=123))
                with patch('tempfile.TemporaryDirectory', side_effect=OSError):
                    worker['review_next']()
                self.assertFalse(list(queue.iterdir()))
                review = json.loads((root / sha / 'review.json').read_text())
                self.assertEqual(review['verdict'], 'incomplete')
                self.assertEqual(review['build_number'], 123)
                self.assertEqual(json.loads(summary.read_text()), dict(merged=True))

    def test_advisory_reports(self):
        import jenkins_review as reviewer

        sha = 'a' * 40
        result = dict(commit=sha, summary='reviewed', findings=['demo.py:1 division by zero'],
                      verdict='request_changes')

        def response(**kwargs):
            data = dict(result, **kwargs)
            return subprocess.CompletedProcess([], 0, json.dumps(dict(status='SUCCESS', structured_output=data)))

        with tempfile.TemporaryDirectory() as tmp, patch.object(reviewer, 'prepare'):
            logs = Path(tmp)
            for proc, expected in (
                (response(), 'request_changes'),
                (response(verdict='approve', findings=[]), 'approve'),
                (response(commit='b' * 40), 'incomplete'),
                (response(findings=[]), 'incomplete'),
                (subprocess.CompletedProcess([], 77, 'private login output'), 'incomplete'),
                (subprocess.CompletedProcess([], 0, 'invalid json'), 'incomplete'),
                (subprocess.TimeoutExpired('agy', 1), 'incomplete'),
            ):
                with self.subTest(expected=expected), patch('subprocess.run', side_effect=[proc]):
                    status = reviewer.review(logs, 'b' * 40, sha, logs, str)
                    self.assertEqual(status['verdict'], expected)
                    self.assertEqual(status['mode'], 'advisory')
                    record = json.loads((logs / 'review.json').read_text())
                    self.assertEqual(record['verdict'], expected)
                    self.assertNotIn('private login output', str(record))
                    self.assertIn(expected, (logs / 'review.md').read_text())

    def test_wait_reports_advice_separately_from_merge(self):
        wait = runpy.run_path(str(SCRIPTS / 'push-and-wait.py'))['wait']
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'sha'
            directory.mkdir()
            data = dict(commit='sha', target='main', build_number=1, merged=True, status='success',
                        duration=20, console_url='local', review=dict(queued=True))
            (directory / 'summary.json').write_text(json.dumps(data))
            with patch.dict(wait.__globals__, CHECKS=Path(tmp)), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(wait('sha', 2), 0)
                self.assertIn('后台审查', out.getvalue())
                self.assertIn('已合入', out.getvalue())


if __name__ == '__main__':
    unittest.main()
