#!/usr/bin/env python3
"""Host unit tests for scripts/native_flags.py and scripts/native-run.py."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))

import native_flags  # noqa: E402
from native_build.compat import checkout_lock
from native_build.runner import cli
from native_build.runner.sandbox import build_bwrap_ro_cmd


class TestNativeFlags(unittest.TestCase):
    def test_derive_from_seed_config(self):
        env = native_flags.derive_native_env(REPO_ROOT / 'configs/native-seed.config')
        self.assertEqual(env['CC'], 'gcc')
        self.assertEqual(env['CXX'], 'g++')
        self.assertEqual(env['AR'], 'ar')
        self.assertIn('-march=x86-64', env['CFLAGS'])
        self.assertIn('-mtune=generic', env['CFLAGS'])
        self.assertIn('-Os', env['CFLAGS'])
        self.assertIn('-Wformat', env['CFLAGS'])
        self.assertIn('-Werror=format-security', env['CFLAGS'])
        self.assertIn('-fPIC', env['CFLAGS'])
        self.assertIn('-fstack-protector', env['CFLAGS'])
        self.assertIn('-D_FORTIFY_SOURCE=1', env['CFLAGS'])
        self.assertIn('-Wl,-z,relro', env['LDFLAGS'])
        self.assertIn('-Wl,-z,now', env['LDFLAGS'])
        self.assertIn('-Wl,-z,pack-relative-relocs', env['LDFLAGS'])
        self.assertEqual(native_flags.validate_native_env(env), [])

    def test_plain_gcc16_bootstrap_flags(self):
        config = REPO_ROOT / 'configs/native-seed.config'
        self.assertIn('CONFIG_GCC_VERSION="16.2.1"', config.read_text().splitlines())
        env = cli.build_sandbox_env(config, 'gcc-bootstrap')
        for name in ('STAGE1_CFLAGS', 'BOOT_CFLAGS', 'BOOT_LDFLAGS'):
            self.assertNotIn('-flto', env[name])
            self.assertNotIn('-fprofile-', env[name])
        self.assertNotIn('/work/host-gcc', env['PATH'])

    def test_reject_cross_and_host_leaks(self):
        base = native_flags.derive_native_env(REPO_ROOT / 'configs/native-seed.config')

        for var in (
            'STAGING_DIR', 'PKG_CONFIG_PATH', 'PKG_CONFIG_LIBDIR', 'TARGET_CROSS',
            'LD_LIBRARY_PATH', 'LD_RUN_PATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH',
            'CPATH', 'LIBRARY_PATH', 'COMPILER_PATH', 'GCC_EXEC_PREFIX',
        ):
            bad = dict(base, **{var: '/tmp/leak'})
            errs = native_flags.validate_native_env(bad)
            self.assertTrue(errs, f'Expected leak rejection for {var}')

        for bad_flag in (
            '-specs=/tmp/hardened.specs',
            '-specs /tmp/hardened.specs',
            '--sysroot=/tmp/sysroot',
            '-isysroot /tmp/sysroot',
            '-isysroot=/tmp/sysroot',
            '-I/home/example/staging_dir/include',
            '-isystem /home/example/build/openwrt/include',
            '-Wl,-rpath,/home/example/build/openwrt/lib',
            '-B/home/example/build/openwrt/bin',
            '-fmacro-prefix-map=/home/example/foo=bar',
            '-ffile-prefix-map=/var/build=/src',
            '-I/usr/local/include',
            '-L/lib/x86_64-linux-gnu',
            '-I/usr/include/x86_64-linux-gnu',
            '-I/var/tmp/inc',
            '-L/var/lib/foo',
            '-I=/tmp/foo',
            '-include/tmp/evil.h',
            '-imacros/var/evil.h',
            '-Wl,-L/tmp/lib',
            '-Wl,-L,/tmp/lib',
            '-Wl,-rpath=/var/lib',
            '-Wl,-rpath -Wl,/tmp/lib',
            '-Wl,-rpath-link,/var/lib',
            '-Wl,--dynamic-linker=/tmp/ld.so',
            '-march=native',
            '-mtune=native',
            '-march=znver4',
        ):
            bad = dict(base, CFLAGS=base['CFLAGS'] + ' ' + bad_flag)
            errs = native_flags.validate_native_env(bad)
            self.assertTrue(errs, f'Expected flag leak rejection for {bad_flag}')

        bad_cxx = dict(base, CXXFLAGS='-Os -pipe')
        self.assertTrue(native_flags.validate_native_env(bad_cxx))
        bad_cxx_arch = dict(base, CXXFLAGS=base['CXXFLAGS'] + ' -march=native')
        self.assertTrue(native_flags.validate_native_env(bad_cxx_arch))


class TestNativeRun(unittest.TestCase):
    def test_namespace_supervisor_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = (Path(tmp), Path(tmp), {}, ['/bin/true'])
            default = build_bwrap_ro_cmd(*args)
            self.assertNotIn('--unshare-pid', default)
            self.assertNotIn('--as-pid-1', default)
            self.assertNotIn('--die-with-parent', default)
            kernel = build_bwrap_ro_cmd(*args, private_pid=True)
            self.assertIn('--unshare-pid', kernel)
            self.assertNotIn('--as-pid-1', kernel)
            self.assertNotIn('--die-with-parent', kernel)
            supervised = build_bwrap_ro_cmd(*args, private_pid=True, as_pid_1=True)
            self.assertIn('--unshare-pid', supervised)
            self.assertIn('--as-pid-1', supervised)
            self.assertIn('--die-with-parent', supervised)
            with self.assertRaisesRegex(ValueError, 'requires --private-pid'):
                build_bwrap_ro_cmd(*args, as_pid_1=True)

    def test_work_directory_lifetime_on_command_failure(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(cli, 'verify_unified_native_root', return_value=[]), \
                patch.object(cli.os, 'umask'), patch.object(cli.subprocess, 'run') as run:
            fifo = Path(tmp) / 'fifo'
            os.mkfifo(fifo)
            args = ['--repo', tmp, '--config', str(REPO_ROOT / 'configs/native-seed.config'),
                    '--jobserver-fifo', str(fifo)]
            run.return_value.returncode = 17

            def sandbox(**kwargs):
                self.assertEqual(kwargs['jobserver_fifo'], fifo)
                self.assertTrue((kwargs['work_dir'] / '.jobserver-fifo').is_file())
                return ['bwrap']

            for work in (None, Path(tmp) / 'persistent'):
                options = [] if work is None else ['--work', str(work)]
                with self.subTest(work=work), patch.object(cli, 'build_bwrap_ro_cmd', side_effect=sandbox) as build:
                    self.assertEqual(cli.main([*args, *options, '--', 'false']), 17)
                    directory = build.call_args.kwargs['work_dir']
                    self.assertEqual(directory.exists(), work is not None)
                    if work is not None:
                        self.assertEqual(directory, work)

    def test_reject_native_root_env(self):
        env = dict(os.environ, NATIVE_ROOT='/tmp/arbitrary-root')
        res = subprocess.run(
            ['python3', str(SCRIPTS_DIR / 'native-run.py'), '--dry-run'],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('NATIVE_ROOT', res.stderr)

    def test_reject_arbitrary_root_arg(self):
        for flag in (['--root', '/tmp/arbitrary'], ['--root=/tmp/arbitrary']):
            with self.subTest(flag=flag):
                res = subprocess.run(
                    ['python3', str(SCRIPTS_DIR / 'native-run.py'), *flag, '--', '/usr/bin/true'],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertIn('--root', res.stderr)

    def test_bwrap_ro_and_overlay_cmd_structure(self):
        env = native_flags.derive_native_env(REPO_ROOT / 'configs/native-seed.config')
        with tempfile.TemporaryDirectory() as tmp:
            seed = Path(tmp) / 'seed'
            work = Path(tmp) / 'work'
            upper = Path(tmp) / 'upper'
            seed.mkdir()
            work.mkdir()
            upper.mkdir()

            ro_cmd = build_bwrap_ro_cmd(seed, work, env, ['/bin/sh', '-c', 'true'])
            self.assertIn('--unshare-user', ro_cmd)
            self.assertIn('--unshare-net', ro_cmd)
            self.assertIn('--ro-bind', ro_cmd)
            self.assertIn('--clearenv', ro_cmd)

            ovl_cmd = build_bwrap_ro_cmd(
                seed, work, env, ['/bin/sh', '-c', 'true'], overlay_upper=upper
            )
            self.assertIn('--overlay-src', ovl_cmd)
            self.assertIn('--ro-overlay', ovl_cmd)
            # In bubblewrap 0.13.1, --overlay-src stacks bottom-to-top: base seed first, upper second.
            src_args = [ovl_cmd[i + 1] for i, tok in enumerate(ovl_cmd) if tok == '--overlay-src']
            self.assertEqual(src_args, [str(seed.resolve()), str(upper.resolve())])

    def test_concurrent_checkout_lock_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_tree = Path(tmp) / 'tree'
            fake_tree.mkdir()
            clean_env = {
                k: v for k, v in os.environ.items()
                if k not in (checkout_lock.ENV_FD, checkout_lock.ENV_ID, 'NATIVE_ROOT', 'NATIVE_REBUILD')
            }
            with checkout_lock.acquire_checkout_lock(fake_tree, nonblocking=True):
                for script, args in [('native-run.py', ['--', '/usr/bin/true']),
                                     ('native-m2.py', ['--output-dir', fake_tree / 'm2'])]:
                    with self.subTest(script=script):
                        res = subprocess.run(
                            [sys.executable, SCRIPTS_DIR / script, '--repo', fake_tree,
                             '--seed-dir', fake_tree / 'seed', '--nonblocking', *args],
                            env=clean_env, capture_output=True, text=True, timeout=10)
                        self.assertNotEqual(res.returncode, 0)
                        self.assertIn('lock', res.stderr.lower())


if __name__ == '__main__':
    unittest.main()
