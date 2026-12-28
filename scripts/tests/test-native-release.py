#!/usr/bin/env python3
"""Native release coordination and immutable production history."""
import argparse
from contextlib import chdir
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_release_fixture import SignedRepo
from native_build.compat import load_script
from native_build.apk import apk_db_identity, index_apk_files
from native_build.hashing import sha256_file
from native_build.kernel import inputs, packaging, tools
from native_build.release import allocation, history, kernel as planning
from native_build.release.retention import published_replacements, reviewed_apks
from native_build.root.metadata import seed_kernel_baseline
from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger

RELEASE = load_script('native-release')


class RebuildTargetTests(unittest.TestCase):
    def test_explicit_toolchain_outputs_without_profile_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            repo, work, m2 = tree / 'repo', tree / 'work', tree / 'm2'
            repo.mkdir()
            work.mkdir()
            config, info = work / 'config', work / 'info'
            config.write_text('CONFIG_PACKAGE_demo=y\n')
            info.write_text('Source-Makefile: package/feeds/packages/gcc/Makefile\nPackage: gcc-go\n'
                            'Source-Makefile: package/libs/glibc/Makefile\nPackage: libc32\n'
                            'Source-Makefile: package/demo/Makefile\nPackage: demo\n')
            write_producers_ledger(repo, {'libc32': dict(track='userspace', source='package/libs/glibc'),
                                          'gcc': dict(track='m2', source='m2')})
            args = ['rebuild-targets', '--repo', str(tree), '--config', str(config), '--packageinfo', str(info),
                    '--packages-dir', str(repo), '--work-dir', str(work), '--m2-dir', str(m2),
                    '--make', 'make', '--packages']
            with (patch.object(RELEASE.toolchain_packages, 'ensure_packages', return_value=True) as ensure,
                  patch.object(RELEASE, 'sync_repo_metadata_to_workspace') as sync,
                  patch.object(RELEASE.subprocess, 'run') as make):
                with self.assertRaisesRegex(ValueError, 'outside userspace'):
                    RELEASE.main(args + ['gcc-go gcc'])
                ensure.assert_not_called()
                RELEASE.main(args + ['gcc-go libc32'])
                ensure.assert_called_once_with(tree, m2, repo, config, work, {'gcc-go', 'libc32'})
                sync.assert_called_once_with(tree, repo, repo / '.repo-index.flock', work)
                make.assert_not_called()
                ensure.return_value = False
                RELEASE.main(args + ['gcc-go demo'])
                self.assertEqual(ensure.call_args.args[-1], {'gcc-go'})
                sync.assert_called_once()
                self.assertEqual(make.call_args.args[0], ['make', '-r', f'NATIVE_CONFIG={config}',
                                                          'NATIVE_EXTRA_PACKAGES=demo', 'package/demo/compile'])


class JenkinsSelectionTests(unittest.TestCase):
    def vm_result(self, name):
        row = dict(name=name, status='PASS')
        if name in ('network-smoke', 'systemd-guest-smoke.sh', 'boot-readiness-guest.py'):
            row['network_links'] = {
                link: [dict(boot_id=f'00000000-0000-4000-8000-{i:012d}', rx=121, tx=543) for i in (1, peer)]
                for link, peer in ([('lan', 2), ('wan', 3)] if name == 'network-smoke' else [('services', 2)])
            }
        return row

    def test_vm_command_uses_pinned_fixture_and_read_only_plan(self):
        ci = load_script('jenkins-release')
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            root = Path(tmp)
            baseline = 'releases/native-test'
            (root / baseline).mkdir(parents=True)
            (root / 'active').symlink_to(baseline)
            (root / 'incoming').mkdir()
            (root / 'logs').mkdir()
            (root / 'source').mkdir()
            ci.write_json(root / 'image-manifest.json', dict(installed_packages=[]))
            plan = dict(schema=1, mode='selected', manifest_sha256='1' * 64, baseline=baseline, risk='low',
                        summary='Router boot', cases=['network-smoke'], reasons={'network-smoke': 'Boot'}, excluded={})
            ci.write_json(root / 'incoming/test.vm-test-plan.json', plan)
            report = dict(candidate='test', manifest_sha256=plan['manifest_sha256'])
            with patch.multiple(ci, CI=root, BUNDLE=root, SOURCE=root / 'source', ACTIVE=root / 'active',
                                LOGS=root / 'logs'), patch.object(ci.subprocess, 'Popen') as popen:
                proc = popen.return_value.__enter__.return_value

                def finish():
                    results = root / 'logs/vm/vm-tests'
                    results.mkdir()
                    ci.write_json(results / 'summary.json', dict(status='PASS', results=[
                        self.vm_result('network-smoke')]))
                    return 0

                proc.wait.side_effect = finish
                ci.run_vm(report)
            command = popen.call_args.args[0]
            self.assertIn('--unshare-net', command)
            for source, target in ((root / baseline, '/feed'), (root / 'logs/vm-test-plan.json', '/plan/vm-test-plan.json')):
                i = command.index(source)
                self.assertEqual(command[i-1:i+2], ['--ro-bind', source, target])
            self.assertEqual(report['vm_argv'][-4:-2], ['-j', '3'])
            self.assertEqual(report['vm_argv'][-2:], ['--plan', '/plan/vm-test-plan.json'])
            self.assertNotIn('--suite', report['vm_argv'])

    def test_plan_archive_and_required_results(self):
        ci = load_script('jenkins-release')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'incoming').mkdir()
            sidecar = root / 'incoming/test.vm-test-plan.json'
            report = dict(candidate='test', manifest_sha256='1' * 64)
            baseline = 'releases/native-first'
            ci.write_json(root / 'image-manifest.json', dict(installed_packages=[
                dict(name='ppp-mod-pppoe'), dict(name='systemd-hostnamed')]))
            plan = dict(schema=1, mode='selected', manifest_sha256=report['manifest_sha256'],
                        baseline=baseline, risk='low', summary='Boot readiness', cases=['services'],
                        reasons={'services': 'Service ordering'}, excluded={'pppoe': 'Unchanged'})
            with patch.multiple(ci, CI=root, LOGS=root, BUNDLE=root):
                self.assertIsNone(ci.vm_selection(report, baseline))
                self.assertIn('pppoe', report['required_results'])
                ci.write_json(sidecar, plan)
                self.assertEqual(ci.vm_selection(report, baseline), {'services', 'network-smoke'})
                self.assertEqual(ci.read_json(root / 'vm-test-plan.json'), plan)
                required = report['required_results']
                self.assertEqual(set(required), {'network-smoke', 'systemd-guest-smoke.sh', 'boot-readiness-guest.py'})
                results = [self.vm_result(n) for n in required]
                ci.check_vm_results(dict(status='PASS', results=results), required)
                mixed = [self.vm_result(n) for n in reversed(required)]
                next(r for r in mixed if r['name'] == 'network-smoke')['network_links']['lan'][1]['boot_id'] = (
                    '00000000-0000-4000-8000-000000000004')
                with self.assertRaisesRegex(ValueError, 'network-smoke LAN pair'):
                    ci.check_vm_results(dict(status='PASS', results=mixed), required)
                with self.assertRaisesRegex(ValueError, 'two-VM'):
                    ci.check_vm_results(dict(status='PASS', results=[dict(name=n, status='PASS')
                                                                    for n in required]), required)
                for rows in ([], results[1:], results * 2, [*results[1:], dict(results[0], status='SKIP')]):
                    with self.assertRaises(RuntimeError):
                        ci.check_vm_results(dict(status='PASS', results=rows), required)
                self.assertIsNone(ci.vm_selection(report, 'releases/native-new'))
                self.assertEqual(report['vm_mode'], 'all')
                self.assertIn('pppoe', report['required_results'])
                for key in ('cases', 'reasons', 'excluded'):
                    del plan[key]
                ci.write_json(sidecar, dict(plan, mode='all'))
                self.assertIsNone(ci.vm_selection(report, baseline))
                self.assertEqual(report['plan_decision'], 'explicit all')


class RetainedAPKTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.active = self.work / 'active'
        self.paths = argparse.Namespace(repo=self.work / 'local', apk=self.work / 'apk', keys=self.work / 'keys')
        self.paths.repo.mkdir()
        self.filename = 'demo-1-r1.apk'
        self.local = self.paths.repo / self.filename
        self.remote = self.active / 'current/native' / self.filename
        self.remote.parent.mkdir(parents=True)
        self.local.write_bytes(b'local')
        self.remote.write_bytes(b'published')
        self.pair = dict(local=RELEASE.LAN.sha256(self.local), published=RELEASE.LAN.sha256(self.remote))
        self.records = {self.filename: self.pair}
        self.pkg = dict(name='demo', filename=self.filename, path=self.local, track='userspace',
                        sha256=self.pair['local'])
        RELEASE.write_json(self.active / 'current/manifest.json',
                           {'apk_files': {'native/' + self.filename: self.pair['published']}})

    def test_amd64_feed_can_offer_but_never_require_legacy_loader(self):
        release, version = '7.3.9-106-amd64', '7.3.9-r106'
        packages = {name: dict(name=name, version=version, depends=deps)
                    for name, deps in packaging.graph(release, version).items()}
        kernel = dict(schema_version=3, sequence=106, kernel_release=release, packages=packages.copy())
        packages['kmodloader-compat'] = dict(name='kmodloader-compat', version='1')
        with patch.object(RELEASE, 'validate_release_record'), patch.object(RELEASE, 'published_history', return_value={}), \
                patch.object(RELEASE.IMAGE, 'adbdump_json', return_value={'packages': packages.values()}), \
                patch.object(RELEASE.LAN, 'link_file'):
            args = (dict(destination=self.work), self.paths, kernel, self.paths.repo)
            self.assertEqual(RELEASE.prepare_generation(*args, self.work / 'ok'), version)
            packages['consumer'] = dict(name='consumer', version='1', depends=['kmodloader-compat'])
            with self.assertRaisesRegex(RuntimeError, 'Retired kernel dependency'):
                RELEASE.prepare_generation(*args, self.work / 'bad')

    def test_only_explicit_digest_pairs(self):
        self.assertEqual(reviewed_apks(self.work), {})
        review = self.work / 'retain-published.json'
        for invalid in ([], {'../demo.apk': self.pair}, {self.filename: {'local': '*'}},
                        {self.filename: dict(self.pair, published='0' * 63)}):
            RELEASE.write_json(review, invalid)
            with self.assertRaises(ValueError):
                reviewed_apks(self.work)
        RELEASE.write_json(review, self.records)
        self.assertEqual(reviewed_apks(self.work), self.records)

    def test_changed_local_bytes_or_version_are_not_substituted(self):
        for change in (dict(sha256='a' * 64), dict(filename='demo-1-r2.apk')):
            self.assertEqual(published_replacements(self.active, self.records, [dict(self.pkg, **change)]), {})
        for change in (dict(track='kernel'), dict(name='linux-uapi-headers')):
            with self.assertRaisesRegex(ValueError, 'kernel or UAPI'):
                published_replacements(self.active, self.records, [dict(self.pkg, **change)])
        self.pair['published'] = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'active feed'):
            published_replacements(self.active, self.records, [self.pkg])

    def test_without_review_preserves_the_original_signed_index(self):
        candidate = self.work / 'candidate'
        candidate.mkdir()
        write_producers_ledger(self.paths.repo, {'demo': self.pair})
        index = self.paths.repo / 'packages.adb'
        index.write_bytes(b'original index')
        verified = {'packages': [self.pkg], 'index_sha256': RELEASE.LAN.sha256(index)}
        with patch.object(RELEASE.LAN, 'index_repository') as reindex:
            digest = RELEASE.stage_packages(self.paths, verified, candidate, None, {})
            reindex.assert_not_called()
        self.assertEqual(digest, verified['index_sha256'])
        for name in (self.filename, 'packages.adb', RELEASE.IMAGE.PRODUCERS_LEDGER_NAME):
            self.assertEqual((candidate / name).read_bytes(), (self.paths.repo / name).read_bytes())

    def test_only_the_staged_ledger_and_index_change(self):
        candidate = self.work / 'candidate'
        candidate.mkdir()
        producer = dict(track='m2', source='m2', sha256=self.pair['local'], filename=self.filename)
        write_producers_ledger(self.paths.repo, {'demo': producer})
        verified = {'packages': [dict(self.pkg, track='m2')]}
        with patch.object(RELEASE.LAN, 'index_repository') as index:
            self.remote.write_bytes(b'wrong bytes')
            with self.assertRaisesRegex(ValueError, 'changed during capture'):
                RELEASE.stage_packages(self.paths, verified, candidate, self.active, self.records)
            index.assert_not_called()
            self.remote.write_bytes(b'published')
            index.side_effect = lambda *a, **kw: (candidate / 'packages.adb').write_bytes(b'index')
            RELEASE.stage_packages(self.paths, verified, candidate, self.active, self.records)
            self.assertEqual(index.call_args.kwargs['changed'], [candidate / self.filename])
        self.assertEqual(read_producers_ledger(self.paths.repo)['demo'], producer)
        self.assertEqual(self.local.read_bytes(), b'local')
        self.assertEqual((candidate / self.filename).read_bytes(), b'published')
        self.assertEqual(read_producers_ledger(candidate)['demo'], dict(producer, sha256=self.pair['published']))


class NativeReleaseTests(unittest.TestCase):
    def test_publishers_share_script_instances(self):
        self.assertIs(RELEASE.LAN.GUARD, RELEASE.GUARD)
        self.assertIs(RELEASE.KERNEL.GUARD, RELEASE.GUARD)
        self.assertIs(RELEASE.LAN.ELF, RELEASE.GUARD.ELF)
        self.assertIs(RELEASE.LAN.DIAGNOSE, RELEASE.LAN.ALLOCATE.DIAGNOSE)
        self.assertIs(RELEASE.GUARD.MIGRATIONS, load_script('apk-migrations'))

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='native-release-test-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.destination = self.root / 'server'
        self.public = self.destination / 'public'
        self.data = {'destination': self.destination, 'base_url': 'http://apk.example:8088'}
        self.kernel = {'sequence': 92, 'kernel_release': '7.3.8-92-openwrt'}
        self.native = argparse.Namespace(apk=self.root / 'apk', keys=self.root / 'keys')

    def test_pending_batch_blocks_readers(self):
        paths = argparse.Namespace(kernel=self.root / 'custom.json')
        pending = self.root / 'custom.json.pending'
        pending.touch()
        with self.assertRaisesRegex(RuntimeError, 'Incomplete kernel transaction'):
            RELEASE.workspace_kernel(paths)
        RELEASE.write_json(paths.kernel, self.kernel)
        with self.assertRaisesRegex(RuntimeError, 'Incomplete kernel transaction'):
            seed_kernel_baseline(ROOT, paths.kernel, self.root)
        pending.unlink()
        self.assertEqual(RELEASE.workspace_kernel(paths), self.kernel)

    def test_history_retains_identity_even_outside_active_view(self):
        old = self.public / 'releases/old'
        (old / 'current').mkdir(parents=True)
        (old / 'kernel-upgrades').mkdir()
        RELEASE.write_json(old / 'current/manifest.json', {'apk_files': {'native/example-1.apk': 'a' * 64}})
        RELEASE.write_json(old / 'kernel-upgrades/manifest.json', {'packages': {}})
        RELEASE.atomic_link(self.public / 'active', Path('releases/different'))
        self.assertEqual(RELEASE.published_hashes(self.public)['example-1.apk'],
                         ('a' * 64, old / 'current/native/example-1.apk'))

    def test_managed_elf_apks_uses_signed_candidate_and_native_history(self):
        paths = [self.public / 'releases/native-old/current/native',
                 self.public / 'staging/native-new/current/native',
                 self.public / 'staging/native-new/kernel-upgrades',
                 self.public / 'external']
        for path in paths:
            path.mkdir(parents=True)
            (path / 'packages.adb').touch()
        expected = {(path.name, str(i), RELEASE.GUARD.apk_identity(f'{i:02x}' * 32))
                    for i, path in enumerate(paths[:3])}

        def dump(_apk, index):
            i = paths.index(index.parent)
            return {'packages': [{'name': index.parent.name, 'version': str(i), 'hashes': f'{i:02x}' * 32}]}

        with patch.object(RELEASE.LAN, 'verify') as verify, patch.object(RELEASE.LAN, 'dump_index', side_effect=dump):
            result = RELEASE.managed_elf_apks(self.native, self.public,
                                             {'snapshot': paths[1].parent}, {'snapshot': paths[2]})
        self.assertEqual(result, expected)
        verify.assert_called_once_with(self.native.apk, self.native.keys,
                                       sorted(path / 'packages.adb' for path in paths[:3]))

    def test_rolling_inventory_binds_abi_name_version_and_producer(self):
        inventory = self.root / 'inventory'
        fragment = inventory / 'package/feeds/packages/sample/libsample'
        fragment.parent.mkdir(parents=True)
        apk = self.root / 'libsample8-1.apk'
        fragment.write_text(f'{apk}\tlibsample8\t1\tx86_64\n')
        entries = [{'path': apk, 'name': 'libsample8', 'version': '1',
                    'arch': 'x86_64', 'source': 'package/feeds/packages/sample'}]
        RELEASE.check_make_inventory(inventory, entries)
        entries[0]['source'] = 'package/custom/conflict'
        with self.assertRaisesRegex(ValueError, 'producer conflict'):
            RELEASE.check_make_inventory(inventory, entries)

    def plan_fixture(self, sequence=92, modern=False):
        paths = RELEASE.layout(self.root)
        paths.kernel.parent.mkdir(parents=True)
        (paths.work / 'kernel-tools').mkdir()
        (self.public / 'active').mkdir(parents=True)
        paths.config.write_text('CONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n'
                                f'CONFIG_OPENWRT_KERNEL_SEQUENCE={sequence}\nCONFIG_KERNEL_CFLAGS=""\n'
                                + ('CONFIG_NATIVE_AMD64_KERNEL=y\n' if modern else ''))
        (self.root / 'target/linux/x86/64').mkdir(parents=True)
        (self.root / 'target/linux/x86/64/target.mk').write_text('KERNEL_PATCHVER:=7.3\n')
        if modern:
            (self.root / 'configs/kernel').mkdir(parents=True)
            (self.root / 'configs/kernel/external-modules.json').write_text('{}')
        self.tools = {'packages': {n: dict(filename=f'{n}-1-r1.apk', version='1-r1',
                                          identity=f'Q1{n}', sha256='original') for n in ('gcc', 'pahole', 'xz')}}
        self.selected = {n: dict(source_path='boot/grub2', variant=v)
                         for n, v in [('grub2', 'pc'), ('grub2-efi', 'efi')]}

        def phase(tree, config, metadata, output):
            output.write_bytes(config.read_bytes())
            return self.selected

        for owner, name, kwargs in (
                (planning.evidence, 'prerequisites', dict(return_value=[])),
                (planning.evidence, 'verify_roots', {}),
                (planning.evidence, 'verify_overlay', dict(return_value=self.tools)),
                (planning, 'verify_assets', {}),
                (planning.profile, 'validate_config', {}),
                (planning, 'normalize_phase', dict(side_effect=phase))):
            self.enterContext(patch.object(owner, name, **kwargs))
        self.active = self.public / 'active/kernel-manifest.json'
        self.paths = paths
        self.plan = lambda: RELEASE.plan_kernel(
            self.root, self.data, paths, self.root, config_path=paths.config).read_text()

    def candidate(self, sequence):
        record = inputs.kernel_build_inputs(self.root, self.paths.config, self.selected, self.tools)
        return dict(inputs.manifest_inputs(record), schema_version=record['schema'], sequence=sequence,
                    kernel_release=(f"{record['linux']['series']}.0-{sequence}-amd64" if record['schema'] == 3
                                    else f'7.3.8-{sequence}-openwrt'), asset_dir='assets/test')

    def test_generation_stays_or_advances_using_track_fingerprint(self):
        self.plan_fixture()
        manifest = self.candidate(92)
        RELEASE.write_json(self.active, manifest)
        RELEASE.write_json(self.paths.kernel, manifest)
        self.assertIn('SEQUENCE=92', self.plan())
        self.selected['grub2']['variant'] = 'other'
        self.assertIn('SEQUENCE=93', self.plan())
        self.assertIn('SEQUENCE=92', self.paths.config.read_text())
        self.paths.kernel.unlink()
        RELEASE.write_json(self.active, {'sequence': 92})
        self.assertIn('SEQUENCE=93', self.plan())

    def test_amd64_uses_a_fresh_identity_and_reuses_the_signed_group(self):
        self.plan_fixture(modern=True)
        dev = self.paths.work / 'm12/7.3.8-103-amd64'
        dev.mkdir(parents=True)
        RELEASE.write_json(dev / 'kernel-manifest.json', dict(sequence=103, kernel_release=dev.name, schema_version=3))
        RELEASE.write_json(self.active, dict(self.kernel, schema_version=2, kernel_inputs_sha256='legacy'))
        self.assertIn('SEQUENCE=104', self.plan())
        candidate = self.candidate(104)
        RELEASE.write_json(self.paths.kernel, candidate)
        self.assertIn('SEQUENCE=104', self.plan())
        self.tools['compiler'] = 'changed'
        self.assertIn('SEQUENCE=105', self.plan())
        self.tools.pop('compiler')
        RELEASE.write_json(self.active, candidate)
        self.assertIn('SEQUENCE=104', self.plan())
        self.tools['compiler'] = 'changed'
        self.assertIn('SEQUENCE=105', self.plan())

    def test_amd64_series_rollover_and_rollback(self):
        self.plan_fixture(sequence=1, modern=True)
        old = dict(self.candidate(108), kernel_release='7.3.10-108-amd64')
        RELEASE.write_json(self.active, old)
        RELEASE.write_json(self.paths.kernel, old)
        target = self.root / 'target/linux/x86/64/target.mk'
        target.write_text('KERNEL_PATCHVER:=7.4\n')
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=1', self.plan().splitlines())
        first = self.candidate(1)
        history.check_generation(self.public, first)
        RELEASE.write_json(self.paths.kernel, first)
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=1', self.plan().splitlines())
        RELEASE.write_json(self.active, first)
        with self.assertRaisesRegex(ValueError, 'older than'):
            history.check_generation(self.public, old)
        with self.assertRaisesRegex(ValueError, 'changed within'):
            history.check_generation(self.public, dict(first, kernel_release='7.4.1-1-amd64'))
        target.write_text('KERNEL_PATCHVER:=7.4\n# next patch\n')
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=2', self.plan().splitlines())
        # Rolling back active to the old series cannot free an already signed number.
        earlier = self.public / 'releases/previous/kernel-manifest.json'
        earlier.parent.mkdir(parents=True)
        RELEASE.write_json(earlier, first)
        RELEASE.write_json(self.active, old)
        RELEASE.write_json(self.paths.kernel, old)
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=2', self.plan().splitlines())
        target.write_text('KERNEL_PATCHVER:=7.5\n')
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=1', self.plan().splitlines())

    def test_amd64_kernel_inputs_are_independent_of_support_and_legacy_kmods(self):
        root = self.root
        for name in ('target/linux/x86/64', 'configs/kernel', 'package/firmware/test', 'package/kernel/test'):
            (root / name).mkdir(parents=True)
        (root / 'target/linux/x86/64/target.mk').write_text('KERNEL_PATCHVER:=7.3\n')
        (root / 'configs/kernel/external-modules.json').write_text('{"test":"package/kernel/test"}')
        config = root / 'config'
        config.write_text('CONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\nCONFIG_NATIVE_AMD64_KERNEL=y\n')
        selection = {'firmware': {'source_path': 'firmware/test', 'variant': ''}}
        tools = {'compiler': 'example', 'host': {}}

        def fields():
            return inputs.manifest_inputs(inputs.kernel_build_inputs(root, config, selection, tools))

        first = fields()
        config.write_text(config.read_text() + 'CONFIG_PACKAGE_kmod-usb=y\nCONFIG_PACKAGE_firewall4=y\n')
        (root / 'package/firmware/test/Makefile').write_text('updated')
        updated = fields()
        self.assertNotEqual(first['support_inputs_sha256'], updated['support_inputs_sha256'])
        self.assertEqual(first['kernel_inputs_sha256'], updated['kernel_inputs_sha256'])
        for path in ('configs/kernel/amd64.config', 'package/kernel/test/test.c'):
            (root / path).write_text('updated')
            self.assertNotEqual(first['kernel_inputs_sha256'], fields()['kernel_inputs_sha256'])
            (root / path).unlink()
        tools['compiler'] = 'replacement'
        self.assertNotEqual(first['kernel_inputs_sha256'], fields()['kernel_inputs_sha256'])

    def test_generation_depends_on_actual_flags_and_tools(self):
        self.plan_fixture(94)
        config = self.paths.config.read_text()
        manifest = self.candidate(94)
        RELEASE.write_json(self.active, manifest)
        RELEASE.write_json(self.paths.kernel, manifest)
        self.assertIn('SEQUENCE=94', self.plan())
        self.paths.config.write_text(config + 'CONFIG_PACKAGE_editor=y\n')
        self.assertIn('SEQUENCE=94', self.plan())
        self.paths.config.write_text(config.replace('CFLAGS=""', 'CFLAGS="-O3"'))
        self.assertIn('SEQUENCE=95', self.plan())
        self.paths.config.write_text(config)
        for tool in self.tools['packages'].values():
            tool['sha256'] = 'replacement'
            self.assertIn('SEQUENCE=95', self.plan())
            tool['sha256'] = 'original'

    def test_allocation_uses_built_revision_for_luci_translation(self):
        self.native.repo = self.root / 'repo'
        self.native.work = self.root / 'work'
        self.native.repo.mkdir()
        packageinfo = self.native.work / 'tmp/.packageinfo'
        packageinfo.parent.mkdir(parents=True)
        ledger = self.root / 'configs/native-apk-releases.mk'
        ledger.parent.mkdir()
        ledger.touch()
        name = 'luci-i18n-commands-zh-cn'
        source = 'package/feeds/luci/luci-app-commands'
        upstream = '26.341.59102~ebef9e6'
        packageinfo.write_text(f'Source-Makefile: {source}/Makefile\nPackage: {name}\nVersion: x\n')
        producer = {'source': source, 'track': 'userspace', 'version': upstream, 'sha256': 'candidate',
                    'filename': f'{name}-{upstream}.apk'}
        entry = {'name': name, 'version': upstream, 'new_sha256': 'candidate',
                 'trust': {'verified': True}, 'decision': {'action': 'allocate_release'}}
        producer_path = self.native.repo / RELEASE.IMAGE.PRODUCERS_LEDGER_NAME
        RELEASE.write_json(producer_path, {'packages': {name: producer}})
        with patch.object(allocation, 'compare_apk_versions', return_value='='):
            def reserve():
                rows = allocation.plan(self.root, self.data, self.native, [entry])
                ledger.write_text(allocation.update(ledger.read_text(), rows))
                return allocation.releases(rows)

            self.assertEqual(reserve(), [{'name': name, 'before': upstream, 'after': upstream + '-r1'}])
            producer['version'] = entry['version'] = upstream + '-r1'
            producer['filename'] = f'{name}-{upstream}-r1.apk'
            RELEASE.write_json(producer_path, {'packages': {name: producer}})
            reserve()
        self.assertEqual(ledger.read_text(), f'ELF_REBUILD_{name}_{upstream}:={upstream}-r2\n')

        entry['new_sha256'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'does not match the current native producer'):
            reserve()


class SignedBaselineTests(SignedRepo):
    def setUp(self):
        super().setUp()
        for module in (RELEASE.GUARD, RELEASE.LAN.GUARD, RELEASE.KERNEL.GUARD):
            for name in ('capture', 'preflight', 'remote', 'same_baseline', 'readiness'):
                self.enterContext(patch.object(module, name, side_effect=AssertionError(name)))

    def test_signed_kbuild_tool_payloads(self):
        import subprocess
        from native_test import test_keys

        libs = ('libasm1', 'libdw1', 'libelf1')

        def package(directory, name, version, *, value='original', mode=0o644, link=None):
            directory.mkdir(parents=True, exist_ok=True)
            output = directory / f'{name}-{version}.apk'
            depends = []
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                if name in libs:
                    file = Path(tmp) / 'usr/lib' / f'{name[:-1]}-0.197.so'
                    inventory = file.parent / 'apk/packages' / f'{name}.elf.json'
                    inventory.parent.mkdir(parents=True)
                    RELEASE.write_json(inventory, dict(package=name, version=version))
                    (file.parent / (name[:-1] + '.so.1')).symlink_to(link or file.name)
                else:
                    file = Path(tmp) / 'usr/include/libelf.h'
                    file.parent.mkdir(parents=True)
                    depends = [f'{n}={version}' for n in libs]
                file.write_text(value)
                file.chmod(mode)
                license = 'GPL-2.0-or-later' + (' OR LGPL-3.0-or-later' if version.endswith('-r2') else '')
                subprocess.run([self.paths.apk, 'mkpkg', '--files', tmp, '--output', output, '--info', 'name:' + name,
                                '--info', 'version:' + version, '--info', 'arch:x86_64', '--info', 'license:' + license,
                                '--info', 'depends:' + ' '.join(depends), '--sign-key', self.key], check=True)
            info, = index_apk_files(self.paths.apk, self.paths.keys, [output])['packages']
            return dict(filename=output.name, version=version, sha256=sha256_file(output), identity=apk_db_identity(info))

        def resolve(name, record):
            return tools.package_input(self.paths, self.public, name, record)

        other_keys = test_keys(self)
        for name in (*libs, 'elfutils-dev'):
            with self.subTest(name=name):
                old = package(self.active / 'current/native', name, '0.197-r1')
                new = package(self.repo, name, '0.197-r2')
                before = resolve(name, old)
                self.assertIn('payload_sha256', before)
                self.assertNotEqual(old['sha256'], new['sha256'])
                self.assertEqual(before, resolve(name, new))
                with patch.object(self.paths, 'keys', other_keys), self.assertRaisesRegex(RuntimeError, 'signature'):
                    resolve(name, new)
                with self.assertRaisesRegex(ValueError, 'filename'):
                    resolve(name, dict(new, filename='../other.apk'))
                changes = [dict(value='changed'), dict(mode=0o755)]
                if name in libs:
                    changes.append(dict(link='other.so'))
                for change in changes:
                    replaced = package(self.repo, name, '0.197-r2', **change)
                    self.assertNotEqual(resolve(name, replaced), before)
                    self.assertEqual(resolve(name, new), new)

    def test_dry_run_keeps_candidate_out_of_served_aliases(self):
        self.assertEqual(self.coordinate(self.freeze(), dry_run=True)['status'], 'dry-run')
        for alias in ('active', 'current', 'kernel-upgrades'):
            self.assertFalse((self.public / alias).is_symlink())
        self.assertFalse((self.server / 'upgrade-receipts').exists())
        self.assertEqual(list((self.public / 'staging').iterdir()), [])

    def test_jenkins_promotes_only_the_tested_bundle(self):
        ci = load_script('jenkins-release')
        bundle = self.freeze()
        report = dict(manifest_sha256=RELEASE.LAN.sha256(bundle / 'manifest.json'))
        with patch.multiple(ci, BUNDLE=bundle, FEEDS=self.data, SOURCE=self.tree,
                            HOST=self.paths.keys.parent):
            for status in (None, 'FAIL', 'SKIP'):
                with self.subTest(status=status), self.assertRaisesRegex(ValueError, 'Missing passing VM'):
                    ci.publish(dict(report, vm=status) if status else report)
            report['vm'] = 'PASS'
            with patch.dict(report, manifest_sha256='0' * 64):
                with self.assertRaisesRegex(ValueError, 'candidate changed'):
                    ci.publish(report)
            self.assertFalse(self.active.exists())
            with patch.dict(report, vm_mode='selected', baseline='releases/native-old'):
                with self.assertRaisesRegex(ValueError, 'Active release changed'):
                    ci.publish(report)
            self.assertFalse(self.active.exists())
            ci.publish(report)
            self.assertEqual(report['publication']['status'], 'published')
            self.assertEqual(RELEASE.LAN.sha256(self.active / 'manifest.json'), report['manifest_sha256'])

    def test_joint_promotion_and_failed_followup(self):
        result = self.coordinate(self.freeze())
        self.assertEqual(result['status'], 'published')
        for view in ('current', 'kernel-upgrades'):
            self.assertEqual((self.public / view).resolve(), self.active.resolve() / view)
        self.add('broken', depends=['absent-provider'])
        self.index()
        with self.assertRaisesRegex(ValueError, 'unsatisfiable'):
            self.coordinate(self.freeze('bad'))
        self.assertEqual(self.active.readlink().as_posix(), result['active'])
        self.assertEqual(list((self.public / 'staging').iterdir()), [])

    def test_rollback_checks_both_views_before_moving_pointer(self):
        batch = Path(self.coordinate(self.freeze())['active']).name
        target = self.public / 'releases' / batch
        self.add('other')
        self.index()
        current = self.coordinate(self.freeze('other'))
        pending = target / 'kernel-manifest.json.pending'
        pending.touch()
        with self.assertRaisesRegex(ValueError, 'Incomplete kernel transaction'):
            RELEASE.rollback(self.data, self.paths, batch)
        pending.unlink()
        (target / 'kernel-upgrades/packages.adb').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'rollback snapshot changed'):
            RELEASE.rollback(self.data, self.paths, batch)
        self.assertEqual(self.active.readlink().as_posix(), current['active'])

    def test_both_wrappers_select_native(self):
        import subprocess
        for wrapper in ('build-and-publish.sh', 'publish-changed-feeds.sh'):
            output = subprocess.check_output([ROOT / 'scripts' / wrapper, '--help'], text=True)
            self.assertIn('--rollback', output)

    def test_staging_vs_signed_producer_and_inactive_history(self):
        from native_build.root.repository.publish import publish_apks
        old = self.package(self.root / 'stage', 'demo', content='older staged output')
        original = RELEASE.LAN.sha256(self.demo)
        bundle = self.freeze()
        manifest, _, entries = RELEASE.verify_bundle(self.paths, bundle)
        self.assertEqual(manifest['files']['packages/' + old.name], original)
        self.assertEqual(next(e for e in entries if e['name'] == 'demo')['source'], 'package/demo')
        first = self.coordinate(bundle)
        self.assertEqual(RELEASE.LAN.sha256(self.active / 'current/native' / old.name), original)
        self.assertEqual(len(list((self.active / 'kernel-upgrades').glob('*.apk'))), 3)
        self.add('other')
        self.index()
        second = self.coordinate(self.freeze('second'))
        RELEASE.rollback(self.data, self.paths, Path(first['active']).name)
        self.add('other', content='changed in inactive history')
        self.index()
        with self.assertRaisesRegex(RELEASE.LAN.SameVersionRebuildError, 'previously published'):
            self.coordinate(self.freeze('third'))
        self.assertEqual(self.active.readlink().as_posix(), first['active'])
        self.assertTrue((self.public / second['active']).is_dir())
        dev = self.package(old.parent, 'demo-dev')
        publish_apks(self.tree, self.repo, self.repo / '.repo-index.flock',
                     [('demo', old, self.demo), ('demo-dev', dev, self.repo / dev.name)],
                     source='package/demo', auto_index=True, sign_key=self.key,
                     pub_key=self.paths.keys / 'public-key.pem')
        changed = RELEASE.LAN.sha256(old)
        self.assertEqual(read_producers_ledger(self.repo)['demo']['sha256'], changed)
        refreshed = self.freeze('refreshed')
        self.assertEqual(RELEASE.LAN.sha256(refreshed / 'packages' / old.name), changed)
        with self.assertRaises(RELEASE.LAN.SameVersionRebuildError) as conflict:
            self.coordinate(refreshed, dry_run=True)
        self.assertIn('demo', [entry['name'] for entry in conflict.exception.entries])
        self.assertEqual(self.active.readlink().as_posix(), first['active'])



class SiblingPublicationTests(SignedRepo):
    """Trace the production Make expansion and real publish-apks on signed fixtures."""

    def setUp(self):
        super().setUp()
        self.dev = self.add('demo-dev')
        self.index()
        self.coordinate(self.freeze())
        self.original = RELEASE.LAN.sha256(self.demo)
        self.stage = self.root / 'stage'
        self.payload = self.root / 'payload'
        self.payload.mkdir()
        self.info = self.root / 'info'
        self.info.mkdir()
        self.stamp = self.root / 'published.stamp'
        self.trace = self.root / 'produced'
        self.staged = self.package(self.stage, 'demo', content='alternate runtime')
        self.package(self.stage, 'demo-dev')
        for name in ('demo', 'demo-dev'):
            (self.info / (name + '.provides')).touch()
            self.package(self.root / 'incoming', name, content='rebuilt ' + name)
        (self.info / 'demo-dev.dev-hash').touch()
        self.stamp.touch()
        # Exercise the exact stamp prerequisites and publish command. Replace
        # only the expensive package builder with copying a pre-signed fixture.
        native = (ROOT / 'include/native-package.mk').read_text()
        start = native.index('  $(NATIVE_PUBLISH_STAMP):')
        publish_rule = native[start:native.index('\nendef', start)]
        pack = (ROOT / 'include/package-pack.mk').read_text()
        start = pack.index('        NATIVE_PUBLISH_PKGS +=')
        prereqs = pack[start:pack.index('        $$(PACK_', start)]
        force = pack.split('    $$(PACK_TARGET_$(1)): ', 1)[1].split(' $(STAMP_BUILT)', 1)[0]
        self.makefile = self.root / 'Makefile'
        self.makefile.write_text(f'''
NATIVE_PUBLISH_STAMP:={self.stamp}
NATIVE_AUTO_INDEX:=1
NATIVE_REPO_LOCK:={self.repo}/.repo-index.flock
PACKAGE_DIR:={self.repo}
PKG_INFO_DIR:={self.info}
SCRIPT_DIR:={ROOT}/scripts
TOPDIR:={self.tree}
BUILD_SUBDIR:=package/demo
BUILD_KEY_APK_SEC:={self.key}
BUILD_KEY_APK_PUB:={self.paths.keys}/public-key.pem
native_dev_packages = $(filter %-dev,$(1))
.PHONY: FORCE
FORCE:
define Output
PACK_$(1):={self.repo}/$(1)-1-r1.apk
STAGE_PACK_$(1):={self.stage}/$(1)-1-r1.apk
IDIR_$(1):={self.payload}
{prereqs}
$$(STAGE_PACK_$(1)): {force} $(if $(filter $(1),$(REBUILD)),FORCE)
\tcp {self.root}/incoming/$(1)-1-r1.apk $$@
\ttouch {self.info}/$(1).provides
\techo $(1) >>{self.trace}
endef
define Publish
{publish_rule}
endef
$(eval $(call Output,demo))
$(eval $(call Output,demo-dev))
$(eval $(Publish))
''')

    def refresh(self, *rebuilt):
        import subprocess
        subprocess.run(['make', '-rs', '-f', self.makefile, 'REBUILD=' + ' '.join(rebuilt), self.stamp],
                       check=True, cwd=self.tree)
        produced = self.trace.read_text().splitlines() if self.trace.exists() else []
        result = self.freeze('checked')
        frozen, _, entries = RELEASE.verify_bundle(self.paths, result)
        producers = read_producers_ledger(self.repo)
        for file in (self.demo, self.dev):
            item = next(p for p in entries if p['filename'] == file.name)
            selected = RELEASE.LAN.sha256(file)
            self.assertEqual(selected, item['sha256'])
            self.assertEqual(selected, producers[item['name']]['sha256'])
            self.assertEqual(selected, frozen['files']['packages/' + file.name])
            self.assertEqual(item['source'], 'package/demo')
        return produced, result

    def test_existing_stage_alone_is_not_an_input_to_freeze(self):
        self.assertEqual(self.refresh()[0], [])
        self.assertEqual(RELEASE.LAN.sha256(self.demo), self.original)

    def test_dev_refresh_and_provides_recovery_include_unproduced_sibling(self):
        (self.info / 'demo-dev.provides').unlink()
        produced, result = self.refresh()
        self.assertEqual(produced, ['demo-dev'])
        self.assertNotEqual(RELEASE.LAN.sha256(self.demo), self.original)
        self.assertEqual(RELEASE.LAN.sha256(self.staged), RELEASE.LAN.sha256(self.demo))
        with self.assertRaises(RELEASE.LAN.SameVersionRebuildError):
            self.coordinate(result)
        self.assertEqual(RELEASE.LAN.sha256(self.active / 'current/native' / self.demo.name), self.original)

    def test_only_dev_repacked(self):
        produced, _ = self.refresh('demo-dev')
        self.assertEqual(produced, ['demo-dev'])
        self.assertEqual(RELEASE.LAN.sha256(self.demo), RELEASE.LAN.sha256(self.staged))
        self.assertTrue((self.info / 'demo-dev.dev-hash').read_text().strip())

    def test_real_runtime_output_with_same_identity_is_checked(self):
        produced, result = self.refresh('demo', 'demo-dev')
        self.assertEqual(set(produced), {'demo', 'demo-dev'})
        self.assertEqual(RELEASE.LAN.sha256(self.demo), RELEASE.LAN.sha256(self.root / 'incoming' / self.demo.name))
        with self.assertRaises(RELEASE.LAN.SameVersionRebuildError):
            self.coordinate(result)

    def test_missing_output_is_restored(self):
        self.demo.unlink()
        self.assertEqual(self.refresh()[0], [])
        self.assertEqual(RELEASE.LAN.sha256(self.demo), RELEASE.LAN.sha256(self.staged))

    def test_retry_after_pack_before_publish_needs_unproduced_output(self):
        # The preceding invocation completed the APK and then stopped before
        # publish-apks. The retry itself never executes the runtime pack rule.
        import subprocess
        subprocess.run(['make', '-rs', '-f', self.makefile, 'REBUILD=demo', self.staged],
                       check=True, cwd=self.tree)
        self.assertEqual(self.trace.read_text().splitlines(), ['demo'])
        self.trace.unlink()
        produced, _ = self.refresh('demo-dev')
        self.assertEqual(produced, ['demo-dev'])
        self.assertEqual(RELEASE.LAN.sha256(self.demo), RELEASE.LAN.sha256(self.root / 'incoming' / self.demo.name))


if __name__ == '__main__':
    unittest.main()
