#!/usr/bin/env python3
"""Exercise propagated constraints through the metadata generator and Kconfig."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


TREE = Path(__file__).resolve().parents[2]
GENERATOR = TREE / 'scripts/package-metadata.pl'
CONF = TREE / 'scripts/config/conf'


class PackageMetadataKconfigTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='package-metadata-kconfig-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'package').mkdir()

    def generate(self, packages):
        metadata = []
        for name, depends, extra in packages:
            metadata.append(
                f'Source-Makefile: package/{name}/Makefile\n'
                f'Package: {name}\nCategory: Test\nTitle: {name}\n'
                f'Depends: {depends}\n{extra}\n'
                'Description: Fixture package\n@@\n')
        source = self.root / 'metadata'
        source.write_text('\n'.join(metadata))
        result = subprocess.run(
            ['perl', str(GENERATOR), 'config', str(source)],
            cwd=self.root, text=True, capture_output=True, check=True)
        return result.stdout

    def configure(self, generated, symbols, settings):
        if not CONF.exists():
            self.skipTest('build scripts/config/conf first')
        (self.root / 'Config.in').write_text(
            'config MODULES\n\tbool\n\tmodules\n\tdefault y\n'
            + symbols + '\n' + generated)
        (self.root / 'input').write_text(''.join(
            f'CONFIG_{key}={value}\n' for key, value in settings.items()))
        environment = os.environ.copy()
        environment['KCONFIG_CONFIG'] = str(self.root / 'output')
        result = subprocess.run(
            [str(CONF), '--fatalrecursive', '--defconfig=input', '-w',
             str(self.root / 'output'), 'Config.in'],
            cwd=self.root, env=environment, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        values = {}
        for line in (self.root / 'output').read_text().splitlines():
            if line.startswith('CONFIG_'):
                key, value = line[7:].split('=', 1)
                values[key] = value
            elif line.startswith('# CONFIG_') and line.endswith(' is not set'):
                values[line[9:-11]] = 'n'
        return values

    def test_nested_guards_do_not_create_package_option_cycles(self):
        # The first feature models dnsmasq/fwknop; the nested condition models
        # gensio's IPv6/SCTP option. All feature options depend on the consumer.
        generated = self.generate([
            ('consumer', '+FEATURE:bridge +(IPV6&&SCTP):sctp',
             'Config:\nconfig FEATURE\n\tbool "Feature"\n'
             '\tdepends on PACKAGE_consumer\n'
             'config SCTP\n\tbool "SCTP"\n'
             '\tdepends on PACKAGE_consumer && IPV6\n@@'),
            ('bridge', '+!LINUX_6_12:legacy +LINUX_6_12:modern', ''),
            ('legacy', '@!LINUX_6_12', ''),
            ('modern', '@LINUX_6_12', ''),
            ('sctp', '@IPV6 +LINUX_6_12:modern', ''),
        ])
        symbols = ('config LINUX_6_12\n\tbool "Old kernel"\n'
                   'config IPV6\n\tbool "IPv6"\n')
        for old, ipv6, feature, sctp in itertools.product('ny', repeat=4):
            with self.subTest(old=old, ipv6=ipv6, feature=feature, sctp=sctp):
                values = self.configure(generated, symbols, {
                    'PACKAGE_consumer': 'y', 'LINUX_6_12': old,
                    'IPV6': ipv6, 'FEATURE': feature, 'SCTP': sctp,
                })
                self.assertEqual(values['PACKAGE_consumer'], 'y')
                self.assertEqual(values.get('PACKAGE_bridge', 'n'), feature)
                self.assertEqual(values.get('PACKAGE_sctp', 'n'),
                                 'y' if ipv6 == sctp == 'y' else 'n')
                self.assertEqual(values.get('PACKAGE_legacy', 'n'),
                                 'y' if feature == 'y' and old == 'n' else 'n')
                self.assertEqual(values.get('PACKAGE_modern', 'n'),
                                 'y' if old == 'y' and (feature == 'y' or ipv6 == sctp == 'y') else 'n')

    def test_required_constraints_and_disjunctions_are_retained(self):
        for condition in ['FEATURE', '(IPV6||FEATURE)',
                          '(IPV6&&FEATURE)||OTHER', '!(IPV6&&FEATURE)',
                          'IPV6_EXTRA']:
            generated = self.generate([
                ('consumer', f'+{condition}:library', ''),
                ('library', '@IPV6', ''),
            ])
            symbols = ''.join(f'config {name}\n\tbool "{name}"\n'
                              for name in ['IPV6', 'FEATURE', 'OTHER', 'IPV6_EXTRA'])
            with self.subTest(condition=condition):
                self.assertIn(f'depends on !({condition}) || IPV6', generated)
                values = self.configure(generated, symbols, {
                    'PACKAGE_consumer': 'y', 'IPV6': 'n', 'FEATURE': 'y',
                    'OTHER': 'y', 'IPV6_EXTRA': 'y',
                })
                self.assertEqual(values.get('PACKAGE_consumer', 'n'), 'n')

    def test_native_features_propagate_only_unsatisfied_constraints(self):
        for gate in ('NATIVE_AMD64_KERNEL', 'TARGET_x86_64', 'LIBGLVND_GLX'):
            generated = self.generate([
                ('consumer', '+FEATURE:bridge',
                 'Config:\nconfig FEATURE\n\tbool "Feature"\n'
                 '\tdepends on PACKAGE_consumer\n@@'),
                ('bridge', f'+({gate}&&OPTION):library', ''),
                ('library', f'@{gate}', ''),
            ])
            symbols = f'config {gate}\n\tbool "Gate"\nconfig OPTION\n\tbool "Option"\n'
            for enabled in 'ny':
                with self.subTest(gate=gate, enabled=enabled):
                    values = self.configure(generated, symbols, {
                        'PACKAGE_consumer': 'y', 'FEATURE': 'y', 'OPTION': 'y', gate: enabled,
                    })
                    self.assertEqual(values['PACKAGE_bridge'], 'y')
                    self.assertEqual(values.get('PACKAGE_library', 'n'), enabled)

    def test_unconditional_path_preserves_gate_and_absorbs_conditional_path(self):
        # The unconditional branch is discovered after the optional one.
        generated = self.generate([
            ('consumer', '+FEATURE:optional +required',
             'Config:\nconfig FEATURE\n\tbool "Feature"\n'
             '\tdepends on PACKAGE_consumer\n@@'),
            ('optional', '@GATE', ''),
            ('required', '@GATE', ''),
        ])
        self.assertNotIn('depends on !(FEATURE) || GATE', generated)
        for gate in 'nmy':
            with self.subTest(gate=gate):
                values = self.configure(generated, 'config GATE\n\ttristate "Gate"\n', {
                    'PACKAGE_consumer': 'y', 'FEATURE': 'y', 'GATE': gate,
                })
                for name in ('consumer', 'required', 'optional'):
                    self.assertEqual(values.get('PACKAGE_' + name, 'n'), gate)

    def test_optional_runtime_observes_its_own_selection(self):
        generated = self.generate([
            ('consumer', '+headers +base', ''),
            ('headers', '+PACKAGE_gl:gl +PACKAGE_gl:gl-headers', ''),
            ('gl', '@GATE base', ''),
            ('gl-headers', '', ''),
            ('base', '', ''),
        ])
        for gate, gl in itertools.product('ny', 'nmy'):
            with self.subTest(gate=gate, gl=gl):
                values = self.configure(generated, 'config GATE\n\tbool "Gate"\n', {
                    'GATE': gate, 'PACKAGE_consumer': 'y', 'PACKAGE_gl': gl,
                })
                self.assertEqual(values['PACKAGE_consumer'], 'y')
                expected = gl if gate == 'y' else 'n'
                self.assertEqual(values.get('PACKAGE_gl', 'n'), expected)
                self.assertEqual(values.get('PACKAGE_gl-headers', 'n'), expected)

    def test_virtual_provider_tristate_fallback_and_constraints(self):
        generated = self.generate([
            ('consumer', '+virtual', ''),
            ('fallback', '+IPV6:library',
             'Provides: virtual\nDefault-Variant: 1\nConflicts: alternative'),
            ('alternative', '', 'Provides: virtual'),
            ('library', '@IPV6', ''),
        ])
        symbols = 'config IPV6\n\tbool "IPv6"\n'
        for consumer, alternative, ipv6 in itertools.product('nmy', 'nmy', 'ny'):
            with self.subTest(consumer=consumer, alternative=alternative, ipv6=ipv6):
                values = self.configure(generated, symbols, {
                    'PACKAGE_consumer': consumer,
                    'PACKAGE_alternative': alternative, 'IPV6': ipv6,
                })
                self.assertEqual(values.get('PACKAGE_consumer', 'n'), consumer)
                expected = consumer if 'nmy'.index(alternative) < 'nmy'.index(consumer) else 'n'
                self.assertEqual(values.get('PACKAGE_fallback', 'n'), expected)
                self.assertEqual(values.get('PACKAGE_library', 'n'),
                                 expected if ipv6 == 'y' else 'n')

    def test_tristate_guards_retain_module_limits(self):
        generated = self.generate([
            ('consumer', '+FEATURE:bridge', ''),
            ('bridge', '+GATE:library', ''),
            ('library', '@GATE', ''),
        ])
        symbols = ('config FEATURE\n\tbool "Feature"\n'
                   'config GATE\n\ttristate "Gate"\n')
        for feature, gate in itertools.product('ny', 'nmy'):
            with self.subTest(feature=feature, gate=gate):
                values = self.configure(generated, symbols, {
                    'PACKAGE_consumer': 'y', 'FEATURE': feature, 'GATE': gate,
                })
                expected = 'm' if feature == 'y' and gate == 'm' else 'y'
                self.assertEqual(values['PACKAGE_consumer'], expected)


    def test_make_dependencies_accept_abi_names_without_shadowing_providers(self):
        packageinfo = self.root / 'metadata'
        packageinfo.write_text(
            'Source-Makefile: package/runtime/Makefile\n'
            'Package: libexample\nABI-Version: 3\n'
            'Package: libdemo2\nABI-Version: 7\n'
            'Source-Makefile: package/shadow/Makefile\n'
            'Package: libexplicit\nABI-Version: 1\n'
            'Package: libvirtual\nABI-Version: 2\n'
            'Source-Makefile: package/direct/Makefile\n'
            'Package: libexplicit1\n'
            'Source-Makefile: package/provider/Makefile\n'
            'Package: alternative\nProvides: libvirtual2\n'
            'Source-Makefile: package/app/Makefile\n'
            'Package: client\nDepends: +libexample3 +libdemo2-7 +libexplicit1 +libvirtual2 +missing\n'
        )
        config = self.root / '.config'
        config.write_text('CONFIG_PACKAGE_client=y\n')
        for options in ([], ['--selective', '--config', str(config)]):
            with self.subTest(options=options):
                result = subprocess.run(
                    ['perl', str(GENERATOR), *options, 'mk', str(packageinfo)],
                    cwd=self.root, text=True, capture_output=True, check=True,
                )
                deps = next(line for line in result.stdout.splitlines()
                            if line.startswith('$(curdir)/app/compile += '))
                self.assertEqual(set(deps.split(' += ')[1].split()), {
                    '$(curdir)/runtime/compile', '$(curdir)/direct/compile',
                    '$(curdir)/provider/compile',
                })
                self.assertEqual(result.stderr.count('which does not exist'), 1)
                self.assertIn("'missing'", result.stderr)

    def test_selective_uses_manifest_coverage_and_recipe_receipts(self):
        source = self.root / 'metadata'
        source.write_text(
            'Source-Makefile: package/relocated/origin/Makefile\n'
            'Package: runtime\nPackage: sdk\n'
            'Source-Makefile: package/dual/Makefile\n'
            'Package: library\nPackage: program\nSource-Native-Build-Receipt: 1\n'
            'Source-Makefile: package/interfaces/Makefile\n'
            'Package: interface\n')
        config = self.root / 'config'
        config.write_text('CONFIG_PACKAGE_program=y\nCONFIG_PACKAGE_sdk=m\n')
        manifest = self.root / 'baseline.json'
        manifest.write_text(json.dumps({
            'build_inputs': {'packages': {
                'package/relocated/origin': {'selection': ['sdk', 'runtime']},
                'package/dual': {'selection': ['library']},
            }},
            'bootstrap_uapi_inputs': {'packages': {
                'package/interfaces': {'selection': ['interface']},
            }},
        }))
        command = ['perl', str(GENERATOR), '--selective', '--config', str(config)]
        graph = subprocess.check_output(
            [*command, '--m2-manifest', str(manifest), 'mk', str(source)], text=True)
        self.assertEqual([line for line in graph.splitlines() if line.startswith('NATIVE_M2_')],
                         ['NATIVE_M2_SATISFIED_BUILDDIRS := relocated/origin'])
        self.assertEqual([line for line in graph.splitlines() if line.startswith('NATIVE_BUILD_RECEIPT')],
                         ['NATIVE_BUILD_RECEIPT_DIRS += dual'])
        self.assertIn('package-y += dual\n', graph)
        self.assertIn('$(curdir)/interfaces/compile: private export NATIVE_SELECT_PACKAGES := interface\n', graph)
        plain = subprocess.check_output([*command, 'mk', str(source)], text=True)
        self.assertNotIn('NATIVE_M2_SATISFIED_BUILDDIRS', plain)
        self.assertNotIn('NATIVE_SELECT_PACKAGES', plain)

    def test_root_only_toolchain_selects_requested_outputs_and_native_deps(self):
        source = self.root / 'metadata'
        source.write_text(
            'Source-Makefile: package/feeds/packages/gcc/Makefile\n'
            'Package: gcc\nPackage: gcc-multilib\nPackage: gcc-go\n'
            'Source-Makefile: package/libs/glibc/Makefile\n'
            'Package: libc\nPackage: libc-static\nPackage: ldd\n'
            'Source-Makefile: package/feeds/packages/zstd/Makefile\n'
            'Source-Native-Dev-Depends: cli-headers\n'
            'Package: libzstd\nPackage: libzstd-dev\nPackage: zstd\n'
            'Source-Makefile: package/headers/Makefile\nPackage: cli-headers\n'
            'Source-Makefile: package/consumer/Makefile\n'
            'Source-Native-Dev-Depends: libc-static\nPackage: consumer\n')
        config = self.root / 'config'
        manifest = self.root / 'baseline.json'
        manifest.write_text(json.dumps({
            'schema_version': 2,
            'build_inputs': {'bootstrap': {'frozen_packages': 'root'}, 'packages': {
                'package/feeds/packages/gcc': {'selection': ['gcc']},
                'package/libs/glibc': {'selection': ['libc']},
                'package/feeds/packages/zstd': {'selection': ['libzstd']},
            }},
        }))
        command = ['perl', str(GENERATOR), '--selective', '--config', str(config),
                   '--m2-manifest', str(manifest), 'mk', str(source)]
        config.write_text('CONFIG_PACKAGE_gcc=y\nCONFIG_PACKAGE_libc=y\nCONFIG_PACKAGE_libzstd-dev=m\n')
        graph = subprocess.check_output(command, text=True)
        self.assertNotIn('NATIVE_TOOLCHAIN_PACKAGES', graph)
        self.assertNotIn('$(curdir)/headers/compile', graph)
        config.write_text('CONFIG_PACKAGE_consumer=y\nCONFIG_PACKAGE_gcc-multilib=m\nCONFIG_PACKAGE_zstd=y\n')
        graph = subprocess.check_output(command, text=True)
        self.assertIn('NATIVE_TOOLCHAIN_PACKAGES := gcc-multilib libc-static\n', graph)
        self.assertIn('NATIVE_M2_SATISFIED_BUILDDIRS := feeds/packages/gcc libs/glibc\n', graph)
        self.assertIn('package-y += feeds/packages/zstd\n', graph)
        self.assertIn('$(curdir)/feeds/packages/zstd/compile += $(curdir)/headers/compile', graph)

    def test_selective_projects_build_outputs_and_retracts_negative_conditions(self):
        source = self.root / 'metadata'
        source.write_text(
            'Source-Makefile: package/client/Makefile\nPackage: client\n'
            'Native-Dev-Depends: sdk PACKAGE_feature&&!DISABLE||OTHER:headers !PACKAGE_feature:fallback\n'
            'Native-Tool-Depends: @TOOL_LIST\nNative-Runtime-Depends-Config: RUNTIME_LIST\n'
            'Source-Makefile: package/sdk/Makefile\nPackage: sdk\nDepends: +feature +policy\n'
            'Source-Makefile: package/feature/Makefile\nPackage: feature\n'
            'Source-Makefile: package/chosen/Makefile\nPackage: chosen\nProvides: @policy\n'
            'Source-Makefile: package/other/Makefile\nPackage: other\nProvides: @policy\n' +
            ''.join(f'Source-Makefile: package/{p}/Makefile\nPackage: {p}\n'
                    for p in ('headers', 'fallback', 'tool', 'runtime')))
        config = self.root / 'config'
        config.write_text('CONFIG_PACKAGE_chosen=y\nCONFIG_TOOL_LIST="tool"\nCONFIG_RUNTIME_LIST="+runtime"\n')
        command = ['perl', str(GENERATOR), '--selective', '--config', str(config),
                   '--extra-packages', 'client', 'mk', str(source)]
        graph = subprocess.check_output(command, text=True)
        self.assertIn('$(curdir)/%: export NATIVE_GRAPH_PACKAGES := client feature headers runtime sdk tool\n', graph)
        self.assertIn('$(curdir)/sdk/compile += $(curdir)/chosen/compile $(curdir)/feature/compile', graph)
        self.assertNotIn('$(curdir)/fallback/compile', graph)
        source.write_text(source.read_text().replace('!PACKAGE_feature:fallback', '!PACKAGE_fallback:fallback'))
        bad = subprocess.run(command, text=True, capture_output=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('Unstable native package conditions: fallback', bad.stderr)

    def test_m1_tool_input_is_not_a_frozen_m2_package(self):
        metadata = self.root / 'metadata'
        metadata.write_text(
            'Source-Makefile: package/flex/Makefile\n'
            'Package: flex\nSource-Native-Tool-Depends: bison\n'
            'Source-Makefile: package/bison/Makefile\nPackage: bison\n'
            'Source-Makefile: package/make/Makefile\nPackage: make\n')
        config = self.root / '.config'
        config.write_text('CONFIG_PACKAGE_flex=y\nCONFIG_PACKAGE_make=y\n')
        manifest = self.root / 'm2.json'
        manifest.write_text(json.dumps({'build_inputs': {'packages': {
            'package/flex': {'selection': ['flex'], 'stage': 'm1-host-tools'},
            'package/make': {'selection': ['make'], 'stage': 'm2-base'},
        }}}))
        graph = subprocess.check_output(
            ['perl', GENERATOR, '--selective', '--config', config,
             '--m2-manifest', manifest, 'mk', metadata], text=True)
        self.assertIn('NATIVE_M2_SATISFIED_BUILDDIRS := make\n', graph)
        self.assertIn('$(curdir)/flex/compile += $(curdir)/bison/compile\n', graph)

    def test_selective_split_package_keeps_its_selected_provider(self):
        packageinfo = self.root / 'metadata'
        packageinfo.write_text(
            'Source-Makefile: package/decoder/Makefile\n'
            'Package: libdecoder\n'
            'Package: libdecoder-dev\nDepends: +libdecoder\n'
            'Source-Makefile: package/alternative/Makefile\n'
            'Package: alternative\nProvides: @libdecoder\n'
            'Source-Makefile: package/player/Makefile\n'
            'Package: player\nDepends: +libdecoder\n'
            'Native-Dev-Depends: libdecoder-dev\n'
        )
        config = self.root / '.config'
        command = ['perl', str(GENERATOR), '--selective', '--config', str(config),
                   'mk', str(packageinfo)]
        config.write_text('CONFIG_PACKAGE_player=y\nCONFIG_PACKAGE_libdecoder=y\n')
        output = subprocess.check_output(command, cwd=self.root, text=True)
        self.assertIn('$(curdir)/decoder/native-extra-pkgs += libdecoder-dev\n', output)
        self.assertIn('$(curdir)/player/compile += $(curdir)/decoder/compile\n', output)
        self.assertNotIn('$(curdir)/alternative/compile', output)
        self.assertNotIn('$(curdir)/decoder/compile +=', output)

        config.write_text('CONFIG_PACKAGE_libdecoder-dev=m\nCONFIG_PACKAGE_alternative=y\n')
        output = subprocess.check_output(command, cwd=self.root, text=True)
        self.assertIn('$(curdir)/decoder/compile += $(curdir)/alternative/compile\n', output)

    def test_native_source_and_package_dependencies_respect_root_tools(self):
        packageinfo = self.root / 'metadata'
        packageinfo.write_text(
            'Source-Makefile: package/consumer/Makefile\n'
            'Source-Native-Dev-Depends: ENABLE:headers DISABLED:missing\n'
            'Source-Native-Tool-Depends: generator installed-tool\n'
            'Package: consumer\n'
            'Native-Dev-Depends: sdk\n'
            'Native-Tool-Depends: ENABLE:compiler tool-alias missing-tool\n'
            'Package: inactive\nNative-Dev-Depends: unused\n'
            'Source-Makefile: package/tool/Makefile\n'
            'Package: installed-tool\nProvides: @tool-alias\n'
            'Source-Makefile: package/alt/Makefile\nPackage: alternate\nProvides: installed-tool\n' +
            ''.join(f'Source-Makefile: package/{name}/Makefile\nPackage: {name}\n'
                    for name in ('headers', 'generator', 'sdk', 'compiler')))
        config = self.root / '.config'
        config.write_text('CONFIG_PACKAGE_consumer=y\nCONFIG_ENABLE=y\nCONFIG_PACKAGE_alternate=m\n')
        manifest = self.root / 'root.json'
        manifest.write_text(json.dumps({'installed_packages': {'installed-tool': '1', 'headers': '1'}}))
        result = subprocess.run(
            ['perl', str(GENERATOR), '--selective', '--config', config, '--root-manifest', manifest,
             'mk', packageinfo], cwd=self.root, text=True, capture_output=True, check=True)
        self.assertIn('$(curdir)/consumer/compile += $(curdir)/compiler/compile $(curdir)/generator/compile '
                      '$(curdir)/headers/compile $(curdir)/sdk/compile\n', result.stdout)
        self.assertNotIn('$(curdir)/tool/native-extra-pkgs', result.stdout)
        self.assertIn('$(curdir)/%: export NATIVE_GRAPH_PROVIDERS := tool:tool-alias=installed-tool\n',
                      result.stdout)
        self.assertEqual(result.stderr.splitlines(), [
            "WARNING: Makefile 'package/consumer/Makefile' has a native tool dependency "
            "on 'missing-tool', which does not exist"])

    def test_native_overlay_follows_signed_track1_runtime_dependencies(self):
        packageinfo = self.root / 'metadata'
        packageinfo.write_text(
            'Source-Makefile: package/consumer/Makefile\n'
            'Source-Native-Dev-Depends: sdk-dev\n'
            'Package: consumer\n'
            'Source-Makefile: package/sdk/Makefile\n'
            'Package: sdk-dev\n'
            'Depends: +kmod-fixture\n'
            'Source-Makefile: package/kernel/linux/Makefile\n'
            'Package: kmod-fixture\n'
            'Source-Makefile: package/support/Makefile\n'
            'Package: runtime-support\n'
            'Provides: @fixture-policy=1\n'
            'Source-Makefile: package/elfutils/Makefile\n'
            'Package: libelf\n'
            'ABI-Version: 1\n'
        )
        config = self.root / '.config'
        config.write_text('CONFIG_PACKAGE_consumer=y\n')
        kernel_manifest = self.root / 'kernel.json'
        kernel_manifest.write_text(json.dumps({'packages': {'kmod-fixture': {}, 'fixture-bundle': {}}}))
        repo_metadata = self.root / 'repo-metadata.json'
        repo_metadata.write_text(json.dumps({'apks': {
            'kmod-fixture.apk': {'pkg_full': 'kmod-fixture', 'depends': ['fixture-bundle']},
            'fixture-bundle.apk': {'pkg_full': 'fixture-bundle', 'depends': ['fixture-policy', 'libelf1']},
        }}))
        result = subprocess.run(
            ['perl', str(GENERATOR), '--selective', '--config', str(config),
             '--kernel-manifest', str(kernel_manifest), '--repo-metadata', str(repo_metadata),
             'mk', str(packageinfo)],
            cwd=self.root, text=True, capture_output=True, check=True,
        ).stdout
        self.assertIn('$(curdir)/consumer/compile += $(curdir)/elfutils/compile $(curdir)/sdk/compile $(curdir)/support/compile', result)
        self.assertIn('$(curdir)/support/native-extra-pkgs += runtime-support', result)

    def test_kernel_track_keeps_firmware_and_build_dependencies(self):
        packageinfo = self.root / 'metadata'
        packageinfo.write_text(
            'Source-Makefile: package/kernel/mac80211/Makefile\n'
            'Package: kmod-fixture\n'
            'Depends: +wireless-regdb +runtime-support\n'
            'Source-Makefile: package/firmware/wireless-regdb/Makefile\n'
            'Build-Depends: regdb-tool/host\n'
            'Package: wireless-regdb\n'
            'Source-Makefile: package/utils/regdb-tool/Makefile\n'
            'Build-Types: host\n'
            'Source-Makefile: package/support/Makefile\n'
            'Package: runtime-support\n'
        )
        config = self.root / '.config'
        config.write_text(
            'CONFIG_PACKAGE_kmod-fixture=m\n'
            'CONFIG_PACKAGE_wireless-regdb=m\n'
            'CONFIG_PACKAGE_runtime-support=m\n'
        )
        command = ['perl', str(GENERATOR), '--config', str(config)]
        selection = json.loads(subprocess.check_output(
            command + ['kernel-selection', str(packageinfo)], cwd=self.root, text=True,
        ))
        self.assertEqual(set(selection), {'kernel', 'kmod-fixture', 'wireless-regdb'})
        output = subprocess.check_output(
            command + ['--selective', '--kernel-track', 'mk', str(packageinfo)],
            cwd=self.root, text=True,
        )
        self.assertIn('$(curdir)/kernel/mac80211/compile += $(curdir)/firmware/wireless-regdb/compile\n', output)
        self.assertIn('$(curdir)/firmware/wireless-regdb/compile += $(curdir)/utils/regdb-tool/host/compile\n', output)
        self.assertNotIn('$(curdir)/support/compile', output)


if __name__ == '__main__':
    unittest.main()
