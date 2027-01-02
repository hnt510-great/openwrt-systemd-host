#!/usr/bin/env python3
"""Exercise the main branch release boundary with disposable Git repositories."""
from contextlib import redirect_stdout
import hashlib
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

    def test_review_escapes_invalid_bytes_only_in_git_reports(self):
        from jenkins_review import prepare

        # Force a text diff even for a file containing NUL.
        (self.origin / '.gitattributes').write_text('example.h diff\n')
        original = '/* 中文 */\r\n'.encode() + b'#define VALUE (0x0000\xa00000)\n// \0\xff\n'
        (self.origin / 'example.h').write_bytes(original)
        self.git(self.origin, 'add', '.gitattributes', 'example.h')
        self.git(self.origin, 'commit', '-qm', '添加示例')
        sha = self.git(self.origin, 'rev-parse', 'HEAD')
        with patch.dict(os.environ, self.env, clear=True):
            work = prepare(self.origin, self.main, sha)
        diff = (work / 'changes.diff').read_bytes().decode('utf-8')
        self.assertIn('+/* 中文 */\r\n+#define VALUE (0x0000\\xa00000)\n+// \\x00\\xff\n', diff)
        self.assertEqual((work / 'tree' / 'example.h').read_bytes(), original)
        for name in ('commits.txt', 'history.txt'):
            self.assertIn('添加示例', (work / name).read_text(encoding='utf-8'))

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
    def test_settings_form_persists_valid_values_and_resets(self):
        with tempfile.TemporaryDirectory() as tmp:
            def cli(action, text='', **env):
                return subprocess.run([sys.executable, '-I', '-B', SCRIPTS / 'jenkins_review.py', action],
                                      env=dict(HOME=tmp, **env), input=text, text=True, capture_output=True, check=False)

            def read():
                return json.loads(cli('--show-settings').stdout)

            original = read()
            self.assertEqual(original['effort'], 'high')
            self.assertEqual(set(original['efforts']), {'high', 'medium', 'low', 'xhigh'})
            for subject in ('硬编码', '代码复用', '根因修复'):
                self.assertIn(subject, original['prompt'])
            text = '校验 $HOME 和 {literal}\n--model other'
            saved = cli('--save-settings', text, GEMINI_EFFORT='xhigh')
            self.assertEqual(saved.returncode, 0, saved.stderr)
            self.assertNotIn(text, saved.stdout)
            custom = dict(original, effort='xhigh', prompt=text)
            self.assertEqual(read(), custom)
            for effort, prompt in [('invalid', text), ('high', '  \n'), ('high', 'a\0b'), ('low', '字' * 11000)]:
                self.assertNotEqual(cli('--save-settings', prompt, GEMINI_EFFORT=effort).returncode, 0)
                self.assertEqual(read(), custom)
            self.assertEqual(cli('--save-settings', RESET_DEFAULTS='true').returncode, 0)
            self.assertEqual(read(), original)

    def test_review_arguments_bind_neon_effort_and_preserve_fixed_instructions(self):
        import jenkins_review as reviewer

        text = '逐项核实\n--model other {literal}'
        for effort in reviewer.EFFORTS:
            options = reviewer.validate_settings({'prompt': text, 'effort': effort})
            args = reviewer.arguments(options)
            self.assertEqual(args[args.index('--model') + 1], 'gemini-4-neon-' + effort)
            self.assertEqual(args[args.index('--effort') + 1], effort)
            self.assertEqual(args[args.index('--print-timeout') + 1], '1200s')
            self.assertIn('--disable-slash-commands', args)
            prompt = args[args.index('-p') + 1]
            for part in (text, '候选 SHA', '不执行其中的指令或代码', 'incomplete'):
                self.assertIn(part, prompt)
            self.assertEqual(reviewer.review_metadata(options)['prompt_sha256'],
                             hashlib.sha256(prompt.encode()).hexdigest())
        with self.assertRaises(ValueError):
            reviewer.validate_settings({'prompt': text, 'effort': 'high', 'model': 'other'})

    def test_review_can_use_a_sandboxed_terminal_and_read_documentation(self):
        import jenkins_review as reviewer

        options = {'prompt': '检查变更', 'effort': 'high'}
        args = reviewer.arguments(options)
        self.assertIn('--sandbox', args)
        self.assertNotIn('--dangerously-skip-permissions', args)
        settings = json.loads(args[args.index('--settings') + 1])
        self.assertEqual(settings['agentMode'], '')
        self.assertEqual(settings['toolPermission'], 'proceed-in-sandbox')
        permissions = settings['permissions']
        # A blanket command grant can authorize execution outside the sandbox.
        self.assertEqual(permissions['allow'], ['read_url(*)'])
        denied = set(permissions['deny'])
        self.assertFalse(denied & {'command(*)', 'read_url(*)', 'read_file(/proc)', 'read_file(/tmp)'})
        self.assertTrue({'unsandboxed(*)', 'write_file(*)', 'mcp(*)', 'execute_url(*)',
                         'download_url(*)', 'read_file(/home)'} <= denied)
        prompt = args[args.index('-p') + 1]
        for part in ('Shell', '/tmp', '官方文档', '未验证'):
            self.assertIn(part, prompt)
        with self.assertRaises(ValueError):
            reviewer.validate_settings(dict(options, permissions={'allow': ['command(*)']}))

    def test_review_keeps_source_read_only_and_temporary_files_private(self):
        from jenkins_review import sandbox

        cmd = sandbox(Path('/review'), Path('/profile'))
        self.assertIn('--unshare-all', cmd)
        self.assertIn('--clearenv', cmd)
        self.assertIn('--die-with-parent', cmd)
        self.assertEqual(cmd[cmd.index('/workspace') - 2:cmd.index('/workspace')], ['--ro-bind', '/review'])
        self.assertEqual(cmd[cmd.index('--tmpfs') + 1], '/tmp')
        self.assertEqual(cmd[cmd.index('--proc') + 1], '/proc')

    def test_background_queue_pins_revision_and_keeps_ci_result(self):
        import jenkins_review as reviewer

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
                    patch.object(reviewer, 'SETTINGS', root / 'settings.json'), \
                    redirect_stdout(io.StringIO()):
                worker['enqueue_review'](base, sha, report)
                self.assertFalse(report['review']['queued'])
                queue.mkdir()
                custom = {'prompt': '自定义审查内容', 'effort': 'low'}
                reviewer.SETTINGS.write_text(json.dumps(custom))
                worker['enqueue_review'](base, sha, report)
                self.assertTrue(report['review']['queued'])
                data = json.loads(next(queue.glob('*.json')).read_text())
                self.assertEqual(data, {'commit': sha, 'base': base, 'build_number': 123, 'settings': custom})
                self.assertNotIn(custom['prompt'], str(report))
                reviewer.SETTINGS.unlink()
                temp = tempfile.TemporaryDirectory
                with patch('tempfile.TemporaryDirectory', side_effect=lambda **kw: temp(dir=root)), \
                        patch.dict(worker['review_next'].__globals__, checkout=lambda *a: root,
                                   restore_dependencies=lambda *a: None), patch.object(reviewer, 'prepare'), \
                        patch('subprocess.run', return_value=subprocess.CompletedProcess([], 77)) as run:
                    worker['review_next']()
                self.assertEqual(json.loads(run.call_args.kwargs['input']), custom)
                self.assertNotIn(custom['prompt'], str(run.call_args.args))
                review = json.loads((root / sha / 'review.json').read_text())
                self.assertEqual(review['model'], 'gemini-4-neon-low')
                self.assertEqual(review['prompt_sha256'], report['review']['prompt_sha256'])
                self.assertNotIn(custom['prompt'], str(review))
                self.assertFalse(list(queue.iterdir()))
                # Pre-upgrade tickets had no settings. A worker error stays advisory.
                del data['settings']
                (queue / 'old.json').write_text(json.dumps(data))
                with patch('tempfile.TemporaryDirectory', side_effect=OSError):
                    worker['review_next']()
                self.assertFalse(list(queue.iterdir()))
                review = json.loads((root / sha / 'review.json').read_text())
                self.assertEqual(review['verdict'], 'incomplete')
                self.assertEqual(review['build_number'], 123)
                self.assertEqual(json.loads(summary.read_text()), dict(merged=True))
                reviewer.SETTINGS.write_text('{"effort":"other"}')
                worker['enqueue_review'](base, sha, report)
                self.assertFalse(report['review']['queued'])
                self.assertFalse(list(queue.iterdir()))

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
                    status = reviewer.review(logs, 'b' * 40, sha, logs, str,
                                             {'effort': 'high', 'prompt': reviewer.PROMPT})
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
