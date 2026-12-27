#!/usr/bin/env python3
"""Host unit tests for M2-A native_flags profiles, native-run extensions, and native-pkg.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from native_test import HOST_BIN


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))

import native_flags  # noqa: E402
from native_build.compat import load_script, native_seed
from native_build.m2 import toolchain
from native_build.runner.sandbox import parse_bind_spec

native_pkg = load_script('native-pkg')
elf_abi = load_script('elf-abi')
native_compile_cache = load_script('native-compile-cache')


class TestNativeCompileReuse(unittest.TestCase):
    def recipe_inputs(self, work, recipe, *args):
        mkhash = HOST_BIN / 'mkhash'
        if not mkhash.is_file():
            self.skipTest('requires the native-host mkhash')
        config = work / 'config'
        config.write_text('CONFIG_USE_APK=y\nCONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n')
        output = work / 'inputs'
        subprocess.run(['make', '-rs', '-C', REPO_ROOT / recipe, f'TOPDIR={REPO_ROOT}', f'MKHASH={mkhash}',
                        f'BUILD_SUBDIR={recipe}', 'NATIVE_BUILD=1', f'NATIVE_WORK_DIR={work}', f'DOTCONFIG={config}',
                        'NATIVE_APK_REUSE_INPUTS=1', f'NATIVE_INPUT_OUTPUT={output}', *args, 'native-build-inputs'],
                       check=True)
        return dict(line.split('=', 1) for line in output.read_text().splitlines() if line.startswith('REUSE_'))

    def test_compiler_dependency_follows_selected_split_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            config = work / 'config'
            config.write_text('CONFIG_USE_APK=y\nCONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n')
            compiler = work / 'tmp/.compiler-inputs.stamp'
            compiler.parent.mkdir()
            compiler.touch()
            (work / 'Makefile').write_text("""
include $(TOPDIR)/rules.mk
PKG_NAME:=split
PKG_RELEASE:=1
PKG_SKIP_DOWNLOAD:=1
include $(INCLUDE_DIR)/package.mk
STAMP_PREPARED:=prepared
STAMP_CONFIGURED:=configured
STAMP_CONFIGURED_DEPENDS:=
STAMP_BUILT:=built
Native/CleanBeforeReconfigure:=
Build/Configure:=echo configure >> calls
Build/Compile:=echo compile >> calls
define Package/data
  TITLE:=Data
  PKGARCH:=all
endef
define Package/helper
  TITLE:=Helper
  PKGARCH:=x86_64
endef
Package/data/install:=true
Package/helper/install:=true
$(foreach p,$(ORDER),$(eval $(call BuildPackage,$(p))))
""")
            (work / 'prepared').touch()
            calls = work / 'calls'
            for order in ('data helper', 'helper data'):
                for selected in ('data', 'helper', 'data helper'):
                    with self.subTest(order=order, selected=selected):
                        command = ['make', '-rs', '-C', work, f'TOPDIR={REPO_ROOT}', 'NATIVE_BUILD=1',
                                   f'NATIVE_WORK_DIR={work}', f'DOTCONFIG={config}', f'ORDER={order}',
                                   f'NATIVE_SELECT_PACKAGES={selected}', '-o', 'prepared', 'built']
                        subprocess.run(command, check=True, capture_output=True)
                        calls.unlink(missing_ok=True)
                        subprocess.run([*command, '-W', compiler], check=True, capture_output=True)
                        subprocess.run(command, check=True, capture_output=True)
                        actual = calls.read_text().splitlines() if calls.exists() else []
                        self.assertEqual(actual, ['configure', 'compile'] if 'helper' in selected else [])

    def test_bpftool_verbosity_does_not_change_build_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            def flags(variant, verbose):
                inputs = self.recipe_inputs(Path(tmp), 'package/network/utils/bpftool',
                                            f'BUILD_VARIANT={variant}', f'OPENWRT_VERBOSE={verbose}')
                return inputs['REUSE_FLAGS']

            for variant in ('minimal', 'full'):
                self.assertEqual(flags(variant, ''), flags(variant, 's'))
            self.assertNotEqual(flags('minimal', ''), flags('full', ''))

    def test_qt_private_consumers_track_their_development_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            info = work / 'staging_dir/pkginfo'
            info.mkdir(parents=True)
            gui = info / 'qt6base-dev.dev-hash'
            wayland = info / 'qt6waylandclient-dev.dev-hash'
            for stamp in (gui, wayland):
                stamp.write_text('a' * 64 + '\n')
            consumers = ('kwin', 'plasma-integration', 'plasma-workspace', 'layer-shell-qt',
                         'fcitx5-qt', 'kwayland', 'konsole')

            def prepared():
                return {name: self.recipe_inputs(work, 'package/custom/' + name)['REUSE_PREPARED_STAMP']
                        for name in consumers}

            before = prepared()
            moved = work / 'other-build'
            shutil.copytree(work / 'staging_dir', moved / 'staging_dir')
            for name in consumers:
                relocated = self.recipe_inputs(moved, 'package/custom/' + name)['REUSE_PREPARED_STAMP']
                self.assertEqual(Path(before[name]).name, Path(relocated).name, name)
            for stamp, expected in ((gui, {'kwin', 'plasma-integration', 'fcitx5-qt'}),
                                    (wayland, {'plasma-workspace', 'layer-shell-qt', 'fcitx5-qt', 'kwayland'})):
                stamp.touch()
                self.assertEqual(prepared(), before)
                original = stamp.stat()
                stamp.write_text('b' * 64 + '\n')
                os.utime(stamp, ns=(original.st_atime_ns, original.st_mtime_ns))
                after = prepared()
                self.assertEqual({name for name in consumers if before[name] != after[name]}, expected)
                before = after

    def test_default_native_prepare_tracks_content_modes_links_and_dev_graph(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            recipe = work / 'example'
            recipe.mkdir()
            (recipe / 'Makefile').write_text(
                'include $(TOPDIR)/rules.mk\nPKG_NAME:=example\nPKG_RELEASE:=1\n'
                'PKG_SKIP_DOWNLOAD:=1\nNATIVE_DEV_DEPENDS:=sdk-dev\n'
                'include $(INCLUDE_DIR)/package.mk\n'
                'Package/example=TITLE:=example\nPackage/example/install:=true\n'
                '$(eval $(call BuildPackage,example))\n')
            source = recipe / 'input'
            source.write_text('before')
            link = recipe / 'link'
            link.symlink_to('input')
            graph = work / 'tmp/.packageauxvars'
            graph.parent.mkdir()
            graph.write_text('Package/sdk-dev/depends = runtime\n')

            def stamp():
                return self.recipe_inputs(work, recipe, 'CONFIG_PACKAGE_example=y')['REUSE_PREPARED_STAMP']

            initial = stamp()
            source.touch()
            self.assertEqual(stamp(), initial)
            original = source.stat()
            source.write_text('edited')
            os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
            edited = stamp()
            self.assertNotEqual(edited, initial)
            source.chmod(original.st_mode ^ 0o100)
            executable = stamp()
            self.assertNotEqual(executable, edited)
            link.unlink()
            link.symlink_to('other')
            redirected = stamp()
            self.assertNotEqual(redirected, executable)
            graph.write_text('Package/sdk-dev/depends = runtime extra-dev\n')
            self.assertNotEqual(stamp(), redirected)
            graph.write_text('Package/sdk-dev/depends = runtime other-runtime\n')
            self.assertEqual(stamp(), redirected)

    def test_failed_autoreconf_stops_before_cleanup_and_configure(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp)
            (recipe / 'Makefile').write_text(
                'include $(TOPDIR)/rules.mk\n'
                'PKG_NAME:=example\n'
                'PKG_FIXUP:=autoreconf\n'
                'PKG_SKIP_DOWNLOAD:=1\n'
                'include $(INCLUDE_DIR)/package.mk\n'
                'Native/CoreTargets:=\n'
                'Native/RefreshOverlayForBuild:=\n'
                'STAMP_PREPARED:=prepared\n'
                'STAMP_CONFIGURED:=configured\n'
                'STAMP_CONFIGURED_DEPENDS:=\n'
                'Build/Configure:=touch ran-configure\n'
                'Native/CleanBeforeReconfigure:=touch cleaned\n'
                '$(eval $(Build/CoreTargets))\n')
            (recipe / 'prepared').touch()
            command = ['make', '-rs', '-C', recipe, f'TOPDIR={REPO_ROOT}', 'NATIVE_BUILD=1',
                       f'NATIVE_WORK_DIR={recipe}', '-o', 'prepared', 'configured']
            failed = subprocess.run(command + ['NATIVE_PKG_RUN=/bin/false'], capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            markers = [recipe / name for name in ('cleaned', 'ran-configure', 'configured')]
            self.assertFalse(any(path.exists() for path in markers))
            subprocess.run(command + ['NATIVE_PKG_RUN=/bin/true'], check=True)
            self.assertTrue(all(path.exists() for path in markers))

    def test_native_epoch_does_not_depend_on_previous_unpack(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp)
            (recipe / 'Makefile').write_text(
                f'TOPDIR := {REPO_ROOT}\n'
                'include $(TOPDIR)/rules.mk\n'
                'PKG_NAME := example\n'
                'include $(INCLUDE_DIR)/package.mk\n'
                'epoch:\n\t@echo $(lastword $(NATIVE_PKG_RUN))\n')
            (recipe / 'version.date').write_text('1700000000\n')
            build = recipe / 'build_dir/example'
            command = ['make', '-rs', '-C', recipe, 'NATIVE_BUILD=1',
                       f'NATIVE_WORK_DIR={recipe}', 'epoch']
            cold = subprocess.check_output(command, text=True)
            self.assertEqual(cold.strip(), 'SOURCE_DATE_EPOCH=1700000000')
            build.mkdir(parents=True, exist_ok=True)
            (build / 'version.date').write_text('1600000000\n')
            self.assertEqual(subprocess.check_output(command, text=True), cold)
            bootstrap = subprocess.check_output(command + ['NATIVE_BOOTSTRAP_STAGE=m2-final'], text=True)
            self.assertEqual(bootstrap.strip(), 'SOURCE_DATE_EPOCH=1600000000')

    def test_perl_config_time_follows_archive_not_recipe(self):
        recipe = REPO_ROOT / 'feeds/packages/lang/perl'
        if not (recipe / 'Makefile').is_file():
            self.skipTest('requires the packages feed')
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'version.date'
            command = ['sh', '-c', '. "$1" && echo "$cf_time"', 'sh', recipe / 'files/native-config.over']

            def config_time(recipe_epoch):
                return subprocess.check_output(
                    command, cwd=tmp, text=True, stderr=subprocess.PIPE,
                    env={**os.environ, 'SOURCE_DATE_EPOCH': recipe_epoch, 'TZ': 'GMT+8'},
                ).strip()

            archive.write_text('1700000000\n')
            self.assertEqual(config_time('1710000000'), 'Tue Nov 14 22:13:20 UTC 2023')
            self.assertEqual(config_time('1720000000'), 'Tue Nov 14 22:13:20 UTC 2023')
            archive.write_text('1700000001\n')
            self.assertEqual(config_time('1720000000'), 'Tue Nov 14 22:13:21 UTC 2023')
            archive.unlink()
            with self.assertRaises(subprocess.CalledProcessError):
                config_time('1720000000')

    def test_perl_input_hash_skips_independent_module_recipes(self):
        source = REPO_ROOT / 'feeds/packages/lang/perl'
        if not (source / 'Makefile').is_file():
            self.skipTest('requires the packages feed')
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp) / 'relocated'
            module = recipe / 'perl-example'
            module.mkdir(parents=True)
            for name in ('Makefile', 'perlver.mk', 'perlmod.mk'):
                shutil.copyfile(source / name, recipe / name)
            (module / 'Makefile').write_text('before\n')

            def digest():
                return self.recipe_inputs(Path(tmp), recipe, 'CONFIG_PACKAGE_perl=y')['REUSE_PREPARED_STAMP']

            initial = digest()
            (module / 'Makefile').write_text('updated\n')
            (recipe / 'Makefile').touch()
            self.assertEqual(initial, digest())
            (recipe / 'local.patch').write_text('changed\n')
            self.assertNotEqual(initial, digest())

    def test_content_prepare_hash_ignores_touch_and_detects_preserved_mtime_edit(self):
        mkhash = HOST_BIN / 'mkhash'
        if not mkhash.is_file():
            self.skipTest('requires the native-host mkhash')
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp)
            (recipe / 'Makefile').write_text(
                f'MKHASH := {mkhash}\ninclude {REPO_ROOT}/include/depends.mk\n'
                'hash:\n\t@echo $(PKG_FILES_MD5)\n'
            )
            source = recipe / 'source.patch'
            source.write_text('before\n')

            def digest():
                return subprocess.check_output(
                    ['make', '-s', '-C', tmp, 'PKG_PREPARE_CONTENT_HASH=1', 'hash'], text=True,
                ).strip()

            initial = digest()
            stat = source.stat()
            os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000_000))
            self.assertEqual(digest(), initial)
            source.write_text('edited\n')
            os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.assertNotEqual(digest(), initial)
            edited = digest()
            source.rename(recipe / 'renamed.patch')
            self.assertNotEqual(digest(), edited)

    def test_merge_timestamps_and_kernelctl_bytecode_are_not_recipe_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for path, source in (('package/feeds/packages/cargo-c', 'Makefile'),
                                 ('package/custom/openwrt-kernel-upgrade', 'files/kernelctl')):
                with self.subTest(recipe=path):
                    if not (REPO_ROOT / path).is_dir():
                        self.skipTest(f'requires {path}')
                    recipe = work / Path(path).name
                    shutil.copytree(REPO_ROOT / path, recipe, ignore=shutil.ignore_patterns('__pycache__'))

                    def stamp():
                        return self.recipe_inputs(work, recipe)['REUSE_PREPARED_STAMP']

                    before = stamp()
                    target = recipe / source
                    stat = target.stat()
                    os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000_000))
                    if source == 'files/kernelctl':
                        cache = target.parent / '__pycache__'
                        cache.mkdir()
                        (cache / 'kernelctl.pyc').write_bytes(b'generated')
                    self.assertEqual(before, stamp())
                    target.write_bytes(target.read_bytes() + b'\n# source edit\n')
                    os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                    self.assertNotEqual(before, stamp())

    @unittest.skipUnless((REPO_ROOT / 'package/feeds/video/mesa').is_dir(), 'requires the video feed')
    def test_mesa_standalone_vulkan_metadata_and_shared_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            recipe = work / 'mesa'
            shutil.copytree(REPO_ROOT / 'package/feeds/video/mesa', recipe)

            def stamps():
                return {v: self.recipe_inputs(work, recipe, 'BUILD_VARIANT=' + v)['REUSE_PREPARED_STAMP']
                        for v in ('virtualization', 'vulkan')}

            before = stamps()
            declarations = recipe / 'vulkan-packages.mk'
            original = declarations.read_text()
            self.assertIn('@USE_RUST_TOOLCHAIN', original)
            declarations.write_text(original.replace('@USE_RUST_TOOLCHAIN', ''))
            after = stamps()
            self.assertEqual(before['virtualization'], after['virtualization'])
            self.assertNotEqual(before['vulkan'], after['vulkan'])
            (recipe / 'patches/999-test.patch').write_text('changed input\n')
            patched = stamps()
            for variant in after:
                self.assertNotEqual(after[variant], patched[variant])

    def test_signed_outputs_and_overlay_must_match_recorded_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            llvm = root / 'llvm-1-r1.apk'
            tool = root / 'dep-1-r1.apk'
            llvm.write_bytes(b'original')
            tool.write_bytes(b'original')
            source = 'package/feeds/video/llvm'
            ledger = {
                'llvm': {'filename': llvm.name, 'sha256': native_seed.sha256_file(llvm),
                         'track': 'userspace', 'source': source},
                'dep': {'filename': tool.name, 'sha256': native_seed.sha256_file(tool)},
            }
            (root / '.repo-producers.json').write_text(json.dumps({'packages': ledger}))
            (root / 'root.json').write_text(json.dumps({'generation_id': 'root-A'}))
            (root / 'overlay.json').write_text(json.dumps({
                'root_generation_id': 'root-A', 'overlay_packages': {'dep': ledger['dep']},
            }))
            (root / 'llvm.install').write_text('llvm\n')
            (root / 'stamp').mkdir()
            (root / 'stamp/.llvm_installed').touch()
            fields = {
                'REUSE_REPO_DIR': str(root), 'REUSE_ROOT_MANIFEST': str(root / 'root.json'),
                'REUSE_OVERLAY_SOURCES': str(root / 'overlay.json'),
                'REUSE_IMAGE_PACKAGES': 'llvm', 'REUSE_INSTALL_STAMP': str(root / 'llvm.install'),
                'REUSE_APKS': f'llvm:{llvm}', 'REUSE_STAGING_ROOT': str(root),
            }
            record, paths = native_compile_cache.snapshot(source, 'input-hash', fields)
            self.assertEqual(paths, [llvm])
            self.assertEqual(record['apks'], {llvm.name: ledger['llvm']['sha256']})
            for path in (tool, llvm):
                with self.subTest(path=path.name):
                    stat = path.stat()
                    path.write_bytes(b'modified')
                    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                    with self.assertRaises(ValueError):
                        native_compile_cache.snapshot(source, 'input-hash', fields)
                    path.write_bytes(b'original')


class TestNativeFlagsProfiles(unittest.TestCase):
    def setUp(self):
        self.cfg = REPO_ROOT / 'configs/native-seed.config'

    def test_all_four_profiles_valid(self):
        for profile in ('default', 'opt-o3', 'glibc', 'gcc-bootstrap'):
            with self.subTest(profile=profile):
                env = native_flags.derive_native_env(
                    self.cfg, profile=profile, prefix_map_pkg='sample-1.0'
                )
                self.assertEqual(native_flags.validate_native_env(env, profile=profile), [])

        opt_o3 = native_flags.derive_native_env(self.cfg, profile='opt-o3', prefix_map_pkg='zlib-2.3.3')
        self.assertIn('-O3', opt_o3['CFLAGS'])
        self.assertNotIn('-Os', opt_o3['CFLAGS'])
        self.assertIn('-ffile-prefix-map=/work=/usr/src/zlib-2.3.3', opt_o3['CFLAGS'])

        glibc_env = native_flags.derive_native_env(self.cfg, profile='glibc', prefix_map_pkg='glibc-2.44')
        self.assertIn('-O2', glibc_env['CFLAGS'])
        for forbidden in ('-Os', '-fstack-protector', '-D_FORTIFY_SOURCE', '-Werror=format-security'):
            self.assertNotIn(forbidden, glibc_env['CFLAGS'])
        self.assertIn('-Wl,-z,pack-relative-relocs', glibc_env['LDFLAGS'])
        self.assertNotIn('-Wl,-z,now', glibc_env['LDFLAGS'])

        gcc_env = native_flags.derive_native_env(self.cfg, profile='gcc-bootstrap', prefix_map_pkg='gcc-15.3.0')
        for forbidden_key in ('CC', 'CXX', 'CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS'):
            self.assertNotIn(forbidden_key, gcc_env)
        for req_key in (
            'STAGE1_CFLAGS', 'BOOT_CFLAGS', 'BOOT_LDFLAGS',
            'CFLAGS_FOR_TARGET', 'CXXFLAGS_FOR_TARGET', 'LDFLAGS_FOR_TARGET',
        ):
            self.assertIn(req_key, gcc_env)
            self.assertTrue(gcc_env[req_key])
        self.assertIn('-ffile-prefix-map=/work=/usr/src/gcc-15.3.0', gcc_env['BOOT_CFLAGS'])

    def test_profile_specific_rejections(self):
        glibc_env = native_flags.derive_native_env(self.cfg, profile='glibc')
        for bad_flag in ('-Os', '-fstack-protector', '-D_FORTIFY_SOURCE=1', '-Werror=format-security'):
            bad = dict(glibc_env, CFLAGS=glibc_env['CFLAGS'] + ' ' + bad_flag)
            self.assertTrue(native_flags.validate_native_env(bad, profile='glibc'))

        gcc_env = native_flags.derive_native_env(self.cfg, profile='gcc-bootstrap')
        for forbidden_key in ('CC', 'CXX', 'CFLAGS', 'CXXFLAGS', 'LDFLAGS'):
            bad = dict(gcc_env, **{forbidden_key: 'gcc'})
            self.assertTrue(native_flags.validate_native_env(bad, profile='gcc-bootstrap'))
        bad_leak = dict(gcc_env, BOOT_CFLAGS=gcc_env['BOOT_CFLAGS'] + ' -I/home/user/inc')
        self.assertTrue(native_flags.validate_native_env(bad_leak, profile='gcc-bootstrap'))
        bad_specs = dict(gcc_env, CFLAGS_FOR_TARGET=gcc_env['CFLAGS_FOR_TARGET'] + ' -specs=/tmp/x.specs')
        self.assertTrue(native_flags.validate_native_env(bad_specs, profile='gcc-bootstrap'))
        bad_sysroot = dict(gcc_env, BOOT_LDFLAGS=gcc_env['BOOT_LDFLAGS'] + ' -isysroot /tmp/sys')
        self.assertTrue(native_flags.validate_native_env(bad_sysroot, profile='gcc-bootstrap'))

        opt_o3 = native_flags.derive_native_env(self.cfg, profile='opt-o3')
        bad_o3 = dict(opt_o3, CFLAGS=opt_o3['CFLAGS'].replace('-O3', '-Os'))
        self.assertTrue(native_flags.validate_native_env(bad_o3, profile='opt-o3'))

        # P1-1: CPPFLAGS fortify, split '-D _FORTIFY_SOURCE', empty CC in gcc-bootstrap,
        # -Wl,-R / --rpath, and forbidden PATH entries.
        bad_glibc_cpp = dict(glibc_env, CPPFLAGS='-D_FORTIFY_SOURCE=2')
        self.assertTrue(native_flags.validate_native_env(bad_glibc_cpp, profile='glibc'))
        bad_glibc_split = dict(glibc_env, CFLAGS=glibc_env['CFLAGS'] + ' -D _FORTIFY_SOURCE=1')
        self.assertTrue(native_flags.validate_native_env(bad_glibc_split, profile='glibc'))

        bad_gcc_empty_cc = dict(gcc_env, CC='')
        self.assertTrue(native_flags.validate_native_env(bad_gcc_empty_cc, profile='gcc-bootstrap'))

        default_env = native_flags.derive_native_env(self.cfg, profile='default')
        for bad_ld in ('-Wl,-R/tmp/evil', '-Wl,--rpath=/tmp/evil', '-Wl,--rpath-link=/tmp/evil'):
            bad_env = dict(default_env, LDFLAGS=default_env['LDFLAGS'] + ' ' + bad_ld)
            self.assertTrue(native_flags.validate_native_env(bad_env, profile='default'), bad_ld)

        bad_path = dict(default_env, PATH='/work/evil:/usr/bin')
        self.assertTrue(native_flags.validate_native_env(bad_path, profile='default'))


class TestNativePkg(unittest.TestCase):
    def setUp(self):
        self.cfg = REPO_ROOT / 'configs/native-seed.config'

    def test_in_tree_and_out_of_tree_work_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / 'src_pkg'
            bld = base / 'bld_pkg'
            dest = base / 'dest_pkg'
            work_in = base / 'work_in'
            work_out = base / 'work_out'
            src.mkdir()
            work_in.mkdir()
            work_out.mkdir()

            ro_in, rw_in, chdir_in = native_pkg.prepare_work_layout(
                work_dir=work_in, src_dir=src, build_dir=src, destdir=dest, ro_src=False
            )
            self.assertEqual(ro_in, [])
            self.assertEqual(chdir_in, '/work/src')
            self.assertTrue((work_in / 'build').is_symlink())
            self.assertEqual(os.readlink(work_in / 'build'), 'src')
            self.assertIn((src.resolve(), '/work/src'), rw_in)
            self.assertIn((dest.resolve(), '/work/destdir'), rw_in)

            ro_out, rw_out, chdir_out = native_pkg.prepare_work_layout(
                work_dir=work_out, src_dir=src, build_dir=bld, destdir=dest, ro_src=True
            )
            self.assertEqual(ro_out, [(src.resolve(), '/work/src')])
            self.assertIn((bld.resolve(), '/work/build'), rw_out)
            self.assertIn((dest.resolve(), '/work/destdir'), rw_out)
            self.assertEqual(chdir_out, '/work/build')

            with self.assertRaises(ValueError):
                native_pkg.prepare_work_layout(
                    work_dir=work_in, src_dir=src, build_dir=src, ro_src=True
                )

    def test_reject_leaks_and_native_root(self):
        with self.assertRaises(ValueError):
            native_pkg.build_package_env_overrides(
                self.cfg, profile='default', extra_cflags='-I/home/example/staging_dir/include'
            )
        with self.assertRaises(ValueError):
            native_pkg.build_package_env_overrides(
                self.cfg, profile='default', extra_ldflags='-specs=/tmp/bad.specs'
            )
        with self.assertRaises(ValueError):
            native_pkg.build_package_env_overrides(
                self.cfg, profile='gcc-bootstrap', extra_cflags='-O2'
            )

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'src'
            src.mkdir()
            env = dict(os.environ, NATIVE_ROOT='/tmp/evil')
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--src-dir', str(src), '--dry-run', '--', '/usr/bin/true',
                ],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn('NATIVE_ROOT', res.stderr)

    def test_native_run_stage_m2_and_bind_validation(self):
        with self.assertRaises(ValueError):
            parse_bind_spec('/tmp/a:/usr/local')
        with self.assertRaises(ValueError):
            parse_bind_spec('/tmp/a:/work/../etc')

        host_p, sb_p = parse_bind_spec('/tmp/a:/work/src')
        self.assertEqual(sb_p, '/work/src')
        self.assertEqual(host_p, Path('/tmp/a').resolve())

        res = subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / 'native-run.py'),
                '--stage', 'm2', '--dry-run',
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn('stage=m2', res.stdout)

        # P2-1: --root after '--' belongs to sandbox command, must not be rejected.
        res_after = subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / 'native-run.py'),
                '--stage', 'm1', '--dry-run', '--', '/usr/bin/echo', '--root', '/work/x',
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(res_after.returncode, 0, res_after.stderr)

        res_before = subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / 'native-run.py'),
                '--stage', 'm1', '--root', '/tmp/evil', '--dry-run',
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(res_before.returncode, 2)

    def test_verify_m2_root_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            m2_dir = Path(tmp)
            root_dir = m2_dir / toolchain.M2_ROOT_NAME
            (root_dir / 'usr/bin').mkdir(parents=True)
            (root_dir / 'usr/sbin').mkdir(parents=True)
            (root_dir / 'usr/lib/apk/db').mkdir(parents=True)
            (root_dir / 'etc/apk/keys').mkdir(parents=True)
            (root_dir / 'bin').symlink_to('usr/bin')
            (root_dir / 'sbin').symlink_to('usr/sbin')
            (root_dir / 'lib').symlink_to('usr/lib')
            (root_dir / 'lib64').symlink_to('usr/lib')
            (root_dir / 'usr/lib64').symlink_to('lib')
            (root_dir / 'usr/bin/bash').write_text('#!/bin/sh\n')
            (root_dir / 'usr/bin/sh').symlink_to('bash')
            (root_dir / 'etc/apk/arch').write_text('x86_64\n')
            (root_dir / 'etc/apk/world').write_text('')
            pub = root_dir / 'etc/apk/keys/public-key.pem'
            pub.write_text('-----BEGIN PUBLIC KEY-----\ntest\n-----END PUBLIC KEY-----\n')
            (root_dir / 'usr/lib/apk/db/installed').write_text('')

            manifest = {
                'stage': 'm2',
                'public_key_sha256': native_seed.sha256_file(pub),
                'root_tree_sha256': native_seed.compute_tree_sha256(root_dir),
                'compare_evidence': 'forged',
                'apks': {},
            }
            (m2_dir / toolchain.M2_MANIFEST_NAME).write_text(json.dumps(manifest))

            # Must not raise AttributeError; must report missing repo/apks/compare_evidence.
            errors = toolchain.verify_m2_root(m2_dir, check_apk_verify=True)
            self.assertTrue(errors)
            joined = '\n'.join(errors)
            self.assertIn('packages.adb', joined)
            self.assertIn('compare_evidence', joined)

            # Tamper: add forbidden /usr/bin/apk and private key.
            (root_dir / 'usr/bin/apk').write_text('x')
            (root_dir / 'etc/private-key.pem').write_text('-----BEGIN PRIVATE KEY-----\n')
            errors2 = toolchain.verify_m2_root(m2_dir, check_apk_verify=False)
            joined2 = '\n'.join(errors2)
            self.assertIn('/usr/bin/apk', joined2)
            self.assertIn('Private key', joined2)
            self.assertIn('hash mismatch', joined2)

    def test_checkout_lock_inheritance_no_deadlock(self):
        root = Path(os.environ.get('NATIVE_ROOT_DIR', REPO_ROOT / 'build_dir/native-root'))
        manifest = Path(os.environ.get('NATIVE_ROOT_MANIFEST', REPO_ROOT / 'build_dir/native-root.manifest.json'))
        if not root.is_dir():
            self.skipTest('Native build root is not installed')
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'src'
            src.mkdir()
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'checkout-lock.py'),
                    '--tree', str(REPO_ROOT), '--',
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--repo', str(REPO_ROOT), '--root-dir', str(root), '--root-manifest', str(manifest),
                    '--src-dir', str(src), '--nonblocking', '--', '/usr/bin/gcc', '-dumpmachine',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), 'x86_64-openwrt-linux-gnu')

    def test_native_package_mk_pkginfo_abi_and_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = f'm2-test-abi-{os.getpid()}'
            stage_dir = Path(tmp) / stage
            try:
                pkginfo_dir = stage_dir / 'staging_dir/pkginfo'
                pkginfo_dir.mkdir(parents=True, exist_ok=True)
                (pkginfo_dir / 'libgcc.version').write_text('1\n')
                makefile = Path(tmp) / 'test.mk'
                makefile.write_text(
                    f'TOPDIR := {REPO_ROOT}\n'
                    'include $(TOPDIR)/rules.mk\n'
                    'include $(INCLUDE_DIR)/feeds.mk\n'
                    'include $(INCLUDE_DIR)/native-package.mk\n'
                    'show:\n'
                    '\t@echo "ABI=[$(call GetABISuffix,libgcc)]"\n'
                    '\t@echo "PKG_INFO_DIR=$(PKG_INFO_DIR)"\n'
                    '\t@echo "RESIDUALS=[$(PKG_CONFIG)|$(HOSTCC)|$(TARGET_CC)|$(M4)|$(BISON_PKGDATADIR)|$(CONFIGURE_CACHE_BASE)]"\n'
                    '\t@echo "RO_ZERO=$(if $(filter 1,$(NATIVE_RO_SRC)),YES,NO)"\n'
                )
                res = subprocess.run(
                    [
                        'make', '-s', '-f', str(makefile), 'show',
                        'NATIVE_BUILD=1', f'NATIVE_WORK_DIR={stage_dir}', 'NATIVE_RO_SRC=0',
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn('ABI=[1]', res.stdout)
                self.assertIn('RESIDUALS=[|||||]', res.stdout)
                self.assertIn('RO_ZERO=NO', res.stdout)

                # Reject cross staging_dir in NATIVE_ELF_ABI_BOOTSTRAP_ROOT
                res_bad = subprocess.run(
                    [
                        'make', '-s', '-f', str(makefile), 'show',
                        'NATIVE_BUILD=1', f'NATIVE_WORK_DIR={stage_dir}',
                        'NATIVE_ELF_ABI_BOOTSTRAP_ROOT=/tmp/staging_dir/toolchain-x86_64',
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(res_bad.returncode, 0)
                self.assertIn('NATIVE_ELF_ABI_BOOTSTRAP_ROOT', res_bad.stderr)
            finally:
                if stage_dir.exists():
                    subprocess.run(['rm', '-rf', str(stage_dir)], check=False)

    def test_elf_abi_merged_usr_bootstrap_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            merged = Path(tmp) / 'merged'
            (merged / 'usr/lib').mkdir(parents=True)
            (merged / 'lib').symlink_to('usr/lib')
            self.assertTrue(elf_abi._is_merged_usr_root(merged))

            sysroot = Path(tmp) / 'sysroot'
            (sysroot / 'lib').mkdir(parents=True)
            self.assertFalse(elf_abi._is_merged_usr_root(sysroot))

    def test_env_list_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'src'
            src.mkdir()
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--src-dir', str(src),
                    '--env-list', "PKGVERSION='OpenWrt GCC 15.3.0' FOO=bar",
                    '--dry-run', '--', '/usr/bin/true',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("'PKGVERSION=OpenWrt GCC 15.3.0'", res.stdout)
            self.assertIn('FOO=bar', res.stdout)

    def test_extra_ro_bind_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src'
            shim = root / 'shim'
            src.mkdir()
            shim.mkdir()

            res_ok = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--src-dir', str(src),
                    '--extra-ro-bind', f'{shim}:/work/m1-crt-shim',
                    '--dry-run', '--', '/usr/bin/true',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
            self.assertIn(f'--ro-bind-src {shim.resolve()}:/work/m1-crt-shim', res_ok.stdout)

            res_conflict = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--src-dir', str(src),
                    '--extra-ro-bind', f'{shim}:/work/src',
                    '--dry-run', '--', '/usr/bin/true',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertNotEqual(res_conflict.returncode, 0)
            self.assertIn('reserved', res_conflict.stderr)

            res_escape = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-pkg.py'),
                    '--src-dir', str(src),
                    '--extra-ro-bind', f'{shim}:/usr/lib',
                    '--dry-run', '--', '/usr/bin/true',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertNotEqual(res_escape.returncode, 0)

            # Direct prepare_work_layout() calls must also reject host escapes and traversal
            # without creating any path outside work_dir.
            work_dir = root / 'work'
            work_dir.mkdir()
            evil_target = root / 'evil-host-escape'
            for bad_sb in (
                str(evil_target),
                '/work',
                f'/work/../{evil_target.name}',
                f'/work/a/../../{evil_target.name}',
                '/work/src',
                '/work/build/sub',
            ):
                with self.assertRaises(ValueError, msg=f'expected rejection for {bad_sb!r}'):
                    native_pkg.prepare_work_layout(
                        work_dir=work_dir,
                        src_dir=src,
                        extra_ro_binds=[(shim, bad_sb)],
                    )
            self.assertFalse(evil_target.exists())


if __name__ == '__main__':
    unittest.main()
