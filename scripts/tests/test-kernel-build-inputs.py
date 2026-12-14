#!/usr/bin/env python3
"""Resolve the effective kernel series before evaluating package Kconfig."""
import importlib.util
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest import mock

TREE = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('kernel_inputs', TREE / 'scripts/kernel-build-inputs.py')
K = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(K)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native_build.kernel import cache, inputs as fingerprints, legacy, process, verification
from native_build.compat import checkout_lock


class KernelSelection(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='kernel-inputs-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.target = self.root / 'target/linux/x86'
        (self.target / '64').mkdir(parents=True)
        (self.target / 'Makefile').write_text('KERNEL_PATCHVER:=6.18\n')
        self.config = {'CONFIG_TARGET_BOARD': '"x86"', 'CONFIG_TARGET_SUBTARGET': '"64"'}

    def test_subtarget_overrides_parent(self):
        (self.target / '64/target.mk').write_text('KERNEL_PATCHVER:=7.3\n')
        self.assertEqual(K.kernel_patchver(self.root, self.config), '7.3')

    def test_parent_retained_for_other_subtargets(self):
        self.config['CONFIG_TARGET_SUBTARGET'] = '"legacy"'
        self.assertEqual(K.kernel_patchver(self.root, self.config), '6.18')

    def test_testing_kernel_override(self):
        (self.target / '64/target.mk').write_text('KERNEL_PATCHVER:=7.3\nKERNEL_TESTING_PATCHVER:=7.4\n')
        self.config['CONFIG_TESTING_KERNEL'] = 'y'
        self.assertEqual(K.kernel_patchver(self.root, self.config), '7.4')

    def test_command_line_takes_precedence(self):
        self.config['CONFIG_TESTING_KERNEL'] = 'y'
        self.assertEqual(K.kernel_patchver(self.root, self.config, ['KERNEL_PATCHVER=7.2']), '7.2')

    def test_command_line_testing_selection(self):
        (self.target / '64/target.mk').write_text('KERNEL_TESTING_PATCHVER:=7.4\n')
        self.assertEqual(K.kernel_patchver(self.root, self.config, ['CONFIG_TESTING_KERNEL=y']), '7.4')

    def test_unresolved_dynamic_selection_fails(self):
        (self.target / '64/target.mk').write_text('KERNEL_PATCHVER:=$(OTHER_VERSION)\n')
        with self.assertRaisesRegex(ValueError, 'Nonliteral'):
            K.kernel_patchver(self.root, self.config)

    def test_fallback_requires_unambiguous_staging_metadata(self):
        (self.target / 'Makefile').unlink()
        path = self.root / 'staging_dir/target-x86_64_glibc/kernel.version'
        path.parent.mkdir(parents=True)
        path.write_text('6.18.55~abc-r1\n')
        self.assertEqual(K.kernel_patchver(self.root, self.config), '6.18')


class NarrowedFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='kernel-fp-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'tmp').mkdir(parents=True)
        (self.root / 'tmp/.packageinfo').write_text(
            'Source-Makefile: package/kernel/linux/Makefile\n'
            'Package: kmod-nic\n'
            'Version: 1000.85.1-r1\n'
            'Source: package/kernel/linux\n'
        )
        (self.root / 'package/kernel/linux').mkdir(parents=True)
        (self.root / 'package/kernel/linux/Makefile').write_text('# kernel\n')
        (self.root / 'target/linux/generic/pending-7.3').mkdir(parents=True)
        (self.root / 'target/linux/generic/pending-7.3/001-active.patch').write_text('active\n')
        (self.root / 'target/linux/generic/pending-6.18').mkdir(parents=True)
        (self.root / 'target/linux/generic/pending-6.18/001-inactive.patch').write_text('inactive\n')
        (self.root / 'target/linux/generic/kernel-7.3').write_text('LINUX_VERSION-7.3 = .5\n')
        (self.root / 'target/linux/generic/kernel-6.18').write_text('LINUX_VERSION-6.18 = .55\n')
        (self.root / 'target/linux/x86/64').mkdir(parents=True)
        (self.root / 'target/linux/x86/Makefile').write_text('KERNEL_PATCHVER:=6.18\n')
        (self.root / 'target/linux/x86/64/target.mk').write_text('KERNEL_PATCHVER:=7.3\n')
        (self.root / 'target/linux/x86/patches-7.3').mkdir(parents=True)
        (self.root / 'target/linux/x86/patches-7.3/001-x86.patch').write_text('x86-7.3\n')
        (self.root / 'target/linux/x86/patches-6.18').mkdir(parents=True)
        (self.root / 'target/linux/x86/patches-6.18/001-x86.patch').write_text('x86-6.18\n')
        (self.root / 'target/linux/x86/image').mkdir(parents=True)
        (self.root / 'target/linux/x86/image/Makefile').write_text('# iso recipe\n')
        (self.root / 'include').mkdir(parents=True)
        (self.root / 'include/kernel-version.mk').write_text('# ver\n')
        self.config = {
            'CONFIG_TARGET_BOARD': '"x86"',
            'CONFIG_TARGET_SUBTARGET': '"64"',
            'CONFIG_OPENWRT_KERNEL_UPGRADE': 'y',
            'CONFIG_OPENWRT_KERNEL_SEQUENCE': '85',
            'CONFIG_PACKAGE_kmod-nic': 'y',
            'CONFIG_INSTALLER_ISO_IMAGES': 'y',
        }
        (self.root / '.config').write_text(
            ''.join(f'{k}={v}\n' for k, v in sorted(self.config.items()))
        )

    def test_iso_recipe_and_inactive_series_changes_do_not_change_fingerprint(self):
        before = K.fingerprint(self.root, self.config)
        # Edit pure ISO recipe, inactive 6.18 patches/version, and GRUB/ISO config
        (self.root / 'target/linux/x86/image/Makefile').write_text('# updated iso recipe\n')
        (self.root / 'target/linux/generic/pending-6.18/001-inactive.patch').write_text('changed 6.18\n')
        (self.root / 'target/linux/x86/patches-6.18/001-x86.patch').write_text('changed x86 6.18\n')
        (self.root / 'target/linux/generic/kernel-6.18').write_text('LINUX_VERSION-6.18 = .56\n')
        cfg2 = {**self.config, 'CONFIG_GRUB_BOOTOPTS': '"split_lock_detect=off"'}
        after = K.fingerprint(self.root, cfg2)
        self.assertTrue(K.same_inputs(before, after))
        _, changes = K.diff_inputs(before, after)
        self.assertEqual(changes, [])

    def test_active_series_patch_and_kcflags_change_fingerprint_with_pinpointed_diff(self):
        before = K.fingerprint(self.root, self.config)
        (self.root / 'target/linux/x86/patches-7.3/001-x86.patch').write_text('modified active patch\n')
        after = K.fingerprint(self.root, self.config)
        self.assertFalse(K.same_inputs(before, after))
        groups, changes = K.diff_inputs(before, after)
        self.assertIn('kernel_patches', groups)
        self.assertTrue(any('kernel_patches: target/linux/x86/patches-7.3/001-x86.patch' in c for c in changes))

        after_flags = K.fingerprint(self.root, self.config, ('KCFLAGS=-O3',))
        self.assertFalse(K.same_inputs(after, after_flags))
        _, flag_changes = K.diff_inputs(after, after_flags)
        self.assertTrue(any(c.startswith('build_env: arguments') for c in flag_changes))

    def test_track1_requires_matching_recorded_inputs(self):
        config = self.root / '.config'
        build_dir = self.root / 'kernel-tree'
        build_dir.mkdir()
        (build_dir / '.config').write_bytes(config.read_bytes())
        manifest = build_dir / verification.MANIFEST_NAME
        manifest.write_text('{}')
        check_args = (self.root, build_dir, config, None, None, None)
        with mock.patch.object(verification, 'collect_and_verify_track1', return_value={}):
            self.assertFalse(verification.check_kernel_reuse(*check_args)[0])
            before = fingerprints.compute_kernel_build_inputs_sha256(self.root, config)
            saved = {'kernel_inputs_sha256': before, 'grub_image_sha256': {'boot.img': 'abc'}}
            manifest.write_text(json.dumps(saved))
            self.assertFalse(verification.check_kernel_reuse(*check_args)[0])
            manifest.write_text(json.dumps(dict(saved, kernel_inputs_version=fingerprints.LEGACY_VERSION)))
            self.assertTrue(verification.check_kernel_reuse(*check_args)[0])
            (self.root / 'target/linux/generic/pending-6.18/001-inactive.patch').write_text('changed\n')
            self.assertTrue(verification.check_kernel_reuse(*check_args)[0])
            (self.root / 'target/linux/generic/pending-7.3/001-active.patch').write_text('changed\n')
            reusable, reason, _ = verification.check_kernel_reuse(*check_args)
            self.assertFalse(reusable)
            self.assertIn('kernel build inputs changed', reason)

    def test_track1_fingerprints_selected_producers(self):
        config = self.root / '.config'
        selection = {
            'kmod-mac80211': {'source_path': 'kernel/mac80211', 'variant': ''},
            'wireless-regdb': {'source_path': 'firmware/wireless-regdb', 'variant': ''},
        }
        patch = self.root / 'package/kernel/mac80211/patches/001-wireless.patch'
        recipe = self.root / 'package/firmware/wireless-regdb/Makefile'
        for path in (patch, recipe):
            path.parent.mkdir(parents=True)
            path.write_text('original\n')
        initial = fingerprints.compute_kernel_build_inputs_sha256(self.root, config, selection)
        for path in (patch, recipe):
            path.write_text('update\n')
            self.assertNotEqual(initial, fingerprints.compute_kernel_build_inputs_sha256(self.root, config, selection))
            path.write_text('original\n')
        signature = legacy.extract_kernel_config_signature(config)
        with config.open('a') as stream:
            stream.write('CONFIG_PACKAGE_dbus-utils=y\n')
        self.assertEqual(signature, legacy.extract_kernel_config_signature(config))
        with config.open('a') as stream:
            stream.write('CONFIG_PACKAGE_MAC80211_MESH=y\n')
        self.assertNotEqual(signature, legacy.extract_kernel_config_signature(config))

    def test_track1_child_inherits_outer_checkout_lock(self):
        lock = checkout_lock
        inner = self.root / 'kernel-tree'
        inner.mkdir()
        with lock.acquire_checkout_lock(self.root) as (fd, identity, _):
            env = {lock.ENV_FD: str(fd), lock.ENV_ID: identity}
            with mock.patch.dict(os.environ, env):
                process.run_logged([
                    sys.executable, str(TREE / 'scripts/checkout-lock.py'), '--tree', str(self.root),
                    '--nonblocking', '--', 'true',
                ], inner, inner / 'child.log', {**os.environ, 'NATIVE_KERNEL_CHECKOUT': str(self.root)})

    def test_linux_tree_ignores_packaging_but_not_compile_inputs(self):
        config = self.root / '.config'
        selection = {'firmware': {'source_path': 'firmware/example', 'variant': ''}}
        tools = {'host': {}, 'compiler_inputs_sha256': 'original'}

        def inputs():
            return fingerprints.kernel_build_inputs(self.root, config, selection, tools)

        for path in ('include/package.mk', 'package/firmware/example/Makefile',
                     'include/kernel.mk', 'target/linux/generic/pending-7.3/001-active.patch'):
            before = inputs()
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('modified\n')
            self.assertNotEqual(K.digest(before), K.digest(inputs()))
            self.assertEqual(fingerprints.linux_object_inputs(before) == fingerprints.linux_object_inputs(inputs()),
                             path in ('include/package.mk', 'package/firmware/example/Makefile'))
        original = fingerprints.linux_object_inputs(inputs())
        tools['compiler_inputs_sha256'] = 'new'
        self.assertNotEqual(original, fingerprints.linux_object_inputs(inputs()))
        tools['compiler_inputs_sha256'] = 'original'
        selection['firmware']['variant'] = 'other'
        self.assertNotEqual(original, fingerprints.linux_object_inputs(inputs()))

    def test_packaging_retry_timestamp(self):
        header = self.root / 'linux-7.3.8/include/generated/utsversion.h'
        self.assertIsNone(cache.prepared_timestamp(self.root))
        header.parent.mkdir(parents=True)
        for value in ('Sun Dec 13 15:57:52 2026', 'Fri Jan  2 01:02:03 2026'):
            header.write_text(f'#define UTS_VERSION "#0 SMP PREEMPT_DYNAMIC {value}"\n')
            self.assertEqual(cache.prepared_timestamp(self.root), value)
        header.write_text('#define UTS_VERSION "#0 custom"\n')
        self.assertIsNone(cache.prepared_timestamp(self.root))

    def test_linux_tree_rotation(self):
        for case in ('packaging', 'generation', 'changed-source', 'bad-record', 'missing', 'wrong-stamp'):
            with self.subTest(case=case):
                directory = self.root / case
                phase = directory / 'cache'
                linux = directory / 'kernel-phase'
                tree = linux / 'linux-7.3.8'
                tree.mkdir(parents=True)
                (linux / 'packages').mkdir()
                phase.mkdir()
                old = {'files': {'include/package.mk': 'old'}}
                new = {'files': {'include/package.mk': 'new'}}
                if case == 'changed-source':
                    new['files']['include/kernel.mk'] = 'changed'
                if case != 'missing':
                    (phase / 'inputs.json').write_text(json.dumps({} if case == 'bad-record' else old))
                prior = {'batch': f'KBUILD_INPUT_KEY={K.digest(old)}-99'}
                key = 'wrong' if case == 'wrong-stamp' else prior['batch'].split('=')[1]
                stamp = tree / (f'.prepared_{key}_' + 'a' * 32)
                stamp.touch()
                sequence = 100 if case == 'generation' else 99
                current = {'batch': f'KBUILD_INPUT_KEY={K.digest(new)}-{sequence}'}
                cache.rotate_batch(directory, phase, linux, prior, current, new)
                self.assertFalse(phase.exists())
                if case == 'packaging':
                    self.assertEqual(current['linux_batch'], prior['batch'])
                    self.assertTrue(tree.exists())
                    self.assertFalse((linux / 'packages').exists())
                    phase.mkdir()
                    (phase / 'inputs.json').write_text(json.dumps(new))
                    retry = {'batch': current['batch']}
                    cache.rotate_batch(directory, phase, linux, current, retry, new)
                    self.assertEqual(retry, current)
                    # include/depends.mk creates this companion after the
                    # first incremental target/linux/compile invocation.
                    stamp.with_name(stamp.name + '_check').touch()
                    third = {'files': {'include/package.mk': 'third'}}
                    next_batch = {'batch': f'KBUILD_INPUT_KEY={K.digest(third)}-99'}
                    cache.rotate_batch(directory, phase, linux, current, next_batch, third)
                    self.assertEqual(next_batch['linux_batch'], prior['batch'])
                else:
                    self.assertEqual(current['linux_batch'], current['batch'])

    def test_track1_generation_inputs(self):
        config = self.root / '.config'
        original = config.read_text()
        selection = {'kmod-wifi': {'source_path': 'kernel/wifi', 'variant': 'regular'}}
        tools = {'packages': {'xz': {'sha256': 'original'}}}

        def fingerprint():
            return fingerprints.compute_kernel_build_inputs_sha256(self.root, config, selection, tools)

        initial = fingerprint()
        config.write_text(original.replace('SEQUENCE=85', 'SEQUENCE=86') + 'CONFIG_PACKAGE_editor=y\n')
        self.assertEqual(initial, fingerprint())
        for option in ('CONFIG_KERNEL_CFLAGS', 'CONFIG_EXTRA_OPTIMIZATION'):
            config.write_text(original + option + '="-O3"\n')
            self.assertNotEqual(initial, fingerprint())
        config.write_text(original)
        selection['kmod-wifi']['variant'] = 'small'
        self.assertNotEqual(initial, fingerprint())
        selection['kmod-wifi']['variant'] = 'regular'
        tools['packages']['xz']['sha256'] = 'replacement'
        self.assertNotEqual(initial, fingerprint())

    def test_env_kernel_config_change_advances_fingerprint(self):
        before = K.fingerprint(self.root, self.config)
        (self.root / 'env').mkdir(parents=True)
        (self.root / 'env/kernel-config').write_text('CONFIG_FOO=y\n')
        after = K.fingerprint(self.root, self.config)
        self.assertFalse(K.same_inputs(before, after))
        _, changes = K.diff_inputs(before, after)
        self.assertTrue(any('kernel_config: env/kernel-config' in c for c in changes))


if __name__ == '__main__':
    unittest.main()
