#!/usr/bin/env python3
"""Kernel generation, evidence, transaction and profile regression tests."""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

TREE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TREE / 'scripts'))

from native_build.hashing import sha256_file
from native_build.inputs import digest
from native_build.kernel import (
    assets, cache, decision, evidence, history, inputs, kbuild, packaging, support, tools, verification,
)
from native_build.release import kernel as planning
from native_build.runner import sandbox


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data)
        return p


class Fingerprints(Scratch):
    def setUp(self):
        super().setUp()
        self.write('target/linux/x86/64/target.mk', 'KERNEL_PATCHVER:=7.3\n')
        self.write('configs/kernel/external-modules.json', '{"demo":"package/kernel/demo/src"}')
        self.config = self.write('.config', 'CONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n'
                                 'CONFIG_NATIVE_AMD64_KERNEL=y\nCONFIG_OPENWRT_KERNEL_SEQUENCE=105\n')
        (self.root / "package/kernel/demo/src").mkdir(parents=True)
        (self.root / "target/linux/generic/pending-7.3").mkdir(parents=True)
        (self.root / "package/firmware/demo").mkdir(parents=True)
        self.selection = {'demo': dict(source_path='firmware/demo', variant='demo')}
        self.tools = dict(compiler='gcc', host={'gcc': 'host', 'quilt': 'q', 'iucode_tool': 'i'},
                          packages={'gcc': dict(filename='gcc-1-r1.apk', version='1-r1', identity='Q1gcc',
                                                sha256='native')})

    def details(self):
        return inputs.kernel_build_inputs(self.root, self.config, self.selection, self.tools)

    def fields(self):
        return inputs.manifest_inputs(self.details())

    def test_components_and_templates(self):
        before = self.fields()
        self.assertEqual(before['kernel_inputs_sha256'], digest({key: before[key] for key in (
            'kernel_inputs_version', 'linux_inputs_sha256', 'packaging_inputs_sha256')}))
        saved = dict(before, schema_version=3)
        inputs.validate_input_record(saved)
        for key in before:
            with self.subTest(key=key), self.assertRaises(ValueError):
                inputs.validate_input_record({k: v for k, v in saved.items() if k != key})
        self.assertNotIn(str(self.root), json.dumps(self.details()))
        self.assertNotIn('105', self.details()['linux']['execution']['arguments'][3])
        self.config.write_text(self.config.read_text().replace('105', '106')
                               + 'CONFIG_TARGET_ROOTFS_PARTSIZE=4096\nCONFIG_PACKAGE_kmod-extra=y\n')
        with patch.dict(os.environ, MAKEFLAGS='-j32 --jobserver-auth=fifo:/tmp/jobs'):
            self.assertEqual(before, self.fields())

    def test_scoped_files(self):
        baseline = self.fields()
        for scope, names in (
            (None, ('scripts/native-run.py', 'scripts/native-amd64.py', 'scripts/native-kernel-track.py',
                    'scripts/native-kbuild.py', 'scripts/native_flags.py', 'scripts/native_build/kernel/cli.py',
                    'scripts/native_build/image/media.py', 'scripts/native_build/runner/cli.py',
                    'target/linux/generic/pending-6.18/010-test.patch', 'package/other/Makefile')),
            ('linux', ('target/linux/generic/pending-7.3/001-test.patch', 'target/linux/generic/kernel-7.3',
                       'configs/kernel/fragments/100-base.config', 'configs/kernel/amd64.config',
                       'package/kernel/demo/src/demo.c', 'include/kernel-defaults.mk')),
            ('packaging', ('scripts/native_build/kernel/packaging.py', 'scripts/kernel-bundle.py',
                           'scripts/apk-index.py', 'scripts/kbuild_helpers.py')),
            ('support', ('package/firmware/demo/Makefile', 'include/package.mk',
                         'scripts/native_build/kernel/support.py')),
        ):
            for name in names:
                with self.subTest(name=name):
                    p = self.write(name, 'a change')
                    current = self.fields()
                    changed = {k for k in current if current[k] != baseline[k]}
                    expected = {scope + '_inputs_sha256'} if scope else set()
                    if scope in ('linux', 'packaging'):
                        expected.add('kernel_inputs_sha256')
                    self.assertEqual(changed, expected)
                    p.unlink()

    def test_firmware_license_helper(self):
        baseline = self.fields()
        helper = self.write('scripts/whence-licenses.sh', 'first')
        rules = self.write('include/package-license.mk', 'first')
        self.assertEqual(baseline, self.fields())
        self.selection['i915-firmware-dmc'] = dict(source_path='firmware/linux-firmware')
        selected = self.fields()
        for f in (helper, rules):
            f.write_text('second')
            changed = self.fields()
            self.assertEqual({k for k in selected if selected[k] != changed[k]}, {'support_inputs_sha256'})
            selected = changed

        self.config.write_text(self.config.read_text().replace('CONFIG_NATIVE_AMD64_KERNEL=y', ''))
        legacy = self.details()
        for f in (helper, rules):
            f.write_text('third')
            self.assertNotEqual(inputs.manifest_inputs(legacy), self.fields())
            self.assertEqual(inputs.linux_object_inputs(legacy), inputs.linux_object_inputs(self.details()))
            legacy = self.details()

    def test_boot_reuse_needs_only_firmware_file_changes(self):
        self.selection['grub2'] = dict(source_path='boot/grub2', variant='pc')
        self.selection['fw'] = dict(source_path='firmware/linux-firmware')
        original = self.details()
        self.assertFalse(inputs.firmware_only_change(None, original))
        self.assertFalse(inputs.firmware_only_change(original, original))
        for name in ('package/firmware/demo/Makefile', 'scripts/whence-licenses.sh',
                     'include/package-license.mk'):
            self.write(name, 'new')
            changed = self.details()
            self.assertTrue(inputs.firmware_only_change(original, changed))
            original = changed
        self.write('package/firmware/demo/Makefile', 'newer')
        for key, value in (('host', {}), ('selection', {}), ('phase_version', 999)):
            different = self.details()
            different['support'][key] = value
            self.assertFalse(inputs.firmware_only_change(original, different))
        for name in ('include/package-pack.mk', 'package/boot/grub2/Makefile'):
            different = self.details()
            different['support']['files'][name] = 'other'
            self.assertFalse(inputs.firmware_only_change(original, different))
        different = self.details()
        different['schema'] = 2
        self.assertFalse(inputs.firmware_only_change(original, different))

    def test_effective_arguments_and_payload_graph(self):
        baseline = self.fields()
        with patch.object(sandbox, 'SANDBOX_VERSION', 999):
            self.assertNotEqual(self.fields()['linux_inputs_sha256'], baseline['linux_inputs_sha256'])
        with patch.object(kbuild, 'OVERRIDES', ('CC=other',)):
            self.assertNotEqual(self.fields()['linux_inputs_sha256'], baseline['linux_inputs_sha256'])
        with patch.object(packaging, 'graph', return_value={'linux-image': ['new-dep']}):
            changed = self.fields()
            self.assertEqual(changed['linux_inputs_sha256'], baseline['linux_inputs_sha256'])
            self.assertNotEqual(changed['kernel_inputs_sha256'], baseline['kernel_inputs_sha256'])
        self.config.write_text(self.config.read_text() + 'CONFIG_KERNEL_CFLAGS="-O3"\n')
        args = kbuild.amd64_args(self.config, kbuild.RELEASE, kbuild.LINUX)
        self.assertTrue(any(x.startswith('KCFLAGS=') and x.endswith('-O3') for x in args))
        self.assertEqual(args, self.details()['linux']['execution']['arguments'])
        self.assertNotEqual(self.fields()['linux_inputs_sha256'], baseline['linux_inputs_sha256'])

    def test_target_cpu_tables_follow_configured_arch(self):
        name = 'include/target.mk'
        target = self.write(name, (TREE / name).read_text())
        original = target.read_text()
        config = self.config.read_text()
        guard = '  ifneq ($(CPU_TYPE),)'
        self.assertIn(guard, original)
        # Exercise both forms on new architecture names without depending on
        # a particular CPU model remaining in the upstream tables.
        for condition, arch in (('ifeq ($(ARCH),example64)', 'example64'),
                                ('ifneq ($(findstring family,$(ARCH)),)', 'family32')):
            extra = (f'  {condition}\n    ifeq ($(CPU_TYPE),tiny)\n      CPU_CFLAGS += -Os\n'
                     '    else\n      CPU_CFLAGS += -O2\n    endif\n  endif\n')
            for selected in ('x86_64', arch):
                with self.subTest(condition=condition, arch=selected):
                    self.config.write_text(config + f'CONFIG_ARCH="{selected}"\n')
                    target.write_text(original)
                    before = self.fields()
                    target.write_text(original.replace(guard, extra + guard))
                    self.assertEqual(before == self.fields(), arch != selected)
                    after = self.fields()
                    target.write_text(target.read_text().replace('CPU_CFLAGS += -Os', 'CPU_CFLAGS += -O3'))
                    self.assertEqual(after == self.fields(), arch != selected)
        self.config.write_text(config + 'CONFIG_ARCH="x86_64"\n')
        target.write_text(original)
        before = self.fields()
        extra = '  ifeq ($(ARCH),newarch)\n    CPU_CFLAGS_tiny = -Os\n  endif\n'
        for rule in (extra.replace('newarch', 'x86_64'), extra.replace('$(ARCH)', '$(OTHER)'),
                     extra.replace('  endif', '  else\n    CPU_TYPE = other\n  endif'),
                     extra.replace('  endif', ''), extra.replace('CPU_CFLAGS_tiny', 'OTHER'),
                     '  CPU_CFLAGS += -g\n'):
            with self.subTest(rule=rule):
                target.write_text(original.replace(guard, rule + guard))
                self.assertNotEqual(before, self.fields())
        target.write_text(original)
        target.chmod(0o755)
        self.assertNotEqual(before, self.fields())
        self.config.write_text(config.replace('CONFIG_NATIVE_AMD64_KERNEL=y\n', '') + 'CONFIG_ARCH="x86_64"\n')
        self.assertEqual(self.details()['files'][name], inputs.kernel_inputs.file_record(target))

    def test_raw_target_history_needs_matching_source_and_inputs(self):
        self.write('target/linux/x86/64/target.mk', 'ARCH:=x86_64\nKERNEL_PATCHVER:=7.3\n')
        name = 'include/target.mk'
        target = self.write(name, 'ifeq ($(DUMP),1)\n'
                            '  ifeq ($(ARCH),example)\n    CPU_CFLAGS += -Os\n  endif\n'
                            '  ifneq ($(CPU_TYPE),)\n  endif\nendif\n')
        self.assertEqual(self.details()['linux']['files'][name], inputs.kernel_inputs.file_record(target))
        self.config.write_text(self.config.read_text() + 'CONFIG_ARCH="x86_64"\n')
        old = self.details()
        old['linux']['files'][name] = inputs.kernel_inputs.file_record(target)

        def current():
            return inputs.kernel_build_inputs(self.root, self.config, self.selection, self.tools, previous=old)

        self.assertEqual(current(), old)
        # A new batch can inherit a proven raw target.mk while switching
        # from APK identities to payloads. Its phase recheck must be stable.
        def projected(previous):
            return inputs.kernel_build_inputs(self.root, self.config, self.selection, self.tools,
                                              previous=previous, package_input=lambda *_: {'payload_sha256': 'new'})

        fresh = projected(old)
        self.assertEqual(fresh['linux']['files'][name], old['linux']['files'][name])
        self.assertEqual(fresh, projected(fresh))
        selected = self.config.read_text()
        self.config.write_text(selected.replace('CONFIG_ARCH="x86_64"', 'CONFIG_ARCH="example"'))
        self.assertNotEqual(current(), old)
        self.config.write_text(selected)
        original = target.read_text()
        changed = original.replace('-Os', '-Og')
        target.write_text(changed)
        self.assertEqual(current(), self.details())
        self.assertNotEqual(current(), old)
        target.write_text(original)
        for cmd in (['init', '-q'], ['add', name], ['-c', 'user.name=Test', '-c', 'user.email=test@invalid',
                                                    'commit', '-qm', 'initial']):
            subprocess.run(['git', *cmd], cwd=self.root, check=True)
        target.write_text(changed)
        self.assertEqual(current(), old)
        target.write_text(changed + 'LINUX_CONF_CMD = other\n')
        self.assertNotEqual(current(), old)
        target.write_text(changed)
        with patch.dict(self.tools, compiler='other'):
            self.assertNotEqual(current(), old)
            self.assertEqual(current(), self.details())

    def test_mapping_and_tool_overrides(self):
        mounts, flags = kbuild.map_arguments('/some/linux', '/some/linux/module', [
            '-C', '/some/linux', 'M=/some/linux/module', 'CC=host',
            'KBUILD_EXTRA_SYMBOLS=/some/linux/a.symvers /another/b.symvers'])
        self.assertIn('M=/work/module', flags)
        self.assertIn('KBUILD_EXTRA_SYMBOLS=/work/symbol-0.symvers /work/symbol-1.symvers', flags)
        self.assertIn('/some/linux/a.symvers:/work/symbol-0.symvers', mounts)
        self.assertIn('CC=gcc', flags)
        self.assertNotIn('CC=host', flags)

    def test_tool_domains_and_variants(self):
        original = self.fields()
        for tool in ('grub-mkimage', 'iucode_tool', 'gcc', 'share/bison/skeletons/yacc.c'):
            with patch.dict(self.tools['host'], {tool: 'updated'}):
                self.assertEqual(original['kernel_inputs_sha256'], self.fields()['kernel_inputs_sha256'])
                self.assertNotEqual(original['support_inputs_sha256'], self.fields()['support_inputs_sha256'])
        for tool in ('quilt', 'unknown'):
            with patch.dict(self.tools['host'], {tool: 'updated'}):
                for key in ('kernel_inputs_sha256', 'support_inputs_sha256'):
                    self.assertNotEqual(original[key], self.fields()[key])
        self.selection['demo']['variant'] = 'alternate'
        self.assertEqual(original['kernel_inputs_sha256'], self.fields()['kernel_inputs_sha256'])
        self.assertNotEqual(original['support_inputs_sha256'], self.fields()['support_inputs_sha256'])
        self.tools['packages']['gcc']['sha256'] = 'different'
        self.assertNotEqual(original['kernel_inputs_sha256'], self.fields()['kernel_inputs_sha256'])

    def test_history_attribution_requires_a_match(self):
        old = {'files': {'configs/kernel/amd64.config': {'sha256': 'old'}}}
        path = self.write('cache/inputs.json', json.dumps(old, indent=2))
        manifest = dict(schema_version=3, kernel_inputs_sha256=digest(old))
        self.assertEqual(planning.cached_inputs(path, manifest), old)
        self.assertIsNone(planning.cached_inputs(path, dict(manifest, kernel_inputs_sha256='other')))
        current = self.details()
        new = dict(inputs.manifest_inputs(current), schema_version=3)
        path.write_text(json.dumps(current))
        self.assertIsNone(planning.cached_inputs(path, manifest))
        self.assertEqual(planning.cached_inputs(path, new), current)
        self.write('configs/kernel/amd64.config', 'CONFIG_TEST=y')
        result = planning.compare(new, current, self.details())
        self.assertEqual(result['categories'], ['linux'])
        self.assertTrue(any('configs/kernel/amd64.config' in change['path'] for change in result['changes']))
        current['support']['host']['gcc'] = 'tampered'
        path.write_text(json.dumps(current))
        self.assertIsNone(planning.cached_inputs(path, new))
        path.write_text('{')
        self.assertIsNone(planning.cached_inputs(path, new))
        path.unlink()
        self.assertIsNone(planning.cached_inputs(path, new))
        self.assertEqual(planning.compare(new, None, self.details())['changes'], [])

    def test_interrupted_support_refresh_keeps_verified_history(self):
        old = self.details()
        manifest = dict(inputs.manifest_inputs(old), schema_version=3)
        self.selection['demo']['variant'] = 'alternate'
        current = self.details()
        path = self.write('cache/inputs.json', json.dumps(current))
        self.assertIsNone(inputs.cached_inputs(path, manifest))
        prior = self.write('.previous-0123456789abcdef/inputs.json', json.dumps(old))
        self.assertEqual(inputs.cached_inputs(path, manifest), old)
        self.assertEqual(planning.compare(manifest, old, current)['categories'], ['support'])
        self.assertIsNone(inputs.cached_inputs(path, dict(manifest, packaging_inputs_sha256='wrong')))
        prior.write_text(json.dumps(current))
        self.assertIsNone(inputs.cached_inputs(path, manifest))
        prior.unlink()
        prior.symlink_to(self.write('unowned/inputs.json', json.dumps(old)))
        self.assertIsNone(inputs.cached_inputs(path, manifest))

    def plan_fixture(self):
        work = self.root / 'work'
        kernel = work / 'kernel-amd64'
        # The Make invocation after planning must start with the original
        # driver selection, even when preflight already projected it away.
        raw = self.write('requested.config', self.config.read_text() + 'CONFIG_PACKAGE_kmod-iwlwifi=y\n')
        paths = argparse.Namespace(work=work, kernel_dir=kernel, kernel=kernel / 'kernel-manifest.json',
                                   keys=self.root / 'keys', apk=self.root / 'apk', config=raw, repo=self.root / 'repo')
        data = {'destination': self.root / 'store'}
        (self.root / 'package/boot/grub2').mkdir(parents=True)
        self.selection.update({n: {'source_path': 'boot/grub2'} for n in ('grub2', 'grub2-efi')})
        active = dict(self.fields(), schema_version=3, sequence=105, kernel_release='7.3.8-105-amd64',
                      asset_dir='assets/original', kbuild_tools=deepcopy(self.tools))
        self.write(paths.kernel, json.dumps(active))
        self.write(kernel / 'cache/inputs.json', json.dumps(self.details()))
        self.write('store/public/active/kernel-manifest.json', json.dumps(active))
        for name in ('scripts/config/conf', 'Config.in', 'work/tmp/.packageinfo', 'work/tmp/.config-package.in',
                     'work/tmp/.config-target.in', 'work/tmp/.config-feeds.in'):
            self.write(name, '')

        def phase(tree, config, metadata, output):
            output.write_bytes(config.read_bytes())
            return self.selection

        self.enterContext(patch.object(evidence, 'prerequisites', return_value=[]))
        self.enterContext(patch.object(evidence, 'verify_roots'))
        self.enterContext(patch.object(evidence, 'verify_overlay', return_value=self.tools))
        verify = self.enterContext(patch.object(planning, 'verify_assets'))
        self.enterContext(patch.object(planning, 'normalize', return_value=self.config))
        self.enterContext(patch.object(planning.profile, 'validate_config'))
        self.enterContext(patch.object(planning, 'normalize_phase', side_effect=phase))
        return data, paths, active, verify

    def test_shared_plan_preflight_and_recheck(self):
        """Change one input at a time and check all three decision points."""
        data, paths, active, verify = self.plan_fixture()
        raw = paths.config

        def check(action, sequence, categories):
            report = planning.explain(self.root, data, paths)
            self.assertEqual(report['decision'], action, report)
            self.assertEqual(report['planned_sequence'], sequence)
            self.assertEqual(report['direct_reuse'], action == 'reuse')
            self.assertEqual(report['inputs_reusable'], action != 'build')
            self.assertEqual(report['comparisons']['local']['categories'], categories)
            plan_config = planning.plan_kernel(self.root, data, paths, self.root, config_path=self.config)
            self.assertEqual(plan_config.read_text(), raw.read_text().replace(
                'CONFIG_OPENWRT_KERNEL_SEQUENCE=105\n', f'CONFIG_OPENWRT_KERNEL_SEQUENCE={sequence}\n'))
            plan = json.loads((self.root / 'kernel-plan.json').read_text())
            fields = self.fields()
            chosen = decision.reuse_action(active, sequence, 3, fields)
            self.assertEqual(chosen, action)
            decision.check_plan(plan, sequence, 3, fields, digest(self.tools), chosen)

        check('reuse', 105, [])
        for path, action, sequence, categories in (
                ('scripts/native-run.py', 'reuse', 105, []),
                ('scripts/native_build/image/disk.py', 'reuse', 105, []),
                ('package/firmware/demo/Makefile', 'support', 105, ['support']),
                ('package/boot/grub2/Makefile', 'support', 105, ['support']),
                ('scripts/native_build/kernel/packaging.py', 'build', 106, ['packaging']),
                ('configs/kernel/fragments/extra.config', 'build', 106, ['linux']),
                ('package/kernel/demo/src/external.c', 'build', 106, ['linux'])):
            with self.subTest(path=path):
                item = self.write(path, 'changed')
                try:
                    check(action, sequence, categories)
                finally:
                    item.unlink()
        verify.side_effect = RuntimeError('bad APK signature')
        report = planning.explain(self.root, data, paths)
        self.assertTrue(report['inputs_reusable'])
        self.assertFalse(report['assets_verified'] or report['direct_reuse'])
        self.assertEqual(report['decision'], 'blocked')
        paths.kernel.unlink()
        report = planning.explain(self.root, data, paths)
        self.assertTrue(report['inputs_reusable'])
        self.assertFalse(report['direct_reuse'])
        self.assertEqual(report['planned_sequence'], 105)
        with self.assertRaisesRegex(RuntimeError, 'Restore'):
            planning.plan_kernel(self.root, data, paths, self.root)

    def elfutils_fixture(self):
        # The commit gate has no native-host. Signed payload extraction is
        # covered by test-native-release.py against the same version change.
        self.payloads = {}

        def elfutils(version):
            packages = {}
            for name in ('elfutils-dev', 'libasm1', 'libdw1', 'libelf1'):
                sha = digest([name, version])
                packages[name] = dict(filename=f'{name}-{version}.apk', version=version, sha256=sha, identity='Q1' + sha)
                self.payloads[sha] = dict(payload_sha256=digest(name))
            return packages

        def resolve(name, entry):
            return self.payloads.get(entry['sha256'], entry)

        self.tools['packages'] = elfutils('0.197-r1')
        data, paths, active, _ = self.plan_fixture()
        self.tools['packages'] = elfutils('0.197-r2')
        self.enterContext(patch.object(tools, 'package_input', lambda paths, public, name, entry: resolve(name, entry)))

        def details(record, original=None):
            current = inputs.kernel_build_inputs(self.root, self.config, self.selection, record, package_input=resolve)
            return inputs.original_inputs(current, original or {}, record, resolve)

        return data, paths, active, details

    def test_elfutils_metadata_reuses_signed_generation_and_keeps_exact_plan(self):
        data, paths, active, details = self.elfutils_fixture()
        before = deepcopy(self.tools)
        first = details(active['kbuild_tools'])
        self.assertEqual(first, details(self.tools))
        self.assertEqual(first['linux']['tools']['packages'].keys(), self.tools['packages'].keys())
        self.assertTrue(all('payload_sha256' in p for p in first['linux']['tools']['packages'].values()))
        # The signed originals predate payload fingerprints. No cache rewrite
        # or old build directory is required to prove their inputs.
        (paths.kernel_dir / 'cache/inputs.json').unlink()
        report = planning.explain(self.root, data, paths)
        self.assertEqual((report['decision'], report['planned_sequence']), ('reuse', 105), report)
        self.assertEqual(report['comparisons']['local']['equivalent_tool_packages'], sorted(self.tools['packages']))
        planning.plan_kernel(self.root, data, paths, self.root, config_path=self.config)
        plan = json.loads((self.root / 'kernel-plan.json').read_text())
        fields = inputs.manifest_inputs(details(self.tools, active))
        self.assertEqual(fields['kernel_inputs_sha256'], active['kernel_inputs_sha256'])
        decision.check_plan(plan, 105, 3, fields, digest(self.tools), 'reuse')
        with self.assertRaisesRegex(RuntimeError, 'differ from plan'):
            decision.check_plan(plan, 105, 3, fields, digest(active['kbuild_tools']), 'reuse')
        self.assertEqual(self.tools, before)
        self.assertEqual(json.loads(paths.kernel.read_text()), active)

    def test_equivalent_local_and_published_tools_keep_their_own_allocations(self):
        data, paths, _, details = self.elfutils_fixture()
        local = dict(self.fields(), schema_version=3, sequence=106, kernel_release='7.3.8-106-amd64',
                     kbuild_tools=self.tools, asset_dir='assets/newer')
        paths.kernel.write_text(json.dumps(local))
        report = planning.explain(self.root, data, paths)
        self.assertEqual((report['decision'], report['planned_sequence']), ('reuse', 106))
        self.assertTrue(report['comparisons']['published']['inputs_match'])
        with patch.object(planning, 'reserved_sequences', return_value={106}):
            report = planning.explain(self.root, data, paths)
            self.assertEqual((report['decision'], report['planned_sequence']), ('blocked', 105))
        with patch.object(planning, 'reserved_sequences', return_value={105, 106}):
            report = planning.explain(self.root, data, paths)
            self.assertEqual((report['decision'], report['planned_sequence']), ('build', 107))
            fresh = inputs.manifest_inputs(details(self.tools))
            self.assertEqual(report['kernel_inputs_sha256'], fresh['kernel_inputs_sha256'])

    def test_tool_metadata_does_not_hide_other_inputs(self):
        data, paths, _, _ = self.elfutils_fixture()
        for key in ('compiler_inputs_sha256', 'compiler', 'target'):
            with self.subTest(key=key), patch.dict(self.tools, {key: 'changed'}):
                report = planning.explain(self.root, data, paths)
                self.assertEqual((report['decision'], report['planned_sequence']), ('build', 106))
                self.assertEqual([c['path'] for c in report['comparisons']['local']['changes']],
                                 [('linux', 'tools', key)])
        with patch.dict(self.tools['packages']):
            del self.tools['packages']['libdw1']
            self.assertEqual(planning.explain(self.root, data, paths)['decision'], 'build')
        self.write('package/firmware/demo/Makefile', 'changed')
        report = planning.explain(self.root, data, paths)
        self.assertEqual((report['decision'], report['planned_sequence']), ('support', 105))
        self.write('scripts/native_build/kernel/packaging.py', 'changed')
        report = planning.explain(self.root, data, paths)
        self.assertEqual((report['decision'], report['planned_sequence']), ('build', 106))
        self.assertEqual(report['comparisons']['local']['categories'], ['packaging', 'support'])

    def test_tool_payload_changes_allocate_even_at_the_same_version(self):
        data, paths, active, details = self.elfutils_fixture()
        first = details(active['kbuild_tools'])
        public = data['destination'] / 'public'
        # Subsequent payload-based batches do not need the original APK files.
        del self.payloads[active['kbuild_tools']['packages']['libdw1']['sha256']]
        self.assertEqual(planning.explain(self.root, data, paths)['decision'], 'build')
        projected = dict(active, **inputs.manifest_inputs(first))
        for path in (paths.kernel, public / 'active/kernel-manifest.json'):
            path.write_text(json.dumps(projected))
        self.assertEqual(planning.explain(self.root, data, paths)['decision'], 'reuse')
        for name in self.tools['packages']:
            with self.subTest(name=name):
                replacement = dict(self.tools['packages'][name], sha256=digest(['changed', name]), identity='Q1changed')
                self.payloads[replacement['sha256']] = dict(payload_sha256=digest(['different', name]))
                with patch.dict(self.tools['packages'], {name: replacement}):
                    result = planning.explain(self.root, data, paths)
                    self.assertEqual((result['decision'], result['planned_sequence']), ('build', 106))

    def test_legacy_selection_and_providers_are_one_batch(self):
        self.config.write_text(self.config.read_text().replace('CONFIG_NATIVE_AMD64_KERNEL=y\n', ''))
        self.selection['kmod-demo'] = dict(source_path='kernel/demo', variant='regular')
        before = self.details()
        self.assertEqual(before['schema'], 2)
        self.assertEqual(before, inputs.kernel_build_inputs(self.root, self.config, self.selection, self.tools,
                                                           package_input=Mock(side_effect=AssertionError)))
        self.assertNotIn('support_inputs_sha256', inputs.manifest_inputs(before))
        self.config.write_text(self.config.read_text() +
                               'CONFIG_TARGET_ROOTFS_PARTSIZE=8192\nCONFIG_TARGET_KERNEL_PARTSIZE=256\n'
                               'CONFIG_GRUB_TIMEOUT="0"\nCONFIG_GRUB_BAUDRATE=57600\n')
        self.assertEqual(before, self.details())
        self.selection['kmod-demo']['variant'] = 'alternate'
        self.assertNotEqual(inputs.linux_object_inputs(before), inputs.linux_object_inputs(self.details()))
        self.selection['kmod-demo']['variant'] = 'regular'
        self.assertEqual(before, self.details())
        self.config.write_text(self.config.read_text() + 'CONFIG_PACKAGE_MAC80211_DEBUGFS=y\n')
        self.assertNotEqual(inputs.linux_object_inputs(before), inputs.linux_object_inputs(self.details()))

    def test_signed_payload_includes_permissions_and_symlinks(self):
        upper = self.root / 'upper'
        binary = self.write('upper/usr/bin/cc', 'tool')
        link = upper / 'usr/bin/gcc'
        link.symlink_to('cc')

        def extract(cmd, **kwargs):
            dest = cmd[cmd.index('--destination') + 1]
            self.write(dest / 'usr/bin/cc', 'tool')
            (dest / 'usr/bin/gcc').symlink_to('cc')

        def check(name):
            evidence.verify_payload('apk', self.root, ['gcc.apk'], upper, self.root / name)

        with patch.object(evidence, 'verify_signed_apk_files') as verify, \
                patch.object(evidence.subprocess, 'run', side_effect=extract):
            check('ok')
            verify.assert_called_once_with('apk', self.root, ['gcc.apk'])
            binary.chmod(binary.stat().st_mode ^ 0o100)
            with self.assertRaisesRegex(RuntimeError, 'usr/bin/cc'):
                check('mode')
            binary.chmod(binary.stat().st_mode ^ 0o100)
            link.unlink()
            link.symlink_to('other')
            with self.assertRaisesRegex(RuntimeError, 'usr/bin/gcc'):
                check('link')

    def test_overlay_whiteouts_must_match_upgraded_files(self):
        db = self.write('lower/installed', 'P:libelf1\nF:usr/lib\nR:old.so\nR:kept.so\n\n'
                                          'P:other\nF:usr/bin\nR:other\n')
        files = evidence.replaced_files(db, {'libelf1'})
        self.assertEqual(files, {'usr/lib/old.so', 'usr/lib/kept.so'})
        upper = self.root / 'upper'
        old = self.write('upper/usr/lib/old.so', '')
        kept = self.write('upper/usr/lib/kept.so', 'new')
        lstat = Path.lstat
        devices = {old: 0}

        def overlay_stat(path):
            if path in devices:
                return Mock(st_mode=stat.S_IFCHR, st_rdev=devices[path])
            return lstat(path)

        def extract(cmd, **kwargs):
            self.write(cmd[cmd.index('--destination') + 1] / 'usr/lib/kept.so', 'new')

        def check(name):
            evidence.verify_payload('apk', self.root, ['libelf.apk'], upper, self.root / name, lower_files=files)

        with patch.object(Path, 'lstat', overlay_stat), patch.object(evidence, 'verify_signed_apk_files'), \
                patch.object(evidence.subprocess, 'run', side_effect=extract):
            check('ok')
            devices[kept] = 0
            with self.assertRaisesRegex(RuntimeError, 'kept.so'):
                check('hidden')
            del devices[kept]
            extra = self.write('upper/usr/bin/other', '')
            devices[extra] = 0
            with self.assertRaisesRegex(RuntimeError, 'usr/bin/other'):
                check('unrelated')
            extra.unlink()
            devices[old] = os.makedev(1, 3)
            with self.assertRaisesRegex(ValueError, 'old.so'):
                check('device')
            old.unlink()
            with self.assertRaisesRegex(RuntimeError, 'old.so'):
                check('missing')

    def test_overlay_recipe_options_are_configuration_specific(self):
        recipe = 'package/feeds/packages/rsync'
        self.write(recipe + '/Makefile', 'ARGS += --$(if $(CONFIG_RSYNC_acl),en,dis)able-acl\n')
        saved = self.write('kernel-tools.config', 'CONFIG_PACKAGE_rsync=y\nCONFIG_RSYNC_acl=y\n')
        self.config.write_text('CONFIG_TARGET_ROOTFS_PARTSIZE=8192\nCONFIG_RSYNC_acl=y\n')
        ledger = {'rsync': dict(source=recipe, track='userspace'), 'zlib-dev': dict(source='m2', track='m2')}
        args = (self.root, self.config, saved, ['rsync'], ledger.keys(), ledger, self.root / '.packageinfo')
        with patch.object(evidence, 'lookup_packageinfo_sources', return_value={'rsync': recipe}):
            evidence.verify_tool_config(*args)
            self.config.write_text('CONFIG_PACKAGE_rsync=y\n')
            with self.assertRaisesRegex(RuntimeError, 'rsync/CONFIG_RSYNC_acl'):
                evidence.verify_tool_config(*args)
        with patch.object(evidence, 'lookup_packageinfo_sources', return_value={'rsync': 'package/other'}):
            with self.assertRaisesRegex(RuntimeError, 'source changed'):
                evidence.verify_tool_config(*args)


class PackageSequence(Scratch):
    def dependencies(self, *, native=True, kernel=False, explicit=False):
        self.write('Makefile', """\
include $(TOPDIR)/rules.mk
PKG_NAME:=sample
PKG_BUILD_DIR:=$(CURDIR)/objects
LINUX_DIR:=$(CURDIR)/linux
PKG_CONFIG_DEPENDS:=CONFIG_KEEP_THIS $(EXTRA)
include $(INCLUDE_DIR)/package.mk
print:
\t@echo "$(strip $(PKG_CONFIG_DEPENDS))"
""")
        return set(subprocess.check_output([
            'make', '-sr', '-C', self.root, f'TOPDIR={TREE}', 'DOTCONFIG=/dev/null', 'DUMP=1',
            f'NATIVE_BUILD={int(native)}', f'NATIVE_KERNEL_PHASE={int(kernel)}',
            'EXTRA=' + ('CONFIG_OPENWRT_KERNEL_SEQUENCE' if explicit else ''), 'print',
        ], text=True).split())

    def test_userspace_needs_an_explicit_sequence_dependency(self):
        base = {'CONFIG_KEEP_THIS', 'CONFIG_OPENWRT_KERNEL_UPGRADE'}
        self.assertEqual(self.dependencies(), base)
        self.assertEqual(self.dependencies(explicit=True), base | {'CONFIG_OPENWRT_KERNEL_SEQUENCE'})

    def test_kernel_and_legacy_builds_track_sequence(self):
        for options in ({'kernel': True}, {'native': False}):
            with self.subTest(options=options):
                self.assertIn('CONFIG_OPENWRT_KERNEL_SEQUENCE', self.dependencies(**options))


class Sequence(unittest.TestCase):
    def setUp(self):
        self.fields = dict(kernel_inputs_version=1, kernel_inputs_sha256='a', support_inputs_sha256='s')
        self.local = dict(self.fields, sequence=105, schema_version=3)

    def test_format_transition_and_floor(self):
        old = dict(self.local)
        del old['kernel_inputs_version']
        for floor, expected in ((92, 107), (200, 200)):
            self.assertEqual(decision.choose_sequence(floor, 3, self.fields, old, {105: old}, old, {106})[0],
                             expected)
        with self.assertRaises(ValueError):
            decision.reuse_action(old, 105, 3, self.fields)
        with self.assertRaises(ValueError):
            decision.choose_sequence(1, 3, self.fields, {}, {}, {}, {999999})

    def test_retry_and_rollback(self):
        active = dict(self.local, kernel_inputs_sha256='older', sequence=100)
        history = {100: active, 104: dict(active, sequence=104)}
        self.assertEqual(decision.choose_sequence(92, 3, self.fields, active, history, self.local, {108})[0], 105)
        self.assertEqual(decision.choose_sequence(92, 3, self.fields, active, history, self.local, {105})[0], 106)
        self.assertEqual(decision.choose_sequence(92, 3, self.fields, active, history, {}, set())[0], 105)
        history[110] = dict(active, sequence=110)
        self.assertEqual(decision.choose_sequence(92, 3, self.fields, active, history, self.local, set())[0], 105)
        self.assertEqual(decision.choose_sequence(92, 3, self.fields, self.local, {105: self.local},
                                                  self.local, {105})[0], 106)
        with self.assertRaisesRegex(ValueError, 'conflict'):
            decision.choose_sequence(92, 3, self.fields, active, history,
                                     dict(active, packages={'different': {}}), set())

    def test_recheck_and_support_only(self):
        self.assertEqual(decision.reuse_action(self.local, 105, 3, self.fields), 'reuse')
        fields = dict(self.fields, support_inputs_sha256='new')
        self.assertEqual(decision.reuse_action(self.local, 105, 3, fields), 'support')
        plan = dict(sequence=105, schema_version=3, inputs=fields, tools_sha256='expected', action='support')
        for args in ((106, 3, fields, 'expected', 'support'), (105, 3, self.fields, 'expected', 'support'),
                     (105, 3, fields, 'changed', 'support'), (105, 3, fields, 'expected', 'build')):
            with self.assertRaises(RuntimeError):
                decision.check_plan(plan, *args)
        decision.check_plan(plan, 105, 3, fields, 'expected', 'support')


class Transactions(Scratch):
    def test_support_refresh_preserves_original_linux_tool_provenance(self):
        phase = self.root / 'phase'
        for name in assets.REQUIRED_GRUB_IMAGE_FILES:
            self.write(phase / 'staging_dir/target-x86_64/image/grub2' / name, name)
        for name in ('bzImage', 'linux.config', 'packages.adb'):
            self.write('original/' + name, name)
        prior = dict(assets.AMD64_PATHS, kernel_release='7.4.0-1-amd64', packages={},
                     kbuild_tools=dict(packages={'tool': 'original'}, host={'grub-mkimage': 'old'}))
        prior['asset_dir'] = 'assets/' + assets.asset_id(prior)
        prior['packages_dir'] = str(self.root / 'original')
        current = dict(packages={'tool': 'repacked'}, host={'grub-mkimage': 'new'})
        with patch.object(assets, 'commit_assets') as commit:
            assets.install_amd64(self.root, self.root / 'kernel-manifest.json', phase, None,
                                 argparse.Namespace(host=self.root), None, {}, {}, current, prior, None, None)
        recorded = commit.call_args.args[2]['kbuild_tools']
        self.assertEqual(recorded['packages'], prior['kbuild_tools']['packages'])
        self.assertEqual(recorded['host'], current['host'])
        self.assertEqual(current['packages'], {'tool': 'repacked'})

    def test_boot_reuse_checks_both_signed_packages_and_images(self):
        media = self.write('assets/grub/boot.img', 'boot')
        manifest = dict(grub_image_dir=str(media.parent), grub_image_sha256={'boot.img': sha256_file(media)},
                        packages_dir=str(self.root / 'assets'), support_packages={})
        for name in ('grub2', 'grub2-efi'):
            apk = self.write('assets/support/' + name + '.apk', name)
            manifest['support_packages'][name] = dict(filename=apk.name, source_path='boot/grub2',
                                                       sha256=sha256_file(apk))

        def stage(directory):
            dest = self.root / directory
            (dest / 'image').mkdir(parents=True)
            (dest / 'packages').mkdir()
            cache.stage_verified_grub(manifest, dest / 'image', dest / 'packages')
            return dest

        dest = stage('good')
        self.assertEqual((dest / 'image/grub2/boot.img').read_bytes(), media.read_bytes())
        for name in manifest['support_packages']:
            self.assertEqual((dest / 'packages' / (name + '.apk')).read_text(), name)
            apk = self.root / 'assets/support' / (name + '.apk')
            apk.write_text('different')
            with self.assertRaisesRegex(RuntimeError, 'GRUB package changed'):
                stage(name)
            apk.write_text(name)
        media.write_text('different')
        with self.assertRaisesRegex(ValueError, 'GRUB media changed'):
            stage('changed-media')

    def test_support_objects_require_completed_matching_manifest(self):
        phase = self.root / 'cache'
        prior = dict(support='same', manifest='committed')
        linux = self.write('linux/vmlinux', 'keep')
        for receipt, key, manifest in (
                ({'support': 'same'}, 'same', 'committed'),
                (prior, 'same', 'other'),
                (prior, 'changed', 'committed'),
                ({'support': 'same'}, 'same', None)):
            obj = self.write('cache/boot/partial.o', '')
            cache.rotate_support(phase, receipt, key, manifest)
            self.assertFalse(obj.exists())
        self.assertEqual(len(list(self.root.glob('.previous-*/boot/partial.o'))), 4)
        obj = self.write('cache/boot/complete.o', 'valid')
        cache.rotate_support(phase, prior, 'same', 'committed')
        self.assertEqual(obj.read_text(), 'valid')
        self.assertEqual(linux.read_text(), 'keep')

    def test_grub_requires_each_linked_module(self):
        build = self.root / 'boot'
        core = build / 'grub-test/grub-core'
        with self.assertRaises(RuntimeError):
            support.check_grub_modules(build)
        self.write(core / 'first.module', 'source')
        self.write(core / 'first.mod', 'result')
        self.write(core / 'other.module', 'source')
        for state in ('missing', 'empty'):
            if state == 'empty':
                self.write(core / 'other.mod', '')
            with self.assertRaisesRegex(RuntimeError, 'missing=.*other'):
                support.check_grub_modules(build)
        self.write(core / 'other.mod', 'result')
        support.check_grub_modules(build)
        self.write(core / 'obsolete.mod', 'stale')
        with self.assertRaisesRegex(RuntimeError, 'extra=.*obsolete'):
            support.check_grub_modules(build)

    def test_direct_build_respects_history_and_other_layouts(self):
        work = self.root / 'work'
        current = work / 'kernel-amd64/kernel-manifest.json'
        public = self.root / 'public'
        old = dict(schema_version=2, sequence=99, kernel_inputs_sha256='legacy')
        self.write('public/releases/earlier/kernel-manifest.json', json.dumps(old))
        self.write('work/kernel/kernel-manifest.json', json.dumps(dict(old, sequence=100)))
        self.write('work/m12/7.3.8-101-amd64/kernel-manifest.json', json.dumps({'sequence': 101}))
        self.write(str(current) + '.candidate', json.dumps({'sequence': 102}))
        for sequence in range(99, 103):
            with self.subTest(sequence=sequence), self.assertRaises(history.GenerationConflict):
                history.check_allocation(public, work, current, sequence, {})
        history.check_allocation(public, work, current, 99, old)
        history.check_allocation(public, work, current, 102, {}, committing=True)
        history.check_allocation(public, work, current, 103, {})
        self.write('public/releases/later/kernel-manifest.json', json.dumps(dict(old, packages={'changed': {}})))
        with self.assertRaisesRegex(history.GenerationConflict, 'Conflicting'):
            history.published_history(public, {})

    def test_series_scope_covers_published_development_and_failed_groups(self):
        work = self.root / 'work'
        current = work / 'kernel-amd64/kernel-manifest.json'
        public = self.root / 'public'
        for minor in (3, 4):
            record = dict(schema_version=3, sequence=1, kernel_release=f'7.{minor}.0-1-amd64')
            self.write(f'public/releases/7.{minor}/kernel-manifest.json', json.dumps(record))
        dev = dict(record, sequence=2, kernel_release='7.4.0-2-amd64')
        self.write('work/m12/7.4.0-2-amd64/kernel-manifest.json', json.dumps(dev))
        self.write(str(current) + '.candidate', json.dumps(dict(record, sequence=3, kernel_release='7.4.0-3-amd64')))
        for sequence in (1, 2, 3):
            with self.assertRaises(history.GenerationConflict):
                history.check_allocation(public, work, current, sequence, {}, series=(7, 4))
            history.check_allocation(public, work, current, sequence, {}, series=(7, 5))
        history.check_allocation(public, work, current, 1, record, series=(7, 4))
        with self.assertRaises(history.GenerationConflict):
            history.check_allocation(public, work, current, 1, record, series=(7, 3))

    def test_release_requires_formal_record_without_changing_old_digests(self):
        for schema in (2, 3):
            old = dict(schema_version=schema, kernel_inputs_sha256='a' * 64, sequence=99,
                       support_inputs_sha256='s', support_packages={'grub2': {}}, kbuild_tools={'cc': 'gcc'})
            with self.assertRaises(ValueError):
                verification.validate_release_record(old)
            old['asset_dir'] = 'assets/' + verification.asset_id(old)
            verification.validate_release_record(old)
            self.assertNotIn('kernel_inputs_version', old)
            with self.assertRaises(ValueError):
                verification.validate_release_record(dict(old, sequence=100))
        with self.assertRaisesRegex(ValueError, 'formal kernel'):
            verification.validate_release_record(dict(schema_version=3, sequence=100))

    def test_sync_failure_restores_old_originals_and_retry_is_safe(self):
        path = self.write('kernel-manifest.json', '{"sequence": 10}')
        original = path.read_bytes()
        target = self.root / 'repo'
        candidate = dict(sequence=11)

        def verify(repo, current, pub, apk, *, recovering=False):
            self.assertEqual(recovering, current == path)
            return json.loads(current.read_text())

        with patch.object(assets, 'verify_assets', side_effect=verify), \
                patch.object(assets, 'sync_track1_to_unified_repo', side_effect=[OSError('sync'), None]) as sync:
            with self.assertRaisesRegex(OSError, 'sync'):
                assets.commit_assets(self.root, path, candidate, None, None, None, target, None)
            self.assertEqual([call.args[1]['sequence'] for call in sync.call_args_list], [11, 10])
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse((self.root / 'kernel-manifest.json.pending').exists())
            self.assertEqual(history.reserved_sequences(self.root, path), {11})

    def test_same_batch_requires_exactly_one_owned_preparation_stamp(self):
        phase = self.root / 'cache'
        linux = self.root / 'linux'
        record = {'schema': 2, 'kernel_inputs_version': 1, 'files': {'include/kernel.mk': 'hash'}}
        key = f'{digest(record)}-102'
        prior = dict(batch=f'KBUILD_INPUT_KEY={key}')
        self.write(phase / 'inputs.json', json.dumps(record))
        stamp = self.write(linux / 'linux-7.3.8' / (f'.prepared_{key}_' + 'a' * 32), '')
        self.assertEqual(cache.reusable_tree(phase, linux, prior, '102', record), (stamp.parent, prior['batch']))
        self.assertIsNone(cache.reusable_tree(phase, linux, prior, '101', record))
        for wrong in (dict(prior, batch='wrong'), dict(prior, linux_batch='wrong')):
            self.assertIsNone(cache.reusable_tree(phase, linux, wrong, '102', record))
        extra = self.write(stamp.parent / (f'.prepared_{key}_' + 'b' * 32), '')
        self.assertIsNone(cache.reusable_tree(phase, linux, prior, '102', record))
        extra.unlink()
        stamp.unlink()
        self.assertIsNone(cache.reusable_tree(phase, linux, prior, '102', record))
        stamp.symlink_to(phase / 'inputs.json')
        self.assertIsNone(cache.reusable_tree(phase, linux, prior, '102', record))

    def test_failure_before_activation(self):
        manifest = self.write('manifest', 'original')
        with patch.object(assets, 'verify_assets', return_value={}), \
                patch.object(assets, 'sync_track1_to_unified_repo') as sync:
            def changed():
                raise RuntimeError('inputs changed')
            with self.assertRaisesRegex(RuntimeError, 'inputs changed'):
                assets.commit_assets(self.root, manifest, {}, None, None, None, self.root, changed)
            sync.assert_not_called()
            self.assertEqual(manifest.read_text(), 'original')
            self.assertFalse((self.root / 'manifest.pending').exists())

    def test_kernel_object_device_renumbering_requires_filesystem_and_inode(self):
        linux = self.root / 'amd64-phase'
        phase = self.root / 'cache'
        for path in (linux, phase):
            path.mkdir()
        owner = dict(work=str(self.root), linux=str(linux), cache=str(phase))
        prior = owner.copy()
        with patch.object(cache.os, 'statvfs', return_value=Mock(f_fsid=123)):
            cache.record_objects(prior, linux, phase)
            for path in (linux, phase):
                prior['inodes'][str(path)][0] += 1
            cache.check_ownership(prior, owner)
            with self.assertRaisesRegex(RuntimeError, 'Replaced'):
                cache.check_ownership(dict(prior, fsids={}), owner)
            prior['inodes'][str(linux)][1] += 1
            with self.assertRaisesRegex(RuntimeError, 'Replaced'):
                cache.check_ownership(prior, owner)
            cache.record_objects(prior, linux, phase)
        with patch.object(cache.os, 'statvfs', return_value=Mock(f_fsid=456)):
            with self.assertRaisesRegex(RuntimeError, 'Replaced'):
                cache.check_ownership(prior, owner)

    def test_kernel_objects_without_filesystem_id_require_original_device(self):
        linux = self.root / 'kernel-phase'
        linux.mkdir()
        owner = dict(work=str(self.root), linux=str(linux), cache=str(self.root / 'absent'))
        prior = owner.copy()
        with patch.object(cache.os, 'statvfs', return_value=Mock(f_fsid=0)):
            cache.record_objects(prior, linux, self.root / 'absent')
        self.assertEqual(prior['fsids'], {})
        cache.check_ownership(prior, owner)
        prior['inodes'][str(linux)][0] += 1
        with self.assertRaisesRegex(RuntimeError, 'Replaced'):
            cache.check_ownership(prior, owner)

    def test_replacement_and_corrupted_same_batch(self):
        phase = self.root / 'cache'
        linux = self.root / 'kernel-phase'
        linux.mkdir()
        inputs = {'files': {}}
        record = dict(work=str(self.root), cache=str(phase), linux=str(linux),
                      batch=f'KBUILD_INPUT_KEY={digest(inputs)}-99')
        old = dict(record, inodes={str(linux): [0, 0]})
        with self.assertRaisesRegex(RuntimeError, 'Replaced'):
            cache.check_ownership(old, record)
        self.write('cache/inputs.json', 'not json')
        cache.rotate_batch(self.root, phase, linux, record.copy(), record, inputs)
        self.assertFalse(linux.exists())
        self.assertFalse(phase.exists())


if __name__ == '__main__':
    unittest.main()
