#!/usr/bin/env python3
"""Exercise the real Make stamp rules across a PKG_NAME -> recipe migration."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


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
