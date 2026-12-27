#!/usr/bin/env python3
"""Host unit tests for scripts/native-seed.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from native_test import APK


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))

from native_build.compat import clean_make_env, native_seed
from native_build.m2 import recipes


def _create_fake_valid_seed(base: Path) -> Path:
    seed_root = base / 'seed-root-m1'
    repo_dir = base / 'repo'
    topdir = base / 'topdir'
    for rel in ('usr/bin', 'usr/sbin', 'usr/lib/apk/db', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
        (seed_root / rel).mkdir(parents=True, exist_ok=True)
    topdir.mkdir(parents=True, exist_ok=True)
    os.symlink('usr/bin', seed_root / 'bin')
    os.symlink('usr/sbin', seed_root / 'sbin')
    os.symlink('usr/lib', seed_root / 'lib')
    os.symlink('usr/lib', seed_root / 'lib64')
    os.symlink('lib', seed_root / 'usr/lib64')

    bash_bin = seed_root / 'usr/bin/bash'
    bash_bin.write_bytes(b'#!/bin/sh\n')
    os.chmod(bash_bin, 0o755)
    os.symlink('bash', seed_root / 'usr/bin/sh')

    (seed_root / 'etc/apk/arch').write_text('x86_64\n')
    (seed_root / 'etc/apk/world').write_text('bash\n')
    (seed_root / 'usr/lib/apk/db/installed').write_text('P:bash\nV:5.3-r1\n\n')
    pub = seed_root / 'etc/apk/keys/public-key.pem'
    pub.write_text('-----BEGIN PUBLIC KEY-----\nTEST\n-----END PUBLIC KEY-----\n')

    topdir_cfg = topdir / '.config'
    topdir_cfg.write_text('CONFIG_TARGET_OPTIMIZATION="-Os -pipe"\n')

    repo_dir.mkdir(parents=True, exist_ok=True)
    adb = repo_dir / 'packages.adb'
    adb.write_bytes(b'ADB-DUMMY')
    apk = repo_dir / 'bash-5.3-r1.apk'
    apk.write_bytes(b'APK-DUMMY')

    tree_sha = native_seed.compute_tree_sha256(seed_root)
    manifest = {
        'schema_version': 1,
        'stage': 'm1',
        'generation_id': 'm1-test',
        'kernel_uapi_version': '7.3.7',
        'config_effective_sha256': native_seed.sha256_file(topdir_cfg),
        'public_key_sha256': native_seed.sha256_file(pub),
        'index_sha256': native_seed.sha256_file(adb),
        'apks': {'bash-5.3-r1.apk': native_seed.sha256_file(apk)},
        'root_tree_sha256': tree_sha,
        'seed_root_rel': 'seed-root-m1',
    }
    (base / 'seed-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return base


class TestNativeSeed(unittest.TestCase):
    def test_gcc16_source_receipt_is_bound_to_the_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            config = base / 'config'
            config.write_text('CONFIG_GCC_VERSION="15.3.0"\n')
            self.assertEqual(native_seed.check_gcc16_receipt(base, config, {}), [])
            config.write_text('CONFIG_GCC_VERSION="16.2.1"\n')
            self.assertTrue(native_seed.check_gcc16_receipt(base, config, {}))
            proof = base / 'gcc16-source.json'
            proof.write_text('original')
            sources = {'gcc-16.tar.xz': dict(version='16.2.1', receipt_sha256=native_seed.sha256_file(proof))}
            self.assertEqual(native_seed.check_gcc16_receipt(base, config, sources), [])
            proof.write_text('different')
            self.assertTrue(native_seed.check_gcc16_receipt(base, config, sources))
            proof.unlink()
            self.assertTrue(native_seed.check_gcc16_receipt(base, config, sources))

    def test_clean_make_env_does_not_inherit_native_preparation_mode(self):
        with patch.dict(os.environ, {'NATIVE_PREP_MODE': '1', 'NATIVE_M2_DIR': '/candidate'}):
            env = clean_make_env()
        self.assertNotIn('NATIVE_PREP_MODE', env)
        self.assertEqual(env['NATIVE_M2_DIR'], '/candidate')

    def test_rebuild_gate_exact_one_only(self):
        self.assertFalse(native_seed.parse_rebuild_gate({}))
        self.assertFalse(native_seed.parse_rebuild_gate({'NATIVE_REBUILD': '', 'NATIVE_SEED_FORCE': ''}))
        self.assertTrue(native_seed.parse_rebuild_gate({'NATIVE_REBUILD': '1'}))
        self.assertTrue(native_seed.parse_rebuild_gate({'NATIVE_SEED_FORCE': '1'}))
        for var in ('NATIVE_REBUILD', 'NATIVE_SEED_FORCE'):
            for bad in ('0', '2', 'true', 'yes', 'TRUE', ' 1 '):
                with self.subTest(var=var, bad=bad):
                    with self.assertRaises(ValueError):
                        native_seed.parse_rebuild_gate({var: bad})

    def test_blacklist_detection(self):
        for forbidden in (
            'apk-mbedtls', 'apk-openssl', 'busybox', 'libpam', 'libopenssl',
            'libmbedtls', 'lua', 'ubus', 'uci', 'ucode', 'bluez-libs',
            'glib2', 'dbus', 'systemd', 'llvm-libs', 'mesa', 'qt6base',
        ):
            self.assertTrue(native_seed.is_forbidden_pkg(forbidden), forbidden)
        for allowed in (
            'libc', 'libgcc1', 'libstdcpp6', 'gcc', 'binutils', 'make',
            'zlib-dev', 'libzstd-dev', 'bash', 'coreutils-sort', 'gawk',
            'bison', 'perl', 'python3-base', 'python3-light',
        ):
            self.assertFalse(native_seed.is_forbidden_pkg(allowed), allowed)

    def test_config_blacklist_check(self):
        self.assertEqual(native_seed.check_config_blacklist(REPO_ROOT / 'configs/native-seed.config'), [])
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / '.config'
            cfg.write_text('CONFIG_PACKAGE_bash=y\nCONFIG_PACKAGE_libopenssl=y\nCONFIG_PACKAGE_libpam=m\n')
            self.assertEqual(native_seed.check_config_blacklist(cfg), ['libopenssl=y', 'libpam=m'])

    def test_dry_run_strict_zero_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'seed-out'
            res = subprocess.run(
                [
                    'python3', str(SCRIPTS_DIR / 'native-seed.py'),
                    '--repo', str(REPO_ROOT),
                    '--output-dir', str(out_dir),
                    '--dry-run',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertFalse(out_dir.exists())

    def test_make_dry_run_zero_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'seed-out'
            for target in ('native-seed', 'native-shell'):
                with self.subTest(target=target):
                    res = subprocess.run(
                        ['make', '-n', target, f'NATIVE_SEED_DIR={out_dir}'],
                        cwd=REPO_ROOT,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertFalse(out_dir.exists())

    def test_manifest_verification_and_tamper_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = _create_fake_valid_seed(Path(tmp))
            self.assertEqual(native_seed.verify_seed_root(base, check_apk_verify=False), [])

            # Tamper with a file inside seed-root-m1 -> must fail tree hash check.
            (base / 'seed-root-m1/usr/bin/extra').write_text('tamper\n')
            errs = native_seed.verify_seed_root(base, check_apk_verify=False)
            self.assertTrue(any('tree SHA-256 mismatch' in e for e in errs), errs)

            # Remove tamper, inject forbidden /etc/apk/repositories -> must fail.
            (base / 'seed-root-m1/usr/bin/extra').unlink()
            (base / 'seed-root-m1/etc/apk/repositories').write_text('http://bad\n')
            errs = native_seed.verify_seed_root(base, check_apk_verify=False)
            self.assertTrue(any('/etc/apk entries' in e for e in errs), errs)

            # Remove repositories, inject private key -> must fail.
            (base / 'seed-root-m1/etc/apk/repositories').unlink()
            (base / 'seed-root-m1/etc/apk/keys/private-key.pem').write_text('-----BEGIN PRIVATE KEY-----\n')
            errs = native_seed.verify_seed_root(base, check_apk_verify=False)
            self.assertTrue(any('Private key' in e for e in errs), errs)

            # Replace private key with extra public key -> must fail keys whitelist.
            (base / 'seed-root-m1/etc/apk/keys/private-key.pem').unlink()
            (base / 'seed-root-m1/etc/apk/keys/extra-key.pem').write_text('-----BEGIN PUBLIC KEY-----\nEXTRA\n')
            errs = native_seed.verify_seed_root(base, check_apk_verify=False)
            self.assertTrue(any('/etc/apk/keys entries' in e for e in errs), errs)

            # Remove extra key, remove installed DB -> must fail.
            (base / 'seed-root-m1/etc/apk/keys/extra-key.pem').unlink()
            (base / 'seed-root-m1/usr/lib/apk/db/installed').unlink()
            errs = native_seed.verify_seed_root(base, check_apk_verify=False)
            self.assertTrue(any('/usr/lib/apk/db/installed' in e for e in errs), errs)

            # Restore installed DB, tamper topdir/.config -> must fail config hash check.
            (base / 'seed-root-m1/usr/lib/apk/db/installed').write_text('P:bash\nV:5.3-r1\n\n')
            (base / 'topdir/.config').write_text('CONFIG_TARGET_OPTIMIZATION="-O0 -march=native"\n')
            errs = native_seed.verify_seed_root(base, check_apk_verify=False)
            self.assertTrue(any('config_effective_sha256' in e for e in errs), errs)

    def test_make_tree_writable_handles_0200_and_0555_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'ovl'
            work_sub = root / 'ovl_work/work'
            ro_sub = root / 'upper/usr/include'
            work_sub.mkdir(parents=True)
            ro_sub.mkdir(parents=True)
            (work_sub / 'marker').write_text('x')
            (ro_sub / 'zlib.h').write_text('h')
            os.chmod(ro_sub / 'zlib.h', 0o444)
            os.chmod(ro_sub, 0o555)
            os.chmod(work_sub, 0o200)

            native_seed.make_tree_writable(root)
            shutil.rmtree(root)
            self.assertFalse(root.exists())

    def test_verify_requires_host_apk_and_rejects_unsigned(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = _create_fake_valid_seed(Path(tmp))
            # Missing host apk binary must fail verification when check_apk_verify=True.
            errs = native_seed.verify_seed_root(base, check_apk_verify=True)
            self.assertTrue(any('Missing host apk binary' in e for e in errs), errs)

            # Even if real host apk is present, unsigned fake packages must fail both verify and native-run.
            real_host_apk = APK
            self.assertTrue(real_host_apk.is_file(), real_host_apk)
            ha_dst = base / 'topdir/staging_dir/host/bin/apk'
            ha_dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(real_host_apk, ha_dst)
            errs = native_seed.verify_seed_root(base, check_apk_verify=True)
            self.assertTrue(any('host apk verify failed' in e for e in errs), errs)

            res = subprocess.run(
                [
                    'python3', str(SCRIPTS_DIR / 'native-run.py'),
                    '--repo', str(REPO_ROOT),
                    '--stage', 'm1',
                    '--seed-dir', str(base),
                    '--nonblocking',
                    '--', '/usr/bin/bash', '-c', 'echo SHOULD_NOT_RUN',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertNotIn('SHOULD_NOT_RUN', res.stdout)

    def test_kernel_uapi_version_matches_source(self):
        version = native_seed.read_kernel_uapi_version(REPO_ROOT)
        spec = recipes.m2_2_specs()[0]
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / 'config'
            config.write_text('CONFIG_USE_APK=y\nCONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n')
            inputs = recipes.effective_build_inputs(REPO_ROOT, config, (spec,))['packages'][spec.target]
        self.assertEqual(inputs['version'], version)
        self.assertRegex(inputs['source_sha256'], r'^[0-9a-f]{64}$')
        self.assertIn(f'PKG_SOURCE=linux-{version}.tar.xz\n', inputs['make'])
        self.assertIn(f'PKG_SOURCE_URL=@KERNEL/linux/kernel/v{version.split(".")[0]}.x\n', inputs['make'])
        self.assertEqual([path for path, _ in inputs['rules']], [f'{spec.target}/Makefile'])

    def test_kernel_uapi_version_is_independent_of_boot_kernel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata = root / recipes.m2_2_specs()[0].target / 'Makefile'
            metadata.parent.mkdir(parents=True)
            for version in ('6.12', '6.12.10', '7.4'):
                metadata.write_text(f'PKG_VERSION:={version}\n')
                self.assertEqual(native_seed.read_kernel_uapi_version(root), version)
            metadata.write_text('PKG_VERSION:=7.4-rc1\n')
            with self.assertRaises(ValueError):
                native_seed.read_kernel_uapi_version(root)

    def test_refresh_target_rejects_non_m1_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                native_seed.refresh_seed_targets(
                    REPO_ROOT,
                    Path(tmp),
                    REPO_ROOT / 'configs/native-seed.config',
                    targets=['package/system/systemd/compile'],
                    jobs=1,
                    verbose=False,
                )

    def test_verify_gawk_sanity_detects_missing_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            errs = native_seed.verify_gawk_sanity(Path(tmp))
            self.assertTrue(any('Missing /usr/bin/gawk' in e for e in errs), errs)


if __name__ == '__main__':
    unittest.main()
