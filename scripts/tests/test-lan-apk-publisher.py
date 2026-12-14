#!/usr/bin/env python3
"""Exercise publication and failure isolation using real signed APK fixtures."""
import errno
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zlib
from unittest import mock

TREE = Path(__file__).resolve().parents[2]
APK = TREE / 'staging_dir/host/bin/apk'
PUBLISHER = TREE / 'scripts/publish-lan-apk-feeds.py'

spec = importlib.util.spec_from_file_location('lan_apk_publisher', PUBLISHER)
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class LinkFileTests(unittest.TestCase):
    def test_amd64_channel_and_retired_configuration_apks(self):
        for component in ('image', 'headers', 'modules', 'base', 'binary'):
            self.assertTrue(publisher.kernel_channel_package({'name': f'linux-{component}-7.3.8-104-amd64'}))
        self.assertFalse(publisher.kernel_channel_package({'name': 'kmod'}))
        prior = [dict(name=name, version='1-r1') for name in ('kmod', 'kmod-tun', 'mac80211-uapi-headers')]
        prior.append(dict(name='vpn', version='1-r1', depends=['kmod-tun>=1']))
        with self.assertRaisesRegex(ValueError, 'Missing amd64 replacement'):
            publisher.retired_amd64_apks(prior, prior)
        new = [dict(name='vpn', version='1-r2', depends=['kmod'])]
        self.assertEqual(publisher.retired_amd64_apks(prior, new),
                         {'kmod-tun-1-r1.apk', 'mac80211-uapi-headers-1-r1.apk', 'vpn-1-r1.apk'})

    def test_hardlink_when_available(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'source.apk'
            destination = Path(temporary) / 'destination.apk'
            source.write_bytes(b'signed package')
            publisher.link_file(source, destination)
            self.assertTrue(source.samefile(destination))

    def test_copy_when_hardlink_is_unavailable(self):
        for code in (errno.EPERM, errno.EXDEV, errno.EOPNOTSUPP, errno.EMLINK):
            with self.subTest(errno=code), tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / 'source.apk'
                destination = Path(temporary) / 'destination.apk'
                source.write_bytes(b'signed package')
                source.chmod(0o444)
                destination.write_bytes(b'old staged file')
                with mock.patch.object(publisher.os, 'link', side_effect=OSError(code, 'blocked')):
                    publisher.link_file(source, destination)
                self.assertEqual(destination.read_bytes(), source.read_bytes())
                self.assertFalse(source.samefile(destination))
                self.assertEqual(destination.stat().st_mode & 0o777, 0o644)
                destination.write_bytes(b'new staged file')
                self.assertEqual(source.read_bytes(), b'signed package')

    def test_unexpected_link_errors_propagate(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / 'destination.apk'
            with mock.patch.object(publisher.os, 'link', side_effect=OSError(errno.EIO, 'I/O error')):
                with self.assertRaises(OSError) as raised:
                    publisher.link_file(Path(temporary) / 'source.apk', destination)
            self.assertEqual(raised.exception.errno, errno.EIO)
            self.assertFalse(destination.exists())


class MetadataBatchTests(unittest.TestCase):
    def test_empty_input_does_not_invoke_apk(self):
        with mock.patch.object(publisher.subprocess, 'check_output') as command:
            self.assertEqual(list(publisher.dump_indexes(APK, [])), [])
        command.assert_not_called()

    def test_incomplete_or_extra_output_is_rejected(self):
        paths = [Path('first.apk'), Path('second.apk')]
        for output in ('{}', '{} {} {}', '{} broken'):
            with self.subTest(output=output), mock.patch.object(
                    publisher.subprocess, 'check_output', return_value=output):
                with self.assertRaises(ValueError):
                    list(publisher.dump_indexes(APK, paths))

    def test_failed_batch_does_not_yield_partial_metadata(self):
        with mock.patch.object(publisher.subprocess, 'check_output',
                side_effect=subprocess.CalledProcessError(1, 'apk', output='{}')):
            with self.assertRaises(subprocess.CalledProcessError):
                next(publisher.dump_indexes(APK, [Path('good.apk'), Path('bad.apk')]))


class PublisherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kernels = list((TREE / 'bin/systemd/targets/x86/64-glibc/packages').glob('kernel-*.apk'))
        if not APK.exists() or len(kernels) != 1:
            raise unittest.SkipTest('Build apk/host and one native-systemd kernel APK first')
        cls.kernel_apk = kernels[0]
        cls.kernel = json.loads(subprocess.check_output(
            [str(APK), 'adbdump', '--format', 'json', str(cls.kernel_apk)]))['info']['version']

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='lan-feed-test-')
        self.root = Path(self.temporary.name)
        self.source = self.root / 'build'
        self.destination = self.root / 'server'
        self.target = self.source / 'bin/systemd/targets/x86/64-glibc/packages'
        self.base = self.source / 'bin/systemd/packages/x86_64/base'
        self.upstream = self.source / 'bin/systemd/packages/x86_64/packages'
        for directory in (self.target, self.base, self.upstream):
            directory.mkdir(parents=True)
        shutil.copyfile(self.kernel_apk, self.target / self.kernel_apk.name)
        self.make_package('libc', '1-r1', 'fixture runtime', depends='')
        self.make_package('feed-probe', '1.0-r1', 'initial')
        self.make_package('feed-kernel-probe', '1.0-r1', 'initial', depends='kernel=' + self.kernel)
        self.make_package('upstream-probe', '1.0-r1', 'initial', custom=False)
        self.command = ['python3', str(PUBLISHER), '--kernel', self.kernel,
                        '--source-root', str(self.source), '--destination', str(self.destination),
                        '--base-url', 'http://127.0.0.1:8088']
        initial = self.publish(incremental=False)
        self.before = Path(initial['snapshot'])
        self.alias = self.destination / 'public/abi' / self.kernel

    def tearDown(self):
        self.temporary.cleanup()

    def make_package(self, name, version, content, *, custom=True, signed=True, depends='libc',
                     provides=''):
        payload = self.root / ('payload-' + name)
        file = payload / 'usr/share/feed-test' / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content + '\n')
        package = (self.base if custom else self.upstream) / f'{name}-{version}.apk'
        origin = 'feeds/base/custom/feed-test' if custom else 'feeds/packages/utils/feed-test'
        command = [str(APK), 'mkpkg', '--info', 'name:' + name, '--info', 'version:' + version,
                   '--info', 'arch:x86_64', '--info', 'license:MIT', '--info', 'origin:' + origin,
                   '--info', 'description:Disposable publishing test', '--info', 'depends:' + depends,
                   '--files', str(payload), '--output', str(package)]
        if signed:
            command += ['--sign-key', str(TREE / 'private-key.pem')]
        if provides:
            command += ['--info', 'provides:' + provides]
        subprocess.run(command, check=True, capture_output=True)
        return package

    def publish(self, *, incremental=True, dry_run=False):
        command = self.command + (['--incremental'] if incremental else [])
        if dry_run:
            command += ['--dry-run']
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def assert_failed_publication(self, expected=None):
        before = self.alias.resolve()
        snapshots = set((self.destination / 'public/snapshots').iterdir())
        result = subprocess.run(self.command + ['--incremental'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        if expected:
            self.assertIn(expected, result.stdout + result.stderr)
        self.assertEqual(self.alias.resolve(), before)
        self.assertEqual(set((self.destination / 'public/snapshots').iterdir()), snapshots)

        return result

    def test_detect_kernel_without_override(self):
        self.command = self.command[:2] + self.command[4:]
        self.assertEqual(self.publish()['kernel'], self.kernel)

    def test_batched_metadata_matches_individual_signed_apks_across_batches(self):
        paths = [self.target / self.kernel_apk.name,
                 self.base / 'feed-probe-1.0-r1.apk',
                 self.base / 'feed-kernel-probe-1.0-r1.apk'] * 45
        expected = {path: publisher.dump_index(APK, path) for path in set(paths)}
        with mock.patch.object(publisher.subprocess, 'check_output',
                wraps=subprocess.check_output) as command:
            actual = list(publisher.dump_indexes(APK, paths))
        self.assertEqual(actual, [(path, expected[path]) for path in paths])
        self.assertEqual(command.call_count, 5)

    def test_kernel_upgrade_view_keeps_userspace_kmod_in_its_repository(self):
        self.make_package('kmod', '32-r3', 'userspace module tool', custom=False)
        self.command += ['--kernel-upgrade-view']
        result = self.publish()
        snapshot = Path(result['snapshot'])
        self.assertTrue((snapshot / 'packages/kmod-32-r3.apk').is_file())
        self.assertFalse((snapshot / 'kmod').exists())
        manifest = json.loads((snapshot / 'manifest.json').read_text())
        self.assertIn('packages/kmod-32-r3.apk', manifest['apk_files'])

    def test_detect_metadata_when_kernel_apk_was_cleaned(self):
        version = self.source / 'staging_dir/target-x86_64_glibc/kernel.version'
        version.parent.mkdir(parents=True)
        version.write_text(self.kernel + '\n')
        (self.target / self.kernel_apk.name).unlink()
        self.command = self.command[:2] + self.command[4:]
        self.assertEqual(self.publish()['status'], 'unchanged')

    def test_detect_new_abi_keeps_old_router_alias_unchanged(self):
        new_kernel = '6.18.55~11111111111111111111111111111111-r1'
        (self.target / self.kernel_apk.name).unlink()
        package = self.make_package('kernel', new_kernel, 'new kernel', custom=False)
        shutil.move(str(package), self.target / package.name)
        self.make_package('feed-kernel-probe', '1.0-r1', 'new ABI', depends='kernel=' + new_kernel)
        self.command = self.command[:2] + self.command[4:]
        result = self.publish()
        self.assertEqual(result['kernel'], new_kernel)
        self.assertEqual(self.alias.resolve(), self.before)
        self.assertTrue((self.destination / 'public/abi' / new_kernel).is_dir())

    def test_detect_rejects_stale_metadata(self):
        version = self.source / 'staging_dir/target-x86_64_glibc/kernel.version'
        version.parent.mkdir(parents=True)
        version.write_text('6.18.55~wrong-r1\n')
        self.command = self.command[:2] + self.command[4:]
        self.assert_failed_publication('does not match kernel APK')

    def test_detect_missing_metadata_and_apk_fails_closed(self):
        (self.target / self.kernel_apk.name).unlink()
        self.command = self.command[:2] + self.command[4:]
        self.assert_failed_publication('Cannot detect build kernel ABI')

    def test_unchanged_is_noop(self):
        snapshots = set((self.destination / 'public/snapshots').iterdir())
        result = self.publish()
        self.assertEqual(result['status'], 'unchanged')
        self.assertEqual(result['affected_repositories'], [])
        self.assertEqual(self.alias.resolve(), self.before)
        self.assertEqual(set((self.destination / 'public/snapshots').iterdir()), snapshots)

    def test_upgrade_retains_old_packages_and_reuses_other_indexes(self):
        (self.base / 'feed-probe-1.0-r1.apk').unlink()
        (self.target / self.kernel_apk.name).unlink()
        new = self.make_package('feed-probe', '1.0-r2', 'upgraded')
        result = self.publish()
        after = Path(result['snapshot'])
        self.assertEqual(result['affected_repositories'], ['base', 'custom'])
        self.assertEqual(len(result['changed_packages']), 1)
        for repository in ('base', 'custom'):
            self.assertTrue((after / repository / 'feed-probe-1.0-r1.apk').exists())
            self.assertEqual(digest(after / repository / new.name), digest(new))
            self.assertNotEqual(digest(after / repository / 'packages.adb'),
                                digest(self.before / repository / 'packages.adb'))
        for repository in ('target', 'packages'):
            self.assertEqual((after / repository / 'packages.adb').stat().st_ino,
                             (self.before / repository / 'packages.adb').stat().st_ino)

    def test_same_version_rebuild_keeps_previous_snapshot_immutable(self):
        filename = 'feed-probe-1.0-r1.apk'
        old_apk = digest(self.before / 'base' / filename)
        old_indexes = {name: digest(self.before / name / 'packages.adb')
                       for name in ('base', 'custom')}
        new = self.make_package('feed-probe', '1.0-r1', 'different payload, same version')
        result = self.assert_failed_publication('bump PKG_RELEASE')
        output = result.stdout + result.stderr
        self.assertIn(f'base/{filename}: change: real content change', output)
        self.assertIn('usr/share/feed-test/feed-probe: text content changed', output)
        for repository in ('base', 'custom'):
            self.assertEqual(digest(self.before / repository / filename), old_apk)
            self.assertEqual(digest(self.before / repository / 'packages.adb'), old_indexes[repository])

    def test_ucode_abi_mismatch_does_not_switch_feed(self):
        self.make_package('ucode', '2-r1', 'new interpreter', provides='ucode-abi=222')
        self.make_package('ucode-mod-probe', '1-r1', 'stale plugin',
                          depends='ucode-abi=111 libucode111')
        self.assert_failed_publication('incompatible lock')

    def test_incremental_abi_upgrade_checks_retained_consumers(self):
        self.make_package('libucode111', '1-r1', 'old library')
        self.make_package('ucode', '1-r1', 'old interpreter', provides='ucode-abi=111')
        plugin = self.make_package('ucode-mod-probe', '1-r1', 'old plugin',
                                   depends='ucode-abi=111 libucode111')
        self.publish()
        plugin.unlink()
        self.make_package('ucode', '2-r1', 'new interpreter', provides='ucode-abi=222')
        self.assert_failed_publication('incompatible lock')
        self.make_package('libucode222', '2-r1', 'new library')
        self.make_package('ucode-mod-probe', '1-r2', 'new plugin',
                          depends='ucode-abi=222 libucode222')
        self.assertEqual(self.publish()['ucode_abi']['abi'], '222')

    def test_same_version_ucode_rebuild_is_rejected(self):
        self.make_package('ucode', '1-r1', 'original', provides='ucode-abi=111')
        self.publish()
        self.make_package('ucode', '1-r1', 'different bytes', provides='ucode-abi=111')
        self.assert_failed_publication('Published APK changed without a new version; bump PKG_RELEASE:')

    def test_same_version_ucode_library_rebuild_is_rejected(self):
        self.make_package('ucode', '1-r1', 'interpreter', provides='ucode-abi=111')
        self.make_package('libucode111', '1-r1', 'original runtime library')
        self.publish()
        self.make_package('libucode111', '1-r1', 'changed runtime library')
        self.assert_failed_publication('Published APK changed without a new version; bump PKG_RELEASE:')

    def test_ucode_and_other_same_version_rebuilds_are_reported_together(self):
        self.make_package('ucode', '1-r1', 'interpreter', provides='ucode-abi=111')
        self.make_package('ucode-mod-probe', '1-r1', 'original plugin', depends='ucode-abi=111')
        self.publish()
        self.make_package('ucode', '1-r1', 'changed interpreter', provides='ucode-abi=111')
        self.make_package('ucode-mod-probe', '1-r1', 'changed plugin', depends='ucode-abi=111')
        self.make_package('feed-probe', '1.0-r1', 'changed ordinary package')
        result = self.assert_failed_publication(
            'Published APK changed without a new version; bump PKG_RELEASE:')
        output = result.stdout + result.stderr
        for filename in ('ucode-1-r1.apk', 'ucode-mod-probe-1-r1.apk', 'feed-probe-1.0-r1.apk'):
            self.assertIn('base/' + filename, output)
        self.assertNotIn('Published ucode consumer changed', output)

    def test_dry_run_does_not_switch_or_retain_a_snapshot(self):
        self.make_package('feed-probe', '1.0-r2', 'preview')
        snapshots = set((self.destination / 'public/snapshots').iterdir())
        result = self.publish(dry_run=True)
        self.assertEqual(result['status'], 'dry-run')
        self.assertEqual(result['affected_repositories'], ['base', 'custom'])
        self.assertEqual(self.alias.resolve(), self.before)
        self.assertEqual(set((self.destination / 'public/snapshots').iterdir()), snapshots)

    def test_wrong_kernel_abi_is_rejected(self):
        self.make_package('kmod-feed-probe', '1.0-r1', 'bad ABI',
                          depends='kernel=6.18.55~00000000000000000000000000000000-r1')
        self.assert_failed_publication('Kernel ABI mismatch')

    def test_existing_kernel_dependent_package_is_immutable(self):
        self.make_package('feed-kernel-probe', '1.0-r1', 'changed protected package',
                          depends='kernel=' + self.kernel)
        self.assert_failed_publication('Existing ABI package changed or disappeared')

    def test_unsigned_package_is_rejected(self):
        self.make_package('unsigned-probe', '1.0-r1', 'no signature', signed=False)
        self.assert_failed_publication()

    def test_conflicting_custom_copies_are_rejected(self):
        package = self.make_package('feed-probe', '1.0-r1', 'conflicting copy')
        shutil.copyfile(package, self.upstream / package.name)
        shutil.copyfile(self.before / 'base' / package.name, package)
        self.assert_failed_publication('Conflicting custom APKs')

    def test_identical_adb_stream_reuses_published_apk_and_records_both_digests(self):
        published = self.before / 'base/feed-probe-1.0-r1.apk'
        orig_bytes = published.read_bytes()
        self.assertEqual(orig_bytes[:4], b'ADBd')
        decomp = zlib.decompressobj(-15)
        raw_adb = decomp.decompress(orig_bytes[4:]) + decomp.flush()
        comp = zlib.compressobj(level=1, method=zlib.DEFLATED, wbits=-15)
        reencoded = b'ADBd' + comp.compress(raw_adb) + comp.flush()
        self.assertNotEqual(reencoded, orig_bytes)
        candidate = self.base / 'feed-probe-1.0-r1.apk'
        candidate.write_bytes(reencoded)
        # Also publish a real new package so a new snapshot is created.
        self.make_package('other-probe', '1.0-r1', 'new pkg')
        result = self.publish()
        self.assertEqual(result['status'], 'published')
        reused = result.get('reused_published_apks', {})
        self.assertIn('base/feed-probe-1.0-r1.apk', reused)
        rec = reused['base/feed-probe-1.0-r1.apk']
        self.assertEqual(rec['candidate_sha256'], digest(candidate))
        self.assertEqual(rec['selected_sha256'], digest(published))
        self.assertEqual(rec['reason'], 'identical_adb_stream_outer_framing_only')
        snap = Path(result['snapshot'])
        self.assertEqual(digest(snap / 'base/feed-probe-1.0-r1.apk'), digest(published))
        manifest = json.loads((snap / 'manifest.json').read_text())
        self.assertEqual(manifest['reused_published_apks']['base/feed-probe-1.0-r1.apk'], rec)

    def test_kernel_upgrade_view_new_abi_enforces_immutability_against_current(self):
        new_kernel = '6.18.55~22222222222222222222222222222222-r1'
        self.make_package('feed-kernel-probe', '1.0-r1', 'new ABI', depends='kernel=' + new_kernel)
        self.make_package('feed-probe', '1.0-r1', 'mutated across new ABI')
        self.command[3] = new_kernel
        self.command += ['--kernel-upgrade-view']
        result = self.assert_failed_publication('bump PKG_RELEASE')
        self.assertIn('base/feed-probe-1.0-r1.apk', result.stdout + result.stderr)
        self.assertFalse((self.destination / 'public/abi' / new_kernel).exists())

    def test_same_version_conflict_fails_before_ucode_and_elf_validation(self):
        self.make_package('feed-probe', '1.0-r1', 'mutated bytes for early reject')
        args = publisher.argparse.Namespace(
            config=None, kernel=self.kernel, source_root=self.source,
            destination=self.destination, base_url='http://127.0.0.1:8088',
            incremental=True, dry_run=False, kernel_upgrade_view=False,
            expected=None, frozen_artifacts=False,
        )
        with mock.patch.object(publisher, 'validate_ucode_abi', side_effect=AssertionError('should not run')) as ucode_mock, \
             mock.patch.object(publisher, 'validate_elf_abi', side_effect=AssertionError('should not run')) as elf_mock:
            with self.assertRaises(publisher.SameVersionRebuildError):
                publisher.publish(args)
        ucode_mock.assert_not_called()
        elf_mock.assert_not_called()

    def test_prune_feeds_accounts_for_grace_period_and_multi_snapshot_hardlinks(self):
        import os
        import time

        with tempfile.TemporaryDirectory(prefix='prune-feeds-test-') as td:
            dest = Path(td)
            snaps = dest / 'public/snapshots'
            live = snaps / '20260101T000000Z'
            old1 = snaps / '20250101T000000Z'
            old2 = snaps / '20250102T000000Z'
            for d in (live, old1, old2):
                d.mkdir(parents=True)
            (dest / 'public/current').symlink_to('snapshots/' + live.name)

            # Shared 4096-byte file hardlinked between old1 (past grace) and old2 (within grace).
            shared = old1 / 'shared.apk'
            shared.write_bytes(b'X' * 4096)
            os.link(shared, old2 / 'shared.apk')
            past = time.time() - 7200
            os.utime(old1, (past, past))

            # When old2 is retained by grace period, deleting old1 frees 0 bytes.
            out1 = subprocess.check_output(
                ['python3', str(TREE / 'scripts/prune-lan-apk-feeds.py'),
                 '--destination', str(dest), '--grace-seconds', '3600'],
                text=True,
            )
            report1 = json.loads(out1[out1.index('{'):])
            self.assertEqual(report1['removed'], 1)
            self.assertEqual(report1['freed_bytes'], 0)

            # When BOTH old1 and old2 are past grace, the shared file is counted ONCE (4096, not 8192).
            os.utime(old2, (past, past))
            out2 = subprocess.check_output(
                ['python3', str(TREE / 'scripts/prune-lan-apk-feeds.py'),
                 '--destination', str(dest), '--grace-seconds', '3600'],
                text=True,
            )
            report2 = json.loads(out2[out2.index('{'):])
            self.assertEqual(report2['removed'], 2)
            self.assertEqual(report2['freed_bytes'], 4096)


if __name__ == '__main__':
    unittest.main(verbosity=2)
