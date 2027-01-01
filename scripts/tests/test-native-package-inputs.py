#!/usr/bin/env python3
"""Exercise daily toolchain dependencies through the real package makefiles."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.root.metadata import (
    declared_dev_packages, development_closure, is_dev_package, write_dev_hash, write_dev_selection,
)


class AutotoolsHooks(unittest.TestCase):
    def test_autoreconf_runs_once_at_first_request(self):
        probe = ('include include/autotools.mk\n'
                 '$(info $(Hooks/Configure/Pre)|$(Hooks/HostConfigure/Pre))\nprobe:\n')
        for fixups, expected in (
            ('gettext-version autoreconf', 'gettext_version_target autoreconf_target|autoreconf_host'),
            ('libtool autoreconf', 'autoreconf_target|autoreconf_host'),
            ('gettext-version libtool patch-libtool autoreconf',
             'gettext_version_target autoreconf_target patch_libtool_target|patch_libtool_host autoreconf_host'),
            ('gettext-version libtool no-autoreconf', 'gettext_version_target|'),
            ('libtool no-autoreconf autoreconf', 'autoreconf_target|autoreconf_host'),
        ):
            with self.subTest(fixups=fixups):
                output = subprocess.check_output(
                    ['make', '-srR', '-f', '-', 'probe', 'PKG_FIXUP=' + fixups],
                    input=probe, text=True, cwd=ROOT)
                self.assertEqual(output.strip(), expected)


class PackageInputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = work = Path(tmp.name) / 'example'
        work.mkdir()
        self.config = work / 'config'
        self.config.write_text('CONFIG_USE_APK=y\nCONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n')
        self.compiler = work / 'tmp/.compiler-inputs.stamp'
        self.compiler.parent.mkdir()
        self.compiler.write_text('compiler\n')
        self.state = work / 'pkg-state/example'
        self.layer = self.state / 'overlay/tool-sources.json'
        self.layer.parent.mkdir(parents=True)
        self.info = work / 'staging_dir/pkginfo'
        self.info.mkdir(parents=True)
        self.objects = work / 'objects'
        self.pack = self.objects / '.pkgdir'
        self.pack.mkdir(parents=True)
        self.deps = self.pack / 'payload.elf.depends'
        self.deps.write_text('\n')
        (self.pack / 'payload.installed').touch()
        (self.pack / 'payload.sibling-abi').write_text('{"files":{},"depends":[]}\n')
        (self.info / 'payload.provides').touch()
        (self.pack / 'payload.elf.provides').write_text('\n')
        (self.state / 'published.stamp').touch()
        (work / 'prepared').touch()
        self.recipe()

    def recipe(self, extra=''):
        (self.work / 'Makefile').write_text("""
include $(TOPDIR)/rules.mk
PKG_NAME:=example
PKG_RELEASE:=1
PKG_SKIP_DOWNLOAD:=1
PKG_BUILD_DIR:=$(CURDIR)/objects
include $(INCLUDE_DIR)/package.mk
STAMP_PREPARED:=prepared
STAMP_CONFIGURED:=configured
STAMP_CONFIGURED_DEPENDS:=
STAMP_BUILT:=built
Native/InstallOverlay = printf '%s\\n' 'TOOLS:$(sort $(NATIVE_RESOLVED_TOOL_DEPENDS))' $(foreach d,$(sort $(NATIVE_RESOLVED_DEV_DEPENDS) $(TEST_OVERLAY_DEV)),DEV:$(d)=$(file <$(PKG_INFO_DIR)/$(d).dev-hash)) > "$(NATIVE_OVERLAY_DIR)/.digest"
NATIVE_PKG_RUN:=true native-pkg.py
define Package/payload
  TITLE:=Example
  PKGARCH:=x86_64
endef
Package/payload/install:=true
Build/Compile:=
""" + extra + """
ORDER?=payload
$(foreach output,$(ORDER),$(eval $(call BuildPackage,$(output))))
""")

    def run_make(self, *args, prepare=False):
        command = ['make', '-rs', '-C', self.work, f'TOPDIR={ROOT}', 'NATIVE_BUILD=1',
                   f'NATIVE_WORK_DIR={self.work}', f'DOTCONFIG={self.config}',
                   f'NATIVE_ROOT_MANIFEST={self.work}/root.json', f'NATIVE_REPO_DIR={self.work}',
                   'NATIVE_SELECT_PACKAGES=payload']
        if not prepare:
            command.extend(['-o', 'prepared'])
        return subprocess.run([*command, *args], check=True, capture_output=True, text=True)

    def make(self, *args):
        self.run_make(*args, 'built')
        return tuple((self.work / name).stat().st_mtime_ns for name in ('configured', 'built'))

    def test_ninja_requires_all_active_steps_to_use_the_same_adapter(self):
        args = ['inspect', f'NATIVE_OVERLAY_TICKET={self.work}/tmp/.overlay-test',
                'NATIVE_CPP_CACHE_TOOL=sccache']
        for adapter, suffix, directory in (('cmake', 'Default', 'openwrt-native-build'),
                                           ('meson', 'Meson', 'openwrt-build')):
            variable = 'CMAKE_BINARY_SUBDIR' if adapter == 'cmake' else 'MESON_BUILD_SUBDIR'

            def check(extra):
                self.recipe(f'include $(INCLUDE_DIR)/{adapter}.mk\n' + extra + """
inspect:
	@echo '$(native_ninja_incremental)|$(native_ninja_tool)'
""")
                return self.run_make(*args).stdout.strip()

            expected = directory + '|sccache'
            self.assertEqual(check(''), expected)
            self.assertEqual(check('CMAKE_SOURCE_SUBDIR:=src'), expected)
            self.assertEqual(check(f'define Build/Compile\n\t$(call Build/Compile/{suffix},app)\n'
                                   '\t$(NATIVE_PKG_RUN) --script helper\nendef\nBuild/Install:='), expected)
            self.assertEqual(check(f'define Build/Configure\n\t$(call Build/Configure/{suffix})\nendef\n'
                                   f'define Build/Install\n\t$(call Build/Install/{suffix})\n\ttrue\nendef'), expected)
            self.assertEqual(check('define Build/Compile\n\t$(if $(FEATURE),helper)\n'
                                   f'\t$(call Build/Compile/{suffix},)\nendef'), expected)
            call = f'\t$(call Build/Compile/{suffix})'
            targets = f'\t$(call Build/Compile/{suffix},app tools/test_bin lib-a.so.2 app@2)'
            for body in ('\n' + call, call + '\n', '\ttrue\n\n' + call, call + '\n\n\ttrue',
                         '\n\t \n' + targets + '\n\n\ttrue\n', '\ttrue\n\t \n\n' + call + '\n'):
                with self.subTest(adapter=adapter, body=body):
                    self.assertEqual(check(f'define Build/Compile\n{body}\nendef'), expected)
            self.assertEqual(check(f'Build/Configure=$(call Build/Configure/{suffix},-DFOO=1)'), expected)
            for override in (
                *(f'Build/Compile=$(call Build/Compile/{suffix},app)' + tail for tail in (
                    ' || $(FALLBACK_BUILD)', ' && $(call Extra/Step)', '&&$(EXTRA)',
                    '; $(call Extra/Step)', ' | (cat)', ' || (cd $(PKG_BUILD_DIR) && ./alt.sh)',
                )),
                f'Build/Configure=$(call Build/Configure/{suffix},-DFOO=1) || $(FALLBACK)',
                f'Build/Install=$(call Build/Install/{suffix},install) && $(call Extra/Step)',
                f'Build/Compile=$(call Build/Compile/{suffix},app && ./alt.sh)',
                f'Build/Compile=$(call Build/Compile/{suffix},$(TARGETS))',
                f'Build/Compile=$(call@Build/Compile/{suffix},app)',
                f'Build/Compile=$(call Build/Compile/{suffix},app) |NL| $(EXTRA)',
                f'define Build/Compile\n{targets} || $(FALLBACK)\n{call}\nendef',
                f'define Build/Compile\n{call}\n{targets} && $(call Extra/Step)\nendef',
                'Build/Configure=$(NATIVE_PKG_RUN) --script configure',
                'Build/Compile=$(NATIVE_PKG_RUN) --script "ninja -C dir"',
                'Build/Compile=$(NATIVE_PKG_RUN) -- /usr/bin/cmake --build dir',
                'Build/Compile=$(NATIVE_PKG_RUN) -- /usr/bin/meson compile -C dir',
                'Build/Install=$(NATIVE_PKG_RUN) -- /usr/bin/meson install -C dir',
                'Build/Install=$(NATIVE_PKG_RUN) -- /usr/bin/ninja -v -C dir install',
                f'Build/Compile/{suffix}=$(NATIVE_PKG_RUN) --script build',
                f'Build/Compile=$(if $(UNUSED),$(call Build/Compile/{suffix}),custom)',
                f'Build/Compile=echo\t$(call Build/Compile/{suffix})',
                f'define Build/Compile\n\t$(if $(UNUSED),\n\t$(call Build/Compile/{suffix},app))\nendef',
                f'define Build/Compile\n\t$(if $(UNUSED),\n\t$(call Build/Compile/{suffix})\n,\n\tcustom\n)\nendef',
                f'define Build/Install\n\t${{if $(UNUSED),\n\t$(call Build/Install/{suffix})\n,custom}}\nendef',
                f'define Build/Configure\n\t$(eval UNUSED = $(strip\n\t$(call Build/Configure/{suffix})\n))\nendef',
                f'define Build/Compile\n\t$(call Build/Compile/{suffix})\n'
                '\t$(NATIVE_PKG_RUN) --script "ninja -C dir extra"\nendef',
                *(f'define Build/Compile\n\t$(call Build/Compile/{suffix})\n'
                  f'\t$(NATIVE_PKG_RUN) {extra}\nendef' for extra in (
                      f"--script 'cd /work/src/{directory} && ninja'",
                      f"--script 'cd /work/src/{directory} && /usr/bin/ninja;'",
                      '-- /usr/bin/ninja', '-- /usr/bin/ninja\t-v',
                      '-- /usr/bin/cmake', '-- /usr/bin/meson',
                  )),
                f'Build/Compile/{suffix}=$(NATIVE_PKG_RUN) -- /usr/bin/ninja -C /work/src/$({variable})/sub',
                f'Build/Configure/{suffix}=$(NATIVE_PKG_RUN) -- ' +
                ('/usr/bin/cmake -S /work/src -B /work/src/other' if adapter == 'cmake' else
                 '/usr/bin/meson setup /work/src/$(MESON_BUILD_SUBDIR) /work/src/sub'),
            ):
                with self.subTest(adapter=adapter, override=override):
                    self.assertEqual(check(override), '|')

    def test_switch_to_custom_build_clears_the_previous_launcher(self):
        ticket = self.work / 'tmp/.overlay-test'
        ticket.mkdir()
        (self.work / 'root.json').write_text('{"generation_id":"root"}')
        self.recipe('PKG_BUILD_DIR:=$(CURDIR)/build_dir/example\nCMAKE_BINARY_SUBDIR:=build\n'
                    'include $(INCLUDE_DIR)/cmake.mk\nBuild/Compile=custom')
        args = [f'NATIVE_OVERLAY_TICKET={ticket}', 'NATIVE_CPP_CACHE_TOOL=sccache', 'configured']
        self.run_make(*args)
        self.assertFalse((ticket / 'ninja.json').exists())
        binary = self.work / 'build_dir/example/build'
        binary.mkdir(parents=True)
        (binary / '.openwrt-ninja').touch()
        (binary / '.openwrt-sccache').touch()
        self.run_make(*args)
        self.assertFalse((binary / '.openwrt-sccache').exists())
        self.assertTrue((ticket / 'discard/.openwrt-sccache').exists())
        session = json.loads((ticket / 'ninja.json').read_text())
        self.assertFalse(session['incremental'])
        self.assertFalse(session['inputs']['cache'])

    def test_resource_epoch_is_scoped_to_one_version_and_release(self):
        self.recipe('PKG_SOURCE_DATE_EPOCH/2.3-r1:=100\n'
                    'source_date_epoch/$(CURDIR):=200\n'
                    'epoch:\n\t@echo $(PKG_SOURCE_DATE_EPOCH)')
        for version, release, expected in [('2.3', 1, '100'), ('2.3', 2, '200'), ('2.4', 1, '200')]:
            with self.subTest(version=version, release=release):
                output = self.run_make(f'PKG_VERSION={version}', f'PKG_RELEASE={release}', 'epoch')
                self.assertEqual(output.stdout.strip(), expected)

    def test_development_hash_selection_follows_source_and_variant_requests(self):
        metadata = self.work / 'tmp/.packageinfo'
        self.assertFalse(declared_dev_packages(metadata))
        metadata.write_text(
            'Source-Native-Dev-Depends: protocol OPTION:toolkit\n'
            'Native-Dev-Depends: !FEATURE:sdk protocol\n'
            'Source-Native-Tool-Depends: tool\nDepends: +runtime\n')
        names = write_dev_selection(metadata, self.info)
        self.assertEqual(names, {'protocol', 'toolkit', 'sdk'})
        (self.info / 'tool.dev-hash').write_text('obsolete\n')
        outputs = 'protocol sdk tool toolkit runtime foo-dev'.split()
        expected = [name for name in outputs if is_dev_package(name, names)]
        self.assertEqual(expected, ['protocol', 'sdk', 'toolkit', 'foo-dev'])
        self.assertEqual(development_closure(self.info, ['direct'], outputs), sorted(expected + ['direct']))
        self.recipe('list-dev:\n\t@echo $(call native_dev_packages,' + ' '.join(outputs) + ')')
        self.assertEqual(self.run_make('list-dev').stdout.split(), expected)

    def test_m3_graph_is_visible_before_recipe_options_are_evaluated(self):
        self.recipe('early := $(CONFIG_PACKAGE_payload)\n'
                    'selection:\n\t@echo "$(early)|$(NATIVE_PUBLISH_PKGS)"')
        for stage in ('m3-wave1-bootstrap', 'm3-wave1'):
            with self.subTest(stage=stage):
                args = [f'NATIVE_BOOTSTRAP_STAGE={stage}', 'NATIVE_GRAPH_PACKAGES=payload']
                batch = self.run_make(*args, 'NATIVE_SELECT_PACKAGES=', 'selection')
                self.assertEqual(batch.stdout.strip(), 'm|payload')
                # The temporary Perl invocation selects its own explicit outputs.
                explicit = self.run_make(*args, 'selection')
                self.assertEqual(explicit.stdout.strip(), '|payload')

    def test_selected_providers_reach_recursive_make_and_direct_diagnostics(self):
        metadata = self.work / 'tmp/.packageinfo'
        metadata.write_text(
            'Source-Makefile: package/example/Makefile\n'
            'Source-Native-Tool-Depends: @TOOL_LIST\n'
            'Package: payload\nNative-Dev-Depends: TLS&&PACKAGE_helper:headers sdk2-7\n'
            'Source-Makefile: package/defaults/Makefile\nPackage: headers\nPackage: client\n'
            'Source-Makefile: package/fast/Makefile\nPackage: accelerated\nProvides: @headers=1\n'
            'Source-Makefile: package/ssh/Makefile\nPackage: client-gssapi\nProvides: client\n'
            'Source-Makefile: package/sdk/Makefile\nPackage: sdk2\nABI-Version: 7\n'
            'Source-Makefile: package/helper/Makefile\nPackage: helper\nABI-Version: 5\n')
        self.config.write_text(self.config.read_text() +
                               'CONFIG_PACKAGE_payload=y\nCONFIG_PACKAGE_accelerated=y\n'
                               'CONFIG_PACKAGE_client-gssapi=y\nCONFIG_TLS=y\nCONFIG_TOOL_LIST="client helper"\n')
        graph = self.work / 'tmp/.packagedeps'
        graph.write_text(subprocess.check_output(
            ['perl', ROOT / 'scripts/package-metadata.pl', '--selective', '--config', self.config,
             'mk', metadata], text=True))
        self.assertIn('$(curdir)/example/compile += $(curdir)/fast/compile $(curdir)/helper/compile '
                      '$(curdir)/sdk/compile $(curdir)/ssh/compile\n', graph.read_text())
        self.assertEqual(write_dev_selection(metadata, self.info), {'headers', 'accelerated', 'sdk2-7', 'sdk2'})
        self.recipe('NATIVE_TOOL_DEPENDS:=@TOOL_LIST\nNATIVE_DEV_DEPENDS/tls:=TLS&&PACKAGE_helper:headers sdk2-7\n'
                    'inspect:\n\t@$(info $(strip $(Native/OverlayInstallCommand)))true')
        (self.work / 'parent.mk').write_text(
            'curdir:=package\ninclude tmp/.packagedeps\npackage/example/inspect:\n'
            '\t@test "$$NATIVE_GRAPH_PACKAGES" = "helper sdk2"\n'
            '\t@$(MAKE) --no-print-directory -o prepared PACKAGE_DEPS_FILE=unused inspect\n'
            'image: package/example/inspect\n\t@test -z "$$NATIVE_GRAPH_PACKAGES$$NATIVE_GRAPH_PROVIDERS"\n')
        args = ['BUILD_VARIANT=tls', 'NATIVE_SELECT_PACKAGES=']
        command = self.run_make('-f', 'parent.mk', *args, 'image').stdout
        self.assertIn("--dev-depends 'accelerated sdk2' --tool-depends 'client-gssapi helper5'", command)
        inputs = self.work / 'inputs'
        self.run_make(*args, f'NATIVE_INPUT_OUTPUT={inputs}', 'native-build-inputs')
        self.assertIn('NATIVE_RESOLVED_DEV_DEPENDS=accelerated sdk2\n', inputs.read_text())
        self.assertIn('NATIVE_RESOLVED_TOOL_DEPENDS=client-gssapi helper5\n', inputs.read_text())

    def test_temporary_bootstrap_tools_are_scoped_to_batch_targets(self):
        self.recipe('overlay-options:\n\t@$(info $(strip $(Native/OverlayInstallCommand)))true')
        options = ['NATIVE_BOOTSTRAP_STAGE=m3-wave1', 'NATIVE_BOOTSTRAP_TOOL_REPO=/temporary',
                   'NATIVE_BOOTSTRAP_TOOL_TARGETS=package/moved/first package/second']
        for source, enabled in (('package/moved/first', True), ('package/second', True),
                                ('package/unrelated/first', False), ('package/dependency', False)):
            with self.subTest(source=source):
                command = self.run_make(*options, f'BUILD_SUBDIR={source}', 'overlay-options').stdout
                self.assertIn('overlay-install', command)
                self.assertEqual('--extra-repo-dir "/temporary"' in command, enabled)
        command = self.run_make(*options[:2], 'BUILD_SUBDIR=package/second', 'overlay-options').stdout
        self.assertNotIn('--extra-repo-dir', command)

    def test_private_library_repack_needs_a_possible_elf_consumer(self):
        self.recipe('Package/payload/depends:=runtime')
        private = self.info / 'runtime.private'
        private.write_text('runtime=1-r1\n')
        self.make()

        def tracks(expected, *args):
            db = self.run_make('-p', 'CONFIG_PACKAGE_runtime=y', *args, 'built').stdout
            for target in ('payload.installed:', '/payload-1.apk:'):
                rules = [line for line in db.splitlines()
                         if target in line and line.startswith(str(self.work))]
                self.assertTrue(rules, target)
                self.assertEqual(any(str(private) in line.split() for line in rules), expected, rules)

        tracks(False)
        tracks(True, 'NATIVE_KERNEL_TOOLS=1')
        tracks(True, 'NATIVE_BOOTSTRAP_STAGE=m3-wave1')
        self.deps.write_text('runtime=1-r1\n')
        tracks(True)
        self.deps.write_text('so:libother.so.1\n')
        tracks(True)
        self.deps.write_text('\n')
        inventory = self.pack / 'payload/usr/lib/apk/packages/payload.elf.json'
        inventory.parent.mkdir(parents=True)
        inventory.write_text('{}\n')
        tracks(True)
        inventory.unlink()
        provides = self.pack / 'payload.elf.provides'
        provides.write_text('so:libexample.so.1=0\n')
        tracks(True)
        provides.write_text('\n')
        tracks(False)
        abi = self.pack / 'payload.sibling-abi'
        for content in ('{"files":{"/bin/tool":{}}}', 'incomplete'):
            abi.write_text(content + '\n')
            tracks(True)
        abi.unlink()
        tracks(True)

    def test_payload_requires_proof_of_no_build(self):
        for step in ('', 'Build/Configure:='):
            self.recipe(step)
            before = self.make()
            self.assertEqual(self.make('-W', self.compiler), before)
        self.recipe()
        for stamp in (self.pack / 'payload.installed', self.state / 'published.stamp'):
            stamp.unlink()
            before = self.make()
            self.assertGreater(self.make('-W', self.compiler), before)
            stamp.touch()
        (self.objects / 'configure').touch()
        before = self.make()
        self.assertGreater(self.make('-W', self.compiler), before)
        (self.objects / 'configure').unlink()
        self.deps.write_text('so:libexample.so.1\n')
        before = self.make()
        self.assertGreater(self.make('-W', self.compiler), before)
        self.deps.unlink()
        before = self.make()
        self.assertGreater(self.make('-W', self.compiler), before)

    def test_real_steps_and_pack_runner_still_invalidate(self):
        for step in ('Build/Prepare:=true', 'Build/Prepare/Default:=true',
                     'Build/Configure:=true', 'Build/Configure/Default:=true',
                     'Build/Compile:=true', 'Build/Install:=true', 'PKG_INSTALL:=1',
                     'Hooks/Configure/Pre+=probe\nprobe:=true', 'Hooks/Compile/Post+=probe\nprobe:=true',
                     'Hooks/Install/Post+=probe\nprobe:=true',
                     'Package/payload/install=cp $(NATIVE_M2_DIR)/lib.a $(1)',
                     'Package/payload/install=$(NATIVE_PKG_RUN) -- generate'):
            with self.subTest(step=step):
                self.recipe(step)
                before = self.make()
                self.assertGreater(self.make('-W', self.compiler), before)
                self.assertEqual(self.make(), self.make())

    def test_prebuilt_tracks_abi_only_with_a_pinned_source_and_inventory(self):
        self.deps.write_text('so:libexample.so.1\n')
        abi = self.info / '.m2.sonames'
        abi.write_text('so:libexample.so.1=0\n')
        inventory = self.pack / 'payload/usr/lib/apk/packages/payload.elf.json'
        inventory.parent.mkdir(parents=True)
        self.recipe('Build/Configure:=')
        args = ['PKG_SOURCE=example.tar.xz', 'PKG_HASH=' + 'a' * 64]
        before = self.make(*args)
        self.assertGreater(self.make(*args, '-W', self.compiler), before)
        inventory.write_text('{"files":{"/usr/bin/example":{}}}\n')
        before = self.make(*args)
        self.assertEqual(self.make(*args, '-W', self.compiler), before)
        self.assertGreater(self.make(*args, '-W', abi), before)
        for override in ('PKG_HASH=skip', 'Build/Compile=true', 'Build/Configure=true'):
            before = self.make(*args, override)
            self.assertGreater(self.make(*args, override, '-W', self.compiler), before)
        abi.unlink()
        before = self.make(*args)
        self.assertGreater(self.make(*args, '-W', self.compiler), before)

    def test_split_pack_runner_only_counts_when_selected(self):
        self.recipe("""
define Package/generated
  TITLE:=Generated
  PKGARCH:=x86_64
endef
Package/generated/install=$(NATIVE_PKG_RUN) -- generate
""")
        for order in ('payload generated', 'generated payload'):
            for selected in ('payload', 'generated', 'payload generated'):
                with self.subTest(order=order, selected=selected):
                    args = [f'ORDER={order}', f'NATIVE_SELECT_PACKAGES={selected}']
                    before = self.make(*args)
                    after = self.make(*args, '-W', self.compiler)
                    self.assertEqual(after > before, 'generated' in selected)

    def test_mixed_arch_explanation_matches_build(self):
        self.recipe("""
define Package/data
  TITLE:=Data
  PKGARCH:=all
endef
Package/data/install:=true
Build/Compile:=true
""")
        output = self.work / 'inputs'
        for order in ('data payload', 'payload data'):
            for selection in ('data', 'data payload'):
                args = [f'ORDER={order}', f'NATIVE_SELECT_PACKAGES={selection}']
                before = self.make(*args)
                self.run_make(*args, 'NATIVE_APK_REUSE_INPUTS=1', 'NATIVE_EXPLAIN_INPUTS=1',
                              f'NATIVE_INPUT_OUTPUT={output}', 'native-build-inputs')
                reasons = next(line for line in output.read_text().splitlines()
                               if line.startswith('COMPILER_REASONS='))
                expected = 'data=noarch' + (' payload=compile' if 'payload' in selection else '')
                self.assertEqual(reasons, 'COMPILER_REASONS=' + expected)
                self.assertEqual(self.make(*args, '-W', self.compiler) > before, 'payload' in selection)

    def test_prepare_generator_runs_again(self):
        for recipe in ('Build/Prepare=$(NATIVE_PKG_RUN) -- generate',
                       'Hooks/Prepare/Pre+=probe\nprobe=$(NATIVE_PKG_RUN) -- generate'):
            self.recipe('NATIVE_DEV_DEPENDS:=sdk-dev\n' + recipe)
            stamp = self.info / 'sdk-dev.dev-hash'
            stamp.write_text('a' * 64 + '\n')
            prepared = self.work / 'prepared'
            self.run_make('built', prepare=True)
            for dependency in (stamp, self.compiler):
                before = prepared.stat().st_mtime_ns
                self.run_make('built', '-W', dependency, prepare=True)
                self.assertGreater(prepared.stat().st_mtime_ns, before)
                stable = prepared.stat().st_mtime_ns
                self.run_make('built', prepare=True)
                self.assertEqual(prepared.stat().st_mtime_ns, stable)

    def test_host_check_keeps_prepared_sources(self):
        self.recipe('Hooks/Prepare/Post+=check\ncheck:=true')
        self.run_make('built', prepare=True)
        prepared = self.work / 'prepared'
        before = prepared.stat().st_mtime_ns
        self.run_make('built', '-W', self.compiler, prepare=True)
        self.assertEqual(prepared.stat().st_mtime_ns, before)

    def test_development_payload_follows_selected_dependency(self):
        self.recipe('NATIVE_DEV_DEPENDS:=OPTION:sdk-dev runtime-static')
        for name in ('sdk-dev', 'runtime-static', 'other-dev'):
            (self.info / f'{name}.dev-hash').write_text('a' * 64 + '\n')
        before = self.make()
        for name in ('sdk-dev', 'other-dev'):
            self.assertEqual(self.make('-W', self.info / f'{name}.dev-hash'), before)
        self.assertGreater(self.make('-W', self.info / 'runtime-static.dev-hash'), before)
        before = self.make('CONFIG_OPTION=y')
        self.assertGreater(self.make('CONFIG_OPTION=y', '-W', self.info / 'sdk-dev.dev-hash'), before)
        (self.info / 'runtime-static.dev-hash').unlink()
        self.assertGreater(self.make(), before)

    def test_development_provider_switch_invalidates_once(self):
        self.recipe('NATIVE_DEV_DEPENDS:=sdk-dev\nBuild/Compile:=true')
        for name in ('sdk-dev', 'accelerated-dev'):
            (self.info / f'{name}.dev-hash').write_text('a' * 64 + '\n')
        before = self.make()
        provider = 'NATIVE_GRAPH_PROVIDERS=dev:sdk-dev=accelerated-dev'
        after = self.make(provider)
        self.assertGreater(after, before)
        (self.info / 'sdk-dev.dev-hash').unlink()
        self.assertEqual(self.make(provider), after)
        self.assertGreater(self.make(provider, '-W', self.info / 'accelerated-dev.dev-hash'), after)

    def test_payload_content_not_repack_time(self):
        self.recipe('NATIVE_DEV_DEPENDS:=sdk-dev\nBuild/Compile:=true')
        sdk = self.work / 'sdk'
        sdk.mkdir()
        stamp = self.info / 'sdk-dev.dev-hash'
        for name in ('sdk.h', 'libcore.a'):
            (sdk / name).write_bytes(b'first')
        write_dev_hash(sdk, stamp)
        before = self.make()
        for name in ('sdk.h', 'libcore.a'):
            (sdk / name).touch()
            write_dev_hash(sdk, stamp)
            self.assertEqual(self.make(), before)
            (sdk / name).write_bytes(b'changed')
            write_dev_hash(sdk, stamp)
            after = self.make()
            self.assertGreater(after, before)
            before = after

    def test_transitive_development_payload_and_lost_receipt(self):
        self.recipe('NATIVE_DEV_DEPENDS:=sdk-dev\nTEST_OVERLAY_DEV:=headers-dev\nBuild/Compile:=true')
        for name in ('sdk-dev', 'headers-dev', 'unused-dev'):
            (self.info / f'{name}.dev-hash').write_text('a' * 64 + '\n')
        before = self.make()
        self.assertEqual(self.make('-W', self.info / 'unused-dev.dev-hash'), before)
        indirect = self.info / 'headers-dev.dev-hash'
        indirect.write_text('b' * 64 + '\n')
        os.utime(indirect, (1, 1))
        rebuilt = self.make()
        self.assertGreater(rebuilt, before)
        self.assertEqual(self.make(), rebuilt)
        (self.layer.parent / '.digest').unlink()
        restored = self.make()
        self.assertGreater(restored, rebuilt)
        indirect.unlink()
        missing = self.make()
        self.assertGreater(missing, restored)
        self.assertGreater(self.make(), missing)
        # Dropping the last request leaves no overlay to refresh the record.
        disabled = self.make('NATIVE_DEV_DEPENDS=')
        self.assertEqual(self.make('NATIVE_DEV_DEPENDS='), disabled)

    def test_debug_is_a_native_cmake_and_meson_configure_input(self):
        for adapter in ('cmake', 'meson', None):
            with self.subTest(adapter=adapter):
                include = f'include $(INCLUDE_DIR)/{adapter}.mk\n' if adapter else ''
                self.recipe(include + 'Build/Configure:=true\nBuild/Compile:=true\nBuild/Install:=')
                before = self.make()
                debug = self.make('CONFIG_DEBUG=y')
                self.assertEqual(debug > before, bool(adapter))
                self.assertEqual(self.make('CONFIG_DEBUG=y'), debug)

    def test_pack_inputs_are_portable_and_do_not_recompile(self):
        self.recipe("""
Package/payload/install=$(CP) $(NATIVE_WORK_DIR)/build_dir/$(INPUT) $(1)/bin/
define Package/payload/postinst
#!/bin/sh
echo "$(MESSAGE)"
endef
Package/payload/conffiles=/etc/$(CONF)
""")
        key = self.pack / 'payload.pack-key'
        before = self.make()

        def update(*args):
            self.run_make('INPUT=original', 'MESSAGE=initial', 'CONF=one', *args, key)
            return key.stat().st_mtime_ns, key.read_text()

        initial = update()
        self.assertIn('@work@/build_dir/original', initial[1])
        self.assertEqual(update('NATIVE_WORK_DIR=/another/location'), initial)
        self.assertEqual(update('CONFIG_UNRELATED=y'), initial)
        for option in ('INPUT=renamed', 'MESSAGE=changed', 'CONF=two',
                       'CONFIG_STRIP_ARGS=--strip-debug', 'CONFIG_NO_STRIP=y'):
            with self.subTest(option=option):
                changed = update(option)
                self.assertNotEqual(changed[1], initial[1])
                self.assertEqual(update(option), changed)
                self.assertEqual(self.make(option), before)
                self.assertEqual(update()[1], initial[1])

        # A path written into the package script is literal data.
        self.assertIn(str(self.work), update(f'MESSAGE={self.work}/bin')[1])

    def test_failed_overlay_and_pack_only_generator(self):
        self.recipe('NATIVE_TOOL_DEPENDS:=generator\nBuild/Configure:=\n'
                    'Package/payload/install=$(NATIVE_PKG_RUN) -- generate')
        owner = self.layer.parent / 'owner.json'
        (self.layer.parent / '.digest').write_text('TOOLS:generator\n')
        tool = dict(filename='generator-1.apk', sha256='a' * 64)
        (self.work / 'root.json').write_text(json.dumps(dict(installed_apks={'generator': tool})))
        self.layer.write_text(json.dumps(dict(root_generation_id='old',
                                              root_tools={'generator': dict(apk=tool)})))
        before = self.make()
        for status, invalidated in [('complete', False), ('building', True), ('kept', False)]:
            owner.write_text(json.dumps(dict(status=status, generation='old')))
            out = self.work / 'explain'
            db = self.run_make('-p', 'NATIVE_EXPLAIN_INPUTS=1', 'NATIVE_APK_REUSE_INPUTS=1',
                               f'NATIVE_INPUT_OUTPUT={out}', 'native-build-inputs').stdout
            lines = out.read_text().splitlines()
            self.assertEqual('TOOL_REPACK=payload' in lines, invalidated)
            for target in ('payload.installed:', '/payload-1.apk:'):
                rules = [line for line in db.splitlines()
                         if target in line and line.startswith(str(self.work))]
                self.assertTrue(rules, target)
                self.assertEqual(any('FORCE' in line.split() for line in rules), invalidated, rules)
            self.assertEqual(self.make(), before)

    def test_generator_tracks_actual_provider(self):
        self.recipe('NATIVE_TOOL_DEPENDS:=virtual-tool\nNATIVE_GRAPH_PROVIDERS:=tool:virtual-tool=generator\n'
                    'Build/Compile:=true')
        (self.layer.parent / 'owner.json').write_text(json.dumps(dict(status='complete', generation='old')))
        tool = dict(filename='generator-1.apk', sha256='a' * 64)
        file = self.work / tool['filename']
        file.write_bytes(b'updated')
        other = dict(tool, sha256=hashlib.sha256(file.read_bytes()).hexdigest())
        root = self.work / 'root.json'
        repo = self.work / '.repo-producers.json'
        root.write_text(json.dumps(dict(installed_apks={'generator': tool})))
        repo.write_text(json.dumps(dict(packages={'generator': other})))
        self.layer.write_text(json.dumps(dict(root_generation_id='old', overlay_packages={},
                                              root_tools={'generator': dict(apk=tool)})))
        before = self.make()
        root.write_text(json.dumps(dict(generation_id='new', installed_apks={'generator': tool})))
        self.assertEqual(self.make(), before)
        root.write_text(json.dumps(dict(installed_apks={'generator': other})))
        self.assertGreater(self.make(), before)
        root.write_text(json.dumps(dict(installed_apks={})))
        self.layer.write_text(json.dumps(dict(root_generation_id='old', root_tools={},
                                              overlay_packages={'generator': other})))
        before = self.make()
        self.assertEqual(self.make(), before)
        # Older overlays may have installed the provider only transitively.
        (self.layer.parent / '.digest').write_text('TOOLS:virtual-tool\n')
        refreshed = self.make()
        self.assertGreater(refreshed, before)
        self.assertEqual(self.make(), refreshed)
        file.write_bytes(b'changed outside the ledger')
        self.assertGreater(self.make(), refreshed)
        file.write_bytes(b'updated')
        before = self.make()
        repo.write_text(json.dumps(dict(packages={'generator': tool})))
        self.assertGreater(self.make(), before)
        self.layer.write_text('{')
        before = self.make()
        self.assertGreater(self.make(), before)

    def test_repository_only_frontend_rebuilds_only_its_consumer(self):
        name = 'gcc-gfortran'
        frontend = self.work / (name + '-16.2.1-r4.apk')
        (self.work / 'root.json').write_text(json.dumps(dict(generation_id='core', installed_apks={})))
        (self.layer.parent / 'owner.json').write_text(json.dumps(dict(status='complete', generation='core')))

        def publish(payload):
            frontend.write_bytes(payload)
            item = dict(filename=frontend.name, sha256=hashlib.sha256(payload).hexdigest())
            (self.work / '.repo-producers.json').write_text(json.dumps(dict(packages={name: item})))
            return item

        def receipt(packages):
            self.layer.write_text(json.dumps(dict(root_generation_id='core', root_tools={},
                                                  overlay_packages=packages)))

        stamp = self.compiler.read_bytes()
        first = publish(b'frontend')
        receipt({})
        self.recipe('Build/Compile:=true')
        core = self.make()
        publish(b'new frontend')
        self.assertEqual(self.make(), core)
        self.recipe('NATIVE_TOOL_DEPENDS:=gcc-gfortran\nBuild/Compile:=true')
        publish(b'frontend')
        receipt({name: first})
        consumer = self.make()
        self.assertEqual(self.make(), consumer)
        second = publish(b'new frontend')
        rebuilt = self.make()
        self.assertGreater(rebuilt, consumer)
        receipt({name: second})
        self.assertEqual(self.make(), rebuilt)
        self.assertEqual(self.compiler.read_bytes(), stamp)

    def test_overlay_can_upgrade_a_root_tool(self):
        self.recipe('NATIVE_TOOL_DEPENDS:=generator helper\nBuild/Compile:=true')
        root = self.work / 'root.json'
        repo = self.work / '.repo-producers.json'
        file = self.work / 'generator-2.apk'
        file.write_bytes(b'overlay')
        base = dict(filename='generator-1.apk', sha256='a' * 64)
        helper = dict(filename='helper-1.apk', sha256='b' * 64)
        installed = dict(generator=base, helper=helper)
        actual = dict(filename=file.name, sha256=hashlib.sha256(file.read_bytes()).hexdigest())
        root.write_text(json.dumps(dict(generation_id='one', installed_apks=installed)))
        repo.write_text(json.dumps(dict(packages=dict(generator=actual))))
        owner = self.layer.parent / 'owner.json'
        owner.write_text(json.dumps(dict(status='complete', generation='one')))
        self.layer.write_text(json.dumps(dict(root_generation_id='one',
                                              root_tools=dict(helper=dict(apk=helper)),
                                              overlay_packages=dict(generator=actual))))
        before = self.make()
        self.assertEqual(self.make(), before)
        # An old receipt still knows its tool base after a UAPI-only update.
        root.write_text(json.dumps(dict(generation_id='headers', tool_generation_id='one', installed_apks=installed)))
        self.assertEqual(self.make(), before)
        # A newer receipt can span another UAPI-only refresh of the same tools.
        receipt = json.loads(self.layer.read_text())
        receipt.update(root_generation_id='headers', tool_generation_id='one')
        self.layer.write_text(json.dumps(receipt))
        owner.write_text(json.dumps(dict(status='complete', generation='headers')))
        root.write_text(json.dumps(dict(generation_id='newer', tool_generation_id='one', installed_apks=installed)))
        self.assertEqual(self.make(), before)
        file.write_bytes(b'changed')
        self.assertGreater(self.make(), before)
        file.write_bytes(b'overlay')
        before = self.make()
        repo.write_text(json.dumps(dict(packages=dict(generator=base))))
        self.assertGreater(self.make(), before)
        repo.write_text(json.dumps(dict(packages=dict(generator=actual))))
        before = self.make()
        root.write_text(json.dumps(dict(generation_id='two', installed_apks=installed)))
        self.assertGreater(self.make(), before)
        root.write_text(json.dumps(dict(generation_id='one', installed_apks=installed)))
        before = self.make()
        ambiguous = json.loads(self.layer.read_text())
        ambiguous['root_tools']['generator'] = dict(apk=base)
        self.layer.write_text(json.dumps(ambiguous))
        self.assertGreater(self.make(), before)


if __name__ == '__main__':
    unittest.main()
