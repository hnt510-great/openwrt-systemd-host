#!/usr/bin/env python3
"""Native Ninja invalidation, generation order and signed development inputs."""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.root import development, metadata
from native_build.runner import ninja_sandbox as sandbox, ninja_state as state


class TestToolSelection(unittest.TestCase):
    def test_cache_does_not_bootstrap_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = Path(tmp) / 'info'
            info.mkdir()
            includes = ROOT / 'include'
            (Path(tmp) / 'linked').symlink_to(includes, target_is_directory=True)
            for name in ('custom_sccache', 'rust', 'llvm', 'application'):
                (info / ('.scan-inputs-' + name)).write_text(f'{includes}/cmake.mk\n')
            (info / '.scan-inputs-custom_lib').write_text(f'{includes}/meson.mk\n')
            rules = """
INCLUDE_DIR := $(CURDIR)/include
package-m := $(TOOL) rust llvm application custom/lib other
package/custom/sccache/compile := package/rust/compile
package/rust/compile := package/llvm/compile
package/llvm/compile := package/rust/compile
include $(INCLUDE_DIR)/native-ninja.mk
package/application/compile: $(package/application/compile)
	@echo app "$$NATIVE_CPP_CACHE_TOOL" $^
package/custom/sccache/compile:
	@echo tool "$$NATIVE_CPP_CACHE_TOOL"
check: package/application/compile
	@echo selected $(native_cache_consumers)
"""

            def check(*args):
                return subprocess.check_output(
                    ['make', '-srR', '-f', '-', 'check', 'TMP_DIR=' + tmp, *args],
                    cwd=ROOT, input=rules, env={'PATH': os.environ['PATH'], 'TMPDIR': tmp}, text=True).splitlines()

            tool = 'TOOL=custom/sccache'
            self.assertEqual(check(tool), ['tool ', 'app sccache package/custom/sccache/compile',
                                           'selected package/application/compile package/custom/lib/compile'])
            self.assertEqual(check(tool, 'INCLUDE_DIR=' + tmp + '/linked'), check(tool))
            for options in ([], [tool, 'NATIVE_CPP_CACHE=0'], [tool, 'NATIVE_KERNEL_PHASE=1'],
                            [tool, 'NATIVE_BOOTSTRAP_STAGE=m1'], [tool, 'NATIVE_ALLOW_M2_EXPERIMENTAL=1']):
                self.assertEqual(check(*options), ['app ', 'selected'])

    def test_parallel_variants_export_cache_only_to_selected_submakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            info = work / 'tmp/info'
            info.mkdir(parents=True)
            (info / '.scan-inputs-custom_app').write_text(f'{ROOT}/include/meson.mk\n')
            for name in ('custom/app', 'custom/sccache', 'helper'):
                package = work / 'package' / name
                package.mkdir(parents=True)
                (package / 'Makefile').write_text(
                    'compile:\n\t@echo "probe $(BUILD_SUBDIR):$(BUILD_VARIANT):$$NATIVE_CPP_CACHE_TOOL"\n')
            rules = """
DEFAULT_SUBDIR_TARGETS := compile
SCRIPT_DIR := $(TOPDIR)/scripts
INCLUDE_DIR := $(TOPDIR)/include
NATIVE_WORK_DIR := $(CURDIR)
TMP_DIR := $(CURDIR)/tmp
NATIVE_BUILD := 1
SUBMAKE := $(MAKE) --no-print-directory
MESSAGE := :
include $(INCLUDE_DIR)/debug.mk
include $(INCLUDE_DIR)/subdir.mk
package-m := custom/app custom/sccache helper
package/builddirs := $(package-m)
package/custom/app/parallel-variants := 1
package/custom/app/variants := small large
package/custom/app/compile := package/helper/compile
include $(INCLUDE_DIR)/native-ninja.mk
$(eval $(call subdir,package))
"""

            def check(target, *options):
                output = subprocess.check_output(
                    ['make', '-srR', '-j4', '-f', '-', 'TOPDIR=' + str(ROOT), target, *options],
                    cwd=work, input=rules, env={'PATH': os.environ['PATH'], 'TMPDIR': tmp}, text=True)
                return sorted(line.removeprefix('probe ') for line in output.splitlines() if line.startswith('probe '))

            both = 'package/custom/app/compile'
            deps = ['package/custom/sccache::', 'package/helper::']
            small = 'package/custom/app:small:sccache'
            large = 'package/custom/app:large:sccache'
            self.assertEqual(check(both), [large, small, *deps])
            self.assertEqual(check(both, 'BUILD_VARIANT=small'), [small, *deps])
            self.assertEqual(check('package/custom/app/large/compile'), [large, *deps])
            self.assertEqual(check(both, 'package/custom/app/variants=', 'package/custom/app/default-variant=large'),
                             [large, *deps])
            self.assertEqual(check(both, 'package/custom/app/variants='), ['package/custom/app::sccache', *deps])
            self.assertEqual(check(both, 'NATIVE_CPP_CACHE=0'),
                             ['package/custom/app:large:', 'package/custom/app:small:', 'package/helper::'])


class TestDevelopment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.files = [{'name': 'feature.h', 'acl': {'mode': 0o644}, 'hash': 'a' * 64},
                      {'name': 'alias.h', 'acl': {'mode': 0o777}, 'target': '00a0' + b'feature.h'.hex()}]

    def inventory(self, variant, name='lib-dev'):
        data = {'paths': [{'name': 'usr/include', 'files': self.files}]}
        sha = variant * 64
        with patch.object(development, 'adbdump_json', return_value=data) as dump:
            for _ in range(2):
                key = development._inventory(self.dir, Path('apk'), Path('dev.apk'), sha)
            self.assertEqual(dump.call_count, 1)
        return {name: dict(apk=sha, manifest=key)}

    def test_shared_inventory_and_delta(self):
        a = self.inventory('1')
        self.files[0]['hash'] = 'b' * 64
        b = self.inventory('2')
        self.assertEqual(development.development_delta(self.dir, a, b), ('', ['/usr/include/feature.h']))
        self.files[1]['target'] = '00a0' + b'other.h'.hex()
        c = self.inventory('3')
        self.assertEqual(development.development_delta(self.dir, b, c)[0], 'link-or-type')
        self.files.pop()
        d = self.inventory('4')
        for pair in [(c, d), (d, c)]:
            self.assertEqual(development.development_delta(self.dir, *pair)[0], 'path-set')
        self.files[0]['acl']['mode'] = 0o600
        e = self.inventory('5')
        self.assertEqual(development.development_delta(self.dir, d, e)[0], 'mode')
        self.assertEqual(development.development_delta(self.dir, e, {})[0], 'provider-set')
        self.assertEqual(development.development_delta(self.dir, e, {'lib-dev': {'apk': 'x'}})[0],
                         'tool-or-runtime:lib-dev')
        changed_abi = {'lib-dev': dict(e['lib-dev'], abi='new')}
        self.assertEqual(development.development_delta(self.dir, e, changed_abi)[0], 'abi:lib-dev')

    def test_manifest_must_match_make_stamp(self):
        root = self.dir / 'idir'
        inc = root / 'usr/include'
        inc.mkdir(parents=True)
        header = inc / 'feature.h'
        header.write_text('feature\n')
        header.chmod(0o644)
        (inc / 'alias.h').symlink_to(header.name)
        self.files[0]['hash'] = state.sha256_file(header)
        expected = metadata.compute_idir_dev_hash(root).strip()
        data = {'paths': [{'name': 'usr/include', 'files': self.files}]}
        packages = {'lib-dev1': dict(version='1-r1', sha256='7' * 64, filename='lib-dev1-1-r1.apk')}
        index = {('lib-dev1', '1-r1'): dict(tags=['openwrt:abiversion=1'])}
        args = self.dir, Path('apk'), self.dir, packages, index
        with patch.object(development, 'adbdump_json', return_value=data):
            selected = development.development_inputs(*args, f'DEV:lib-dev={expected}\n', [])
            self.assertIn('manifest', selected['lib-dev1'])
            with self.assertRaises(ValueError):
                development.development_inputs(*args, 'DEV:lib-dev=wrong\n', [])
            selected = development.development_inputs(*args, f'DEV:lib-dev={expected}\n', ['lib-dev'])
            self.assertNotIn('manifest', selected['lib-dev1'])

    def test_corrupt_inventory_is_rejected_and_regenerated(self):
        a = self.inventory('1')
        b = self.inventory('2')
        (self.dir / ('1' * 64 + '.json')).write_text('{}')
        with self.assertRaises(ValueError):
            development.development_delta(self.dir, a, b)
        self.assertEqual(self.inventory('1'), a)

    def test_unsafe_paths(self):
        with self.assertRaises(ValueError):
            development._payload({'paths': [{'name': '../escape', 'files': self.files}]})


class TestReceipt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name).resolve()
        self.ticket = work / 'tmp/.overlay-example'
        self.source = work / 'build_dir/example'
        self.binary = self.source / 'openwrt-build'
        self.state = work / 'pkg-state/example'
        for p in (self.ticket, self.binary, self.state / 'overlay'):
            p.mkdir(parents=True)
        self.args = argparse.Namespace(
            state=self.state, source=self.source, binary=self.binary.name, prepared=self.source / '.prepared',
            configured=self.source / '.configured', epoch='1', root_manifest=work / 'root.json',
            compiler=work / 'compiler', incremental=True, cache=False, dev_only=True, explain=False,
            triggers='lib.dev-hash FORCE', resume=False)
        for p in (self.args.prepared, self.args.configured, self.args.compiler, self.state / 'flags.stamp',
                  self.state / 'published.stamp', self.binary / '.ninja_log', self.binary / '.ninja_deps',
                  self.binary / 'build.ninja', self.binary / 'a.o', self.source / 'a.c', self.source / '.built',
                  self.ticket / 'state', self.state / 'overlay/.digest'):
            p.touch()
        self.args.root_manifest.write_text('{"generation_id": "gcc"}')
        (self.ticket / 'ninja-inputs.json').write_text('{"dev": {"apk": "hash"}}')
        (self.ticket / 'ninja-report.json').write_text(
            '{"built":true,"compiled":1,"layouts":{"configured":"A","produced":"B"}}')
        (self.state / 'overlay/tool-sources.json').write_text(
            '{"overlay_packages":{"sccache":{"sha256":"verified-sha"}}}')
        (self.state / 'objects.json').write_text('{"current": {"complete": true}}')
        env = patch.dict(os.environ, NATIVE_OVERLAY_TICKET=str(self.ticket))
        env.start()
        self.addCleanup(env.stop)
        state.begin(self.args)
        state.complete(self.ticket, self.state, self.source, True)

    def reason(self):
        with patch.object(state, 'development_delta', return_value=('', ['/usr/include/a.h'])):
            state.begin(self.args)
        return json.loads((self.ticket / 'ninja.json').read_text())['reason']

    def test_only_successful_development_edit_can_move_tree(self):
        self.assertEqual(self.reason(), 'development-files')
        self.assertFalse(self.binary.exists())
        self.assertTrue((self.ticket / 'previous/a.o').is_file())
        state.complete(self.ticket, self.state, self.source, False)
        self.assertFalse((self.state / 'ninja.json').exists())
        self.assertEqual(self.reason(), 'no-receipt')

    def test_failures_and_other_inputs(self):
        self.args.dev_only = False
        self.assertEqual(self.reason(), 'other-input')
        self.args.dev_only = True
        for name, file in (('compiler', self.args.compiler), ('flags', self.state / 'flags.stamp'),
                           ('modified-tree', self.source / 'a.c'), ('modified-tree', self.binary / 'a.o'),
                           ('modified-tree', self.binary / '.ninja_deps')):
            stamp = file.stat().st_mtime_ns
            file.write_text('modified')
            os.utime(file, ns=(stamp, stamp))
            self.assertEqual(self.reason(), name)
            self.assertTrue(self.binary.exists())
            file.write_text('')
        (self.source / '.built').unlink()
        self.assertEqual(self.reason(), 'new-or-incomplete-build')

    def test_reverted_development_change_still_needs_a_real_trigger(self):
        self.args.triggers = 'FORCE'
        state.begin(self.args)
        self.assertTrue(self.binary.is_dir())
        self.args.triggers = 'lib.dev-hash FORCE'
        state.begin(self.args)
        session = json.loads((self.ticket / 'ninja.json').read_text())
        self.assertEqual(session['reason'], 'unchanged-development-files')
        self.assertTrue((self.ticket / 'previous/a.o').exists())

    def test_replaced_development_pch_has_no_local_producer(self):
        for path in ('/usr/include/a.h.gch', '/usr/include/a.h.gch/variant'):
            with self.subTest(path=path), patch.object(state, 'development_delta', return_value=('', [path])):
                state.begin(self.args)
                session = json.loads((self.ticket / 'ninja.json').read_text())
                self.assertEqual(session['reason'], 'development-pch')
                self.assertEqual(session['changes'], [path])
                self.assertTrue(self.binary.is_dir())

    def test_invalid_receipt(self):
        (self.state / 'ninja.json').write_text('{"format":1}')
        self.assertIn('invalid-state', self.reason())
        self.assertTrue(self.binary.exists())

    def test_cache_mount_and_command_scope(self):
        self.args.cache = True
        state.begin(self.args)
        work = self.ticket / 'mount'
        work.mkdir()
        env, ro, rw = {}, [], []
        command, private = state.prepare_command(self.ticket, self.source, work,
            ['/usr/bin/meson', 'setup', '/work/src/openwrt-build', '/work/src'], env, ro, rw)
        self.assertTrue(private)
        self.assertIn('--native-file=/work/ninja-native.ini', command)
        self.assertEqual(json.loads((work / 'ninja-session.json').read_text())['launcher_dir'],
                         '/work/src/openwrt-build')
        self.assertEqual(env['SCCACHE_DIRECT'], 'false')
        self.assertNotIn('CC', env)
        self.assertEqual(rw, [(self.state / 'cpp-cache', '/work/ninja-cache')])
        self.assertNotIn('/work/ninja-previous', dict(ro).values())
        self.assertEqual(state.prepare_command(self.ticket, self.source, work, ['other'], {}, [], []),
                         (['other'], False))
        self.assertTrue(env['SCCACHE_C_CUSTOM_CACHE_BUSTER'])
        # A cache-only run and a combined run must use the same namespace.
        self.args.incremental = False
        state.begin(self.args)
        second = self.ticket / 'second'
        second.mkdir()
        other = {}
        state.prepare_command(self.ticket, self.source, second,
                              ['/usr/bin/ninja', '-C', '/work/src/openwrt-build'], other, [], [])
        self.assertIsNone(json.loads((second / 'ninja-session.json').read_text())['launcher_dir'])
        self.assertEqual(env['SCCACHE_C_CUSTOM_CACHE_BUSTER'], other['SCCACHE_C_CUSTOM_CACHE_BUSTER'])
        (self.state / 'overlay/tool-sources.json').write_text('{"overlay_packages":{},"root_tools":{}}')
        with self.assertRaises(ValueError):
            state.begin(self.args)

    def test_only_adapter_commands_receive_a_launcher(self):
        self.args.cache = True
        state.begin(self.args)
        binary = '/work/src/openwrt-build'
        work = self.ticket / 'mount'
        work.mkdir()
        for cmd in (['cmake', '--build', binary], ['cmake', '--install', binary],
                    ['cmake', '-S', binary, '-B', '/work/other'],
                    ['meson', 'setup', binary, '/work/src/sub'],
                    ['meson', 'compile', '-C', binary], ['meson', 'install', '-C', binary],
                    ['ninja', '-v', '-C', binary], ['bash', '-c', 'ninja -C ' + binary]):
            with self.subTest(cmd=cmd):
                command = ['/usr/bin/' + cmd[0], *cmd[1:]]
                env, ro, rw = {}, [], []
                result = state.prepare_command(self.ticket, self.source, work, command, env, ro, rw)
                self.assertEqual(result, (command, False))
                self.assertEqual((env, ro, rw, list(work.iterdir())), ({}, [], [], []))
        env = {}
        command = ['/usr/bin/cmake', '-S', '/work/src/sub', '-B', binary, '-G', 'Ninja']
        _, private = state.prepare_command(self.ticket, self.source, work, command, env, [], [])
        self.assertTrue(private)
        self.assertEqual(env['CMAKE_C_COMPILER_LAUNCHER'], '/usr/bin/sccache')
        self.assertEqual(env['CMAKE_CXX_COMPILER_LAUNCHER'], '/usr/bin/sccache')

    def test_overlay_success_is_required(self):
        (self.state / 'objects.json').write_text('{"current": {"complete": false}}')
        self.assertEqual(self.reason(), 'incomplete-build')
        self.assertTrue(self.binary.is_dir())

    def test_nonstandard_cmake_output_requires_ownership(self):
        self.args.binary = 'out/cmake'
        binary = self.source / self.args.binary
        binary.mkdir(parents=True)
        custom = binary / 'upstream.cmake'
        custom.write_text('upstream source')
        (self.ticket / 'ninja.json').unlink()
        state.begin(self.args)
        self.assertFalse((self.ticket / 'ninja.json').exists())
        self.assertTrue(custom.is_file())
        custom.unlink()
        (binary / 'CMakeCache.txt').write_text('CMAKE_CACHEFILE_DIR:INTERNAL=/work/src/out/cmake\n')
        (binary / 'build.ninja').touch()
        state.begin(self.args)
        self.assertTrue((self.ticket / 'discard/build.ninja').is_file())
        self.assertTrue((binary / '.openwrt-ninja').exists())
        (binary / 'built.o').touch()
        self.args.resume = True
        state.begin(self.args)
        self.assertTrue((binary / 'built.o').exists())

    def test_diagnostics_exclude_compile_cache_hits(self):
        (self.ticket / 'ninja-report.json').write_text(
            '{"built":true, "compiled":12, "cache_hits":8, "cache_misses":2, "configure_cache_hits":5}')
        state.complete(self.ticket, self.state, self.source, True)
        data = json.loads((self.state / 'ninja-last.json').read_text())
        self.assertEqual(data['cache_hit_rate'], .8)
        self.assertEqual(data['recompiled'], 4)


class TestCancellation(unittest.TestCase):
    def test_term_reaps_server_during_startup_and_build(self):
        def terminate(*args):
            sandbox.cancel(signal.SIGTERM, None)

        for ready in (False, True):
            with self.subTest(ready=ready), patch.dict(os.environ, SCCACHE_SERVER_UDS='/tmp/test.sock'), \
                    patch.object(subprocess, 'Popen') as start, patch.object(subprocess, 'run') as stop, \
                    patch.object(Path, 'is_socket', return_value=ready), \
                    patch.object(sandbox.time, 'sleep', side_effect=terminate):
                server = start.return_value
                server.poll.return_value = None
                with self.assertRaises(SystemExit) as exit_code:
                    with sandbox.cache_server(True):
                        self.assertTrue(ready)
                        terminate()
                self.assertEqual(exit_code.exception.code, 143)
                stop.assert_not_called()
                server.kill.assert_called_once_with()
                server.wait.assert_called_once_with()


class TestPchEdges(unittest.TestCase):
    def test_only_identifiable_normal_producers_can_satisfy_an_include(self):
        header = 'foo.h.gch'
        normal, order = (header, False), (header, True)
        meson = 'lib.p/foo.h.gch'
        variant = 'other.p/foo.h.gch/variant'
        for edges, flags, producers, expected in (
            ([normal], '-include foo.h', {header}, True),
            ([normal], '--include foo.h', {header}, True),
            ([normal], '--include=foo.h', {header}, True),
            ([normal], '-include /work/src/build/foo.h', {header}, True),
            ([normal], '-Wall -Winvalid-pch -include /work/src/build/foo.h', {header}, True),
            ([normal], '-I. -L --include=foo.h', {header}, False),
            ([normal], '-I. -MT --include=/work/src/build/foo.h', {header}, False),
            ([normal], '-Iother.p -I- -include foo.h', {header}, False),
            ([normal], '-iquote other.p --include=foo.h', {header}, False),
            ([(meson, False)], '-include lib.p/foo.h', {meson}, True),
            ([(meson, False)], '-Iother.p -I- -include lib.p/foo.h', {meson}, False),
            ([(meson, False)], '-Ilib.p -include foo.h', {meson}, True),
            ([(meson, False)], '-I lib.p -fpch-preprocess -include foo.h', {meson}, True),
            ([(meson, False)], '-Xassembler -Ilib.p -Iother.p -include foo.h', {meson}, False),
            ([(meson, False)], '-Xlinker -Ilib.p -Iother.p -include foo.h', {meson}, False),
            ([(meson, False)], '-MT -Ilib.p -Iother.p -include foo.h', {meson}, False),
            ([normal], '-Xlinker --include=foo.h', {header}, False),
            ([(meson, False)], '-Ilib.p -isystem /usr/include/sdk -include foo.h', {meson}, True),
            ([(meson, False)], '-Ilib.p -Iother.p -isystem ./lib.p/ -include foo.h', {meson}, False),
            ([(meson, False)], '-Ilib.p -Iother.p -isystem/work/src/build/lib.p -include foo.h', {meson}, False),
            ([(meson, False)], '-iprefix /work/src/build/ -iwithprefixbefore other.p -Ilib.p -include foo.h',
             {meson}, False),
            ([(meson, False)], '-Iother.p -Ilib.p -include foo.h', {meson}, False),
            ([(meson, False)], '-Ilib.p -iquote other.p -include foo.h', {meson}, False),
            ([normal], '-include /work/src/other/foo.h', {header}, False),
            ([normal], '-include foo.h', set(), False),
            ([normal], '-include bar.h', {header}, False),
            ([normal], '', {header}, False),
            ([normal], '--include bar.h', {header}, False),
            ([normal], '--include=bar.h', {header}, False),
            ([normal], '-include foo.h --include=bar.h', {header}, False),
            ([normal], '-Wp,--include,bar.h -include foo.h', {header}, False),
            ([normal, order], '-include foo.h', {header}, False),
            ([normal, (variant, True)], '-include foo.h', {header, variant}, False),
            ([normal, (variant, False)], '-include foo.h', {header, variant}, False),
            ([(variant, True)], '', set(), False),
            ([order], '', {header}, False),
            ([], '', set(), True),
            ([], '', {header}, False),
            ([], '-include config.h', set(), True),
            ([], '-include foo.h', {header}, False),
            ([], '--include foo.h', {header}, False),
            ([], '--include=foo.h', {header}, False),
            ([], '-Wp,-include,foo.h', {header}, False),
            ([], '-fpch-preprocess', set(), False),
        ):
            with self.subTest(edges=edges, flags=flags, producers=producers):
                for compiler in ('gcc', '/usr/bin/sccache /usr/bin/g++'):
                    result = sandbox.verified_pch(edges, compiler + ' ' + flags, producers, Path('/work/src/build'),
                                                  Path('/work/ninja-previous'), lambda: bool(producers))
                    self.assertEqual(result, expected, compiler)

    def test_generated_pch_in_working_directory_shadows_meson_include(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, build = Path(tmp) / 'old', Path(tmp) / 'build'
            old.mkdir()
            build.mkdir()
            header = 'lib.p/foo.h.gch'
            for directory in (old, build):
                with self.subTest(directory=directory.name):
                    shadow = directory / 'foo.h.gch'
                    shadow.touch()
                    self.assertFalse(sandbox.verified_pch(
                        [(header, False)], 'gcc -Ilib.p -include foo.h', {header}, build, old, lambda: True))
                    shadow.unlink()

    @unittest.skipUnless(shutil.which('ninja') and shutil.which('gcc'), 'requires Ninja and GCC')
    def test_system_directory_can_displace_the_first_pch_search_path(self):
        # GCC ignores -Ilib.p when the same directory is also a system
        # directory. The PCH it actually reads is hidden behind a phony.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            build, old = root / 'build', root / 'old'
            value = root / 'value.h'
            (root / 'main.c').write_text('int main(void) { return VALUE; }\n')
            command = ['ninja', '-C', str(build), '-j1']

            def configure(number):
                value.write_text(f'#define VALUE {number}\n')
                os.utime(value, (0, 0))
                (build / 'lib.p').mkdir(parents=True)
                (build / 'other.p').mkdir()
                (build / 'lib.p/foo.h').write_text('#define VALUE 7\n')
                (build / 'other.p/foo.h').write_text('#include "../../value.h"\n')
                (build / 'build.ninja').write_text("""
rule cc
  command = /usr/bin/gcc $flags -MD -MF $out.d -c $in -o $out
  deps = gcc
  depfile = $out.d
rule link
  command = gcc $in -o $out
build lib.p/foo.h.gch: cc lib.p/foo.h
  flags = -x c-header
build other.p/foo.h.gch: cc other.p/foo.h
  flags = -x c-header
build pre: phony other.p/foo.h.gch
build main.o: cc ../main.c | lib.p/foo.h.gch || pre
  flags = -Ilib.p -Iother.p -isystem lib.p -include foo.h
build app: link main.o
default app
""")

            configure(1)
            before, after = {}, {}
            self.assertEqual(sandbox.build_ninja(command, build, None, [], before, {}), 0)
            self.assertEqual(subprocess.run([build / 'app']).returncode, 1)
            build.rename(old)
            configure(2)
            self.assertEqual(sandbox.build_ninja(command, build, old, [str(value)], after, before['layouts']), 0)
            self.assertEqual(subprocess.run([build / 'app']).returncode, 2)
            self.assertEqual(after['reused'], 0, after)
            incremental = sandbox.digest(build / 'app')
            subprocess.run([*command, '-t', 'clean'], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
            self.assertEqual(sandbox.digest(build / 'app'), incremental)

    @unittest.skipUnless(shutil.which('ninja') and shutil.which('gcc'), 'requires Ninja and GCC')
    def test_backdated_header_behind_an_order_only_or_implicit_pch(self):
        # GCC can consume prefix.h.gch without listing its inputs in main.o.d.
        # Use a non-CMake name and no -fpch-preprocess hint.
        for edge, flags, include in (
            (' || prefix.h.gch', '-include prefix.h', ''),
            ('', '-include prefix.h', ''),
            (' || pre', '-I.', '#include "prefix.h"'),
            (' || pre', '-I.', '#include <prefix.h>'),
            (' || pre', '--include prefix.h', ''),
            (' || pre', '--include=prefix.h', ''),
        ):
            with self.subTest(edge=edge, flags=flags, include=include), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                build, old = root / 'build', root / 'old'
                value = root / 'value.h'
                (root / 'main.c').write_text(include + '\nint main(void) { return VALUE; }\n')
                for number in (1, 2):
                    value.write_text(f'#define VALUE {number}\n')
                    os.utime(value, (0, 0))
                    build.mkdir()
                    (build / 'prefix.h').write_text('#include "../value.h"\n')
                    (build / 'build.ninja').write_text("""
rule cc
  command = /usr/bin/gcc $flags -MD -MF $out.d -c $in -o $out
  deps = gcc
  depfile = $out.d
rule link
  command = gcc $in -o $out
build prefix.h.gch: cc prefix.h
  flags = -x c-header
build pre: phony prefix.h.gch
build main.o: cc ../main.c""" + edge + """
  flags = """ + flags + """
build app: link main.o
default prefix.h.gch app
""")
                    # Select the PCH first even for the graph with no explicit edge.
                    command = ['ninja', '-C', str(build), '-j1']
                    if number == 1:
                        layouts = dict(configured=sandbox.layout(build))
                        subprocess.run([*command, 'prefix.h.gch'], check=True, stdout=subprocess.DEVNULL)
                        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
                        layouts['produced'] = sandbox.layout(build)
                        self.assertEqual(subprocess.run([build / 'app']).returncode, 1)
                        build.rename(old)
                    else:
                        report = {}
                        result = sandbox.build_ninja(command, build, old, [str(value)], report, layouts)
                        self.assertEqual(result, 0)
                        self.assertEqual(report['reused'], 0, report)
                        self.assertEqual(report['compiled'], 1, report)
                        self.assertEqual(subprocess.run([build / 'app']).returncode, 2)
                        incremental = sandbox.digest(build / 'app')
                        subprocess.run([*command, '-t', 'clean'], check=True, stdout=subprocess.DEVNULL)
                        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
                        self.assertEqual(sandbox.digest(build / 'app'), incremental)


@unittest.skipUnless(all(shutil.which(tool) for tool in ('ninja', 'cmake', 'gcc', 'ar')),
                     'requires CMake, Ninja, GCC and ar')
class TestNinjaBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name).resolve()
        self.bin = self.src / 'openwrt-native-build'
        self.old = self.src / 'previous'
        self.dev = self.src / 'dev'
        self.dev.mkdir()
        (self.src / 'CMakeLists.txt').write_text("""
cmake_minimum_required(VERSION 3.20)
project(test C)
include(CheckCSourceCompiles)
set(CMAKE_REQUIRED_INCLUDES ${CMAKE_SOURCE_DIR}/dev)
check_c_source_compiles("#include <feature.h>\\nint main() {return OPTIONAL;}" HAS_FEATURE)
configure_file(probe.h.in probe.h)
if(EXISTS "${CMAKE_SOURCE_DIR}/dev/direct.dep")
    set_source_files_properties(fixed.c PROPERTIES OBJECT_DEPENDS "${CMAKE_SOURCE_DIR}/dev/direct.dep")
endif()
add_custom_command(OUTPUT generated.h
    COMMAND ${CMAKE_COMMAND} -E copy ${CMAKE_SOURCE_DIR}/dev/data generated.h
    COMMAND ${CMAKE_COMMAND} -P ${CMAKE_SOURCE_DIR}/extras.cmake
    DEPENDS ${CMAKE_SOURCE_DIR}/dev/data)
add_executable(app main.c sample.c probe.c generated.c fixed.c generated.h)
target_include_directories(app PRIVATE ${CMAKE_BINARY_DIR} dev)
target_link_libraries(app PRIVATE ${CMAKE_SOURCE_DIR}/dev/library.a)
""")
        (self.src / 'probe.h.in').write_text('#cmakedefine01 HAS_FEATURE\n')
        (self.src / 'main.c').write_text(
            'int sample(void),probe(void),generated(void),fixed(void),library(void);\n'
            'int main(void){return sample()+probe()+generated()+fixed()+library();}\n')
        (self.src / 'sample.c').write_text('#include <sample.h>\nint sample(void){return SAMPLE;}\n')
        (self.src / 'generated.c').write_text('#include "generated.h"\nint generated(void){return GENERATED;}\n')
        (self.src / 'probe.c').write_text('#include "probe.h"\nint probe(void){return HAS_FEATURE;}\n')
        (self.src / 'fixed.c').write_text(
            '#if __has_include("optional.h")\nint fixed(void){return 4;}\n'
            '#else\nint fixed(void){return 64;}\n#endif\n')
        (self.src / 'extras.cmake').write_text("""
file(READ "${CMAKE_CURRENT_LIST_DIR}/dev/option" option)
if(option MATCHES "yes")
    file(WRITE optional.h "/* generated */")
endif()
""")
        self.write('option', 'yes')
        self.write('direct.dep', 'explicit dependency')
        self.write('sample.h', '#define SAMPLE 2')
        self.write('feature.h', '#define OPTIONAL 10')
        self.write('data', '#define GENERATED 8')
        self.write('unused.h', '#define UNUSED 1')
        self.library(16)
        self.initial_build()

    def initial_build(self):
        self.configure()
        self.layouts = dict(configured=sandbox.layout(self.bin))
        self.run_tool('ninja', '-C', self.bin)
        self.layouts['produced'] = sandbox.layout(self.bin)
        self.assertEqual(self.result(), 31)
        self.bin.rename(self.old)

    def write(self, path, text):
        file = self.dev / path
        file.write_text(text + '\n')
        os.utime(file, (0, 0))

    def library(self, value):
        self.write('library.c', f'int library(void){{return {value};}}')
        self.run_tool('/usr/bin/gcc', '-c', 'library.c', '-o', 'library.o')
        self.run_tool('ar', 'rcs', 'library.a', 'library.o')
        os.utime(self.dev / 'library.a', (0, 0))

    def run_tool(self, *cmd):
        subprocess.run(cmd, cwd=self.dev, check=True, stdout=subprocess.DEVNULL)

    def configure(self, *extra):
        self.run_tool('cmake', '-S', self.src, '-B', self.bin, '-G', 'Ninja',
                      '-DCMAKE_C_COMPILER=/usr/bin/gcc', *extra)

    def result(self):
        return subprocess.run([self.bin / 'app']).returncode

    def rebuild(self, changes, expected, *extra):
        self.configure(*extra)
        report = {}
        result = sandbox.build_ninja(['ninja', '-C', str(self.bin), '-j2'], self.bin, self.old,
                                     [str(self.dev / p) for p in changes], report, self.layouts)
        self.assertEqual(result, 0)
        self.assertEqual(self.result(), expected)
        product = sandbox.digest(self.bin / 'app')
        self.bin.rename(self.src / 'result')
        self.configure(*extra)
        self.run_tool('ninja', '-C', self.bin)
        self.assertEqual(sandbox.digest(self.bin / 'app'), product)
        return report

    def test_irrelevant_change_preserves_all_objects(self):
        self.write('unused.h', '#define UNUSED 0')
        report = self.rebuild(['unused.h'], 31)
        self.assertEqual(report['reused'], 5, report)
        self.assertEqual(report['compiled'], 0)
        self.assertEqual(report['linked'], 1)

    def test_unlisted_pch_in_either_tree_disables_implicit_reuse(self):
        self.configure()
        for directory in (self.old, self.bin):
            with self.subTest(tree=directory.name):
                pch = directory / 'prefix.h.gch'
                pch.mkdir()
                (pch / 'variant').touch()
                eligible, _ = sandbox.candidates('ninja', self.old, self.bin, [], {})
                self.assertEqual(eligible, {})
                shutil.rmtree(pch)

    def test_backdated_header_generator_probe_and_archive(self):
        self.write('sample.h', '#define SAMPLE 3')
        self.write('feature.h', '/* no optional feature */')
        self.write('data', '#define GENERATED 9')
        self.library(32)
        report = self.rebuild(['sample.h', 'feature.h', 'data', 'library.a'], 48)
        self.assertEqual(report['compiled'], 3, report)
        self.assertEqual(report['reused'], 2)

    def test_command_change(self):
        report = self.rebuild(['unused.h'], 31, '-DCMAKE_C_FLAGS=-DUPDATED')
        self.assertEqual(report['reused'], 0)
        self.assertEqual(report['compiled'], 5)

    def enable_pch(self):
        with (self.src / 'CMakeLists.txt').open('a') as stream:
            stream.write('target_precompile_headers(app PRIVATE <sample.h>)\n')
        (self.src / 'fixed.c').write_text('int fixed(void){return SAMPLE+2;}\n')
        shutil.rmtree(self.old)
        self.initial_build()

    def test_precompiled_header_has_its_own_verified_dependencies(self):
        self.enable_pch()
        self.write('unused.h', '/* changed */')
        report = self.rebuild(['unused.h'], 31)
        self.assertEqual(report['pch_reused'], 1, report)
        self.assertEqual(report['reused'], 5)
        self.assertEqual(report['compiled'], 0)

    def test_backdated_input_of_precompiled_header(self):
        self.enable_pch()
        self.write('sample.h', '#define SAMPLE 3')
        report = self.rebuild(['sample.h'], 33)
        self.assertEqual(report['pch_reused'], 0)
        self.assertEqual(report['pch_compiled'], 1)
        self.assertEqual(report['compiled'], 5)

    def test_object_dependency_outside_preprocessor_records(self):
        self.write('direct.dep', 'changed')
        report = self.rebuild(['direct.dep'], 31)
        self.assertEqual(report['compiled'], 1)
        self.assertEqual(report['reused'], 4)

    def test_generator_dropped_an_unlisted_byproduct(self):
        self.write('option', 'no')
        report = self.rebuild(['option'], 91)
        self.assertEqual(report['reason'], 'generated-layout')
        self.assertEqual(report['reused'], 0)

    def test_configured_directory_requires_its_own_generator(self):
        # As with Meson's Blueprint batch target, setup creates the directory
        # and a custom command is responsible for its contents.
        with (self.src / 'CMakeLists.txt').open('a') as stream:
            stream.write('file(MAKE_DIRECTORY "${CMAKE_BINARY_DIR}/ui")\n'
                         'add_custom_command(OUTPUT ui COMMAND ${CMAKE_COMMAND} -E touch ui/resource)\n'
                         'add_custom_command(OUTPUT generated.h APPEND DEPENDS ui)\n')
        with (self.src / 'extras.cmake').open('a') as stream:
            stream.write('if(NOT EXISTS ui/resource)\n  message(FATAL_ERROR "missing UI")\nendif()\n')
        shutil.rmtree(self.old)
        self.initial_build()
        report = self.rebuild(['unused.h'], 31)
        self.assertEqual(report['reused'], 5)

    def test_unknown_log_format(self):
        (self.old / '.ninja_log').write_text('# ninja log v100\n')
        report = self.rebuild(['unused.h'], 31)
        self.assertEqual(report['reason'], 'unsupported-log')
        self.assertEqual(report['compiled'], 5)

    def test_generator_added_a_shadowing_header_after_a_compile_wave(self):
        # Build a host tool before generating the app's includes. A newly
        # visible header has no positive edge in the old dependency log.
        (self.src / 'tool.c').write_text('int main(void){return 0;}\n')
        with (self.src / 'CMakeLists.txt').open('a') as stream:
            stream.write('add_executable(tool tool.c)\n'
                         'add_custom_command(OUTPUT generated.h APPEND DEPENDS tool)\n')
        with (self.src / 'extras.cmake').open('a') as stream:
            stream.write('if(option MATCHES "shadow")\n'
                         '  file(WRITE sample.h "#define SAMPLE 6\\n")\n'
                         'endif()\n')
        shutil.rmtree(self.old)
        self.initial_build()
        self.write('option', 'yes shadow')
        with patch.object(subprocess, 'run', wraps=subprocess.run) as run:
            report = self.rebuild(['option'], 35)
        self.assertEqual(report['reason'], 'new-generated-path')
        self.assertEqual(report['reused'], 0)
        run.assert_any_call(['ninja', '-t', 'clean'], cwd=self.bin, check=True)

    def test_generator_failure_is_not_retried_in_a_partially_built_tree(self):
        self.configure()
        (self.dev / 'data').unlink()
        result = sandbox.build_ninja(['ninja', '-C', str(self.bin)], self.bin, self.old, [], {})
        self.assertNotEqual(result, 0)
        self.assertFalse((self.bin / 'app').exists())

    def test_unavailable_dep_query_falls_back(self):
        with patch.object(sandbox, 'dependency_records', side_effect=ValueError('broken deps')):
            report = self.rebuild([], 31)
        self.assertEqual(report['reason'], 'ninja-query:broken deps')
        self.assertEqual(report['compiled'], 5)

    def test_shadowing_configure_output(self):
        with (self.src / 'CMakeLists.txt').open('a') as stream:
            stream.write('file(WRITE "${CMAKE_BINARY_DIR}/sample.h" "#define SAMPLE 6\\n")\n')
        report = self.rebuild(['unused.h'], 35)
        self.assertEqual(report['reused'], 0)
        self.assertEqual(report['reason'], 'configured-layout')


if __name__ == '__main__':
    unittest.main()
