#!/usr/bin/env python3
"""Negative controls for the host-GCC bootstrap acceptance checks."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from native_build.bootstrap import gcc16, gcc16_tools
from native_build.compat import load_script, native_seed as seed
from native_build.paths import find_host_apk

audit = load_script('native-batch-audit')
migration = load_script('verify-bootstrap-migration')


class HostGccAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_gcc16_stage1_requires_both_toolchains_and_unchanged_paths(self):
        driver = self.root / 'driver'
        (driver / 'startup').mkdir(parents=True)
        (driver / 'bin').mkdir()
        for name in ('adalib', 'adainclude'):
            (driver / 'startup' / name).symlink_to(Path('..') / gcc16_tools.PRIVATE / name)
        header = b'\x7fELF\x02\x01' + bytes(12) + b'\x3e\x00'
        for name in gcc16_tools.TOOLS:
            wrapper = driver / 'bin' / name
            wrapper.touch(mode=0o755)
            wrapper.with_suffix('.elf').write_bytes(header)
        with patch.object(subprocess, 'check_output', return_value=''):
            for name in ('gnat1', 'gnatbind', 'gnatlink', 'gdc', 'd21'):
                wrapper = driver / 'bin' / name
                wrapper.unlink()
                with self.assertRaisesRegex(ValueError, name):
                    gcc16_tools.verify(driver, self.root)
                wrapper.touch(mode=0o755)
            for name in ('adainclude/system.ads', 'adalib/libgnat.a', 'include/d/object.d', 'libgphobos.a'):
                entry = driver / gcc16_tools.PRIVATE / name
                entry.parent.mkdir(parents=True, exist_ok=True)
                entry.touch()
            (self.root / 'usr/include/gnu').mkdir(parents=True)
            (self.root / 'usr/include/gnu/stubs-32.h').touch()
            with self.assertRaisesRegex(ValueError, 'lib-names-32'):
                gcc16_tools.verify(driver, self.root)
            (self.root / 'usr/include/gnu/lib-names-32.h').touch()
            (driver / 'startup/32').mkdir()
            (driver / 'startup/32/Scrt1.o').symlink_to('/usr/lib/Scrt1.o')
            with self.assertRaisesRegex(ValueError, 'i686 glibc startup'):
                gcc16_tools.verify(driver, self.root)
            (driver / 'startup/adalib').unlink()
            (driver / 'startup/adalib').symlink_to('/usr/lib')
            with self.assertRaisesRegex(ValueError, 'GNAT startup'):
                gcc16_tools.verify(driver, self.root)

    def test_gcc16_stage1_lock_rejects_missing_rpm(self):
        data = gcc16_tools.sources(SCRIPTS.parent)
        self.assertEqual(len(data), 12)
        data.pop(next(name for name in data if name.startswith('gcc-gdc-')))
        lock = self.root / gcc16_tools.LOCK
        lock.parent.mkdir(parents=True)
        lock.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'package set'):
            gcc16_tools.sources(self.root)

    def test_gcc16_signature_must_cover_the_locked_key_and_payload(self):
        fpr = 'A' * 40
        with patch.object(subprocess, 'run'), patch.object(subprocess, 'check_output') as query:
            for key, signature in [('B' * 40, fpr), (fpr, 'B' * 40), (fpr, ''), (fpr, fpr[-16:])]:
                query.side_effect = [key + ' Fedora 45', 'gcc.src.rpm:\n'
                                     f'Header OpenPGP signature, key fingerprint: {signature}: OK\n'
                                     'Header SHA256 digest: OK\nPayload SHA256 digest: OK\n']
                with self.subTest(key=key, signature=signature), self.assertRaises(RuntimeError):
                    gcc16.check_signature('gcc.src.rpm', self.root, 'pubkey', fpr)

    def test_gcc16_missing_or_corrupt_member(self):
        lock = {}
        for name in gcc16.MEMBERS:
            file = self.root / name
            file.write_text(name)
            lock[name] = dict(file=name, sha256=seed.sha256_file(file))
        archive = self.root / 'gcc'
        archive.write_text('corrupt')
        with self.assertRaisesRegex(RuntimeError, 'mismatched GCC source'):
            gcc16.check_members(self.root, lock, [])
        archive.unlink()
        with self.assertRaisesRegex(RuntimeError, 'missing GCC SRPM member'):
            gcc16.check_members(self.root, lock, [])

    def test_gcc16_strict_patch(self):
        delta = self.root / 'change.patch'
        delta.write_text('--- a/test\n+++ b/test\n@@ -1,3 +1,3 @@\n one\n-two\n+changed\n three\n')
        row = dict(cwd='.', strip=1, offsets=[], file=delta.name, sha256=seed.sha256_file(delta))
        target = self.root / 'test'
        for case, data in [('offset', 'zero\none\ntwo\nthree\n'), ('fuzz', 'wrong\ntwo\nthree\n'),
                           ('reverse', 'one\nchanged\nthree\n')]:
            target.write_text(data)
            with self.subTest(case=case), self.assertRaises(RuntimeError):
                gcc16.apply_patch(self.root, row, delta)
        target.write_text('one\ntwo\nthree\n')
        gcc16.apply_patch(self.root, row, delta)
        self.assertEqual(target.read_text(), 'one\nchanged\nthree\n')

    def test_gcc16_series(self):
        series = json.loads((SCRIPTS.parent / gcc16.FEED / 'gcc16-series.json').read_text())
        gcc16.validate_series(series)
        common = gcc16.selected(series, 'm1')
        self.assertEqual(gcc16.selected(series, 'm2'), [*common, series[-1]])
        ids = {r['id'] for r in common}
        self.assertTrue({'5', '6', '50', '990', '991'} <= ids)
        self.assertFalse({'7', '100', 'handoff'} & ids)
        for bad in ([series[1], series[0], *series[2:]], [series[0], *series],
                    [row for row in series if row['id'] != '50'],
                    [row | {'condition': 'rhel>=9'} if row['id'] == '6' else row for row in series]):
            with self.assertRaises(RuntimeError):
                gcc16.validate_series(bad)

    def test_gcc16_m1_uses_verified_tree_without_downloading_a_tarball(self):
        bootstrap = load_script('native-host-gcc').Bootstrap
        builder = bootstrap.__new__(bootstrap)
        builder.repo = builder.output = self.root
        builder.inputs_file = self.root / 'inputs'
        builder.sources = {}
        builder.inputs = Mock(return_value=(
            dict(PKG_NAME='gcc', PKG_VERSION=gcc16.VERSION, PKG_SOURCE='gcc.tar.xz'),
            dict(sources={'version': gcc16.VERSION})))
        with patch.object(gcc16, 'prepare', return_value=dict(sources={'version': gcc16.VERSION})) as prepare:
            self.assertEqual(builder.unpack(None), self.root / 'sources/gcc')
            prepare.assert_called_once_with(self.root, self.root / 'dl', self.root / 'sources/gcc', 'm1')
            with self.assertRaises(RuntimeError):
                builder.unpack(None, patches=False)
            self.assertTrue((self.root / 'gcc16-source.json').is_file())

    def test_build_python_checks_extensions_with_sysroot_loader(self):
        bootstrap_type = load_script('native-host-gcc').Bootstrap
        builder = bootstrap_type.__new__(bootstrap_type)
        builder.output = builder.logs = self.root
        builder.sysroot = self.root / 'sysroot'
        builder.jobs = 2
        builder.unpack = Mock(return_value=self.root / 'python')
        builder.run = Mock()
        builder.install_python_runtime = Mock()
        builder.python()
        commands = [call.args[1] for call in builder.run.call_args_list if call.args[1][0] == 'make']
        self.assertEqual(len(commands), 2)
        for command in commands:
            self.assertIn('RUNSHARED=/bootstrap/sysroot/usr/lib/ld-linux-x86-64.so.2 '
                          '--library-path /bootstrap/sysroot/usr/lib', command)
        builder.install_python_runtime.assert_called_once_with(builder.sysroot)

    def test_m1_copies_only_build_python_runtime(self):
        bootstrap_type = load_script('native-host-gcc').Bootstrap
        builder = bootstrap_type.__new__(bootstrap_type)
        builder.output = self.root
        source = self.root / 'python-install/usr'
        for path in ('bin/python3.14', 'bin/python3-config', 'include/python3.14/Python.h',
                     'lib/libpython3.14.a', 'lib/python3.14/json/__init__.py',
                     'lib/python3.14/lib-dynload/_hashlib.so',
                     'lib/python3.14/config-3.14/Makefile', 'share/man/man1/python3.14.1'):
            file = source / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        (source / 'bin/python3').symlink_to('python3.14')
        for name in ('sysroot', 'm2-tools-root'):
            target = self.root / name
            builder.install_python_runtime(target)
            installed = {file.relative_to(target).as_posix() for file in target.rglob('*') if file.is_file()}
            self.assertEqual(installed, {'usr/bin/python3', 'usr/bin/python3.14',
                                         'usr/lib/python3.14/json/__init__.py',
                                         'usr/lib/python3.14/lib-dynload/_hashlib.so'})
            self.assertEqual((target / 'usr/bin/python3').readlink(), Path('python3.14'))

    def test_stage1_handoff_rejects_missing_or_replaced_runtime(self):
        handoff = load_script('native-stage1-handoff')
        (self.root / 'stage_current').write_text('stage1')
        receipt = self.root / 'receipt.json'
        with self.assertRaisesRegex(ValueError, 'missing required outputs'):
            handoff.inventory(self.root)
        for name in handoff.REQUIRED:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'example')
            path.chmod(0o755)
        receipt.write_text(json.dumps({'stage1_files': handoff.inventory(self.root)}))
        handoff.verify(self.root, receipt)
        runtime = self.root / handoff.TARGET / 'libgcc/libgcc.a'
        extra = runtime.with_name('unrecorded.o')
        extra.write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError, 'unrecorded.o'):
            handoff.verify(self.root, receipt)
        extra.unlink()
        runtime.write_bytes(b'replacement')
        with self.assertRaisesRegex(ValueError, 'libgcc.a'):
            handoff.verify(self.root, receipt)

    def test_stage1_resume_after_rotation(self):
        from native_build.bootstrap.gcc import resume_stage1_handoff

        handoff = load_script('native-stage1-handoff')
        build = self.root / 'stages/m2-final/build_dir/gcc-16.2.1-build'
        layer = self.root / 'layers/m2-stage1-crt'
        upper = layer / 'upper'
        upper.mkdir(parents=True)
        for name in handoff.REQUIRED:
            file = build / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch(mode=0o755)
        link = build / 'gcc/front.h'
        link.symlink_to('header.h')
        current = build / 'stage_current'
        current.write_text('stage1')
        self.assertIsNone(resume_stage1_handoff(self.root, gcc16.VERSION))
        (layer / 'inputs.json').write_text(json.dumps({
            'stage1_files': handoff.inventory(build), 'layer_sha256': seed.compute_tree_sha256(upper)}))
        for component in ('gcc', handoff.TARGET):
            (build / component).rename(build / ('prev-' + component))
        current.write_text('stage2')
        self.assertEqual(resume_stage1_handoff(self.root, gcc16.VERSION), upper)
        link = build / 'prev-gcc/front.h'
        link.unlink()
        link.symlink_to('replacement.h')
        with self.assertRaisesRegex(ValueError, 'front.h'):
            resume_stage1_handoff(self.root, gcc16.VERSION)
        link.unlink()
        link.symlink_to('header.h')
        (build / 'prev-gcc/lto1').unlink()
        with self.assertRaisesRegex(ValueError, 'lto1'):
            resume_stage1_handoff(self.root, gcc16.VERSION)

    def test_stage1_source_link_matches_outside_the_build_namespace(self):
        handoff = load_script('native-stage1-handoff')
        source = self.root / 'gcc-15'
        source.mkdir()
        header = source / 'sample.h'
        header.write_text('initial')
        build = self.root / 'gcc-15-build'
        build.mkdir()
        (build / 'stage_current').write_text('stage1')
        for name in handoff.REQUIRED:
            file = build / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch(mode=0o755)
        (build / 'gcc/sample.h').symlink_to('/work/src/sample.h')
        inventory = handoff.inventory(build)
        self.assertEqual(inventory['gcc/sample.h'], {'link': '/work/src/sample.h', 'source_sha256': handoff.checksum(header)})
        receipt = self.root / 'manifest'
        receipt.write_text(json.dumps({'stage1_files': inventory}))
        header.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'gcc/sample.h'):
            handoff.verify(build, receipt)

    def test_gcc16_diagnostic_example_is_not_a_build_path(self):
        header = self.root / 'context.h'
        example = ('In file included from "/usr/local/include/curses.h:5:\n'
                   '       from "/home/example/src/nifty_printer.h:56:')
        for name in ('diagnostic.h', 'diagnostics/context.h', 'unrelated.h'):
            rel = 'gcc.apk:/usr/lib/gcc/target/16/plugin/include/' + name
            for extra in ('', '\n#include "/home/example/src/real.h"'):
                header.write_text('/* ' + example + ' */' + extra)
                problems = []
                audit.scan_payload(header, rel, (), problems, {}, {})
                self.assertEqual(bool(problems), bool(extra) or name == 'unrelated.h')

    def test_metadata_and_independent_baseline_checks(self):
        metadata = self.root / 'probe.pc'
        metadata.write_text(f'prefix={self.root}/host-only\n')
        problems = []
        audit.scan_payload(metadata, 'fixture.apk:/usr/lib/pkgconfig/probe.pc',
                           (bytes(self.root),), problems, {}, {})
        self.assertEqual(problems, ['fixture.apk:/usr/lib/pkgconfig/probe.pc: host or build path in installed metadata'])
        script = self.root / 'tool'
        script.write_text('#!/bin/sh\nexec /work/src/bin/helper "$@"\n')
        problems = []
        audit.scan_payload(script, 'fixture.apk:/usr/bin/tool', (), problems, {}, {})
        self.assertEqual(problems, ['fixture.apk:/usr/bin/tool: host or build path in installed script'])
        args = argparse.Namespace(repo=self.root / 'checkout', root_dir=self.root / 'root',
                                  m2_dir=self.root / 'candidate-m2')
        with self.assertRaisesRegex(RuntimeError, 'reference points to the candidate'):
            migration.verify_baseline(self.root, args, '/unused')
        args.root_dir = self.root / 'candidate'
        with self.assertRaises(FileNotFoundError):
            migration.verify_baseline(self.root, args, '/unused')

    def test_removed_signed_sibling_remains_in_old_abi(self):
        apk = find_host_apk(SCRIPTS.parent)
        old = self.root / 'old'
        old.mkdir()
        keys = self.root / 'keys'
        keys.mkdir()
        private = self.root / 'key.pem'
        subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', private], check=True)
        subprocess.run(['openssl', 'pkey', '-in', private, '-pubout', '-out', keys / 'test.pem'], check=True)
        payload = self.root / 'payload'
        lib = payload / 'usr/lib'
        lib.mkdir(parents=True)
        present = old / 'group-1-r1.apk'
        absent = old / 'group-runtime-1-r1.apk'

        def package(name, output):
            subprocess.run([apk, 'mkpkg', '--info', f'name:{name}', '--info', 'version:1-r1',
                            '--info', 'origin:group', '--info', 'arch:x86_64', '--files', payload,
                            '--sign-key', private, '--output', output], check=True)

        package('group', present)
        source = self.root / 'fixture.c'
        source.write_text('int fixture(void) { return 1; }\n')
        subprocess.run(['cc', '-shared', '-fPIC', source, '-Wl,-soname,libfixture.so.1',
                        '-o', lib / 'libfixture.so.1'], check=True)
        package('group-runtime', absent)
        subprocess.run([apk, 'mkndx', '--keys-dir', keys, '--sign-key', private,
                        '--output', old / 'packages.adb', present, absent], check=True)
        proof = migration.signed_library_abi(apk, old, keys, [present], keys)
        self.assertTrue(proof[absent.name + '/libfixture.so.1']['missing_soname'])

    def test_apk_filenames_keep_numeric_name_components(self):
        for filename, name in (('libpcre2-16-10.49-r1.apk', 'libpcre2-16'),
                               ('liblz4-1-1.11.1-r1.apk', 'liblz4-1'), ('accel-support-1.apk', 'accel-support')):
            self.assertEqual(seed.apk_package_name(filename), name)

    def test_historical_manifest_cannot_satisfy_host_gcc(self):
        (self.root / seed.MANIFEST_NAME).write_text(json.dumps({'stage': 'm1'}))
        errors = seed.verify_host_gcc_seed(self.root, self.root / 'config')
        self.assertEqual(len(errors), 2)
        self.assertIn(seed.HOST_GCC_M2_MANIFEST, errors[0])
        self.assertIn(seed.HOST_GCC_M3_MANIFEST, errors[1])


if __name__ == '__main__':
    unittest.main()
