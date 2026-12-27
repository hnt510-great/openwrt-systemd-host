#!/usr/bin/env python3
"""M16 host-only signed publication, inspection, recovery and allocation tests."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from native_release_fixture import ROOT, SignedRepo, release
from native_build.inputs import digest
from native_build.release import allocation, coordinator, diagnosis, history, plan, transaction, views

LAN = release.LAN


def tree_state(directory):
    return {str(p.relative_to(directory)): (
        p.stat(follow_symlinks=False).st_mtime_ns,
        os.readlink(p) if p.is_symlink() else LAN.sha256(p) if p.is_file() else None)
        for p in directory.rglob('*')}


class PlanTests(SignedRepo):
    def setUp(self):
        super().setUp()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        for command in ('ssh', 'scp', 'curl', 'wget', 'make'):
            path = self.bin / command
            path.write_text('#!/bin/sh\ntouch "' + str(self.root / 'unexpected-call') + '"\nexit 99\n')
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + ':' + os.environ['PATH'])
        # The wrappers start fresh Python interpreters. Process-local mocks
        # alone would miss a device call there, including an ignored failure.
        self.startup = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='native-traps-')))
        self.traps = self.startup / 'sitecustomize.py'
        self.traps.write_text(f'''
import os, sys
def stop():
    open({str(self.root / 'unexpected-call')!r}, 'w').close()
    os._exit(99)
def profile(frame, event, arg):
    if (event == 'call' and frame.f_code.co_name in
            ('capture', 'preflight', 'remote', 'readiness', 'same_baseline', 'policy', 'authorize')
            and frame.f_code.co_filename.endswith('apk-upgrade-preflight.py')):
        stop()
def audit(event, args):
    if event in ('socket.connect', 'socket.sendto', 'socket.getaddrinfo'):
        stop()
    if '--explain-publish' in sys.argv and event == 'fcntl.flock' and args[1] & 2:
        stop()
sys.setprofile(profile)
sys.addaudithook(audit)
''')
        self.env['PYTHONPATH'] = str(self.startup)
        self.addCleanup(lambda: self.assertFalse((self.root / 'unexpected-call').exists()))
        for module in (release.GUARD, LAN.GUARD, release.KERNEL.GUARD):
            for name in ('remote', 'capture', 'preflight', 'readiness', 'same_baseline'):
                self.enterContext(patch.object(module, name, side_effect=AssertionError(name)))

    def run_cli(self, *args, **kwargs):
        return self.cli(*args, env=self.env, **kwargs)

    def test_read_only_wrappers_and_missing_input(self):
        # Reject signing or index generation even if invoked in a disposable directory.
        self.paths.apk.unlink()
        from native_release_fixture import apk
        self.paths.apk.write_text(
            '#!/bin/sh\ncase "$1" in verify|version|adbdump|extract) exec "' + str(apk)
            + '" "$@";; *) exit 99;; esac\n')
        self.paths.apk.chmod(0o755)
        before = tree_state(self.root)
        self.env['PYTHONPYCACHEPREFIX'] = str(self.startup / 'cache')
        for script in ('build-and-publish.sh', 'publish-changed-feeds.sh', 'native-release.py'):
            result = self.run_cli('--explain-publish', script=script)
            self.assertEqual(result['local_status'], 'clear')
            self.assertEqual(result['preflight'], 'not_run')
            self.assertEqual(result['actions'], {'publish': 4})
            self.assertIn('snapshot_installability', result['unchecked'])
            self.assertEqual(before, tree_state(self.root))
            self.assertFalse((self.startup / 'cache' / str(ROOT / 'scripts').lstrip('/')).exists())
        (self.repo / '.repo-index.flock').unlink()
        result = self.run_cli('--explain-publish', code=2)
        self.assertTrue(result['missing_inputs'])
        self.assertFalse((self.repo / '.repo-index.flock').exists())
        self.assertFalse(self.server.exists())

    def test_exclusive_actions_cannot_build(self):
        for args in (['--dry-run'], ['--explain-kernel'], ['--explain-m2'], ['--rolling'],
                     ['--rollback', 'native-a'], ['--allocate-rebuilds'], ['--vm-artifacts', 'foo'],
                     ['world'], ['package/foo/compile'], ['-j16']):
            with self.subTest(args=args):
                result = subprocess.run([ROOT / 'scripts/build-and-publish.sh', '--source-root', self.tree,
                                         '--config', self.config, '--explain-publish', *args],
                                        env=self.env, capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(self.server.exists())

    def test_wrappers_both_configurations_and_rollback(self):
        before = self.run_cli('--explain-publish')
        dry = self.run_cli('--dry-run', '--artifacts', self.freeze(), script='build-and-publish.sh')
        self.assert_selected(before, dry, dry_run=True)
        original = json.loads(self.config.read_text())
        self.config.write_text(json.dumps(dict(original, upgrade_preflight={
            'ssh_target': 'never-contact.invalid', 'fetch_origin': 'http://not-used.invalid'})))
        old_config = self.run_cli('--explain-publish')
        self.assertEqual(before, old_config)
        initial = self.run_cli('--artifacts', self.root / 'bundle')
        self.assert_selected(before, initial)
        self.assertEqual(initial['status'], 'published')
        receipt = self.server / 'upgrade-receipts' / (self.active.resolve().name + '.json')
        self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(receipt.read_text())['schema'], transaction.RECEIPT_SCHEMA)
        self.assertNotIn('invalid', receipt.read_text())
        self.assertNotIn('baseline', receipt.read_text())
        self.assertEqual(self.run_cli()['status'], 'unchanged')
        self.assertEqual(len(list(receipt.parent.glob('*.json'))), 1)
        self.add('demo', '1-r2')
        self.index()
        # Read the shipped default, overriding only its server location and origin.
        args = ['--destination', self.server, '--base-url', self.data['base_url']]
        following = self.run_cli('--explain-publish', *args, default=True)
        self.assertEqual(following['actions']['retain_incremental'], 1)
        self.assert_selected(following, self.run_cli(*args, default=True))
        self.config.write_text(json.dumps(original))
        rollback = self.run_cli('--rollback', receipt.stem)
        self.assertEqual(initial['active'], rollback['active'])
        self.assertEqual(rollback['preflight'], 'not_run')
        self.assertEqual(self.active.resolve().name, receipt.stem)

    def assert_selected(self, report, result, dry_run=False):
        self.assertEqual(result['repository_checks'], 'passed')
        self.assertEqual(result['preflight'], 'not_run')
        self.assertNotIn('router', result)
        self.assertNotIn('simulation', result)
        if dry_run:
            self.assertEqual(result['status'], 'dry-run')
            self.assertFalse(self.active.is_symlink())
            self.assertFalse((self.server / 'upgrade-receipts').exists())
            return
        for view in history.VIEWS:
            files, _ = views.view_files(view, release.read_json(self.active / view / 'manifest.json'))
            self.assertEqual(files, views.selected_files(report['packages'], view))
            self.assertEqual(digest(files), report['views'][view]['selection_sha256'])

    def test_reviewed_retention_and_frozen_conflict(self):
        self.run_cli()
        original = LAN.sha256(self.demo)
        self.add('demo', content='replacement')
        self.index()
        bundle = self.freeze()
        conflict = self.run_cli('--explain-publish', '--package', 'kernel', code=1)
        self.assertEqual([p['name'] for p in conflict['packages']], ['kernel'])
        self.assertEqual(conflict['blockers'][0]['name'], 'demo')
        record = {self.demo.name: {'local': LAN.sha256(self.demo), 'published': original}}
        release.write_json(self.paths.work / 'retain-published.json', record)
        report = self.run_cli('--explain-publish')
        self.assertEqual(report['actions']['retain_published'], 1)
        selected = next(row for row in report['packages'] if row['name'] == 'demo')
        self.assertEqual(selected['local_sha256'], LAN.sha256(self.demo))
        self.assertEqual(selected['selected_sha256'], original)
        retained = self.freeze('retained', reviewed=record)
        frozen_retention = self.run_cli('--explain-publish', '--artifacts', retained, '--package', 'demo')
        self.assertEqual(frozen_retention['packages'], [selected])
        self.assert_selected(report, self.run_cli())
        frozen = self.run_cli('--explain-publish', '--artifacts', bundle, code=1)
        self.assertEqual(frozen['local_status'], 'blocked')
        self.assertFalse(any('allocation' in p for p in frozen['packages']))
        self.assertNotEqual(LAN.sha256(self.demo), original)
        self.add('demo', content='another replacement')
        self.index()
        self.assertEqual(self.run_cli('--explain-publish', code=1)['actions']['conflict'], 1)

    def test_adb_stream_reuse_is_only_for_active_unfrozen_userspace(self):
        self.run_cli()
        original = LAN.sha256(self.demo)
        raw, _ = LAN.DIAGNOSE.decompress_adb_stream(self.demo.read_bytes())
        self.assertIsNotNone(raw)
        self.demo.write_bytes(raw)
        self.assertNotEqual(LAN.sha256(self.demo), original)
        from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger
        producers = read_producers_ledger(self.repo)
        producers['demo']['sha256'] = LAN.sha256(self.demo)
        write_producers_ledger(self.repo, producers)
        self.index()
        report = self.run_cli('--explain-publish')
        self.assertEqual(report['actions']['reuse_published'], 1)
        self.assert_selected(report, self.run_cli())
        actual = release.read_json(self.server / 'upgrade-receipts' / (self.active.resolve().name + '.json'))
        self.assertEqual(actual['reused_published_apks']['native/' + self.demo.name]['selected_sha256'], original)
        frozen = self.freeze()
        self.assertEqual(self.run_cli('--explain-publish', '--artifacts', frozen, code=1)['actions']['conflict'], 1)
        with self.assertRaises(LAN.SameVersionRebuildError):
            transaction.coordinate(self.tree, self.data, self.paths, frozen, frozen=True, dry_run=True,
                                   progress=lambda *args: None)

    def test_pending_and_drift_are_unknown(self):
        pending = self.paths.kernel.with_name('kernel-manifest.json.pending')
        pending.touch()
        result = self.run_cli('--explain-publish', code=2)
        self.assertEqual(result['local_status'], 'unknown')
        pending.unlink()
        stage = self.public / 'staging/native-unfinished'
        stage.mkdir(parents=True)
        self.assertEqual(self.run_cli('--explain-publish', code=2)['local_status'], 'unknown')
        with self.assertRaisesRegex(RuntimeError, 'Unfinished native publication'):
            self.coordinate(self.freeze('pending'))
        self.assertTrue(stage.exists())
        self.assertFalse(self.active.is_symlink())
        stage.rmdir()
        state = history.publication_state(self.public)
        with patch.object(history, 'publication_state', side_effect=[state, dict(state, active='other')]):
            result = plan.explain_publish(self.tree, self.data, self.paths)
        self.assertEqual(result['local_status'], 'unknown')
        self.assertIn('changed', result['missing_inputs'][0])

    def test_active_signed_index_drift_is_unknown(self):
        self.run_cli()
        project = views.project

        def drift(*args, **kwargs):
            rows = project(*args, **kwargs)
            (self.active / 'current/native/packages.adb').write_bytes(b'changed')
            return rows

        with patch.object(views, 'project', side_effect=drift):
            report = plan.explain_publish(self.tree, self.data, self.paths)
        self.assertEqual(report['local_status'], 'unknown')
        self.assertEqual(report['views']['current']['coverage'], 'unknown')
        self.assertIn('changed', report['missing_inputs'][0])

    def test_build_wrapper_rolling_and_real_allocation_retry(self):
        # Only the build graph is substituted. The CLI still verifies APKs,
        # freezes inventory, reserves, stages, solves and switches for real.
        from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger

        self.traps.write_text(self.traps.read_text() +
            'from native_build.release import kernel\n'
            'def plan(tree, data, paths, temporary, **kwargs):\n'
            '    (temporary / "kernel-plan.json").write_text("{}")\n'
            '    return paths.config\n'
            'kernel.plan_kernel = plan\n')
        self.env['PYTHONPATH'] = os.pathsep.join([str(self.startup), str(ROOT / 'scripts')])
        self.paths.config.touch()
        runner = self.bin / 'make'
        runner.write_text(f'''#!/usr/bin/env python3
import fcntl, os, shutil, sys
from pathlib import Path
lock = Path({str(self.server / '.upgrade-publish.lock')!r})
if lock.exists():
    with lock.open('rb') as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
repo = Path({str(self.repo)!r})
if 'rebuild-targets' in sys.argv:
    assert 'NATIVE_REBUILD_PACKAGES=demo' in sys.argv
    assert 'ELF_REBUILD_demo_1-r1:=1-r2' in Path({str(self.ledger)!r}).read_text()
    repo.joinpath('demo-1-r1.apk').unlink()
    shutil.copytree(Path({str(self.root / 'rebuilt')!r}), repo, dirs_exist_ok=True)
elif 'rolling-packages' in sys.argv:
    plan = next(s[19:] for s in sys.argv if s.startswith('NATIVE_KERNEL_PLAN='))
    assert Path(plan).is_file()
    dest = Path(next(s.split('=',1)[1] for s in sys.argv if s.startswith('ROLLING_APK_DIR=')))
    entry = dest / 'package/demo/demo'
    entry.parent.mkdir(parents=True)
    package = next(repo.glob('demo-*.apk'))
    version = package.name[5:-4]
    entry.write_text(f'{{package}}\\tdemo\\t{{version}}\\tx86_64\\n')
else:
    assert 'kernel-tools' in sys.argv
''')
        script = 'build-and-publish.sh'
        first = self.run_cli('--rolling', script=script)
        self.assertEqual(first['status'], 'published')
        self.add('demo', content='changed')
        self.index()
        rebuilt = self.root / 'rebuilt'
        shutil.copytree(self.repo, rebuilt)
        (rebuilt / self.demo.name).unlink()
        (rebuilt / '.repo-index.flock').unlink()
        updated = self.package(rebuilt, 'demo', '1-r2', 'changed')
        producers = read_producers_ledger(rebuilt)
        producers['demo'].update(version='1-r2', filename=updated.name, sha256=LAN.sha256(updated))
        write_producers_ledger(rebuilt, producers)
        LAN.index_repository(self.paths.apk, self.paths.keys, self.paths.keys, rebuilt)
        result = self.run_cli('--allocate-rebuilds', '--rolling', script=script)
        self.assertEqual(result['status'], 'published')
        self.assertEqual(LAN.sha256(self.active / 'current/native' / updated.name), LAN.sha256(updated))
        self.assertEqual(self.run_cli('--rollback', Path(first['active']).name, script=script)['active'],
                         first['active'])

    def test_read_only_does_not_wait_for_or_create_locks(self):
        with (self.repo / '.repo-index.flock').open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            report = self.run_cli('--explain-publish', code=2)
            self.assertIn('being updated', report['missing_inputs'][0])
        self.assertFalse((self.tree / '.openwrt-checkout.lock').exists())
        self.assertFalse(self.server.exists())

    def test_first_publication_protected_with_custom_config(self):
        result = subprocess.run([sys.executable, ROOT / 'scripts/publish-lan-apk-feeds.py',
                                 '--config', self.config, '--source-root', self.tree],
                                env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('coordinated', result.stdout)
        with patch.object(release.KERNEL.GUARD, 'TREE', self.tree):
            with self.assertRaisesRegex(ValueError, 'coordinated'):
                release.KERNEL.publish(self.repo, self.server, self.paths.apk, self.key, self.paths.keys)
        self.assertFalse(self.server.exists())

    def test_missing_ledger_or_producer_evidence_is_unknown(self):
        self.ledger.unlink()
        result = self.run_cli('--explain-publish', code=2)
        self.assertIn(self.ledger.name, result['missing_inputs'][0])
        self.ledger.touch()
        producers = self.repo / '.repo-producers.json'
        data = release.read_json(producers)
        del data['packages']['demo']['sha256']
        release.write_json(producers, data)
        result = self.run_cli('--explain-publish', code=2)
        self.assertIn(self.demo.name, result['missing_inputs'][0])
        self.assertFalse(self.server.exists())

    def test_support_retention_uses_apk_order_and_inactive_history(self):
        first = self.run_cli()['active']
        for version in ('1-r1', '1-r2', '1-r10', '1-r3'):
            self.add('ubox', version)
            self.index()
            report = self.run_cli('--explain-publish')
            self.assert_selected(report, self.run_cli())
        retained = {p.name for p in (self.active / 'kernel-upgrades').glob('ubox-*.apk')}
        self.assertEqual(retained, {'ubox-1-r2.apk', 'ubox-1-r10.apk', 'ubox-1-r3.apk'})
        self.assertEqual(report['actions']['retire'], 1)
        self.run_cli('--rollback', Path(first).name)
        self.add('ubox', content='different')
        self.index()
        report = self.run_cli('--explain-publish', '--package', 'ubox', code=1)
        self.assertEqual(report['actions']['conflict'], 2)
        self.assertEqual(len(report['blockers']), 1)
        self.assertEqual(report['blockers'][0]['paths'],
                         ['kernel-upgrades/ubox-1-r1.apk', 'native/ubox-1-r1.apk'])
        self.assertTrue(all(p['reason'] == 'historical_identity' for p in report['packages']))
        with self.assertRaises(LAN.SameVersionRebuildError):
            self.coordinate(self.freeze())
        self.assertEqual(str(self.active.readlink()), first)

    def test_shared_support_conflict_has_one_actionable_approval_digest(self):
        self.add('ubox')
        self.index()
        self.run_cli()
        self.add('ubox', content='\0binary difference')
        self.index()
        with self.packageinfo.open('a') as stream:
            stream.write('Package: ubox\nVersion: 1-r1\n')
        before = tree_state(self.root)
        report = self.run_cli('--explain-publish', '--package', 'ubox', code=1)
        self.assertEqual(tree_state(self.root), before)
        user, kernel = report['packages']
        self.assertEqual(user['diagnosis'], kernel['diagnosis'])
        self.assertTrue(user['diagnosis']['signatures_verified'])
        self.assertEqual(kernel['diagnosis']['decision']['action'], 'review_before_allocate')
        approval = self.root / 'approval.json'
        release.write_json(approval, dict(schema=1, reason='review of shared signed package',
                                          policy_version=LAN.DIAGNOSE.POLICY_VERSION, **kernel['diagnosis']))
        preview = self.run_cli('--allocate-rebuilds', '--dry-run', '--approval', approval)
        self.assertEqual(preview['releases'], [dict(name='ubox', before='1-r1', after='1-r2')])
        self.assertFalse(self.ledger.read_bytes())

    def test_missing_frozen_apk(self):
        frozen = self.freeze()
        (frozen / 'packages' / self.demo.name).unlink()
        result = self.run_cli('--explain-publish', '--artifacts', frozen, code=2)
        self.assertIn(self.demo.name, result['missing_inputs'][0])

    def test_three_allocations_then_stop_without_a_fourth_write(self):
        names = ('demo', 'next', 'third', 'fourth')
        with self.packageinfo.open('a') as stream:
            for name in names[1:]:
                self.add(name)
                stream.write(f'Package: {name}\nVersion: 1-r1\n')
        self.index()
        self.coordinate(self.freeze())
        first = self.active.readlink()
        self.add('demo', content='changed')
        self.index()
        attempts = []

        def make(args):
            if 'rebuild-targets' in args:
                name = names[len(attempts)]
                self.assertIn('NATIVE_REBUILD_PACKAGES=' + name, args)
                attempts.append(name)
                self.add(name, '1-r2', content='changed')
                self.index()
            if 'rolling-packages' in args:
                # A different recipe introduces another conflict on each refresh.
                name = names[len(attempts)]
                apk = self.add(name, content='changed')
                self.index()
                directory = Path(next(p.split('=', 1)[1] for p in args if p.startswith('ROLLING_APK_DIR=')))
                fragment = directory / 'package/demo' / name
                fragment.parent.mkdir(parents=True)
                fragment.write_text(f'{apk}\t{name}\t1-r1\tx86_64\n')

        args = argparse.Namespace(artifacts=None, approval=None, allocate_rebuilds=True, dry_run=False)
        with self.assertRaisesRegex(LAN.SameVersionRebuildError, 'fourth'):
            coordinator.run(self.tree, self.data, self.paths, self.root, 'publish', args, [], make,
                            lambda *a: None, plan_kernel=lambda *a, **k: self.paths.config)
        self.assertEqual(attempts, list(names[:3]))
        self.assertEqual(len(self.ledger.read_text().splitlines()), 3)
        self.assertNotIn('fourth', self.ledger.read_text())
        self.assertEqual(self.active.readlink(), first)

    def test_amd64_signed_group_and_retired_consumers(self):
        from native_build.kernel.packaging import graph
        from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger

        loader = Path('/lib64/ld-linux-x86-64.so.2')
        libc = next((p / 'libc.so.6' for p in (Path('/usr/lib64'), Path('/lib/x86_64-linux-gnu'))
                     if (p / 'libc.so.6').is_file()), None)
        if not libc or not loader.is_file():
            self.skipTest('x86-64 glibc host fixtures required')
        self.add('kmod-probe', depends=['linux-image-openwrt>=1'])
        self.add('consumer', depends=['kmod-probe'])
        self.index()
        self.run_cli()
        producers = read_producers_ledger(self.repo)
        for name in (*self.kernel['packages'], 'kmod-probe', 'consumer'):
            (self.repo / producers.pop(name)['filename']).unlink()
        write_producers_ledger(self.repo, producers)
        release_id = '7.3.8-2-amd64'
        version = '7.3.8-r2'
        self.kernel.update(schema_version=3, packages={}, sequence=2, kernel_release=release_id,
                           kernel_version=version, support_inputs_sha256='b' * 64, kbuild_tools={'compiler': 'fixture'})
        self.add('libc', track='m2', files={'usr/lib/libc.so.6': libc, 'usr/lib/' + loader.name: loader})
        self.add('grub2', track='kernel')
        self.kernel['support_packages'] = {'grub2': self.kernel['packages'].pop('grub2')}
        self.add('consumer', '1-r2')
        self.add('kmodloader-compat')
        for name, deps in graph(release_id, version).items():
            files = None
            if name == 'linux-headers-' + release_id:
                files = {'usr/src/linux-headers-' + release_id + '/' + helper: '/usr/bin/true'
                         for helper in ('scripts/basic/fixdep', 'scripts/mod/modpost', 'tools/objtool/objtool')}
            self.add(name, version, depends=deps, track='kernel', files=files)
        self.index()
        with patch.object(release.candidate, 'verify_assets'):
            incomplete = self.freeze('missing-kernel-deps')
        before = self.active.readlink()
        for dry_run in (True, False):
            with self.assertRaisesRegex(ValueError, 'unsatisfiable packages') as failed:
                self.coordinate(incomplete, dry_run=dry_run)
            for missing in ('linux-image-amd64', 'openwrt-kernel-groups', 'linux-headers-amd64', 'binutils'):
                self.assertIn(missing, str(failed.exception))
            self.assertEqual(self.active.readlink(), before)
        self.add('openwrt-kernel-upgrade', provides=['openwrt-kernel-components=1', 'openwrt-kernel-groups=1'])
        for tool in ('gcc', 'make', 'binutils'):
            self.add(tool)
        self.index()
        with patch.object(release.candidate, 'verify_assets'):
            bundle = self.freeze('amd64')
        report = self.run_cli('--explain-publish', '--artifacts', bundle)
        self.assertEqual(report['actions']['retire'], 2)
        self.assert_selected(report, self.run_cli('--artifacts', bundle))
        self.assertTrue((self.active / 'current/native/kmodloader-compat-1-r1.apk').exists())
        self.assertFalse((self.active / 'current/native/kmod-probe-1-r1.apk').exists())

    def test_schema2_bundle_and_rollback_history(self):
        self.kernel['schema_version'] = 2
        self.index()
        # A frozen schema-2 input does not require loose kernel assets.
        with patch.object(release.candidate, 'verify_assets'):
            bundle = self.freeze()
        report = self.run_cli('--explain-publish', '--artifacts', bundle)
        self.assert_selected(report, self.run_cli('--artifacts', bundle))
        first = self.active.resolve().name
        self.add('extra')
        self.index()
        with patch.object(release.candidate, 'verify_assets'):
            self.run_cli('--artifacts', self.freeze('second'))
        self.run_cli('--rollback', first)
        self.add('extra', content='changed')
        self.index()
        with patch.object(release.candidate, 'verify_assets'):
            report = self.run_cli('--explain-publish', '--artifacts', self.freeze('third'), code=1)
        self.assertIn('historical_identity', [p['reason'] for p in report['packages']])


class RepositoryABITests(SignedRepo):
    def test_simulated_selection_must_match_the_request_and_signed_index(self):
        client = ('client', '1-r1', 'a' * 64)
        provider = ('provider', '1-r2', 'b' * 64)
        identities = {key[:2]: key for key in (client, provider)}
        output = '(1/2) Installing provider (1-r2)\n(2/2) Installing client (1-r1)\nOK: 9 KiB in 2 packages\n'
        self.assertEqual(LAN.simulated_selection(output, client, identities), (provider, client))
        for bad in (output.split('\n', 1)[1], output.replace('2 packages', '1 package'),
                    output.replace('provider (1-r2)', 'client (1-r1)'), output.replace('1-r2', '1-r3'),
                    output.replace('client (1-r1)', 'unknown (1-r1)'), output.split('OK:')[0]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'Incomplete APK simulation'):
                LAN.simulated_selection(bad, client, identities)

    def shared(self, name, source, *args):
        output = self.root / name
        subprocess.run(['cc', '-shared', '-nostdlib', '-fPIC', '-x', 'c', '-', '-x', 'none',
                        '-o', output, *args], text=True, input=source, check=True)
        return output

    def provider(self, version, source, label=None):
        args = ['-Wl,-soname,libprobe.so.1']
        if label:
            script = self.root / 'versions.map'
            script.write_text(label + ' { global: *; };\n')
            args.append('-Wl,--version-script=' + str(script))
        library = self.shared('libprobe.so.1', source, *args)
        self.add('provider', version, files={'usr/lib/libprobe.so.1': library}, elf=True)
        return library

    def pair(self, label=None):
        library = self.provider('1-r1', 'int api(void){return 1;} int unused(void){return 1;}', label)
        client = self.shared('client.so', 'extern int api(void); int use(void){return api();}', library)
        self.add('client', files={'usr/lib/test/client.so': client}, depends=['so:libprobe.so.1'], elf=True)
        self.index()
        self.coordinate(self.freeze('baseline'))
        # Keep the original consumer only in the incremental signed view.
        from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger
        producers = read_producers_ledger(self.repo)
        (self.repo / producers.pop('client')['filename']).unlink()
        write_producers_ledger(self.repo, producers)

    def blocked(self, label, error):
        self.index()
        bundle = self.freeze(label)
        active = self.active.resolve()
        receipts = tree_state(self.server / 'upgrade-receipts')
        for dry_run in (True, False):
            with self.subTest(label=label, dry_run=dry_run), self.assertRaisesRegex(ValueError, error):
                self.coordinate(bundle, dry_run=dry_run)
            self.assertEqual(self.active.resolve(), active)
            self.assertEqual(tree_state(self.server / 'upgrade-receipts'), receipts)

    def test_same_soname_blocks_only_used_exports_of_reachable_providers(self):
        self.pair()
        self.provider('1-r2', 'int other(void){return 2;}')
        self.add('combined', depends=['client=1-r1', 'provider=1-r2'])
        other = self.shared('unrelated.so', 'int api(void){return 1;}')
        self.add('unrelated', files={'usr/lib/unrelated.so': other}, elf=True)
        self.blocked('removed', 'client.*libprobe.so.1.*missing strong symbols.*api')
        self.provider('1-r2', 'int api(void){return 2;}')
        self.index()
        self.assertEqual(self.coordinate(self.freeze('unused-removed'))['status'], 'published')

    def test_removed_provider_is_used_only_for_the_previous_solution(self):
        self.pair()
        repo = self.root / 'candidate/native'
        repo.mkdir(parents=True)
        shutil.copyfile(self.active / 'current/native/client-1-r1.apk', repo / 'client-1-r1.apk')
        replacement = self.shared('new.so', 'int other(void){return 1;}', '-Wl,-soname,libprobe.so.1')
        self.package(repo, 'replacement', files={'usr/lib/libprobe.so.1': replacement}, elf=True)
        index = LAN.index_repository(self.paths.apk, self.paths.keys, self.paths.keys, repo)
        with self.assertRaisesRegex(ValueError, 'client.*missing strong symbols.*api'):
            LAN.validate_repository_abi(self.paths.apk, self.paths.keys, repo.parent, {'native': index},
                                        self.root / 'audit', native=True, previous=self.active)

    def test_gnu_version_and_strong_symbol_are_independently_required(self):
        self.pair('PROBE_1')
        self.provider('1-r2', 'int api(void){return 2;}', 'PROBE_2')
        self.blocked('version', 'client.*libprobe.so.1.*missing version PROBE_1')
        self.provider('1-r2', 'int other(void){return 2;}', 'PROBE_1')
        self.blocked('symbol', 'client.*missing strong symbols.*api@PROBE_1')

    def test_exact_provider_pin_decides_both_compatible_and_incompatible_clients(self):
        source = 'int api(void){return 1;}'
        old = self.provider('1-r1', source, 'PROBE_1')
        self.index()
        self.coordinate(self.freeze('baseline'))
        use = 'extern int api(void); int use(void){return api();}'
        good = self.shared('good.so', use, old)
        new = self.provider('1-r2', source, 'PROBE_2')
        bad = self.shared('bad.so', use, new)
        deps = ['so:libprobe.so.1', 'provider=1-r1']
        self.add('client', files={'usr/lib/test/client.so': bad}, depends=deps, elf=True)
        self.blocked('wrong-pin', 'client.*missing version PROBE_2')
        self.add('client', files={'usr/lib/test/client.so': good}, depends=deps, elf=True)
        self.index()
        bundle = self.freeze('right-pin')
        self.assertEqual(self.coordinate(bundle, dry_run=True)['status'], 'dry-run')
        self.assertEqual(self.coordinate(bundle)['status'], 'published')
        self.assertEqual(self.coordinate(bundle)['status'], 'unchanged')

    def test_constraint_on_another_package_changes_a_nested_consumers_provider(self):
        source = 'int api(void){return 1;}'
        self.provider('1-r1', source, 'PROBE_1')
        self.index()
        self.coordinate(self.freeze('baseline'))
        new = self.provider('1-r2', source, 'PROBE_2')
        app = self.shared('client.so', 'extern int api(void); int use(void){return api();}', new)
        self.add('client', files={'usr/lib/test/client.so': app}, depends=['so:libprobe.so.1'], elf=True)
        self.index()
        self.coordinate(self.freeze('working'))
        self.add('combination', depends=['client', 'provider=1-r1'])
        self.blocked('mixed', 'combination.*client.*missing version PROBE_2')

    def test_first_older_consumer_and_provider_change_affecting_only_history(self):
        self.add('client', '2-r1')
        old = self.provider('1-r1', 'int api(void){return 1;}', 'PROBE_1')
        self.index()
        self.coordinate(self.freeze('baseline'))
        app = self.shared('client.so', 'extern int api(void); int use(void){return api();}', old)
        self.add('client', files={'usr/lib/test/client.so': app}, depends=['so:libprobe.so.1'], elf=True)
        self.provider('1-r2', 'int other(void){return 2;}', 'PROBE_1')
        self.blocked('first-older', 'client=1-r1.*missing strong symbols.*api@PROBE_1')
        self.provider('1-r2', 'int api(void){return 2;}', 'PROBE_1')
        self.index()
        self.coordinate(self.freeze('valid'))
        self.provider('1-r3', 'int other(void){return 3;}', 'PROBE_1')
        self.blocked('new-provider', 'client=1-r1.*missing strong symbols.*api@PROBE_1')

    def test_existing_older_defect_is_reported_but_cannot_grow(self):
        old = self.provider('1-r1', 'int api(void){return 1;} int extra(void){return 2;}', 'PROBE_1')
        app = self.shared('client.so', 'extern int api(void), extra(void); int use(void){return api()+extra();}', old)
        self.add('client', files={'usr/lib/test/client.so': app}, depends=['so:libprobe.so.1'], elf=True)
        self.index()
        self.coordinate(self.freeze('baseline'))
        self.add('client', '2-r1')
        self.provider('1-r2', 'int extra(void){return 2;}', 'PROBE_1')
        self.index()
        # Recreate a signed active batch accepted by the former newest-only audit.
        with patch.object(LAN, 'validate_symbols', return_value=[]):
            self.coordinate(self.freeze('historical'))
        self.add('unrelated')
        self.index()
        bundle = self.freeze('unrelated')
        for dry_run in (True, False):
            self.assertEqual(self.coordinate(bundle, dry_run=dry_run)['retained_abi_incompatibilities'], 1)
        receipt = release.read_json(self.server / 'upgrade-receipts' / (self.active.resolve().name + '.json'))
        self.assertEqual(receipt['stages']['userspace']['retained_incompatibilities'], [
            dict(request='client=1-r1', consumer='client=1-r1', path='/usr/lib/test/client.so')])
        self.provider('1-r3', 'int other(void){return 3;}', 'PROBE_1')
        self.blocked('worse', 'client=1-r1.*missing strong symbols.*extra@PROBE_1')

    def test_typed_symbols_and_ifunc(self):
        self.pair('PROBE_1')
        for kind, declaration in [('OBJECT', 'int api;'), ('TLS', '__thread int api;')]:
            self.provider('1-r2', declaration, 'PROBE_1')
            self.blocked(kind, 'api@PROBE_1.*STT_FUNC -> STT_' + kind)
        self.provider('1-r2', 'static int impl(void){return 1;} static void *resolve(void){return impl;}'
                      'int api(void) __attribute__((ifunc("resolve")));', 'PROBE_1')
        self.index()
        self.assertEqual(self.coordinate(self.freeze('ifunc'))['status'], 'published')

    def test_only_first_gnu_compatibility_version_satisfies_unversioned_relocation(self):
        self.pair()
        for label, valid in [('OTHER {}; LEGACY', False), ('LEGACY', True)]:
            self.provider('1-r2', 'int old(void){return 1;} __asm__(".symver old,api@LEGACY");', label)
            if valid:
                self.index()
                self.assertEqual(self.coordinate(self.freeze('compat'))['status'], 'published')
            else:
                self.blocked('hidden', 'missing strong symbols.*api')

    def test_export_can_move_into_reachable_dependency(self):
        self.pair()
        other = self.shared('other.so', 'int api(void){return 1;} int helper(void){return 2;}',
                            '-Wl,-soname,libother.so.1')
        self.add('other', files={'usr/lib/libother.so.1': other}, elf=True)
        lib = self.shared('replacement.so', 'extern int helper(void); int use(void){return helper();}',
                          '-Wl,-soname,libprobe.so.1', other)
        self.add('provider', '1-r2', files={'usr/lib/libprobe.so.1': lib}, elf=True,
                 depends=['so:libother.so.1'])
        self.index()
        self.assertEqual(self.coordinate(self.freeze('moved'))['status'], 'published')
        other = self.shared('other.so', 'int helper(void){return 3;}', '-Wl,-soname,libother.so.1')
        self.add('other', '1-r2', files={'usr/lib/libother.so.1': other}, elf=True)
        self.add('provider', '1-r3', files={'usr/lib/libprobe.so.1': lib}, elf=True,
                 depends=['so:libother.so.1'])
        self.blocked('transitive-loss', 'client.*missing strong symbols.*api')

    def test_weak_reference_and_unversioned_plugin_callback(self):
        lib = self.provider('1-r1', 'int api(void){return 1;} int optional(void){return 1;}')
        plugin = self.shared('plugin.so', 'extern int optional(void) __attribute__((weak));'
                             'extern int callback(void), api(void);'
                             'int use(void){return api()+callback()+(optional ? optional():0);}', lib)
        self.add('plugin', files={'usr/lib/test/plugin.so': plugin}, depends=['so:libprobe.so.1'], elf=True)
        self.index()
        self.coordinate(self.freeze('baseline'))
        self.provider('1-r2', 'int api(void){return 2;}')
        self.index()
        self.assertEqual(self.coordinate(self.freeze('weak'))['status'], 'published')

    def test_plain_package_with_ucode_module_requires_both_locks(self):
        plugin = self.shared('example.so', 'void uc_module_init(void){}')
        files = {'usr/lib/ucode/sub/example.so': plugin}
        self.add('example', files=files, elf=True)
        self.blocked('no-interpreter', 'ucode ABI preflight: missing interpreter')
        self.add('ucode', provides=['ucode-abi=123'])
        self.add('libucode123')
        self.blocked('no-lock', 'example lacks .*libucode123.*ucode-abi=123')
        self.add('example', files=files, depends=['libucode123', 'ucode-abi=123'], elf=True)
        self.index()
        self.assertEqual(self.coordinate(self.freeze('locked'))['status'], 'published')

    def test_undeclared_embedded_ucode_detected_by_needed(self):
        lib = self.shared('uc.so', 'int api(void){return 1;}', '-Wl,-soname,libucode.so.123')
        app = self.shared('embedded.so', 'extern int api(void); int use(void){return api();}', lib)
        self.add('ucode', provides=['ucode-abi=123'])
        self.add('libucode123', files={'usr/lib/libucode.so.123': lib}, elf=True)
        self.add('embedded', files={'usr/lib/test/embedded.so': app}, depends=['so:libucode.so.123'], elf=True)
        self.blocked('no-lock', 'embedded lacks .*libucode123.*ucode-abi=123')

    def test_removed_ucode_dependency_does_not_select_old_lock(self):
        self.add('ucode', provides=['ucode-abi=111'])
        self.add('example', '1-r9', depends=['ucode-abi=111'])
        self.index()
        self.coordinate(self.freeze('baseline'))
        self.add('ucode', '2-r1', provides=['ucode-abi=222'])
        self.add('example', '1-r10')
        self.index()
        self.assertEqual(self.coordinate(self.freeze('retired'))['status'], 'published')
        self.assertEqual(release.read_json(self.active / 'current/manifest.json')['ucode_abi'],
                         dict(abi='222', packages=['ucode']))

    def test_older_module_requires_its_own_lock_and_installable_interpreter(self):
        self.add('ucode', '2-r1', provides=['ucode-abi=222'])
        self.add('example', '2-r1')
        self.index()
        self.coordinate(self.freeze('baseline'))
        plugin = self.shared('example.so', 'void uc_module_init(void){}')
        files = {'usr/lib/ucode/example.so': plugin}
        self.add('libucode111')
        self.add('example', files=files, elf=True)
        self.blocked('older-no-lock', 'example: missing staged libucode ABI')
        self.add('example', files=files, elf=True, depends=['libucode111', 'ucode-abi=111'])
        self.blocked('older-no-interpreter', 'unsatisfiable packages')
        self.add('ucode', provides=['ucode-abi=111'])
        self.index()
        self.assertEqual(self.coordinate(self.freeze('older-locked'))['status'], 'published')

    def test_first_introduction_of_older_elf_checks_stamp_and_metadata(self):
        self.add('client', '2-r1')
        self.index()
        self.coordinate(self.freeze('baseline'))
        lib = self.provider('1-r1', 'int api(void){return 1;}')
        client = self.shared('client.so', 'extern int api(void); int use(void){return api();}', lib)
        files = {'usr/lib/test/client.so': client}
        self.add('client', files=files)
        self.blocked('no-inventory', 'client-1-r1: missing/stale ELF inventory')
        self.add('client', files=files, elf=True)
        self.blocked('no-metadata', 'client.*missing ELF metadata.*so:libprobe.so.1')
        self.add('client', files=files, elf=True, depends=['so:libprobe.so.1'])
        self.index()
        self.assertEqual(self.coordinate(self.freeze('valid'))['status'], 'published')

    def test_older_elf_can_use_exact_retained_private_provider(self):
        library = self.shared('libpriv.so', 'int api(void){return 1;}', '-Wl,-soname,libpriv.so')
        client = self.shared('client.so', 'extern int api(void); int use(void){return api();}',
                             library, '-Wl,-rpath,$ORIGIN/../private')
        self.add('private', files={'usr/lib/private/libpriv.so': library}, elf=True)
        self.add('client', '2-r1')
        self.index()
        self.coordinate(self.freeze('baseline'))
        self.add('private', '2-r1')
        self.add('client', files={'usr/lib/app/client.so': client}, depends=['private=1-r1'], elf=True)
        self.index()
        self.assertEqual(self.coordinate(self.freeze('older-private'))['status'], 'published')


class FailureTests(SignedRepo):
    def setUp(self):
        super().setUp()
        self.first = self.coordinate(self.freeze())
        self.batch = self.active.resolve().name
        self.receipts = self.server / 'upgrade-receipts'
        self.receipt = self.receipts / (self.batch + '.json')
        self.add('second')
        self.index()
        self.next = self.freeze('next')

    def unchanged(self):
        self.assertEqual(str(self.active.readlink()), self.first['active'])
        self.assertEqual(list(self.receipts.iterdir()), [self.receipt])
        self.assertEqual(list((self.public / 'releases').iterdir()), [self.active.resolve()])
        for directory in ('staging', 'kernel-snapshots', 'snapshots'):
            self.assertFalse(list((self.public / directory).glob('*')))

    def test_second_view_failure_and_receipt_failure(self):
        for owner, name in ((release.KERNEL, 'publish'), (transaction, 'write_receipt'),
                            (transaction, 'sync_directory')):
            with self.subTest(name=name), patch.object(owner, name, side_effect=OSError('stop')):
                with self.assertRaisesRegex(OSError, 'stop'):
                    self.coordinate(self.next)
                self.unchanged()

    def test_unchanged_repeats_current_abi_and_solver_checks(self):
        for check in ('validate_elf_abi', 'validate_ucode_abi', 'validate_snapshot_installability'):
            with self.subTest(check=check), patch.object(LAN, check, side_effect=ValueError(check)):
                with self.assertRaisesRegex(ValueError, check):
                    self.coordinate(self.root / 'bundle')
                self.unchanged()

    def test_real_elf_and_ucode_errors_stop_dry_run_and_commit(self):
        self.add('elf-app', files={'usr/bin/fixture': '/usr/bin/true'})
        self.index()
        with self.assertRaisesRegex(ValueError, 'missing/stale ELF inventory'):
            self.coordinate(self.freeze('no-inventory'), dry_run=True)
        self.unchanged()
        self.add('ucode-mod-demo')
        self.index()
        with self.assertRaisesRegex(ValueError, 'missing interpreter provider'):
            self.coordinate(self.freeze('no-interpreter'))
        self.unchanged()

    def test_interruption_at_atomic_switch(self):
        with patch.object(release, 'atomic_link', side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):
                self.coordinate(self.next)
        self.unchanged()

        def switched(path, target):
            self.assertTrue((self.receipts / (target.name + '.json')).is_file())
            transaction.atomic_link(path, target)
            raise KeyboardInterrupt()

        with patch.object(release, 'atomic_link', side_effect=switched):
            with self.assertRaises(KeyboardInterrupt):
                self.coordinate(self.next)
        self.assertTrue((self.active / 'current/native/second-1-r1.apk').is_file())
        self.assertEqual(len(list(self.receipts.iterdir())), 2)
        self.assertFalse(list((self.public / 'staging').iterdir()))
        release.rollback(self.data, self.paths, self.batch)
        self.assertEqual(str(self.active.readlink()), self.first['active'])

    def test_changes_after_solver_fail_closed(self):
        def tamper(percent, phase):
            if percent == 90:
                target = next((self.public / 'staging').glob('native-*/current/native/second-*.apk'))
                target.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'snapshot changed'):
            self.coordinate(self.next, progress=tamper)
        self.unchanged()

        def policy_drift(percent, phase):
            if percent == 90:
                self.ledger.write_text('# changed')
        with self.assertRaisesRegex(ValueError, 'ledger changed'):
            self.coordinate(self.next, progress=policy_drift)
        self.unchanged()

        def bundle_drift(percent, phase):
            if percent == 90:
                (self.next / 'packages/packages.adb').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'artifacts changed'):
            self.coordinate(self.next, progress=bundle_drift)
        self.unchanged()

    def test_retained_file_tampering_cannot_modify_active(self):
        live = self.active / 'current/native' / self.demo.name
        before = LAN.sha256(live)

        def tamper(percent, phase):
            if percent == 90:
                file = next((self.public / 'staging').glob('native-*/current/native/demo-*.apk'))
                self.assertFalse(file.samefile(live))
                file.write_bytes(b'changed')

        with self.assertRaisesRegex(ValueError, 'snapshot changed'):
            self.coordinate(self.next, progress=tamper)
        self.assertEqual(LAN.sha256(live), before)
        self.unchanged()

    def test_only_effective_policy_changes_invalidate_prepared_batch(self):
        self.data = release.configuration(self.config)
        origin = release.read_json(self.config)

        def drift(percent, phase):
            if percent == 90:
                release.write_json(self.config, dict(origin, base_url='https://changed.invalid'))

        with self.assertRaisesRegex(RuntimeError, 'configuration changed'):
            self.coordinate(self.next, progress=drift)
        self.unchanged()
        release.write_json(self.config, origin)

        def ignored(percent, phase):
            if percent == 90:
                release.write_json(self.config, dict(origin, upgrade_preflight={'ssh_target': 'not-used'}))

        self.assertEqual(self.coordinate(self.next, progress=ignored)['status'], 'published')
        receipt = self.receipts / (self.active.resolve().name + '.json')
        self.assertNotIn('not-used', receipt.read_text())
        self.assertEqual(release.read_json(receipt)['validation']['policy_sha256'], digest(origin))

    def test_rollback_rejects_link_to_identical_bytes(self):
        self.coordinate(self.next)
        live = self.active.resolve()
        old = self.public / 'releases' / self.batch / 'current/native' / self.demo.name
        old.unlink()
        old.symlink_to(self.demo)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            release.rollback(self.data, self.paths, self.batch)
        self.assertEqual(self.active.resolve(), live)

    def test_rollback_detects_changes_after_first_view_was_verified(self):
        self.coordinate(self.next)
        live = self.active.resolve()
        verify = views.verify_view

        def drift(paths, root, view, **kwargs):
            result = verify(paths, root, view, **kwargs)
            if view == 'kernel-upgrades':
                (root.parent / 'current/native' / self.demo.name).write_bytes(b'changed')
            return result

        with patch.object(views, 'verify_view', side_effect=drift):
            with self.assertRaisesRegex(ValueError, 'changed during verification'):
                release.rollback(self.data, self.paths, self.batch)
        self.assertEqual(self.active.resolve(), live)

    def test_active_drift_is_not_overwritten(self):
        other = self.public / 'releases/native-other'
        shutil.copytree(self.active.resolve(), other)
        def drift(percent, phase):
            if percent == 90:
                release.atomic_link(self.active, Path('releases/native-other'))
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.coordinate(self.next, progress=drift)
        self.assertEqual(self.active.resolve(), other)
        self.assertEqual(list(self.receipts.iterdir()), [self.receipt])
        self.assertFalse(list((self.public / 'staging').iterdir()))

    def test_invalid_signature_even_if_file_digests_updated(self):
        apk = self.next / 'packages/second-1-r1.apk'
        buf = bytearray(apk.read_bytes())
        buf[-6] ^= 1
        apk.write_bytes(buf)
        ledger = apk.parent / '.repo-producers.json'
        producers = release.read_json(ledger)
        producers['packages']['second']['sha256'] = LAN.sha256(apk)
        release.write_json(ledger, producers)
        frozen = release.read_json(self.next / 'manifest.json')
        for p in (apk, ledger):
            frozen['files'][str(p.relative_to(self.next))] = LAN.sha256(p)
        release.write_json(self.next / 'manifest.json', frozen)
        with self.assertRaisesRegex(RuntimeError, 'verify'):
            self.coordinate(self.next)
        self.unchanged()

    def test_rollback_versions_reject_unknown_missing_mismatched_or_incomplete(self):
        self.coordinate(self.next)
        current = self.active.resolve()
        saved = release.read_json(self.receipt)
        self.receipt.unlink()
        with self.assertRaises(FileNotFoundError):
            release.rollback(self.data, self.paths, self.batch)
        for bad in (dict(saved, schema=99), dict(saved, batch='native-other'), dict(saved, validation={}),
                    dict(saved, status='rejected'), dict(saved, schema=1)):
            release.write_json(self.receipt, bad)
            with self.assertRaises(ValueError):
                release.rollback(self.data, self.paths, self.batch)
            self.assertEqual(self.active.resolve(), current)
        legacy = dict(schema=1, status='passed', stages=saved['stages'], baseline={'model': 'packages'})
        for view, kind in transaction.STAGES:
            legacy['stages'][kind]['snapshot'] = str(self.public / 'staging' / self.batch / view)
        release.write_json(self.receipt, legacy)
        release.rollback(self.data, self.paths, self.batch)
        self.assertEqual(self.active.resolve().name, self.batch)

    def test_low_level_aliases_are_protected_without_device_config(self):
        for guard in (LAN.GUARD, release.KERNEL.GUARD):
            with patch.object(guard, 'TREE', self.tree):
                self.assertIsNone(guard.policy(self.server))
                with self.assertRaisesRegex(ValueError, 'coordinated'):
                    guard.require_coordinator(self.server)
            with self.assertRaisesRegex(ValueError, 'coordinated'):
                guard.require_coordinator(self.server)
        with self.assertRaisesRegex(ValueError, 'coordinated'):
            release.KERNEL.publish(self.repo, self.server, self.paths.apk, self.key, self.paths.keys)
        with self.assertRaisesRegex(ValueError, 'coordinated'):
            LAN.publish(argparse.Namespace(source_root=self.tree, native_repo=self.repo, kernel='1',
                                           destination=self.server, dry_run=False))
        self.unchanged()


class AllocationTests(SignedRepo):
    def setUp(self):
        super().setUp()
        self.coordinate(self.freeze())
        self.add('demo', content='new package data')
        self.index()
        self.local = self.freeze('conflict')

    def conflict(self):
        with self.assertRaises(LAN.SameVersionRebuildError) as exc:
            self.coordinate(self.local, dry_run=True)
        return exc.exception

    def test_allocation_tracks_exact_dependencies_in_signed_index(self):
        self.add('demo-dev', depends=['demo=1-r1'])
        self.index()
        self.local = self.freeze('with-client')
        rows = allocation.apply(self.tree, self.data, self.paths, self.conflict().entries)
        self.assertEqual(rows, [dict(name='demo', before='1-r1', after='1-r2')])
        self.assertEqual(LAN.ALLOCATE.ledger_entries(self.ledger.read_text()), {
            'ELF_REBUILD_demo_1-r1': '1-r2', 'ELF_DEP_demo_1-r1': 'demo=1-r2'})

    def test_abi_pin_uses_binary_name_and_follows_next_reservation(self):
        row = dict(name='libdemo2', key='ELF_REBUILD_libdemo_1-r1', recipe='1-r1',
                   before='1-r1', after='1-r2')
        unrelated = [dict(depends=['libdemo2>=1-r1', 'libdemo2=0-r1', 'libdemo=1-r1',
                                   'so:libdemo.so.2=1-r1'])]
        self.assertNotIn('ELF_DEP_', allocation.update('', [row], packages=unrelated))
        text = allocation.update('', [row], packages=[dict(depends=['libdemo2=1-r1'])])
        self.assertIn('ELF_DEP_libdemo2_1-r1:=libdemo2=1-r2\n', text)
        next_row = dict(row, before='1-r2', after='1-r3')
        updated = allocation.update(text, [next_row], packages=[dict(depends=['libdemo2=1-r2'])])
        self.assertEqual(LAN.ALLOCATE.ledger_entries(updated), {
            'ELF_REBUILD_libdemo_1-r1': '1-r3', 'ELF_DEP_libdemo2_1-r1': 'libdemo2=1-r3'})
        self.assertEqual(updated.count('ELF_DEP_'), 1)

    def test_preview_revalidation_and_reservation_recovery(self):
        error = self.conflict()
        preview = self.cli('--allocate-rebuilds', '--dry-run')
        self.assertEqual(preview['status'], 'allocation-preview')
        self.assertEqual(preview['repository_checks'], 'not_run')
        self.assertFalse(self.ledger.read_text())
        self.assertEqual(preview['releases'], [dict(name='demo', before='1-r1', after='1-r2')])
        self.assertFalse((self.paths.work / 'release-allocations').exists())
        original = self.ledger.read_text()
        for changes in (dict(report_sha256='0' * 64), dict(new_sha256='0' * 64)):
            with self.assertRaisesRegex(ValueError, 'evidence changed'):
                allocation.apply(self.tree, self.data, self.paths, [dict(error.entries[0], **changes)])
            self.assertEqual(self.ledger.read_text(), original)
        with self.assertRaisesRegex(ValueError, 'history changed'):
            allocation.apply(self.tree, self.data, self.paths, error.entries, expected_state={})
        first = allocation.apply(self.tree, self.data, self.paths, error.entries)
        self.assertEqual(self.ledger.read_text(), 'ELF_REBUILD_demo_1-r1:=1-r2\n')
        self.assertEqual(first, allocation.apply(self.tree, self.data, self.paths, error.entries))
        self.assertEqual(self.ledger.read_text(), 'ELF_REBUILD_demo_1-r1:=1-r2\n')

    def test_all_or_nothing_and_approval_digests(self):
        error = self.conflict()
        entry = error.entries[0]
        review = dict(entry, decision={'action': 'review_before_allocate'})
        approval = dict(schema=1, policy_version=LAN.DIAGNOSE.POLICY_VERSION,
                        reason='test approval', **diagnosis.evidence(review))
        self.assertIn('after', allocation.plan(self.tree, self.data, self.paths, [review], [approval])[0])
        for key in ('snapshot', 'report_sha256', 'new_sha256', 'old_sha256', 'policy_version'):
            item = allocation.plan(self.tree, self.data, self.paths, [review], [dict(approval, **{key: 'stale'})])
            self.assertIn('blocked', item[0])
        self.add('tool', track='m2')
        self.index()
        for track, filename in (('m2', 'tool-1-r1.apk'), ('kernel', 'kernel-1-r1.apk')):
            other = dict(entry, name=filename.split('-')[0], new_sha256=LAN.sha256(self.repo / filename))
            rows = allocation.plan(self.tree, self.data, self.paths, [entry, other])
            self.assertIn('after', rows[0])
            self.assertIn(track, rows[1]['blocked'])
            with self.assertRaises(ValueError):
                allocation.update('', rows)
        self.assertFalse(self.ledger.read_text())

    def test_real_review_uses_the_report_and_original_approval_bytes(self):
        self.add('demo', content='\0opaque change')
        self.index()
        self.local = self.freeze('review')
        report = self.cli('--explain-publish', '--package', 'demo', code=1)
        row = report['packages'][0]
        self.assertEqual(row['diagnosis']['decision']['action'], 'review_before_allocate')
        self.assertIn('blocked', row['allocation'])
        evidence = row['diagnosis']
        approval = dict(schema=1, policy_version=LAN.DIAGNOSE.POLICY_VERSION, reason='reviewed fixture',
                        **{k: evidence[k] for k in ('name', 'report_sha256', 'new_sha256', 'old_sha256', 'snapshot')})
        path = self.root / 'approval.json'
        release.write_json(path, dict(approval, report_sha256='f' * 64))
        result = self.cli('--dry-run', '--allocate-rebuilds', '--approval', path)
        self.assertTrue(result['blockers'])
        release.write_json(path, approval)
        result = self.cli('--dry-run', '--allocate-rebuilds', '--approval', path)
        self.assertFalse(result['blockers'])
        self.assertEqual(result['releases'][0]['after'], '1-r2')
        self.assertFalse(self.ledger.read_text())
        entry = self.conflict().entries
        self.assertEqual(entry[0]['report_sha256'], approval['report_sha256'])
        expected = LAN.sha256(path)
        path.write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, 'Approval changed'):
            allocation.apply(self.tree, self.data, self.paths, entry, [approval],
                             approval_path=path, approval_sha256=expected)
        self.assertFalse(self.ledger.read_text())
        allocation.apply(self.tree, self.data, self.paths, entry, [approval],
                         approval_path=path, approval_sha256=LAN.sha256(path))
        self.assertEqual(self.ledger.read_text(), 'ELF_REBUILD_demo_1-r1:=1-r2\n')

    def test_allocation_rechecks_producer_and_ledger_after_planning(self):
        entries = self.conflict().entries
        original = allocation.plan
        for path in (self.repo / '.repo-producers.json', self.ledger):
            with self.subTest(path=path):
                before = path.read_bytes()
                def drift(*args, **kwargs):
                    result = original(*args, **kwargs)
                    path.write_bytes(before + b'\n')
                    return result
                with patch.object(allocation, 'plan', side_effect=drift):
                    with self.assertRaisesRegex(ValueError, 'changed during allocation'):
                        allocation.apply(self.tree, self.data, self.paths, entries)
                self.assertEqual(path.read_bytes(), before + b'\n')
                path.write_bytes(before)
                self.assertFalse((self.paths.work / 'release-allocations').exists())
                self.assertFalse(self.ledger.read_bytes())

    def test_only_version_or_coallocated_exact_pins_can_change(self):
        versions = dict(demo=('1-r1', '1-r2'), lib=('2-r1', '2-r2'))
        original = self.package(self.root / 'before', 'demo', depends=['lib=2-r1', 'libextra=2-r1'])
        for content, deps, allowed in (
                ('original', ['lib=2-r1', 'libextra=2-r1'], True),
                ('original', ['lib=2-r2', 'libextra=2-r1'], True),
                ('changed', ['lib=2-r2', 'libextra=2-r1'], False),
                ('original', ['lib=2-r2', 'libextra=2-r2'], False),
                ('original', ['lib=2-r3', 'libextra=2-r1'], False),
                ('original', ['lib>=2-r2', 'libextra=2-r1'], False)):
            with self.subTest(content=content, deps=deps):
                new = self.package(self.root / 'after', 'demo', '1-r2', content, deps)
                if allowed:
                    self.assertEqual(diagnosis.verify_rebuild(self.paths, original, new, 'demo', versions),
                                     LAN.sha256(new))
                else:
                    with self.assertRaisesRegex(ValueError, 'post-allocation'):
                        diagnosis.verify_rebuild(self.paths, original, new, 'demo', versions)

    def test_rebuild_only_moves_exact_package_aliases_with_the_producer(self):
        versions = dict(demo=('1-r1', '1-r2'))
        fixed = ['demo-any', 'so:libdemo.so.1=1-r1', 'unrelated=4-r1']
        original = self.package(self.root / 'before', 'demo',
                                provides=['hostapd=1-r1', 'wpa-supplicant=1-r1', *fixed])
        bumped = ['hostapd=1-r2', 'wpa-supplicant=1-r2']
        for provides, allowed in (
                ([*bumped, *fixed], True),
                ([*bumped, *fixed, 'extra=1-r2'], False),
                ([*bumped, *fixed[1:]], False),
                (['hostapd=1-r3', bumped[1], *fixed], False),
                (['hostapd=1-r1', bumped[1], *fixed], False),
                ([*bumped, 'demo-any=1-r2', *fixed[1:]], False),
                ([*bumped, fixed[0], 'so:libdemo.so.1=1-r2', fixed[2]], False),
                ([*bumped, *fixed[:2], 'unrelated=4-r2'], False)):
            with self.subTest(provides=provides):
                rebuilt = self.package(self.root / 'after', 'demo', '1-r2', provides=provides)
                if allowed:
                    self.assertEqual(diagnosis.verify_rebuild(self.paths, original, rebuilt, 'demo', versions),
                                     LAN.sha256(rebuilt))
                else:
                    with self.assertRaisesRegex(ValueError, 'post-allocation provides'):
                        diagnosis.verify_rebuild(self.paths, original, rebuilt, 'demo', versions)

    def test_only_the_matching_elf_inventory_version_can_change(self):
        source = self.root / 'inventory.json'
        versions = dict(demo=('1-r1', '1-r2'))

        def apk(version, package='demo', extra=False):
            release.write_json(source, dict(package=package, version=version, files=['unexpected'] if extra else []))
            return self.package(self.root / 'inventory', 'demo', version,
                                files={f'usr/lib/apk/packages/{package}.elf.json': source})

        original = apk('1-r1')
        rebuilt = apk('1-r2')
        self.assertEqual(diagnosis.verify_rebuild(self.paths, original, rebuilt, 'demo', versions),
                         LAN.sha256(rebuilt))
        with self.assertRaisesRegex(ValueError, 'post-allocation drift'):
            diagnosis.verify_rebuild(self.paths, original, apk('1-r2', extra=True), 'demo', versions)
        with self.assertRaisesRegex(ValueError, 'post-allocation drift'):
            diagnosis.verify_rebuild(self.paths, apk('1-r1', 'demo-dev'), apk('1-r2', 'demo-dev'), 'demo', versions)

    def test_retry_rebuild_refresh_freeze_without_production_lock(self):
        calls = []
        def make(args):
            with (self.server / '.upgrade-publish.lock').open('rb') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if 'rebuild-targets' in args:
                calls.append('rebuild')
                self.assertIn('NATIVE_REBUILD_PACKAGES=demo', args)
                self.demo = self.add('demo', '1-r2', 'new package data')
                self.index()
            elif 'rolling-packages' in args:
                calls.append('rolling')
                inventory = Path(next(s.split('=', 1)[1] for s in args if s.startswith('ROLLING_APK_DIR=')))
                fragment = inventory / 'package/demo/demo'
                fragment.parent.mkdir(parents=True)
                fragment.write_text(f'{self.demo}\tdemo\t1-r2\tx86_64\n')
            else:
                self.assertIn('kernel-tools', args)
                calls.append('tools')
        def kernel(*args, **kwargs):
            calls.append('plan')
            return self.paths.config
        args = argparse.Namespace(artifacts=None, approval=None, allocate_rebuilds=True, dry_run=False)
        result = coordinator.run(self.tree, self.data, self.paths, self.root, 'publish', args, [], make,
                                 lambda *a: None, plan_kernel=kernel)
        self.assertEqual(calls, ['rebuild', 'tools', 'plan', 'rolling'])
        self.assertEqual(result['status'], 'published')
        self.assertTrue((self.active / 'current/native/demo-1-r2.apk').is_file())
        self.assertFalse(list((self.paths.work / 'release-allocations').iterdir()))

    def test_rejected_drift_cannot_be_published_on_a_later_retry(self):
        allocation.apply(self.tree, self.data, self.paths, self.conflict().entries)
        self.add('demo', '1-r2', 'unrelated data')
        self.index()
        with self.assertRaisesRegex(ValueError, 'post-allocation drift'):
            release.main(['--source-root', str(self.tree), '--config', str(self.config)])
        self.assertFalse((self.active / 'current/native/demo-1-r2.apk').exists())

    def test_interrupted_rebuild_still_requires_matching_reservation(self):
        allocation.apply(self.tree, self.data, self.paths, self.conflict().entries)
        self.add('demo', '1-r2', 'new package data')
        self.index()
        before = self.ledger.read_text()
        self.ledger.write_text(before.replace('1-r2', '1-r3'))
        report = self.cli('--explain-publish', code=1)
        self.assertIn('reservation changed', report['blockers'][0]['reason'])
        with self.assertRaisesRegex(ValueError, 'reservation changed'):
            release.main(['--source-root', str(self.tree), '--config', str(self.config)])
        self.ledger.write_text(before)
        self.assertEqual(self.cli()['status'], 'published')
        self.assertFalse(list((self.paths.work / 'release-allocations').iterdir()))

    def test_concurrent_publisher_uses_the_reservation_during_rebuild(self):
        self.add('demo', '1-r2', 'other publisher')
        self.index()
        peer = self.freeze('peer')
        self.add('demo', '1-r1', 'new package data')
        self.index()
        rebuilt = []

        def make(args):
            if 'rebuild-targets' in args:
                if not rebuilt:
                    transaction.coordinate(self.tree, self.data, self.paths, peer, dry_run=False,
                                           frozen=True, progress=lambda *a: None)
                version = LAN.ALLOCATE.ledger_entries(self.ledger.read_text())['ELF_REBUILD_demo_1-r1']
                rebuilt.append(version)
                self.demo = self.add('demo', version, 'new package data')
                self.index()
            elif 'rolling-packages' in args:
                inventory = Path(next(s.split('=', 1)[1] for s in args if s.startswith('ROLLING_APK_DIR=')))
                fragment = inventory / 'package/demo/demo'
                fragment.parent.mkdir(parents=True)
                fragment.write_text(f'{self.demo}\tdemo\t{rebuilt[-1]}\tx86_64\n')

        args = argparse.Namespace(artifacts=None, approval=None, allocate_rebuilds=True, dry_run=False)
        result = coordinator.run(self.tree, self.data, self.paths, self.root, 'publish', args, [], make,
                                 lambda *a: None, plan_kernel=lambda *a, **k: self.paths.config)
        self.assertEqual(result['status'], 'published')
        self.assertEqual(rebuilt, ['1-r2', '1-r3'])
        current = self.active / 'current/native'
        self.assertEqual(LAN.sha256(current / 'demo-1-r2.apk'), LAN.sha256(peer / 'packages/demo-1-r2.apk'))
        self.assertEqual(LAN.sha256(current / 'demo-1-r3.apk'), LAN.sha256(self.demo))
        self.assertFalse(list((self.paths.work / 'release-allocations').iterdir()))

    def test_interrupted_second_reservation_binds_the_exact_previous_build(self):
        allocation.apply(self.tree, self.data, self.paths, self.conflict().entries)
        self.add('demo', '1-r2', 'other publisher')
        self.index()
        transaction.coordinate(self.tree, self.data, self.paths, self.freeze('peer'),
                               dry_run=False, frozen=True, progress=lambda *a: None)
        self.add('demo', '1-r2', 'new package data')
        self.index()
        self.local = self.freeze('again')
        allocation.apply(self.tree, self.data, self.paths, self.conflict().entries)
        result = self.cli('--dry-run', '--allocate-rebuilds')
        self.assertEqual(result['releases'], [dict(name='demo', before='1-r2', after='1-r3')])
        self.add('demo', '1-r2', 'unapproved change')
        self.index()
        report = self.cli('--explain-publish', code=1)
        self.assertIn('reservation changed', report['blockers'][0]['reason'])

    def test_full_build_retry_rebinds_both_media_to_new_index(self):
        output = self.root / 'vm-artifacts'
        config = self.paths.config
        config.write_text('CONFIG_TARGET_x86_64=y\n')
        media_indexes = []
        plans = []

        def kernel(tree, data, paths, scratch, *, config_path):
            # The real verifier extracts signed tool files into a fresh directory.
            (scratch / 'payload').mkdir()
            plans.append(scratch / 'kernel-plan.json')
            plans[-1].write_text('{}')
            return config

        def media(repo):
            self.paths.images.mkdir(parents=True, exist_ok=True)
            sha = LAN.sha256(repo / 'packages.adb')
            media_indexes.append(sha)
            image = self.paths.images / 'disk.img.gz'
            installer = self.paths.images / 'installer.iso'
            image.write_text('disk ' + sha)
            installer.write_text('installer ' + sha)
            release.write_json(self.paths.image_manifest, dict(
                repo_index_sha256=sha, kernel_manifest_sha256=LAN.sha256(self.paths.kernel),
                public_key_sha256=self.kernel['public_key_sha256'], config_path=str(config),
                config_sha256=LAN.sha256(config), image_path=str(image), image_sha256=LAN.sha256(image),
                installer_iso=dict(path=str(installer), sha256=LAN.sha256(installer))))

        def make(args):
            if 'kernel-tools' in args:
                return
            if 'rebuild-targets' in args:
                self.demo = self.add('demo', '1-r2', 'new package data')
                self.index()
                return
            self.assertIn(f'NATIVE_KERNEL_PLAN={plans[-1]}', args)
            if 'images' in args:
                repo = Path(next(p.split('=', 1)[1] for p in args if p.startswith('NATIVE_REPO_DIR=')))
                self.assertNotEqual(repo, self.repo)
                media(repo)
                return
            if 'rolling-packages' not in args:
                media(self.repo)
            inventory = Path(next(s.split('=', 1)[1] for s in args if s.startswith('ROLLING_APK_DIR=')))
            fragment = inventory / 'package/demo/demo'
            fragment.parent.mkdir(parents=True)
            version = self.demo.name.removeprefix('demo-').removesuffix('.apk')
            fragment.write_text(f'{self.demo}\tdemo\t{version}\tx86_64\n')

        args = argparse.Namespace(artifacts=None, approval=None, allocate_rebuilds=True,
                                  rolling=False, vm_artifacts=output, dry_run=False)
        result = coordinator.run(self.tree, self.data, self.paths, self.root, 'build', args, [], make,
                                 lambda *a: None, plan_kernel=kernel)
        self.assertEqual(result['status'], 'published')
        self.assertEqual(len(set(plans)), 2)
        manifest, _, _ = release.verify_bundle(self.paths, output)
        self.assertEqual(len(set(media_indexes)), 2)
        self.assertEqual(manifest['index_sha256'], media_indexes[-1])
        self.assertEqual((output / 'disk.img.gz').read_text(), 'disk ' + media_indexes[-1])
        self.assertEqual((output / 'installer.iso').read_text(), 'installer ' + media_indexes[-1])


if __name__ == '__main__':
    unittest.main()
