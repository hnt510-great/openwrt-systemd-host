#!/usr/bin/env python3
"""Native release coordination and immutable production history."""
import argparse
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.compat import load_script
from native_build.kernel import inputs, packaging
from native_build.release import kernel as planning
from native_build.release.retention import published_replacements, reviewed_apks
from native_build.root.metadata import seed_kernel_baseline
from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger

RELEASE = load_script('native-release')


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
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='native-release-test-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.destination = self.root / 'server'
        self.public = self.destination / 'public'
        self.data = {'destination': self.destination, 'base_url': 'http://apk.example:8088',
                     'upgrade_preflight': {'ssh_target': 'test@192.0.2.1'}}
        self.kernel = {'sequence': 92, 'kernel_release': '7.3.8-92-openwrt'}
        self.manifest = {'sequence': 92, 'release': self.kernel['kernel_release']}
        self.native = argparse.Namespace(apk=self.root / 'apk', keys=self.root / 'keys')
        self.baseline = {'model': 'packages'}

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

    def make_views(self):
        def user_publish(_):
            view = Path(tempfile.mkdtemp(dir=self.public))
            (view / 'native').mkdir()
            (view / 'native/packages.adb').write_bytes(b'userspace')
            RELEASE.write_json(view / 'manifest.json', {'apk_files': {}})
            path = self.public / 'current'
            return {'status': 'prepared', 'snapshot': str(view), 'alias': str(path),
                    'previous': str(path.resolve()) if path.exists() else None}

        def kernel_publish(*args, **kwargs):
            view = Path(tempfile.mkdtemp(dir=self.public))
            (view / 'packages.adb').write_bytes(b'kernel')
            RELEASE.write_json(view / 'manifest.json', {'packages': {}})
            path = self.public / 'kernel-upgrades'
            return {'status': 'prepared', 'snapshot': str(view), 'alias': str(path),
                    'previous': str(path.resolve()) if path.exists() else None}

        return user_publish, kernel_publish

    def coordinate(self, dry_run, fail=False):
        userspace, kernel = self.make_views()

        def stage_kernel(_data, _paths, _kernel, _packages, stage):
            stage.mkdir()
            return 'abi'

        with (
            patch.object(RELEASE.GUARD, 'policy', return_value=None),
            patch.object(RELEASE.GUARD, 'capture', return_value=self.baseline),
            patch.object(RELEASE.GUARD, 'preflight', side_effect=ValueError('solver failure') if fail else None,
                         return_value={'baseline': self.baseline, 'simulation': {'plan': {'status': 'passed'}}}),
            patch.object(RELEASE.GUARD, 'authorize'),
            patch.object(RELEASE.GUARD, 'same_baseline', return_value=True),
            patch.object(RELEASE, 'verify_bundle', return_value=(self.manifest, self.kernel, [])),
            patch.object(RELEASE, 'prepare_generation', side_effect=stage_kernel),
            patch.object(RELEASE, 'managed_elf_apks', return_value=set()),
            patch.object(RELEASE.LAN, 'publish', side_effect=userspace),
            patch.object(RELEASE.KERNEL, 'publish', side_effect=kernel),
            patch.object(RELEASE.LAN, 'validate_snapshot_installability'),
        ):
            return RELEASE.coordinate(self.root, self.data, self.native, self.root / 'bundle',
                                      dry_run=dry_run, progress=lambda *args: None)

    def test_dry_run_keeps_candidate_out_of_served_aliases(self):
        self.assertEqual(self.coordinate(True)['status'], 'dry-run')
        self.assertFalse((self.public / 'current').is_symlink())
        self.assertFalse((self.public / 'kernel-upgrades').is_symlink())
        self.assertFalse((self.public / 'active').exists())
        self.assertEqual(list((self.public / 'staging').iterdir()), [])

    def test_joint_promotion_and_failed_followup(self):
        result = self.coordinate(False)
        self.assertEqual(result['status'], 'published')
        live = self.public / 'active'
        self.assertEqual((self.public / 'current').resolve(), live.resolve() / 'current')
        self.assertEqual((self.public / 'kernel-upgrades').resolve(), live.resolve() / 'kernel-upgrades')
        with self.assertRaisesRegex(ValueError, 'solver failure'):
            self.coordinate(False, fail=True)
        self.assertEqual(live.readlink().as_posix(), result['active'])
        self.assertEqual(list((self.public / 'staging').iterdir()), [])

    def test_history_retains_identity_even_outside_active_view(self):
        old = self.public / 'releases/old'
        (old / 'current').mkdir(parents=True)
        (old / 'kernel-upgrades').mkdir()
        RELEASE.write_json(old / 'current/manifest.json', {'apk_files': {'native/example-1.apk': 'old-digest'}})
        RELEASE.write_json(old / 'kernel-upgrades/manifest.json', {'packages': {}})
        RELEASE.atomic_link(self.public / 'active', Path('releases/different'))
        self.assertEqual(RELEASE.published_hashes(self.public)['example-1.apk'],
                         ('old-digest', old / 'current/native/example-1.apk'))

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
        self.tools = {'packages': {n: {'sha256': 'original'} for n in ('gcc', 'pahole', 'xz')}}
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
                    asset_dir='assets/test')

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
        RELEASE.write_json(dev / 'kernel-manifest.json', {'sequence': 103})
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
        def kernel():
            return inputs.compute_kernel_build_inputs_sha256(root, config, selection, tools)
        def support():
            return inputs.support_inputs_sha256(root, selection, tools)
        first, original = kernel(), support()
        config.write_text(config.read_text() + 'CONFIG_PACKAGE_kmod-usb=y\nCONFIG_PACKAGE_firewall4=y\n')
        (root / 'package/firmware/test/Makefile').write_text('updated')
        self.assertNotEqual(original, support())
        self.assertEqual(first, kernel())
        for path in ('configs/kernel/amd64.config', 'package/kernel/test/test.c'):
            (root / path).write_text('updated')
            self.assertNotEqual(first, kernel())
            (root / path).unlink()
        tools['compiler'] = 'replacement'
        self.assertNotEqual(first, kernel())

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
        producer = {'source': source, 'track': 'userspace', 'version': upstream, 'sha256': 'candidate'}
        entry = {'name': name, 'version': upstream, 'new_sha256': 'candidate',
                 'trust': {'verified': True}, 'decision': {'action': 'allocate_release'}}
        producer_path = self.native.repo / RELEASE.IMAGE.PRODUCERS_LEDGER_NAME
        RELEASE.write_json(producer_path, {'packages': {name: producer}})
        with patch.object(RELEASE.subprocess, 'check_output', return_value='='):
            result = RELEASE.allocate_releases(self.root, self.data, self.native, [entry], None, dry_run=False)
            self.assertEqual(result, [{'name': name, 'before': upstream, 'after': upstream + '-r1'}])
            producer['version'] = entry['version'] = upstream + '-r1'
            RELEASE.write_json(producer_path, {'packages': {name: producer}})
            RELEASE.allocate_releases(self.root, self.data, self.native, [entry], None, dry_run=False)
        self.assertEqual(ledger.read_text(), f'ELF_REBUILD_{name}_{upstream}:={upstream}-r2\n')

        entry['new_sha256'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'does not match the current native producer'):
            RELEASE.allocate_releases(self.root, self.data, self.native, [entry], None, dry_run=True)

    def test_rollback_checks_both_views_before_moving_pointer(self):
        batch = 'native-old'
        target = self.public / 'releases' / batch
        stages = {}
        for kind, name in (('userspace', 'current'), ('kernel', 'kernel-upgrades')):
            view = target / name
            view.mkdir(parents=True)
            (view / 'packages.adb').write_bytes(kind.encode())
            stages[kind] = {'files': RELEASE.GUARD.snapshot_hashes(view)}
        receipts = self.destination / 'upgrade-receipts'
        receipts.mkdir()
        kernel = target / 'kernel-manifest.json'
        RELEASE.write_json(kernel, dict(self.kernel, schema_version=1, kernel_inputs_sha256='a' * 64))
        RELEASE.write_json(target / 'manifest.json',
                           dict(self.manifest, files={kernel.name: RELEASE.LAN.sha256(kernel)}))
        RELEASE.write_json(receipts / (batch + '.json'),
                           {'status': 'passed', 'baseline': self.baseline, 'stages': stages})
        with patch.object(RELEASE.LAN, 'verify'):
            RELEASE.rollback(self.data, self.native, batch)
            pointer = self.public / 'active'
            self.assertEqual(pointer.resolve(), target)
            pending = target / 'kernel-manifest.json.pending'
            pending.touch()
            with self.assertRaisesRegex(ValueError, 'Incomplete kernel transaction'):
                RELEASE.rollback(self.data, self.native, batch)
            pending.unlink()
            (target / 'kernel-upgrades/packages.adb').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'rollback snapshot changed'):
                RELEASE.rollback(self.data, self.native, batch)
            self.assertEqual(pointer.resolve(), target)


if __name__ == '__main__':
    unittest.main()
