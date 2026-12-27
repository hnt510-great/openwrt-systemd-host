#!/usr/bin/env python3
"""Exercise the real Make stamp rules across a PKG_NAME -> recipe migration."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.bootstrap import pipeline


class PackageState(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        (self.work / 'Makefile').write_text(f"""
NATIVE_BUILD:=1
NATIVE_WORK_DIR:=$(CURDIR)
NATIVE_AUTO_INDEX:=0
PKG_NAME:=llvm-project
PKG_DIR_NAME:=llvm
PKG_BUILD_DIR:=$(CURDIR)/objects
PKG_INSTALL_STAMP:=$(CURDIR)/llvm.default.install
STAMP_PREPARED:=$(PKG_BUILD_DIR)/.prepared
STAMP_CONFIGURED:=$(PKG_BUILD_DIR)/.configured_abcd
STAMP_BUILT:=$(PKG_BUILD_DIR)/.built
include {ROOT}/include/native-package.mk
include {ROOT}/include/native-package.mk
IPKGS:=llvm
$(eval $(call Native/CompilerDependency,llvm))
$(eval $(call Native/CoreTargets))
.PHONY: FORCE compile
compile: $(STAMP_BUILT)
$(STAMP_CONFIGURED): $(STAMP_PREPARED)
	@echo configure >> calls
	@touch $@
$(STAMP_BUILT): $(STAMP_CONFIGURED)
	@echo compile >> calls
	@touch $@
""")
        self.old = self.work / 'pkg-state/llvm-project'
        self.new = self.work / 'pkg-state/llvm'
        self.objects = self.work / 'objects'
        self.objects.mkdir()
        self.make('PKG_DIR_NAME=llvm-project', str(self.old / 'flags.stamp'))
        for i, path in enumerate((self.objects / '.prepared', self.old / 'flags.stamp',
                                  self.old / 'configured.seen', self.objects / '.configured_abcd',
                                  self.objects / '.built', self.old / 'published.stamp',
                                  self.work / 'llvm.default.install')):
            path.touch()
            os.utime(path, (10000 + i, 10000 + i))

    def make(self, *args):
        subprocess.run(['make', '-sr', *args], cwd=self.work, check=True, capture_output=True)

    def test_migrate_only_identical_flags(self):
        self.make('compile')
        self.make('compile')
        self.assertFalse((self.work / 'calls').exists())
        self.assertEqual((self.new / 'flags.stamp').stat().st_mtime_ns, (self.old / 'flags.stamp').stat().st_mtime_ns)
        self.assertFalse((self.new / 'published.stamp').exists())
        self.make('compile', 'NATIVE_EXTRA_CFLAGS=-O3')
        self.assertEqual((self.work / 'calls').read_text().splitlines(), ['configure', 'compile'])

    def test_changed_flags(self):
        self.make('compile', 'NATIVE_EXTRA_CFLAGS=-O2')
        self.assertTrue((self.work / 'calls').exists())

    def test_newer_toolchain(self):
        (self.work / 'tmp').mkdir()
        (self.work / 'tmp/.compiler-inputs').touch()
        self.make('compile')
        self.assertTrue((self.work / 'calls').exists())

    def compiler(self):
        root = self.work / pipeline.m2.M2_ROOT_NAME
        for name in ('bin/cpp', 'bin/gcc-ar', 'bin/gcc-nm', 'bin/gcc-ranlib', 'bin/gcov',
                     'bin/gcov-tool', 'bin/gcov-dump', 'bin/lto-dump', 'lib/bfd-plugins/liblto_plugin.so',
                     'bin/gcc', 'bin/g++', 'bin/as', 'bin/ld', 'bin/ar', 'bin/ranlib',
                     'bin/nm', 'bin/objcopy', 'bin/strip', 'lib/libc.so.6', 'lib/libgcc_s.so.1',
                     'lib/libstdc++.so.6', 'include/stdio.h', 'libexec/gcc/cc1',
                     'lib/gcc/x86/15/plugin/plugin.la', 'lib/gcc/x86/15/plugin/plugin.so'):
            path = root / 'usr' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        return root

    def inventory(self, identity):
        (self.work / pipeline.m2.M2_MANIFEST_NAME).write_text(json.dumps(
            dict(apks={'linux-uapi-headers-1.apk': 'sha'}, root_tree_sha256=identity)))
        with patch.object(pipeline, 'apk_header_paths', return_value=[]):
            pipeline.write_compiler_inputs(self.work, self.work, host_apk=Path('apk'))

    def test_compiler_tools_and_repo_only_payload(self):
        root = self.compiler()
        self.inventory('core')
        stamp = self.work / 'tmp/.compiler-inputs.stamp'
        before = stamp.read_bytes()
        (self.work / 'optional.apk').write_bytes(b'new frontend')
        self.inventory('core')
        self.assertEqual(stamp.read_bytes(), before)
        (root / 'usr/bin/gcc-ar').write_bytes(b'changed LTO wrapper')
        self.inventory('changed')
        self.assertNotEqual(stamp.read_bytes(), before)

    def test_compiler_metadata_and_plugin(self):
        root = self.compiler()
        self.inventory('old')
        output = self.work / 'tmp/.compiler-inputs'
        stamp = self.work / 'tmp/.compiler-inputs.stamp'
        old = output.read_bytes()
        stamp.unlink()
        os.utime(output, (9000, 9000))
        plugin = root / 'usr/lib/gcc/x86/15/plugin'
        (plugin / 'plugin.la').write_text('corrected metadata')
        self.inventory('new')
        self.assertNotEqual(old, output.read_bytes())
        self.assertEqual(stamp.stat().st_mtime, 9000)
        self.make('compile')
        (plugin / 'plugin.la').unlink()
        self.inventory('removed')
        self.make('compile')
        self.assertFalse((self.work / 'calls').exists())
        (plugin / 'plugin.so').write_text('new binary')
        self.inventory('binary')
        self.make('compile')
        self.inventory('binary')
        self.make('compile')
        self.assertEqual((self.work / 'calls').read_text().splitlines(), ['configure', 'compile'])

    def test_compiler_migration_checks_actual_inputs(self):
        root = self.compiler()
        self.inventory('old')
        (self.work / 'tmp/.compiler-inputs.stamp').unlink()
        os.utime(self.work / 'tmp/.compiler-inputs', (9000, 9000))
        (root / 'usr/include/stdio.h').write_text('new header')
        self.inventory('changed')
        self.make('compile')
        self.assertEqual((self.work / 'calls').read_text().splitlines(), ['configure', 'compile'])

    def test_compiler_migration_rejects_invalid_cache(self):
        self.compiler()
        self.inventory('old')
        (self.work / 'tmp/.compiler-inputs.stamp').unlink()
        output = self.work / 'tmp/.compiler-inputs'
        output.write_text('{')
        os.utime(output, (9000, 9000))
        self.inventory('old')
        self.assertIn('usr/bin/gcc', json.loads(output.read_text()))
        self.make('compile')
        self.assertTrue((self.work / 'calls').exists())

    def test_legacy_checkout_replaced_compiler(self):
        self.compiler()
        self.inventory('current')
        output = self.work / 'tmp/.compiler-inputs'
        stamp = self.work / 'tmp/.compiler-inputs.stamp'
        os.utime(stamp, (9000, 9000))
        other = json.loads(output.read_text())
        other['usr/bin/gcc'] = 'f' * 64
        output.write_text(json.dumps(other))
        (self.work / 'tmp/.compiler-inputs.generation').write_text('legacy')
        self.inventory('current')
        self.make('compile', 'PKGARCH=all')
        self.assertFalse((self.work / 'calls').exists())
        self.make('compile')
        self.assertEqual((self.work / 'calls').read_text().splitlines(), ['configure', 'compile'])

    def test_incomplete_build(self):
        (self.objects / '.built').unlink()
        self.make('compile')
        self.assertEqual((self.work / 'calls').read_text().splitlines(), ['configure', 'compile'])

    def test_other_recipe_owns_old_state(self):
        (self.old / 'objects.json').write_text('{}')
        self.make('compile')
        self.assertTrue((self.work / 'calls').exists())

    def test_another_variant(self):
        self.make('compile', 'BUILD_VARIANT=alternate')
        self.assertTrue((self.work / 'calls').exists())

    def test_later_configuration_of_shared_name(self):
        (self.old / 'configured.seen').touch()
        self.make('compile')
        self.assertTrue((self.work / 'calls').exists())


if __name__ == '__main__':
    unittest.main()
