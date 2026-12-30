#!/usr/bin/env python3
"""AMD64 configuration, package membership and runtime transaction invariants."""
import importlib.machinery
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from native_profiles import PROFILES
from native_test import WORK

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


from native_build.kernel import amd64 as A, external, packaging, profile as P, verification as I

F = load('kernel_feed', ROOT / 'scripts/publish-kernel-upgrade-feed.py')
K = load('kernelctl', ROOT / 'package/custom/openwrt-kernel-upgrade/files/kernelctl')
R = '7.3.8-100-amd64'
V = '7.3.8-r100'


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.m = K.KernelManager(self.root)
        self.m.policy.mkdir(parents=True)

    def test_installer_overlay_filesystems_are_available_before_module_loading(self):
        config = A.compose([A.CONFIG / 'amd64.config', *sorted((A.CONFIG / 'fragments').glob('*.config'))])
        for name in ('EXT4', 'BTRFS', 'XFS', 'F2FS', 'OVERLAY'):
            key = f'CONFIG_{name}_FS'
            self.assertEqual(config[key], key + '=y')

    def test_profiles_keep_firmware_and_drop_driver_packages(self):
        for profile, path in PROFILES.items():
            text = path.read_text()
            group = dict(schema_version=3, sequence=100, kernel_release=R)
            output = P.project(text, group)
            self.assertEqual(output, P.project(output, group))
            self.assertIn('CONFIG_NATIVE_AMD64_KERNEL=y', text.splitlines())
            legacy = text.replace('CONFIG_NATIVE_AMD64_KERNEL=y\n', '')
            self.assertEqual(legacy, P.project(legacy, {'schema_version': 2}))
            self.assertNotIn('CONFIG_PACKAGE_kmod-', output)
            self.assertNotIn('CONFIG_PACKAGE_kernel-dev-headers', output)
            self.assertIn('CONFIG_PACKAGE_kmod=y', output)
            headers = 'CONFIG_PACKAGE_native-build-deps=y' in text.splitlines()
            self.assertEqual('CONFIG_NATIVE_AMD64_HEADERS=y' in output, headers, profile)
            self.assertEqual([s for s in text.splitlines() if 'firmware' in s and 'kmod-' not in s],
                             [s for s in output.splitlines() if 'firmware' in s and 'kmod-' not in s])

    def test_standalone_external_drivers_survive_projection(self):
        text = (ROOT / 'configs/x86-64-native-router.config').read_text()
        requests = ('cryptodev', 'jool-netfilter', 'mdio-netlink', 'ipt-chaos', 'dahdi')
        selected = P.project(text + ''.join(f'\nCONFIG_PACKAGE_kmod-{n}=m' for n in requests), {})
        self.assertNotIn('CONFIG_PACKAGE_kmod-', selected)
        self.assertEqual(P.project(selected, {}), selected)
        profile = self.root / 'selected'
        profile.write_text(selected)
        drivers = external.select(A.CONFIG / 'external-modules.json', profile)
        self.assertTrue({'cryptodev', 'jool', 'mdio-netlink', 'echo', 'dahdi'} <= drivers.keys())
        self.assertLess(list(drivers).index('echo'), list(drivers).index('dahdi'))
        self.assertTrue({'xt_CHAOS', 'xt_DELUDE', 'xt_TARPIT'} <=
                        set(drivers['xtables-addons']['parts'][0]['modules']))

    def test_amd64_selection_works_before_first_kernel_and_preserves_new_allocations(self):
        text = (ROOT / 'configs/x86-64-native-router.config').read_text()
        text = text.replace('CONFIG_NATIVE_AMD64_KERNEL=y\n', '')
        self.assertEqual(P.project(text, {}), text)
        profile = P.project(text + '\nCONFIG_NATIVE_AMD64_KERNEL=y\n', {})
        self.assertNotIn('CONFIG_PACKAGE_kmod-', profile)
        self.assertIn('CONFIG_PACKAGE_kmod=y', profile)
        self.assertEqual(P.project(profile, {}), profile)
        with self.assertRaisesRegex(ValueError, 'Invalid amd64 kernel group'):
            P.project(profile, dict(schema_version=2, sequence=99, kernel_release='7.3.8-99-openwrt'))
        group = dict(schema_version=3, sequence=100, kernel_release=R, kernel_inputs_sha256='official')
        with self.assertRaisesRegex(ValueError, 'CONFIG_NATIVE_AMD64_KERNEL'):
            P.project(text, group)
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=1', P.project(profile, group).splitlines())
        profile = re.sub(r'^CONFIG_LINUX_\d+_\d+=y$', 'CONFIG_LINUX_7_3=y', profile, flags=re.M)
        projected = P.project(profile, group)
        self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE=100', projected)
        newer = projected.replace('SEQUENCE=100', 'SEQUENCE=101')
        self.assertEqual(P.project(newer, group), newer)
        self.assertEqual(P.project(newer, dict(group, kernel_inputs_sha256=None)), projected)
        with self.assertRaisesRegex(ValueError, 'Invalid amd64 kernel sequence'):
            P.project(projected.replace('SEQUENCE=100', 'SEQUENCE=0'), group)

    def test_kconfig_headers_and_legacy_loader(self):
        conf = ROOT / 'scripts/config/conf'
        tmp = Path(os.environ.get('OPENWRT_KCONFIG_TMP_DIR', WORK / 'tmp'))
        if not conf.exists() or not (tmp / '.config-package.in').exists():
            self.skipTest('Requires the native package scan and Kconfig parser')
        def normalize(text):
            source = self.root / 'profile.input'
            output = self.root / 'profile.config'
            source.write_text(text)
            subprocess.run([conf, '-s', '--fatalrecursive', f'--defconfig={source}', 'Config.in'],
                           cwd=ROOT, check=True, env=dict(os.environ, KCONFIG_CONFIG=str(output),
                                                         OPENWRT_KCONFIG_TMP_DIR=str(tmp)))
            return P.project(output.read_text(), {}).splitlines()

        for name, path in PROFILES.items():
            profile = path.read_text()
            selected = normalize(profile)
            self.assertIn('CONFIG_NATIVE_AMD64_KERNEL=y', selected)
            self.assertIn('CONFIG_PACKAGE_kmodloader-compat=m', selected)
            for mode in ('AC', 'AX', 'BE'):
                self.assertIn(f'CONFIG_DRIVER_11{mode}_SUPPORT=y', selected, name)
            headers = 'CONFIG_PACKAGE_native-build-deps=y' in selected
            self.assertEqual('CONFIG_NATIVE_AMD64_HEADERS=y' in selected, headers, name)
            # A normalized amd64 snapshot saves the feed-only choice. Let
            # schema 2 select its own default in the synthetic legacy input.
            legacy = profile.replace('CONFIG_NATIVE_AMD64_KERNEL=y\n', '')
            legacy = legacy.replace('CONFIG_PACKAGE_kmodloader-compat=m\n', '')
            self.assertIn('CONFIG_PACKAGE_kmodloader-compat=y', normalize(legacy), name)

    def test_config(self):
        entries = A.compose([A.CONFIG / 'amd64.config', *sorted((A.CONFIG / 'fragments').glob('*.config'))])
        self.assertEqual(entries['CONFIG_MODULE_STRIPPED'], '# CONFIG_MODULE_STRIPPED is not set')
        for key in ('IWLDVM', 'IWLMVM', 'IWLMLD', 'IWLWIFI', 'CFG80211', 'MAC80211'):
            self.assertEqual(entries['CONFIG_' + key], f'CONFIG_{key}=m')

    def test_config_rejects_overrides_and_package_options(self):
        path = self.root / 'a'
        for text in ('CONFIG_A=y\nCONFIG_A=m', 'CONFIG_PACKAGE_kmod-tun=y'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                A.compose([path])

    def test_graph(self):
        packages = packaging.graph(R, V)
        self.assertEqual(len(packages), 7)
        self.assertEqual(packages['linux-image-amd64'], [f'linux-image-{R}={V}'])
        for kind in ('base', 'modules', 'binary'):
            self.assertIn(f'linux-{kind}-{R}={V}', packages['linux-image-' + R])
        self.assertFalse(any(n.startswith('kmod-') for n in packages))

    def test_reject_missing_extra_or_wrong_release(self):
        for name in ('modules.builtin', 'modules.builtin.modinfo', 'modules.order'):
            (self.root / name).write_text('kernel/foo.ko\n')
        (self.root / 'kernel').mkdir()
        module = self.root / 'kernel/foo.ko'
        with self.assertRaises(ValueError):
            packaging.check_modules(self.root, R, [])
        module.write_bytes(b'vermagic=7.3.8-99-openwrt SMP')
        with self.assertRaises(ValueError):
            packaging.check_modules(self.root, R, [])
        module.write_bytes(b'vermagic=' + R.encode() + b' SMP')
        self.assertEqual(packaging.check_modules(self.root, R, []), ['kernel/foo.ko'])
        with self.assertRaises(ValueError):
            packaging.check_modules(self.root, R, ['button-hotplug'])

    def test_parallel_groups(self):
        self.assertEqual(K.sequence(R), 100)
        self.assertEqual(K.sequence('7.3.8-99-openwrt'), 99)
        records = {n: {'V': V, 'C': 'Q1' + n} for n in packaging.graph(R, V)}
        with patch.object(self.m, 'installed', return_value=records):
            self.m.protect()
            self.assertEqual(len(self.m.kernel_packages({'kernels': {}}, R)), 5)
        pins = (self.m.policy / 'protected').read_text().splitlines()
        self.assertEqual(len(pins), 5)
        self.assertFalse(any(n.startswith('linux-image-amd64>') for n in pins))
        self.assertIn('linux-modules-' + R + '><Q1linux-modules-' + R, pins)

    def test_kernel_event_order(self):
        directory = self.root / 'etc/kernel/postinst.d'
        directory.mkdir(parents=True)
        for name in ('20-second', '10-first', '30-disabled.bak'):
            script = directory / name
            script.write_text('#!/bin/sh\n')
            script.chmod(0o755)
        with patch.object(self.m, 'command') as command:
            self.m.hooks('kernel/postinst.d', R, 'vmlinuz')
            self.assertEqual([Path(call.args[0]).name for call in command.call_args_list],
                             ['10-first', '20-second'])
            self.m.hooks('kernel/postinst.d', '7.3.8-99-openwrt', 'vmlinuz')
            self.assertEqual(command.call_count, 2)

    def test_series_order_in_channel_and_kernelctl(self):
        def group(release):
            version = release.removesuffix('-amd64').replace('-', '-r')
            return {f'{name}-{version}.apk': {'info': dict(name=name, version=version, depends=deps)}
                    for name, deps in packaging.graph(release, version).items()}

        old = ['7.3.9-106-amd64', '7.3.9-107-amd64', '7.3.10-108-amd64']
        new = '7.4.0-1-amd64'
        self.assertGreater(K.release_order(new), K.release_order(old[-1]))
        self.assertGreater(K.release_order('7.10.0-1-amd64'), K.release_order('7.9.1-99-amd64'))
        self.assertEqual(K.sequence(new), 1)
        self.assertIn('openwrt-kernel-upgrade>=1-r4', packaging.graph(new, '7.4.0-r1')['linux-image-' + new])
        packages = {name: data for release in old for name, data in group(release).items()}
        with patch.object(F.subprocess, 'check_output', return_value='='):
            _, images, sequence, _ = F.select_channel(packages, packages, None, None)
            previous = dict(images=images, sequence=sequence)
            incoming = group(new)
            kept, images, sequence, _ = F.select_channel(packages | incoming, incoming, previous, None)
            self.assertEqual(sequence, 1)
            self.assertEqual(set(images), {'linux-image-' + name for name in [*old[1:], new]})
            previous = dict(images=images, sequence=sequence)
            for stale in ('7.3.11-109-amd64', '7.4.1-1-amd64'):
                incoming = group(stale)
                with self.assertRaises(ValueError):
                    F.select_channel(kept | incoming, incoming, previous, None)
            incoming = group('7.4.1-2-amd64')
            self.assertEqual(F.select_channel(kept | incoming, incoming, previous, None)[2], 2)

    def test_signed_channel_refuses_partial_group(self):
        packages = {n: {'info': dict(name=n, version=V, depends=deps)}
                    for n, deps in packaging.graph(R, V).items()}
        images = {'linux-image-' + R: V}
        F.validate_amd64_groups(packages, images)
        del packages['linux-modules-' + R]
        with self.assertRaisesRegex(ValueError, 'Missing kernel component'):
            F.validate_amd64_groups(packages, images)

    def test_installed_root_must_have_matched_components(self):
        installed = {n: dict(version=V, depends=deps) for n, deps in packaging.graph(R, V).items()}
        manifest = dict(kernel_release=R, sequence=100, packages=installed.copy())
        I.validate_amd64_packages(manifest, installed, installed)
        for name in ('linux-headers-amd64', 'linux-headers-' + R):
            del installed[name]
        I.validate_amd64_packages(manifest, installed, installed)
        with self.assertRaisesRegex(RuntimeError, 'Retired kernel package'):
            I.validate_amd64_packages(manifest, ['kmod-nft-core'])
        with self.assertRaisesRegex(RuntimeError, 'Retired kernel package'):
            I.validate_amd64_packages(manifest, ['kmodloader-compat'])
        for dep in ('kmodloader-compat', 'kmod-nft-core', 'kernel=7.3.8', 'kernel-dev-headers', 'linux-image-openwrt>=1'):
            packages = dict(installed, consumer=dict(depends=['kmod', dep]))
            with self.assertRaisesRegex(RuntimeError, 'Retired kernel dependency'):
                I.validate_amd64_packages(manifest, packages, packages)
        packages = dict(installed, consumer=dict(depends=['kmod', '!kmod-nft-core']))
        I.validate_amd64_packages(manifest, packages, packages)
        del installed['linux-base-' + R]
        with self.assertRaisesRegex(RuntimeError, 'Incorrect installed kernel component'):
            I.validate_amd64_packages(manifest, installed, installed)

    def test_verify_group(self):
        meta = self.m.metadata(R)
        meta.mkdir(parents=True)
        (meta / 'vmlinuz').write_bytes(b'test')
        image = dict(release=R, sequence=100, version=V, schema=3,
                     kernel_sha256=K.sha256(meta / 'vmlinuz'), files=K.inventory(self.root))
        (meta / 'image.json').write_text(json.dumps(image))
        records = {n: {'V': V} for n in packaging.graph(R, V)}
        with patch.object(self.m, 'installed', return_value=records):
            self.assertEqual(self.m.image(R), image)
            records['linux-modules-' + R]['V'] = '7.3.8-r99'
            with self.assertRaises(K.KernelError):
                self.m.image(R)
            del records['linux-modules-' + R]
            with self.assertRaises(K.KernelError):
                self.m.image(R)


if __name__ == '__main__':
    unittest.main()
