#!/usr/bin/env python3
"""Host unit tests for M2-B/M2-C native toolchain recipes, native-m2.py, and native-m2-audit.py."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from native_test import APK, HOST


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))

from native_build.inputs import digest
from native_build.m2 import gcc_config, recipes
from native_build.root.repository import imports
from native_build.runner import cli as native_run


def _load_module(name: str, filename: str):
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


native_seed = _load_module('native_seed', 'native-seed.py')
native_m2 = _load_module('native_m2', 'native-m2.py')
native_m2_audit = _load_module('native_m2_audit', 'native-m2-audit.py')


M2_PLANNED_VERSIONS = {
    'linux-uapi-headers': f'{native_seed.read_kernel_uapi_version(REPO_ROOT)}-r1',
    'libc': '2.44-r8',
    'libpthread': '2.44-r8',
    'librt': '2.44-r8',
    'libthread-db': '2.44-r8',
    'libc-dev': '2.44-r8',
    'libc-static': '2.44-r8',
    'glibc-gconv': '2.44_p1-r9',
    'ldd': '2.44-r8',
    'ldconfig': '2.44-r8',
    'glibc-getent': '2.44_p3-r9',
    'glibc-locale-utf8': '2.44_p2-r8',
    'glibc-extra-libs': '2.44-r8',
    'libgcc1': '15.3.0-r19',
    'libstdcpp6': '15.3.0-r19',
    'libatomic1': '15.3.0-r19',
    'libquadmath1': '15.3.0-r19',
    'libgomp1': '15.3.0-r19',
    'gcc': '15.3.0-r19',
    'libbfd': '2.46.0-r6',
    'libctf': '2.46.0-r6',
    'libopcodes': '2.46.0-r6',
    'objdump': '2.46.0-r6',
    'ar': '2.46.0-r6',
    'binutils': '2.46.0-r6',
    'zlib': '2.3.3-r7',
    'zlib-dev': '2.3.3-r7',
    'libzstd': '1.6.0-r4',
    'libzstd-dev': '1.6.0-r4',
    'make': '4.4.1-r7',
    'libpkgconf': '1.8.0-r7',
    'pkgconf': '1.8.0-r7',
}


def _make_synthetic_provenance() -> dict[str, dict[str, object]]:
    prov: dict[str, dict[str, object]] = {}
    for key in native_m2.M2_REQUIRED_PROVENANCE_KEYS:
        digest = hashlib.sha256(f'stage3:{key}'.encode('utf-8')).hexdigest()
        prov[key] = {
            'matched': True,
            'stage3_sha256': digest,
            'installed_sha256': digest,
        }
    return prov


def _make_synthetic_compare_record(label: str, *, compared_objects: int = 512) -> dict[str, object]:
    return {
        'label': label,
        'passed': True,
        'status': 'pass',
        'stage_current': 'stage3',
        'stage_final': 'stage3',
        'stage_last': 'stage3',
        'compare_marker_exists': True,
        'bad_compare_exists': False,
        'stage2_lean_exists': False,
        'layout': 'unstaged',
        'compared_objects': compared_objects,
        'differing_objects': 0,
        'missing_stage2': 0,
        'missing_stage3': 0,
        'compared_components': ['gcc'],
        'config_checks': {
            'build_triple': True,
            'host_triple': True,
            'target_triple': True,
            'enable_bootstrap': True,
            'build_config_no': True,
            'out_of_tree': True,
        },
        'log_checks': {
            'comparing_stages_2_and_3': True,
            'comparison_successful': True,
            'no_comparison_failure': True,
            'comparison_order_valid': True,
        },
        'stage3_binary_provenance': _make_synthetic_provenance(),
    }


def _build_synthetic_m2_dir(base: Path) -> tuple[Path, dict[str, object]]:
    """Create a structurally valid synthetic m2-toolchain-root + repo + manifest for unit tests."""
    m2_dir = base / 'native-m2'
    root_dir = m2_dir / native_m2.M2_ROOT_NAME
    repo_dir = m2_dir / native_m2.M2_REPO_DIR_NAME
    for rel in (
        'usr/bin',
        'usr/sbin',
        'usr/lib/apk/db',
        'usr/lib/apk/packages',
        'etc/apk/keys',
        'dev',
        'proc',
        'tmp',
        'work',
    ):
        (root_dir / rel).mkdir(parents=True, exist_ok=True)
    os.symlink('usr/bin', root_dir / 'bin')
    os.symlink('usr/sbin', root_dir / 'sbin')
    os.symlink('usr/lib', root_dir / 'lib')
    os.symlink('usr/lib', root_dir / 'lib64')
    os.symlink('lib', root_dir / 'usr/lib64')

    (root_dir / 'usr/bin/binutils-strings').write_bytes(b'stub-strings')
    (root_dir / 'usr/lib/apk/packages/binutils.alternatives').write_text(
        '200:/usr/bin/strings:/usr/bin/binutils-strings\n'
    )
    native_m2.apply_m2_alternatives(root_dir)

    (root_dir / 'etc/apk/arch').write_text('x86_64\n')
    (root_dir / 'etc/apk/world').write_text('\n'.join(native_m2.M2_ROOT_APKS) + '\n')
    pub_key = root_dir / 'etc/apk/keys/public-key.pem'
    pub_key.write_text('-----BEGIN PUBLIC KEY-----\nMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEtest\n-----END PUBLIC KEY-----\n')

    # Populate synthetic installed DB matching exact M2_ROOT_APKS and M2_PLANNED_VERSIONS.
    db_lines: list[str] = []
    for pkg in native_m2.M2_ROOT_APKS:
        db_lines.append(f'P:{pkg}')
        db_lines.append(f'V:{M2_PLANNED_VERSIONS[pkg]}')
        db_lines.append('')
    (root_dir / 'usr/lib/apk/db/installed').write_text('\n'.join(db_lines) + '\n')

    # Populate only the installed M2 selection and packages.adb.
    repo_dir.mkdir(parents=True, exist_ok=True)
    apks_map: dict[str, str] = {}
    for pkg in native_m2.M2_ROOT_APKS:
        fname = f'{pkg}-{M2_PLANNED_VERSIONS[pkg]}.apk'
        apk_path = repo_dir / fname
        apk_path.write_bytes(f'fake-apk:{fname}'.encode('utf-8'))
        apks_map[fname] = native_seed.sha256_file(apk_path)
    index_path = repo_dir / 'packages.adb'
    index_path.write_bytes(b'fake-packages-adb')

    compare_report = native_m2.build_compare_report(
        _make_synthetic_compare_record('m2.1'),
    )
    compare_path = m2_dir / native_m2.M2_COMPARE_REPORT_NAME
    compare_path.write_text(json.dumps(compare_report, indent=2, sort_keys=True) + '\n')

    tree_sha = native_seed.compute_tree_sha256(root_dir)
    manifest: dict[str, object] = {
        'schema_version': native_m2.M2_SCHEMA,
        'stage': 'm2',
        'generation_id': 'm2-0123456789abcdef',
        'public_key_sha256': native_seed.sha256_file(pub_key),
        'index_sha256': native_seed.sha256_file(index_path),
        'apks': apks_map,
        'installed_packages': sorted(native_m2.M2_ROOT_APKS),
        'repo_only_packages': [],
        'compare_evidence': {
            'passed': True,
            'status': 'pass',
            'report_rel': native_m2.M2_COMPARE_REPORT_NAME,
            'report_sha256': native_seed.sha256_file(compare_path),
            'compared_objects': 512,
            'differing_objects': 0,
            'missing_stage2': 0,
            'missing_stage3': 0,
            'bootstrap': _make_synthetic_compare_record('m2.1'),
        },
        'root_tree_sha256': tree_sha,
        'root_rel': native_m2.M2_ROOT_NAME,
    }
    (m2_dir / native_m2.M2_MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    return m2_dir, manifest


class NativeM2GatesTests(unittest.TestCase):
    def test_rebuild_env_exact_gate(self):
        self.assertFalse(native_m2.validate_rebuild_env({}))
        self.assertTrue(native_m2.validate_rebuild_env({'NATIVE_REBUILD': '1'}))
        for bad in ('0', '2', 'true', 'yes', ''):
            with self.assertRaises(ValueError):
                native_m2.validate_rebuild_env({'NATIVE_REBUILD': bad})
            env = {k: v for k, v in os.environ.items() if k != 'NATIVE_ROOT'}
            env['NATIVE_REBUILD'] = bad
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / 'native-m2.py'), '--dry-run'],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 2, msg=f'NATIVE_REBUILD={bad!r} must exit 2')

    def test_reject_unaudited_root_overrides(self):
        for script in ('native-m2.py', 'native-m2-audit.py'):
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / script), '--root', '/tmp/fake'],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 2)
            self.assertIn('--root', res.stderr)

            env = {'PATH': '/usr/bin:/bin', 'NATIVE_ROOT': '/tmp/fake'}
            res2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / script)],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res2.returncode, 2)
            self.assertIn('NATIVE_ROOT', res2.stderr)

    def test_dry_run_strictly_zero_writes(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'never-created-m2'
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-m2.py'),
                    '--output-dir', str(out_dir),
                    '--phase', 'm2.1',
                    '--dry-run',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertFalse(out_dir.exists(), 'dry-run must not create output_dir')
            plan = json.loads(res.stdout)
            self.assertEqual(plan['phase'], 'm2.1')
            self.assertEqual(len(plan['steps']), 1)
            self.assertEqual(plan['steps'][0]['stage'], 'm2-final')
            self.assertEqual(plan['steps'][0]['phase'], 'm2.1')

            # Default phase ('all') covers M2.1 (single 3-stage GCC) -> M2.2 (base tools) -> assemble.
            res_all = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / 'native-m2.py'),
                    '--output-dir', str(out_dir),
                    '--dry-run',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res_all.returncode, 0, msg=res_all.stderr)
            self.assertFalse(out_dir.exists(), 'default all dry-run must not create output_dir')
            plan_all = json.loads(res_all.stdout)
            self.assertEqual(plan_all['phase'], 'all')
            self.assertEqual(
                [s['stage'] for s in plan_all['steps']],
                ['m2-final', 'm2-final', 'm2-assemble'],
            )
            assemble_step = plan_all['steps'][-1]
            self.assertEqual(assemble_step['repo_apks'], assemble_step['root_apks'])
            self.assertEqual(len(assemble_step['root_apks']), 25)
            self.assertEqual(assemble_step['repo_only_apks'], [])

    def test_make_dry_run_native_m2_zero_writes(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'make-n-never-created'
            res = subprocess.run(
                ['make', '-C', str(REPO_ROOT), '-n', 'world', f'NATIVE_M2_DIR={out_dir}'],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertFalse(out_dir.exists(), 'make -n world must not create output dir')
            self.assertIn('native-prep-world', res.stdout)
            self.assertNotIn('checkout-lock.py', res.stdout)

    def test_build_make_cmd_m2_1_gcc_bootstrap(self):
        gcc_spec = native_m2.m2_1_spec()
        self.assertEqual(gcc_spec.target, 'package/feeds/packages/gcc')
        self.assertEqual(gcc_spec.extra_make_vars.get('NATIVE_GCC_BOOTSTRAP'), '1')
        cmd = native_m2.build_make_cmd(
            repo=REPO_ROOT,
            seed_dir=REPO_ROOT / 'build_dir/native-seed',
            output_dir=REPO_ROOT / 'build_dir/native-m2',
            stage='m2-final',
            spec=gcc_spec,
            jobs=8,
            overlay_upper=REPO_ROOT / 'build_dir/native-m2/layers/m2-m1-crt-layer/upper',
            elf_abi_bootstrap_root=REPO_ROOT / 'build_dir/native-seed/seed-root-m1',
        )
        self.assertIn('-r', cmd)
        c_idx = cmd.index('-C')
        self.assertEqual(cmd[c_idx + 1], str(REPO_ROOT / 'package/feeds/packages/gcc'))
        self.assertIn(f'TOPDIR={REPO_ROOT}', cmd)
        self.assertIn('BUILD_SUBDIR=package/feeds/packages/gcc', cmd)
        self.assertIn('NATIVE_BUILD=1', cmd)
        self.assertIn('NATIVE_BOOTSTRAP_STAGE=m1', cmd)
        self.assertIn(f'NATIVE_REPO_DIR={REPO_ROOT}/build_dir/native-m2/stages/m2-final/packages', cmd)
        self.assertIn('ROLLING_APK_DIR=', cmd)
        self.assertIn('NATIVE_GCC_BOOTSTRAP=1', cmd)
        self.assertIn('compile', cmd)
        self.assertNotIn('package/feeds/packages/gcc/compile', cmd)
        self.assertTrue(any(tok.startswith('NATIVE_BOOTSTRAP_UPPER=') for tok in cmd))

    def test_m2_1_and_m2_2_specs_and_package_inventories(self):
        spec_1 = native_m2.m2_1_spec()
        self.assertEqual(spec_1.target, 'package/feeds/packages/gcc')
        self.assertEqual(spec_1.extra_make_vars.get('NATIVE_GCC_BOOTSTRAP'), '1')
        uapi, glibc, libs, tools = native_m2.m2_2_specs()
        self.assertEqual(uapi.select_packages, ('linux-uapi-headers',))
        self.assertEqual(glibc.select_packages, native_m2.GLIBC_CORE_PACKAGES)
        self.assertEqual(
            [s.target for s in libs],
            ['package/libs/zlib', 'package/feeds/packages/zstd', 'package/feeds/packages/pkgconf'],
        )
        self.assertEqual(
            [s.target for s in tools],
            ['package/devel/binutils', 'package/feeds/packages/make'],
        )
        self.assertEqual(len(native_m2.M2_NON_GCC_REPO_APKS), 19)
        self.assertEqual(len(native_m2.GCC_APK_NAMES), 45)
        self.assertIn('libhwasan0', native_m2.GCC_OPTIONAL_APKS)
        self.assertEqual(len(native_m2.M2_ROOT_APKS), 25)
        self.assertEqual(native_m2.M2_REPO_ONLY_APKS, ())
        self.assertEqual(native_m2.M2_REPO_APKS, native_m2.M2_ROOT_APKS)
        self.assertEqual(len(set(native_m2.M2_REPO_APKS)), 25)
        self.assertNotIn('glibc-getent', native_m2.M2_REPO_APKS)
        self.assertNotIn('zlib-dev', native_m2.M2_ROOT_APKS)
        self.assertNotIn('libzstd-dev', native_m2.M2_ROOT_APKS)
        self.assertNotIn('libc-static', native_m2.M2_ROOT_APKS)
        self.assertNotIn('ldd', native_m2.M2_REPO_APKS)
        self.assertNotIn('ldd', native_m2.M2_ROOT_APKS)
        self.assertIn('libquadmath1', native_m2.M2_ROOT_APKS)
        self.assertNotIn('libquadmath0', native_m2.M2_REPO_APKS)

    def test_gcc_core_scope(self):
        core = {'libgcc1', 'libstdcpp6', 'libatomic1', 'libquadmath1', 'libgomp1', 'gcc'}
        self.assertEqual(set(native_m2.GCC_CORE_APKS), core)
        self.assertEqual(set(native_m2.overlay_packages()['stage3']), core)
        self.assertNotIn('glibc32', native_m2.overlay_packages())
        self.assertEqual(native_m2.overlay_packages(True)['glibc32'],
                         ('gcc-stage3-i686',))
        for packages in native_m2.overlay_packages().values():
            self.assertEqual(set(packages).intersection(native_m2.GCC_APK_NAMES), core)
        self.assertEqual(set(native_m2.M2_ROOT_APKS).intersection(native_m2.GCC_APK_NAMES), core)
        self.assertFalse(set(native_m2.M2_REPO_ONLY_APKS).intersection(native_m2.M2_ROOT_APKS))
        self.assertFalse(set(native_m2.M2_NON_GCC_REPO_APKS).intersection(native_m2.GCC_APK_NAMES))

    def test_kernel_and_native_build_modes_are_exclusive(self):
        result = subprocess.run(
            ['make', '-C', str(REPO_ROOT), 'NATIVE_BUILD=1', 'NATIVE_KERNEL_TRACK=1', 'help'],
            capture_output=True, text=True, timeout=15, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('cannot be combined with NATIVE_KERNEL_TRACK=1', result.stderr)

    def test_select_stage_apks_exact_and_errors(self):
        with tempfile.TemporaryDirectory() as td:
            pkg_dir = Path(td)
            (pkg_dir / 'libc-2.44-r8.apk').write_bytes(b'x')
            (pkg_dir / 'libquadmath1-15.3.0-r19.apk').write_bytes(b'x')

            selected = native_m2.select_stage_apks(pkg_dir, ('libc', 'libquadmath1'))
            self.assertEqual([p.name for p in selected], ['libc-2.44-r8.apk', 'libquadmath1-15.3.0-r19.apk'])

            with self.assertRaises(RuntimeError):
                native_m2.select_stage_apks(pkg_dir, ('libc', 'missing-pkg'))

            with self.assertRaisesRegex(RuntimeError, 'Unexpected APKs'):
                native_m2.select_stage_apks(pkg_dir, ('libc',), exact=True)
            with self.assertRaisesRegex(RuntimeError, 'Duplicate APK selection'):
                native_m2.select_stage_apks(pkg_dir, ('libc', 'libc'))
            (pkg_dir / 'libc-2.44-r9.apk').write_bytes(b'y')
            with self.assertRaises(RuntimeError):
                native_m2.select_stage_apks(pkg_dir, ('libc',))

class NativeM2VerifyAndCompareTests(unittest.TestCase):
    def test_verify_m2_root_valid_and_tamper_cases(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            m2_dir, manifest = _build_synthetic_m2_dir(base)
            root_dir = m2_dir / native_m2.M2_ROOT_NAME
            manifest_path = m2_dir / native_m2.M2_MANIFEST_NAME

            # Baseline synthetic M2 root passes structural + hash verification.
            self.assertEqual(native_m2.verify_m2_root(m2_dir, check_apk_verify=False), [])
            # M2 root must NOT have /usr/bin/sh -> bash.
            self.assertFalse((root_dir / 'usr/bin/sh').exists() or (root_dir / 'usr/bin/sh').is_symlink())
            self.assertEqual(os.readlink(root_dir / 'usr/bin/strings'), '/usr/bin/binutils-strings')

            # 1. Tampering a file inside m2-toolchain-root must fail root_tree_sha256.
            (root_dir / 'usr/bin/binutils-strings').write_bytes(b'tampered!')
            errs = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('SHA-256 mismatch' in e for e in errs), msg=errs)
            (root_dir / 'usr/bin/binutils-strings').write_bytes(b'stub-strings')
            self.assertEqual(native_m2.verify_m2_root(m2_dir, check_apk_verify=False), [])

            # 2. Plan A violation: stray /usr/include/zlib.h in m2-toolchain-root.
            (root_dir / 'usr/include').mkdir(parents=True, exist_ok=True)
            (root_dir / 'usr/include/zlib.h').write_text('/* forbidden */\n')
            errs_pa = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('Plan A violation' in e for e in errs_pa), msg=errs_pa)
            (root_dir / 'usr/include/zlib.h').unlink()
            (root_dir / 'usr/include').rmdir()

            # 3. Mixing M1 package (bash) into installed DB or repo must fail.
            installed_db = root_dir / 'usr/lib/apk/db/installed'
            orig_db = installed_db.read_text()
            installed_db.write_text(orig_db + '\nP:bash\nV:5.3-r5\n\n')
            errs_m1 = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('Unexpected packages installed' in e and 'bash' in e for e in errs_m1), msg=errs_m1)
            installed_db.write_text(orig_db.replace('V:15.3.0-r19', 'V:15.3.0-r18', 1))
            errs_ver = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('version mismatch' in e for e in errs_ver), msg=errs_ver)
            installed_db.write_text(orig_db)

            # 4. Missing or failing compare_evidence must fail.
            bad_manifest = dict(manifest)
            bad_manifest['compare_evidence'] = {'passed': False, 'status': 'fail'}
            manifest_path.write_text(json.dumps(bad_manifest))
            errs_cmp = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('compare_evidence' in e for e in errs_cmp), msg=errs_cmp)

            # 5. compare_evidence with < 500 objects or stage2-lean must fail.
            bad_manifest2 = json.loads(json.dumps(manifest))
            bad_manifest2['compare_evidence']['bootstrap']['compared_objects'] = 100
            bad_manifest2['compare_evidence']['bootstrap']['stage2_lean_exists'] = True
            manifest_path.write_text(json.dumps(bad_manifest2))
            errs_cmp2 = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('compared_objects' in e for e in errs_cmp2), msg=errs_cmp2)
            self.assertTrue(any('stage2_lean_exists' in e for e in errs_cmp2), msg=errs_cmp2)
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')

            # 5b. compare_evidence bypass attempts: omitted report_rel/sha, traversal, bool-as-int, missing provenance.
            for label_case, mutator, expected_substr in (
                (
                    'missing_report_rel',
                    lambda m: m['compare_evidence'].pop('report_rel', None),
                    'missing report_rel',
                ),
                (
                    'traversal_report_rel',
                    lambda m: m['compare_evidence'].__setitem__('report_rel', '../escape.json'),
                    'safe relative path',
                ),
                (
                    'missing_report_sha',
                    lambda m: m['compare_evidence'].pop('report_sha256', None),
                    'report_sha256',
                ),
                (
                    'bool_differing_objects',
                    lambda m: m['compare_evidence']['bootstrap'].__setitem__('differing_objects', False),
                    'differing_objects',
                ),
                (
                    'missing_provenance',
                    lambda m: m['compare_evidence']['bootstrap'].pop('stage3_binary_provenance', None),
                    'stage3_binary_provenance',
                ),
            ):
                bad_m = json.loads(json.dumps(manifest))
                mutator(bad_m)
                manifest_path.write_text(json.dumps(bad_m))
                errs_b = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
                self.assertTrue(
                    any(expected_substr in e for e in errs_b),
                    msg=f'{label_case}: expected {expected_substr!r} in {errs_b}',
                )
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')

            # 6. Forged / unsigned APK must fail when check_apk_verify=True (if host apk exists).
            host_apk = native_m2._find_host_apk(m2_dir, repo=REPO_ROOT)
            if host_apk is not None:
                errs_sig = native_m2.verify_m2_root(m2_dir, check_apk_verify=True, repo=REPO_ROOT)
                self.assertTrue(any('apk verify failed' in e for e in errs_sig), msg=errs_sig)

            # 7. Private key inside root must fail.
            (root_dir / 'etc/apk/keys/private-key.pem').write_text('-----BEGIN PRIVATE KEY-----\nfake\n')
            errs_pk = native_m2.verify_m2_root(m2_dir, check_apk_verify=False)
            self.assertTrue(any('Private key' in e for e in errs_pk), msg=errs_pk)

    def test_audit_gcc_bootstrap_compare_unstaged_staged_and_failures(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            build = root / 'gcc-15.3.0-build'
            inst = root / 'ipkg-install'
            log = root / 'gcc.log'
            build.mkdir()
            valid_cfg = (
                '  $ /work/src/configure --build=x86_64-openwrt-linux-gnu '
                '--host=x86_64-openwrt-linux-gnu --target=x86_64-openwrt-linux-gnu '
                '--enable-bootstrap --with-build-config=no\n'
                "BUILD_CONFIG=''\n"
                "build='x86_64-openwrt-linux-gnu'\n"
                "host='x86_64-openwrt-linux-gnu'\n"
                "target='x86_64-openwrt-linux-gnu'\n"
            )
            (build / 'config.log').write_text(valid_cfg)
            (build / 'stage_current').write_text('stage3\n')
            (build / 'stage_final').write_text('stage3\n')
            (build / 'stage_last').write_text('stage3\n')
            (build / 'compare').write_text('timestamp\n')
            valid_log = 'Comparing stages 2 and 3\nComparison successful.\n'
            log.write_text(valid_log)

            # Unstaged post-`make bootstrap` layout: prev-gcc vs gcc + target libgcc + post-compare libquadmath.
            (build / 'prev-gcc').mkdir()
            (build / 'gcc').mkdir()
            elf_hdr_a = b'\x7fELF' + b'A' * 12
            elf_hdr_b = b'\x7fELF' + b'B' * 12
            for i in range(505):
                # Differing 16-byte ELF header bytes after magic, identical body beyond byte 16.
                payload = f'object-body-{i:04d}'.encode('utf-8') * 4
                (build / 'prev-gcc' / f'obj_{i:04d}.o').write_bytes(elf_hdr_a + payload)
                (build / 'gcc' / f'obj_{i:04d}.o').write_bytes(elf_hdr_b + payload)

            # Empty prev-fixincludes/ vs post-compare all-host fixincludes/*.o (bootstrap_fixincludes=no).
            (build / 'prev-fixincludes').mkdir()
            (build / 'fixincludes').mkdir()
            (build / 'fixincludes/fixfixes.o').write_bytes(elf_hdr_b + b'F' * 16)

            # Bootstrapped target libgcc + post-compare-only libquadmath.
            triple = native_m2.M2_GCC_TARGET_TRIPLE
            (build / f'prev-{triple}/libgcc').mkdir(parents=True)
            (build / f'{triple}/libgcc').mkdir(parents=True)
            (build / f'{triple}/libquadmath/.libs').mkdir(parents=True)
            (build / f'{triple}/libstdc++-v3/src/.libs').mkdir(parents=True)
            (build / f'{triple}/libatomic/.libs').mkdir(parents=True)
            (build / f'{triple}/libgomp/.libs').mkdir(parents=True)
            (build / 'lto-plugin/.libs').mkdir(parents=True)
            (build / f'prev-{triple}/libgcc/unwind.o').write_bytes(elf_hdr_a + b'0' * 16)
            (build / f'{triple}/libgcc/unwind.o').write_bytes(elf_hdr_b + b'0' * 16)
            (build / f'{triple}/libquadmath/quad.o').write_bytes(elf_hdr_b + b'Q' * 16)

            # Full stage3 binaries, LTO plugin, and runtime libs matching installed destdir.
            libexec = inst / f'usr/lib/gcc/{triple}/15.3.0'
            libexec.mkdir(parents=True)
            (inst / 'usr/bin').mkdir(parents=True, exist_ok=True)
            (inst / 'usr/lib').mkdir(parents=True, exist_ok=True)
            for src_name, dst_path in (
                ('cc1', libexec / 'cc1'),
                ('cc1plus', libexec / 'cc1plus'),
                ('lto1', libexec / 'lto1'),
                ('lto-wrapper', libexec / 'lto-wrapper'),
                ('collect2', libexec / 'collect2'),
                ('xgcc', inst / 'usr/bin/gcc'),
                ('xg++', inst / 'usr/bin/g++'),
                ('cpp', inst / 'usr/bin/cpp'),
                ('gcov', inst / 'usr/bin/gcov'),
                ('gcov-dump', inst / 'usr/bin/gcov-dump'),
                ('gcov-tool', inst / 'usr/bin/gcov-tool'),
                ('lto-dump', inst / 'usr/bin/lto-dump'),
                ('gcc-ar', inst / 'usr/bin/gcc-ar'),
                ('gcc-nm', inst / 'usr/bin/gcc-nm'),
                ('gcc-ranlib', inst / 'usr/bin/gcc-ranlib'),
            ):
                blob = f'bin:{src_name}'.encode('utf-8')
                (build / 'gcc' / src_name).write_bytes(blob)
                dst_path.write_bytes(blob)

            plugin_blob = b'bin:liblto_plugin.so'
            (build / 'lto-plugin/.libs/liblto_plugin.so').write_bytes(plugin_blob)
            (libexec / 'liblto_plugin.so').write_bytes(plugin_blob)

            # Runtime libraries (real versioned .so + SONAME symlinks).
            for soname, real_name, subdir in (
                ('libgcc_s.so.1', 'libgcc_s.so.1', 'libgcc'),
                ('libstdc++.so.6', 'libstdc++.so.6.0.34', 'libstdc++-v3/src/.libs'),
                ('libatomic.so.1', 'libatomic.so.1.2.0', 'libatomic/.libs'),
                ('libquadmath.so.0', 'libquadmath.so.0.0.0', 'libquadmath/.libs'),
                ('libgomp.so.1', 'libgomp.so.1.0.0', 'libgomp/.libs'),
            ):
                blob = f'lib:{real_name}'.encode('utf-8')
                (build / triple / subdir / real_name).write_bytes(blob)
                (inst / 'usr/lib' / real_name).write_bytes(blob)
                if soname != real_name:
                    os.symlink(real_name, inst / 'usr/lib' / soname)

            res = native_m2.audit_gcc_bootstrap_compare(
                build, label='m2.3c', gcc_install_dir=inst, compile_log=log,
            )
            self.assertTrue(res['passed'], msg=res['errors'])
            self.assertEqual(res['layout'], 'unstaged')
            self.assertEqual(res['compared_objects'], 506)
            self.assertEqual(res['differing_objects'], 0)
            self.assertEqual(res['missing_stage2'], 0)
            self.assertEqual(res['missing_stage3'], 0)
            self.assertEqual(
                res['skipped_post_compare_host_components'],
                ['fixincludes'],
            )
            self.assertEqual(
                res['skipped_post_compare_target_subdirs'],
                ['libatomic', 'libgomp', 'libquadmath', 'libstdc++-v3'],
            )

            # Negative: an empty prev-libcpp/ with libcpp/*.o must NOT be silently skipped.
            (build / 'prev-libcpp').mkdir()
            (build / 'libcpp').mkdir()
            (build / 'libcpp/lex.o').write_bytes(elf_hdr_b + b'L' * 16)
            res_empty_libcpp = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_empty_libcpp['passed'])
            self.assertEqual(res_empty_libcpp['missing_stage2'], 1)
            (build / 'libcpp/lex.o').unlink()
            (build / 'libcpp').rmdir()
            (build / 'prev-libcpp').rmdir()
            self.assertEqual(set(res['stage3_binary_provenance'].keys()), set(native_m2.M2_REQUIRED_PROVENANCE_KEYS))

            # Negative 1: 1-byte diff past byte 16 must fail.
            (build / 'gcc' / 'obj_0010.o').write_bytes(elf_hdr_b + b'DIFFERENT_PAYLOAD')
            res_diff = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_diff['passed'])
            self.assertEqual(res_diff['differing_objects'], 1)
            (build / 'gcc' / 'obj_0010.o').write_bytes(
                elf_hdr_b + f'object-body-{10:04d}'.encode('utf-8') * 4
            )

            # Negative 1b: short (<=16 byte) or non-ELF object must fail comparison.
            (build / 'prev-gcc' / 'obj_0011.o').write_bytes(b'\x7fELF' + b'\x00' * 12)
            (build / 'gcc' / 'obj_0011.o').write_bytes(b'\x7fELF' + b'\x00' * 12)
            res_short = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_short['passed'])
            self.assertEqual(res_short['differing_objects'], 1)
            (build / 'prev-gcc' / 'obj_0011.o').write_bytes(b'NOT_ELF_HEADER!!' + b'X' * 32)
            (build / 'gcc' / 'obj_0011.o').write_bytes(b'NOT_ELF_HEADER!!' + b'X' * 32)
            res_nonelf = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_nonelf['passed'])
            self.assertEqual(res_nonelf['differing_objects'], 1)
            (build / 'prev-gcc' / 'obj_0011.o').write_bytes(elf_hdr_a + f'object-body-{11:04d}'.encode('utf-8') * 4)
            (build / 'gcc' / 'obj_0011.o').write_bytes(elf_hdr_b + f'object-body-{11:04d}'.encode('utf-8') * 4)

            # Negative 2: stage2-lean marker must fail.
            (build / 'stage2-lean').write_text('timestamp\n')
            res_lean = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_lean['passed'])
            self.assertTrue(res_lean['stage2_lean_exists'])
            (build / 'stage2-lean').unlink()

            # Negative 3: installed cc1 or stage3 runtime lib mismatch must fail.
            (libexec / 'cc1').write_bytes(b'stage1-impostor')
            res_prov = native_m2.audit_gcc_bootstrap_compare(build, gcc_install_dir=inst, compile_log=log)
            self.assertFalse(res_prov['passed'])
            self.assertTrue(any('cc1' in e for e in res_prov['errors']))
            (libexec / 'cc1').write_bytes(b'bin:xgcc')  # reset below
            (libexec / 'cc1').write_bytes(b'bin:cc1')

            (inst / 'usr/lib/libstdc++.so.6.0.34').write_bytes(b'stage1-libstdcpp')
            res_prov_lib = native_m2.audit_gcc_bootstrap_compare(build, gcc_install_dir=inst, compile_log=log)
            self.assertFalse(res_prov_lib['passed'])
            self.assertTrue(any('libstdc++.so.6' in e for e in res_prov_lib['errors']))
            (inst / 'usr/lib/libstdc++.so.6.0.34').write_bytes(b'lib:libstdc++.so.6.0.34')

            # Negative 4: .bad_compare marker must fail.
            (build / '.bad_compare').write_text('gcc/foo.o differs\n')
            res_bad = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_bad['passed'])
            self.assertTrue(res_bad['bad_compare_exists'])
            (build / '.bad_compare').unlink()

            # Negative 5: missing stage2 counterpart AND extra stage2-only object (missing stage3) must fail.
            (build / 'gcc' / 'extra_only_stage3.o').write_bytes(elf_hdr_b + b'X' * 16)
            res_miss = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_miss['passed'])
            self.assertEqual(res_miss['missing_stage2'], 1)
            (build / 'gcc' / 'extra_only_stage3.o').unlink()

            (build / 'prev-gcc' / 'extra_only_stage2.o').write_bytes(elf_hdr_a + b'Y' * 16)
            res_miss3 = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_miss3['passed'])
            self.assertEqual(res_miss3['missing_stage3'], 1)
            (build / 'prev-gcc' / 'extra_only_stage2.o').unlink()

            # Negative 5b: orphan prev-<comp> without <comp> must fail.
            (build / 'prev-orphan').mkdir()
            res_orphan = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_orphan['passed'])
            self.assertTrue(any('prev-orphan' in e for e in res_orphan['errors']))
            (build / 'prev-orphan').rmdir()

            # Negative 5c: in-tree configure, --disable-bootstrap, and bad compile log order/failure must fail.
            (build / 'config.log').write_text(valid_cfg.replace('/work/src/configure', './configure'))
            res_intree = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_intree['passed'])
            self.assertFalse(res_intree['config_checks']['out_of_tree'])
            (build / 'config.log').write_text(valid_cfg.replace('--enable-bootstrap', '--disable-bootstrap'))
            res_dis = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_dis['passed'])
            self.assertFalse(res_dis['config_checks']['enable_bootstrap'])
            (build / 'config.log').write_text(valid_cfg)

            log.write_text('Comparison successful.\nComparing stages 2 and 3\n')
            res_order = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_order['passed'])
            self.assertFalse(res_order['log_checks']['comparison_order_valid'])
            log.write_text('Comparing stages 2 and 3\nBootstrap comparison failure!\nComparison successful.\n')
            res_fail_log = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log)
            self.assertFalse(res_fail_log['passed'])
            self.assertFalse(res_fail_log['log_checks']['no_comparison_failure'])
            log.write_text(valid_log)

            # Negative 6: too few objects (< min_objects) must fail.
            res_few = native_m2.audit_gcc_bootstrap_compare(build, compile_log=log, min_objects=1000)
            self.assertFalse(res_few['passed'])
            self.assertTrue(any('minimum 1000' in e for e in res_few['errors']))

            # Staged layout (stage2-gcc / stage3-gcc) also passes cleanly.
            (build / 'stage_current').unlink()
            (build / 'prev-gcc').rename(build / 'stage2-gcc')
            (build / 'gcc').rename(build / 'stage3-gcc')
            res_staged = native_m2.audit_gcc_bootstrap_compare(
                build, label='m2.3a', gcc_install_dir=inst, compile_log=log,
            )
            self.assertTrue(res_staged['passed'], msg=res_staged['errors'])
            self.assertEqual(res_staged['layout'], 'staged')
            self.assertEqual(res_staged['compared_objects'], 505)

    def test_verify_cli_and_native_run_stage_m2_delegation(self):
        with tempfile.TemporaryDirectory() as td:
            missing_m2 = Path(td) / 'missing-m2'
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / 'native-m2.py'), '--output-dir', str(missing_m2), '--verify'],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 1)
            self.assertFalse(missing_m2.exists(), '--verify must be strictly read-only')

            # The runner uses the M2 verifier without demanding bash.
            m2_dir, _ = _build_synthetic_m2_dir(Path(td))
            self.assertEqual(native_run.verify_m2_root(m2_dir, check_apk_verify=False), [])

    def test_apk_audit_stdout_parsers_and_real_tamper_detection(self):
        # Pure parser assertions.
        self.assertEqual(native_m2.parse_apk_audit_system_output(''), [])
        self.assertEqual(native_m2.parse_apk_audit_system_output('\n'), [])
        sys_errs = native_m2.parse_apk_audit_system_output(
            'U usr/include/linux/version.h\nX usr/include/linux/types.h\n'
        )
        self.assertEqual(len(sys_errs), 2)

        clean_full = '\n'.join(sorted(native_m2.M2_ROOT_AUDIT_FULL_ALLOWED)) + '\n'
        self.assertEqual(native_m2.parse_apk_audit_full_output(clean_full), [])

        dirty_full = (
            clean_full
            + 'U usr/include/linux/version.h\n'
            + 'X usr/include/linux/types.h\n'
            + 'A usr/bin/rogue\n'
        )
        full_errs = native_m2.parse_apk_audit_full_output(dirty_full)
        self.assertEqual(len(full_errs), 3, msg=full_errs)

    def test_apk_audit_tamper_detection(self):
        host_apk = APK
        pub_key = HOST / 'keys/public-key.pem'
        m2_repo = Path(os.environ.get('NATIVE_M2_DIR', REPO_ROOT / 'build_dir/native-m2')) / 'repo'
        with tempfile.TemporaryDirectory(prefix='test-apk-audit-real.') as td:
            root = Path(td)
            for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
                (root / rel).mkdir(parents=True, exist_ok=True)
            os.symlink('usr/bin', root / 'bin')
            os.symlink('usr/sbin', root / 'sbin')
            os.symlink('usr/lib', root / 'lib')
            os.symlink('usr/lib', root / 'lib64')
            os.symlink('lib', root / 'usr/lib64')
            (root / 'etc/apk/keys/public-key.pem').write_bytes(pub_key.read_bytes())

            inst = subprocess.run(
                [
                    'unshare', '--user', '--map-root-user', '--net', '--',
                    str(host_apk.resolve()),
                    '--root', str(root.resolve()),
                    '--initdb', '--arch', 'x86_64',
                    '--keys-dir', str((root / 'etc/apk/keys').resolve()),
                    '--no-network', '--no-cache', '--no-logfile',
                    '--repositories-file', '/dev/null',
                    '--repository', f'file://{(m2_repo / "packages.adb").resolve()}',
                    'add', '--no-scripts', 'linux-uapi-headers', 'ldconfig', 'binutils',
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(inst.returncode, 0, msg=inst.stderr)
            for item in list((root / 'etc/apk').iterdir()):
                if item.name not in ('arch', 'world', 'keys'):
                    item.unlink()
            native_m2.apply_m2_alternatives(root)

            def _run_audit(mode: str) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [
                        'unshare', '--user', '--map-root-user', '--net', '--',
                        str(host_apk.resolve()),
                        '--root', str(root.resolve()),
                        '--arch', 'x86_64',
                        '--no-network', '--no-cache', '--no-logfile',
                        'audit', mode,
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )

            r_sys = _run_audit('--system')
            self.assertEqual(r_sys.returncode, 0, msg=r_sys.stderr)
            self.assertEqual(native_m2.parse_apk_audit_system_output(r_sys.stdout), [])

            r_full = _run_audit('--full')
            self.assertEqual(r_full.returncode, 0, msg=r_full.stderr)
            self.assertEqual(native_m2.parse_apk_audit_full_output(r_full.stdout), [])

            # Tamper tracked file, delete tracked file, and drop untracked rogue file.
            vh = root / 'usr/include/linux/version.h'
            vh.write_text(vh.read_text() + '\n/* tampered */\n')
            (root / 'usr/include/linux/types.h').unlink()
            (root / 'usr/bin/rogue').write_text('evil\n')

            r_sys_bad = _run_audit('--system')
            self.assertEqual(r_sys_bad.returncode, 0)
            bad_sys_errs = native_m2.parse_apk_audit_system_output(r_sys_bad.stdout)
            self.assertTrue(any('version.h' in e for e in bad_sys_errs), msg=bad_sys_errs)
            self.assertTrue(any('types.h' in e for e in bad_sys_errs), msg=bad_sys_errs)

            r_full_bad = _run_audit('--full')
            self.assertEqual(r_full_bad.returncode, 0)
            bad_full_errs = native_m2.parse_apk_audit_full_output(r_full_bad.stdout)
            self.assertTrue(any('version.h' in e for e in bad_full_errs), msg=bad_full_errs)
            self.assertTrue(any('types.h' in e for e in bad_full_errs), msg=bad_full_errs)
            self.assertTrue(any('usr/bin/rogue' in e for e in bad_full_errs), msg=bad_full_errs)

    def test_atomic_bundle_publish_and_rollback_on_failure(self):
        with tempfile.TemporaryDirectory(prefix='test-atomic-pub.') as td:
            out_dir = Path(td) / 'out'
            out_dir.mkdir()

            def _make_bundle(parent: Path, tag: str, freeze: bool = True) -> Path:
                b = parent / f'bundle-{tag}'
                b.mkdir()
                (b / native_m2.M2_COMPARE_REPORT_NAME).write_text(f'{{"tag":"{tag}"}}\n')
                (b / native_m2.M2_REPO_DIR_NAME).mkdir()
                (b / native_m2.M2_REPO_DIR_NAME / 'packages.adb').write_text(f'idx-{tag}')
                r = b / native_m2.M2_ROOT_NAME
                (r / 'usr/bin').mkdir(parents=True)
                (r / 'usr/bin/marker').write_text(f'root-{tag}')
                if freeze:
                    native_seed.freeze_tree_readonly(r)
                (b / native_m2.M2_MANIFEST_NAME).write_text(f'{{"generation_id":"m2-{tag}"}}\n')
                return b

            # 1. Initial publish into empty output_dir (preserving frozen 0o555 root mode).
            b1 = _make_bundle(Path(td), 'v1')
            native_m2._publish_m2_bundle_atomic(b1, out_dir)
            self.assertEqual(os.lstat(out_dir / native_m2.M2_ROOT_NAME).st_mode & 0o222, 0)
            self.assertIn('v1', (out_dir / native_m2.M2_MANIFEST_NAME).read_text())
            self.assertEqual((out_dir / native_m2.M2_ROOT_NAME / 'usr/bin/marker').read_text(), 'root-v1')
            self.assertEqual((out_dir / native_m2.M2_REPO_DIR_NAME / 'packages.adb').read_text(), 'idx-v1')

            # 2. Failed publish (missing manifest in staging bundle) must roll back cleanly to v1!
            b_broken = _make_bundle(Path(td), 'broken')
            (b_broken / native_m2.M2_MANIFEST_NAME).unlink()
            with self.assertRaises(FileNotFoundError):
                native_m2._publish_m2_bundle_atomic(b_broken, out_dir)
            self.assertIn('v1', (out_dir / native_m2.M2_MANIFEST_NAME).read_text())
            self.assertEqual((out_dir / native_m2.M2_ROOT_NAME / 'usr/bin/marker').read_text(), 'root-v1')
            self.assertEqual((out_dir / native_m2.M2_REPO_DIR_NAME / 'packages.adb').read_text(), 'idx-v1')
            self.assertIn('v1', (out_dir / native_m2.M2_COMPARE_REPORT_NAME).read_text())
            # No leftover .m2-publish.backup.* directories.
            self.assertEqual(list(out_dir.glob('.m2-publish.backup.*')), [])

            # 3. Overwrite publish over frozen v1 root succeeds cleanly.
            b2 = _make_bundle(Path(td), 'v2')
            native_m2._publish_m2_bundle_atomic(b2, out_dir)
            self.assertIn('v2', (out_dir / native_m2.M2_MANIFEST_NAME).read_text())
            self.assertEqual((out_dir / native_m2.M2_ROOT_NAME / 'usr/bin/marker').read_text(), 'root-v2')
            self.assertEqual((out_dir / native_m2.M2_REPO_DIR_NAME / 'packages.adb').read_text(), 'idx-v2')
            native_seed.make_tree_writable(out_dir)
            native_seed.make_tree_writable(b_broken)

    def test_uapi_probe_prints_sublevel_even_for_base_release(self):
        self.assertEqual(native_m2_audit.expected_uapi_output('7.4'), '7.4.0')
        self.assertEqual(native_m2_audit.expected_uapi_output('7.4.0'), '7.4.0')
        self.assertEqual(native_m2_audit.expected_uapi_output('7.4.1'), '7.4.1')

    def test_gcc_batch_versions(self):
        for version in ('15.3.0', '16.2.1'):
            inputs = {'packages': {native_m2.m2_1_spec().target: {
                'version': version, 'sources': {'date': '20261029'}}}}
            files = {f'{pkg}-{version}-r1.apk': 'x' for pkg in native_m2.GCC_APK_NAMES}
            manifest = {'apks': files, 'build_inputs': inputs}
            self.assertEqual(native_m2_audit._gcc_version(manifest), version)
            self.assertEqual(native_m2.compiler_identity(inputs).endswith(' 20261029'), version == '16.2.1')
            files[f'libgcc1-{version}-r8.apk'] = files.pop(f'libgcc1-{version}-r1.apk')
            self.assertEqual(native_m2.manifest_gcc_version(manifest), version)
            for extra in ('gcc-14.4.0-r1.apk', 'libgcc1-14.4.0-r1.apk', f'libgcc1-{version}-r7.apk'):
                with self.assertRaises(ValueError):
                    native_m2_audit._gcc_version({'apks': files | {extra: 'x'}})
            inputs['packages'][native_m2.m2_1_spec().target]['version'] = '14.4.0'
            with self.assertRaises(ValueError):
                native_m2_audit._gcc_version(manifest)

    def test_gcc_signed_payload_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            private = root / 'usr/lib/gcc' / native_m2.M2_GCC_TARGET_TRIPLE / '16'
            private.mkdir(parents=True)
            frontend = private / 'f951'
            frontend.write_bytes(b'stage3')
            info = dict(name='gcc-gfortran', version='16.2.1-r7', depends=['gcc=16.2.1-r2'])

            def check(owners=None):
                return native_m2_audit.gcc_package_errors(
                    'gcc-gfortran', '16.2.1-r7', info, '16.2.1-r2', root,
                    {} if owners is None else owners)

            with patch.dict(native_m2.GCC_FRONTENDS, {'gcc-gfortran': ('f951',)}):
                owners = {}
                self.assertEqual(check(owners), [])
                self.assertIn('Duplicate GCC file', str(check(owners)))
                for bad in ([], ['gcc'], ['gcc=16.2.1-r7'], ['gcc>=16.2.1-r2']):
                    info['depends'] = bad
                    self.assertIn('exact dependency', str(check()))
                info['depends'] = ['gcc=16.2.1-r2']
                for target in ('/etc/passwd', '../../../../outside', 'missing'):
                    (private / 'link').symlink_to(target)
                    self.assertIn('Invalid GCC package link', str(check()))
                    (private / 'link').unlink()
                dev = private / 'libgfortran.so'
                dev.symlink_to('../../../libgfortran.so.5')
                self.assertEqual(check(), [])
                dev.unlink()
                wrong_owner = private / 'libgo.so'
                wrong_owner.symlink_to('../../../libgo.so.25')
                self.assertIn('Invalid GCC package link', str(check()))
                wrong_owner.unlink()
                frontend.unlink()
                self.assertIn('Missing private frontend', str(check()))
            runtime = root / 'usr/lib/libquadmath.so.0'
            runtime.write_bytes(b'libquadmath')
            metadata = dict(name='libquadmath1', version='16.2.1-r4', depends=['libgcc1'])

            def runtime_errors():
                return native_m2_audit.gcc_package_errors(
                    'libquadmath1', '16.2.1-r4', metadata, '16.2.1-r2', root, {})

            self.assertEqual(runtime_errors(), [])
            metadata['depends'].append('gcc')
            self.assertIn('must not depend', str(runtime_errors()))
            frontend.touch()
            self.assertIn('Unexpected runtime payload', str(runtime_errors()))

    def test_import_uses_frozen_gcc_selection_and_exact_membership(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            directory, manifest = _build_synthetic_m2_dir(base)
            key = directory / native_m2.M2_ROOT_NAME / 'etc/apk/keys/public-key.pem'
            repo = directory / 'repo'

            def load():
                (directory / native_m2.M2_MANIFEST_NAME).write_text(json.dumps(manifest))
                with patch.object(imports, 'import_track_apks') as publish:
                    imports.import_m2_to_repo(base, directory, base / 'out', base / 'key', key,
                                              bootstrap_uapi=True)
                    return {p.name for _, p, _ in publish.call_args.kwargs['entries']}

            self.assertEqual(load(), set(manifest['apks']))
            with patch.dict(manifest, apks=None):
                with self.assertRaisesRegex(RuntimeError, 'Invalid frozen M2 APK manifest'):
                    load()
            recipe = {'version': '16.2.1', 'selection': list(recipes.GCC_CORE_PACKAGES),
                      'gcc_config': {'languages': 'c,c++', 'multilib': 'yes'}}
            inputs = {'schema': 2, 'bootstrap': recipes.bootstrap_inputs(True),
                      'packages': {native_m2.m2_1_spec().target: recipe}}
            manifest['build_inputs'] = {**inputs, 'sha256': digest(inputs)}
            for path in repo.glob('*.apk'):
                path.unlink()
            files = manifest['apks'] = {}
            for name in native_m2.M2_REPO_APKS:
                path = repo / f'{name}-16.2.1-r1.apk'
                path.write_bytes(name.encode())
                files[path.name] = native_seed.sha256_file(path)
            self.assertEqual(load(), set(files))
            for spec, optional in ((native_m2.m2_1_spec(), 'gcc-multilib'),
                                   (native_m2.m2_2_specs()[1], 'libc-static')):
                altered = {**inputs, 'packages': {**inputs['packages'], spec.target: {
                    **inputs['packages'].get(spec.target, {}), 'selection': [*spec.select_packages, optional],
                }}}
                with self.subTest(package=optional), patch.dict(
                        manifest, build_inputs={**altered, 'sha256': digest(altered)}):
                    with self.assertRaisesRegex(ValueError, 'Unexpected frozen M2 package selection'):
                        load()
            with patch.dict(manifest, bootstrap_uapi_inputs={'packages': None}):
                with self.assertRaisesRegex(ValueError, 'Invalid frozen M2 package inputs'):
                    load()
            legacy = {**inputs, 'bootstrap': {k: v for k, v in inputs['bootstrap'].items()
                                               if k != 'frozen_packages'}}
            with patch.dict(manifest, schema_version=1, build_inputs={**legacy, 'sha256': digest(legacy)}):
                self.assertEqual(len(native_m2.manifest_repo_apks(manifest)), 73)
                with self.assertRaisesRegex(RuntimeError, 'verification-only'):
                    load()
                with patch.dict(recipe, gcc_config=gcc_config.BASELINE):
                    manifest['build_inputs'] = {**legacy, 'sha256': digest(legacy)}
                    self.assertEqual(len(native_m2.manifest_repo_apks(manifest)), 32)
                    with self.assertRaisesRegex(RuntimeError, 'verification-only'):
                        load()
            unexpected = repo / 'gcc-multilib-16.2.1-r1.apk'
            unexpected.touch()
            with self.assertRaisesRegex(RuntimeError, 'Unexpected APKs'):
                load()
            unexpected.unlink()
            files.pop('libgcc1-16.2.1-r1.apk')
            with self.assertRaisesRegex(RuntimeError, 'set does not match'):
                load()
            (repo / 'libgcc1-16.2.1-r1.apk').unlink()
            with self.assertRaisesRegex(RuntimeError, 'Missing expected APKs'):
                load()

    def test_gcc_optional_scope_and_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            directory, manifest = _build_synthetic_m2_dir(Path(td))
            manifest['repo_only_packages'].append('gcc')
            (directory / native_m2.M2_MANIFEST_NAME).write_text(json.dumps(manifest))
            errors = native_m2.verify_m2_root(directory, check_apk_verify=False)
            self.assertIn('repo_only_packages', str(errors))

    def test_gcc_multilib_requires_declared_package_directory_and_abi(self):
        target = native_m2.M2_GCC_TARGET_TRIPLE
        paths = ('usr/lib32/libgcc_s.so.1', f'usr/lib/gcc/{target}/16/32/crtbegin.o')
        with patch.dict(recipes.GCC_MULTILIB_PACKAGES, {'fixture': 'gcc-32'}):
            for path in paths:
                self.assertTrue(native_m2_audit._m32_payload('gcc-32', path, True))
                with self.assertRaises(ValueError):
                    native_m2_audit._m32_payload('gcc', path, True)
                with self.assertRaises(ValueError):
                    native_m2_audit._m32_payload('gcc-32', path, False)
            with self.assertRaises(ValueError):
                native_m2_audit._m32_payload('gcc-32', 'usr/lib/libgcc_s.so.1', True)
        member = '  Class: ELF32\n  Machine: Intel 80386\n'
        with patch.object(subprocess, 'run') as run:
            run.return_value.returncode = 0
            run.return_value.stdout = member * 2
            self.assertTrue(native_m2_audit._i686_archive(Path('lib.a')))
            run.return_value.stdout += '  Class: ELF64\n  Machine: Advanced Micro Devices X86-64\n'
            self.assertFalse(native_m2_audit._i686_archive(Path('lib.a')))
        for elf_class, machine, m32, ok in ((1, 3, True, True), (2, 62, False, True), (1, 62, True, False),
                                            (1, 3, False, False), (2, 62, True, False), (1, 62, False, False)):
            header = b'\x7fELF' + bytes([elf_class, 1]) + bytes(12) + bytes([machine, 0])
            self.assertEqual(gcc_config.matches_x86_elf(header, m32=m32), ok)

    def _gcc16_fixture(self, out_dir):
        triple = native_m2.M2_GCC_TARGET_TRIPLE
        elf_a = b'\x7fELF' + b'A' * 12
        elf_b = b'\x7fELF' + b'B' * 12

        stage = native_m2.M2_FINAL_STAGE
        log_rel = f'{stage}/01-gcc-bootstrap.log'
        sdir = out_dir / 'stages' / stage
        bdir = sdir / 'build_dir' / f'gcc-{native_m2.M2_GCC_VERSION}-build'
        idir = sdir / 'build_dir' / f'gcc-{native_m2.M2_GCC_VERSION}' / 'ipkg-install'
        lpath = out_dir / 'logs' / log_rel
        bdir.mkdir(parents=True)
        lpath.parent.mkdir(parents=True, exist_ok=True)
        (bdir / 'config.log').write_text(
            f'  $ /work/src/configure --build={triple} --host={triple} --target={triple} '
            '--enable-bootstrap --with-build-config=no --with-gcc-major-version-only '
            '--enable-languages=c,c++ --disable-multilib\n'
            f"BUILD_CONFIG=''\nbuild='{triple}'\nhost='{triple}'\ntarget='{triple}'\n"
        )
        (bdir / 'stage_current').write_text('stage3\n')
        (bdir / 'stage_final').write_text('stage3\n')
        (bdir / 'stage_last').write_text('stage3\n')
        (bdir / 'compare').write_text('ok\n')
        lpath.write_text('Comparing stages 2 and 3\nComparison successful.\n')
        for component in ('gmp', 'mpfr', 'mpc', 'libbacktrace', 'libcody', 'libcpp',
                          'libdecnumber', 'libiberty', 'lto-plugin', triple):
            for prefix in ('prev-', ''):
                directory = bdir / (prefix + component)
                directory.mkdir(exist_ok=True)
                (directory / 'unit.o').write_bytes(elf_a + b'content')
        for sub in ('libstdc++-v3', 'libgcc', 'libgomp', 'libatomic'):
            (bdir / f'prev-{triple}' / sub).mkdir()
        (bdir / 'prev-gcc').mkdir()
        (bdir / 'gcc').mkdir()
        for i in range(505):
            body = f'obj-{stage}-{i:04d}'.encode('utf-8') * 3
            (bdir / 'prev-gcc' / f'o{i:04d}.o').write_bytes(elf_a + body)
            (bdir / 'gcc' / f'o{i:04d}.o').write_bytes(elf_b + body)
        (bdir / 'lto-plugin/.libs').mkdir(parents=True)
        libexec = idir / f'usr/lib/gcc/{triple}/16'
        libexec.mkdir(parents=True)
        (idir / 'usr/bin').mkdir(parents=True, exist_ok=True)
        (idir / 'usr/lib').mkdir(parents=True, exist_ok=True)
        for src_n, dst_p in (
            ('cc1', libexec / 'cc1'),
            ('cc1plus', libexec / 'cc1plus'),
            ('lto1', libexec / 'lto1'),
            ('lto-wrapper', libexec / 'lto-wrapper'),
            ('collect2', libexec / 'collect2'),
            ('xgcc', idir / 'usr/bin/gcc'),
            ('xg++', idir / 'usr/bin/g++'),
            ('cpp', idir / 'usr/bin/cpp'),
            ('gcov', idir / 'usr/bin/gcov'),
            ('gcov-dump', idir / 'usr/bin/gcov-dump'),
            ('gcov-tool', idir / 'usr/bin/gcov-tool'),
            ('lto-dump', idir / 'usr/bin/lto-dump'),
            ('gcc-ar', idir / 'usr/bin/gcc-ar'),
            ('gcc-nm', idir / 'usr/bin/gcc-nm'),
            ('gcc-ranlib', idir / 'usr/bin/gcc-ranlib'),
        ):
            blob = f'{stage}:{src_n}'.encode('utf-8')
            (bdir / 'gcc' / src_n).write_bytes(blob)
            dst_p.write_bytes(blob)
        (bdir / 'lto-plugin/.libs/liblto_plugin.so').write_bytes(b'plugin')
        (libexec / 'liblto_plugin.so').write_bytes(b'plugin')
        for soname, real_n, sub in (
            ('libgcc_s.so.1', 'libgcc_s.so.1', 'libgcc'),
            ('libstdc++.so.6', 'libstdc++.so.6.0.34', 'libstdc++-v3/src/.libs'),
            ('libatomic.so.1', 'libatomic.so.1.2.0', 'libatomic/.libs'),
            ('libquadmath.so.0', 'libquadmath.so.0.0.0', 'libquadmath/.libs'),
            ('libgomp.so.1', 'libgomp.so.1.0.0', 'libgomp/.libs'),
        ):
            (bdir / triple / sub).mkdir(parents=True, exist_ok=True)
            blob = f'{stage}:{real_n}'.encode('utf-8')
            (bdir / triple / sub / real_n).write_bytes(blob)
            (idir / 'usr/lib' / real_n).write_bytes(blob)
            if soname != real_n:
                os.symlink(real_n, idir / 'usr/lib' / soname)

        return out_dir / 'stages/m2-final/build_dir'

    def test_gcc16_full_config_and_replay(self):
        with tempfile.TemporaryDirectory(prefix='test-full-gcc.') as td:
            out_dir = Path(td)
            base = self._gcc16_fixture(out_dir)
            triple = native_m2.M2_GCC_TARGET_TRIPLE
            build = base / 'gcc-16.2.1-build'
            install = base / 'gcc-16.2.1/ipkg-install'
            private = install / 'usr/lib/gcc' / triple / '16'
            cfg = build / 'config.log'
            baseline = cfg.read_text()
            flags = ('--enable-languages=c,c++,fortran,objc,obj-c++,go,m2,algol68,cobol,ada,d,lto '
                     '--enable-multilib --with-multilib-list=m64,m32 --enable-libsanitizer '
                     '--enable-offload-targets=nvptx-none,amdgcn-amdhsa --enable-offload-defaulted '
                     '--without-cuda-driver --disable-libgcobol --enable-cet --with-tls=gnu2 '
                     '--enable-decimal-float --with-isl=/work/isl --enable-libitm')
            expected = gcc_config.selection(('--enable-bootstrap --with-build-config=no '
                                             '--with-gcc-major-version-only ' + flags).split())
            with self.assertRaisesRegex(ValueError, 'overrides the per-ABI defaults'):
                gcc_config.selection(['--with-arch=x86-64', '--with-arch_32=i686'])
            full = baseline.replace('--enable-languages=c,c++ --disable-multilib', flags)
            _, tokens = native_m2._configure_invocation(full)
            stage1 = {name: 'hash' for name in ('gcc/gnat1', 'gcc/d21', f'{triple}/32/libgcc/libgcc.a',
                                                f'{triple}/32/libgcc/crtbegin.o', f'{triple}/32/libgcc/crtend.o',
                                                f'{triple}/32/libstdc++-v3/src/.libs/libstdc++.a')}
            stage1.update(dict.fromkeys((
                'gcc/gnatbind', 'gcc/gdc', 'ada-generators/gen_il-main', 'ada-generators/xsnamest',
                'ada-generators/xoscons', f'{triple}/libphobos/libdruntime/gcc/config.d',
                f'{triple}/libphobos/libdruntime/gcc/libbacktrace.d', f'{triple}/libphobos/src/libgphobos.spec',
                f'{triple}/libphobos/src/.libs/libgphobos.a'), 'hash'))
            gcc_config.verify_stage1(expected, stage1, tokens)
            with self.assertRaisesRegex(ValueError, 'conflicts'):
                gcc_config.verify_stage1(gcc_config.BASELINE, stage1, tokens)
            for key in stage1:
                with self.subTest(missing=key), self.assertRaisesRegex(ValueError, 'Stage 1 outputs'):
                    gcc_config.verify_stage1(expected, {**stage1, key: None}, tokens)

            def compare(config=expected):
                return native_m2.audit_gcc_bootstrap_compare(
                    build, gcc_install_dir=install, expected_config=config,
                    compile_log=out_dir / 'logs/m2-final/01-gcc-bootstrap.log')

            self.assertFalse(compare()['config_checks']['plain_bootstrap'])
            cfg.write_text(full)
            for name in ('cc1obj', 'cc1objplus', 'f951', 'go1', 'cc1gm2', 'a681', 'cobol1', 'gnat1', 'd21'):
                (build / 'gcc' / name).write_bytes(name.encode())
                (private / name).write_bytes(name.encode())
            for lib in ('libgfortran', 'libobjc', 'libgo', 'libffi', 'libgm2', 'libga68', 'libada',
                        'libsanitizer', '32/libsanitizer'):
                (build / triple / lib).mkdir(parents=True)
            for target in (build / triple, build / f'prev-{triple}'):
                for lib in ('libphobos', 'libbacktrace', '32/libgcc', '32/libstdc++-v3/src/.libs'):
                    (target / lib).mkdir(parents=True, exist_ok=True)
                    (target / lib / 'unit.o').write_bytes(b'\x7fELF' + b'0' * 20)
            (install / 'usr/lib32').mkdir()
            elf32 = b'\x7fELF\x01\x01' + bytes(12) + b'\x03\0'
            (build / triple / '32/libgcc/32').mkdir()
            for name, sub in (('libgcc_s.so.1', 'libgcc/32'), ('libstdc++.so.6', 'libstdc++-v3/src/.libs')):
                (build / triple / '32' / sub / name).write_bytes(elf32)
                (install / 'usr/lib32' / name).write_bytes(elf32)

            elf64 = b'\x7fELF\x02\x01' + bytes(12) + b'\x3e\0'
            (build / 'gcc/gnatmake').write_bytes(elf64)
            (install / 'usr/bin/gnatmake').write_bytes(elf64)
            for abi, rts, header in (('', 'rts', elf64), ('32', 'rts_32', elf32)):
                for parent in (private / abi / 'adalib', build / 'gcc/ada' / rts):
                    parent.mkdir(parents=True)
                    for name in ('libgnat-16.so', 'libgnarl-16.so'):
                        (parent / name).write_bytes(header)
            (build / 'gcc/ada/rts/body.o').write_bytes(elf64)
            for name, sub in (('libgphobos.so.7', 'src'), ('libgdruntime.so.7', 'libdruntime')):
                directory = build / triple / 'libphobos' / sub / '.libs'
                directory.mkdir(parents=True)
                (directory / name).write_bytes(elf64)
                (install / 'usr/lib' / name).write_bytes(elf64)
            module = build / triple / 'libphobos/src/std/.libs/array.o'
            module.parent.mkdir(parents=True)
            module.write_bytes(elf64)
            source = base / 'gcc-16.2.1/libphobos/src'
            source.mkdir(parents=True)
            (source / 'Makefile.in').write_text('std/array.lo')
            cfg3 = build / triple / 'libphobos/config.log'
            cfg2 = build / f'prev-{triple}/libphobos/config.log'
            invocation = '  $ /work/src/libphobos/configure --prefix=/usr'
            probe = '\nconfigure:16069: checking for --with-libphobos-druntime-only\n'
            cfg2.write_text(invocation + probe)
            cfg3.write_text(invocation + probe)
            self.assertFalse(compare()['passed'])
            cfg2.write_text(invocation + ' --with-libphobos-druntime-only' + probe)
            cfg3.write_text(invocation + ' --with-libphobos-druntime-only=yes' + probe)
            self.assertFalse(compare()['passed'])
            cfg3.write_text(invocation + probe)
            extra = module.with_name('unexpected.o')
            extra.write_bytes(elf64)
            self.assertFalse(compare()['passed'])
            extra.unlink()
            valid = compare()
            self.assertTrue(valid['passed'], valid['errors'])
            self.assertEqual(valid['stage3_only_objects']['count'], 2)
            self.assertEqual(valid['gcc_config'], expected)
            self.assertTrue(valid['stage3_binary_provenance']['f951']['matched'])
            self.assertFalse(compare(None)['config_checks']['plain_bootstrap'])
            for old, new in ((',ada', ''), (',amdgcn-amdhsa', ''), ('m64,m32', 'm64,mx32'),
                             (f'--target={triple}', '--target=i686-openwrt-linux-gnu'),
                             ('--enable-cet', '--disable-cet'), ('build-config=no', 'build-config=bootstrap-lto'),
                             ('--enable-multilib', '--disable-multilib'), ('--with-tls=gnu2', '--with-tls=gnu')):
                with self.subTest(option=old):
                    cfg.write_text(full.replace(old, new))
                    self.assertFalse(compare()['config_checks']['plain_bootstrap'])
            cfg.write_text(full)
            for lib in ('libunknown', 'libgcobol', '32/libunknown', 'x32'):
                extra = build / triple / lib
                extra.mkdir()
                self.assertFalse(compare()['passed'], lib)
                extra.rmdir()
            for file in (private / 'f951', private / 'adalib/libgnat-16.so', private / '32/adalib/libgnarl-16.so',
                         install / 'usr/bin/gnatmake', install / 'usr/lib/libgphobos.so.7',
                         install / 'usr/lib32/libgcc_s.so.1',
                         build / triple / '32/libgcc/unit.o', build / triple / 'libphobos/unit.o'):
                original = file.read_bytes()
                file.unlink()
                self.assertFalse(compare()['passed'], str(file))
                file.write_bytes(b'wrong stage')
                self.assertFalse(compare()['passed'], str(file))
                file.write_bytes(original)

            inputs = dict(schema=2, bootstrap={}, packages={
                native_m2.m2_1_spec().target: dict(version='16.2.1', gcc_config=expected)})
            inputs['sha256'] = digest(inputs)
            report = native_m2.build_compare_report(valid)
            path = out_dir / native_m2.M2_COMPARE_REPORT_NAME
            path.write_text(json.dumps(report))
            manifest = dict(apks={'gcc-16.2.1-r1.apk': 'x'}, build_inputs=inputs,
                            compare_evidence=dict(report_rel=path.name, report_sha256=native_seed.sha256_file(path),
                                                  bootstrap=valid))
            manifest_path = out_dir / native_m2.M2_MANIFEST_NAME
            for key in ('build_inputs', 'gcc_build_inputs'):
                manifest_path.write_text(json.dumps({**manifest, key: inputs}))
                replay = native_m2_audit.audit_compare(out_dir)
                self.assertTrue(replay['passed'], replay['errors'])
                manifest.pop('build_inputs', None)
            compact = dict(valid, gcc_config=gcc_config.BASELINE)
            manifest['compare_evidence']['bootstrap'] = compact
            manifest_path.write_text(json.dumps(dict(manifest, build_inputs=inputs)))
            self.assertFalse(native_m2_audit.audit_compare(out_dir)['passed'])
            errors = []
            native_m2._validate_compare_subrecord('bootstrap', valid, errors, expected)
            self.assertEqual(errors, [])
            invalid = dict(valid, skipped_post_compare_target_subdirs=['32/libgcc'])
            native_m2._validate_compare_subrecord('bootstrap', invalid, errors, expected)
            self.assertIn('invalid post-compare', str(errors))
            inputs['sha256'] = '0' * 64
            manifest_path.write_text(json.dumps(dict(manifest, build_inputs=inputs)))
            self.assertIn('digest', native_m2_audit.audit_compare(out_dir)['errors'][0])
            for key in ('f951', '32/libgcc_s.so.1'):
                errors = []
                del valid['stage3_binary_provenance'][key]
                native_m2._validate_compare_subrecord('bootstrap', valid, errors, expected)
                self.assertTrue(any(key in err for err in errors))

    def test_audit_compare_detects_archived_and_manifest_tampering(self):
        with tempfile.TemporaryDirectory(prefix='test-audit-cmp.') as td:
            out_dir = Path(td)
            triple = native_m2.M2_GCC_TARGET_TRIPLE
            base = self._gcc16_fixture(out_dir)
            r_boot = native_m2._load_or_audit_compare(
                out_dir, native_m2.M2_FINAL_STAGE, 'm2.1', f'{native_m2.M2_FINAL_STAGE}/01-gcc-bootstrap.log'
            )
            report = native_m2.build_compare_report(r_boot)
            report_path = out_dir / native_m2.M2_COMPARE_REPORT_NAME
            report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
            manifest_path = out_dir / native_m2.M2_MANIFEST_NAME
            manifest_path.write_text(json.dumps({
                'apks': {'gcc-16.2.1-r1.apk': 'x'},
                'compare_evidence': {
                    'report_rel': native_m2.M2_COMPARE_REPORT_NAME,
                    'report_sha256': native_seed.sha256_file(report_path),
                },
            }))

            # Clean consistency passes.
            ok_res = native_m2_audit.audit_compare(out_dir)
            self.assertTrue(ok_res['passed'], msg=ok_res['errors'])

            private = base / 'gcc-16.2.1/ipkg-install/usr/lib/gcc' / triple
            old = private / '15.3.0'
            old.mkdir()
            (old / 'cc1').write_bytes(b'x')
            self.assertFalse(native_m2_audit.audit_compare(out_dir)['passed'])
            (old / 'cc1').unlink()
            old.rmdir()
            frontend = private / '16/cc1plus'
            frontend.rename(private / 'removed')
            self.assertFalse(native_m2_audit.audit_compare(out_dir)['passed'])
            (private / 'removed').rename(frontend)
            cfg = base / 'gcc-16.2.1-build/config.log'
            original = cfg.read_text()
            cfg.write_text(original.replace('build-config=no', 'build-config=bootstrap-lto'))
            self.assertFalse(native_m2_audit.audit_compare(out_dir)['passed'])
            cfg.write_text(original)

            # Tampering archived report count must fail vs live recomputation and manifest hash.
            tampered = json.loads(report_path.read_text())
            tampered['bootstrap']['compared_objects'] = 999
            report_path.write_text(json.dumps(tampered, indent=2, sort_keys=True) + '\n')
            bad_res = native_m2_audit.audit_compare(out_dir)
            self.assertFalse(bad_res['passed'])
            self.assertTrue(any('differs from live recomputation' in e for e in bad_res['errors']), msg=bad_res['errors'])
            self.assertTrue(any('report_sha256 mismatch' in e for e in bad_res['errors']), msg=bad_res['errors'])

    def test_m2_planned_versions_avoid_elf_rebuild_reservations(self):
        reserved = native_m2_audit.parse_elf_rebuild_reservations(
            REPO_ROOT / 'configs/apk-elf-rebuilds.mk'
        )
        self.assertGreater(len(reserved), 100)
        for pkg, ver in M2_PLANNED_VERSIONS.items():
            self.assertNotIn(
                (pkg, ver),
                reserved,
                f'Planned M2 formal version {pkg}={ver} collides with configs/apk-elf-rebuilds.mk',
            )


class NativeM2RecipeDumpTests(unittest.TestCase):
    def test_offload_pins_only_invalidate_packaging(self):
        version = recipes.gcc16.VERSION
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            tree = work / 'tree'
            devel = tree / 'package/devel'
            devel.mkdir(parents=True)
            for path in ('rules.mk', 'include', 'scripts', 'configs', 'toolchain', 'feeds'):
                (tree / path).symlink_to(REPO_ROOT / path)
            for path in ('gcc-addon.mk', 'gcc-addon-pack.mk', 'gcc-offload.sh'):
                (devel / path).write_bytes((REPO_ROOT / 'package/devel' / path).read_bytes())
            config = work / 'config'
            config.write_text('CONFIG_USE_APK=y\nCONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n')
            repo = work / 'repo'
            repo.mkdir()
            (repo / f'gcc-{version}-r2.apk').touch()
            for device in ('nvptx', 'amdgcn'):
                with self.subTest(device=device):
                    name = 'gcc-offload-' + device
                    recipe = 'package/devel/' + name
                    (tree / recipe).mkdir()
                    (tree / recipe / 'Makefile').write_bytes((REPO_ROOT / recipe / 'Makefile').read_bytes())
                    peer = 'gcc-plugin-' + device
                    apk = repo / f'{peer}-{version}-r3.apk'
                    apk.touch()
                    key = work / f'build_dir/{name}-{version}/.pkgdir/{name}.pack-key'
                    output = work / 'inputs'

                    def stamps():
                        subprocess.run([
                            'make', '-rs', '-C', tree / recipe, f'TOPDIR={tree}', f'BUILD_SUBDIR={recipe}',
                            'NATIVE_BUILD=1', f'NATIVE_HOST_ROOT={HOST}', f'NATIVE_WORK_DIR={work}',
                            f'NATIVE_REPO_DIR={repo}',
                            f'DOTCONFIG={config}', f'NATIVE_SELECT_PACKAGES={name}',
                            'NATIVE_APK_REUSE_INPUTS=1', 'NATIVE_EXPLAIN_INPUTS=1',
                            f'NATIVE_INPUT_OUTPUT={output}', 'native-build-inputs', key,
                        ], check=True)
                        fields = dict(line.split('=', 1) for line in output.read_text().splitlines() if '=' in line)
                        return fields['REUSE_PREPARED_STAMP'], fields['CONFIGURED_STAMP']

                    before = stamps()
                    self.assertRegex(before[0], r'\.prepared_[0-9a-f]{64}_')
                    self.assertRegex(before[1], r'\.configured_[0-9a-f]{32}')
                    original = key.read_bytes(), key.stat().st_mtime_ns
                    with (devel / 'gcc-addon-pack.mk').open('a') as f:
                        f.write('\n# Packaging-only edit\n')
                    self.assertEqual(stamps(), before)
                    self.assertEqual((key.read_bytes(), key.stat().st_mtime_ns), original)

                    apk.rename(repo / f'{peer}-{version}-r4.apk')
                    self.assertEqual(stamps(), before)
                    self.assertIn(f'Depends: gcc={version}-r2, {peer}={version}-r4', key.read_text())
                    with (devel / 'gcc-offload.sh').open('a') as f:
                        f.write('\nexport CFLAGS_FOR_TARGET=-O1\n')
                    self.assertNotEqual(stamps()[0], before[0])

    def test_addon_pack_keys_require_unique_compiler_and_peer_without_prepare(self):
        version = recipes.gcc16.VERSION
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            config = work / 'config'
            config.write_text('CONFIG_USE_APK=y\nCONFIG_TARGET_BOARD="x86"\nCONFIG_TARGET_SUBTARGET="64"\n')
            repo = work / 'repo'
            repo.mkdir()
            gcc = repo / f'gcc-{version}-r2.apk'
            gcc.touch()
            for name, peer in (('gcc-offload-amdgcn', 'gcc-plugin-amdgcn'), ('gcc-offload-nvptx', 'gcc-plugin-nvptx'),
                               ('gcc-gcobol', 'gcc-cobol-frontend'), ('gcc-plugin-amdgcn', 'libgomp1')):
                with self.subTest(package=name):
                    recipe = 'package/devel/' + name
                    key = work / f'build_dir/{name}-{version}/.pkgdir/{name}.pack-key'
                    cmd = ['make', '-rs', '-C', REPO_ROOT / recipe, f'TOPDIR={REPO_ROOT}', f'BUILD_SUBDIR={recipe}',
                           'NATIVE_BUILD=1', f'NATIVE_WORK_DIR={work}', f'NATIVE_REPO_DIR={repo}',
                           f'DOTCONFIG={config}', f'NATIVE_SELECT_PACKAGES={name}', key]
                    apk = repo / f'{peer}-{version}-r3.apk'
                    apk.touch()
                    subprocess.run(cmd, check=True)
                    before = key.read_text()
                    self.assertIn(f'Depends: gcc={version}-r2, {peer}={version}-r3', before)
                    if name == 'gcc-gcobol':
                        self.assertIn(f', libgcobol2={version}-r', before)

                    def rejected(count):
                        result = subprocess.run(cmd, capture_output=True, text=True)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(f'{name} requires exactly one', result.stderr)
                        self.assertIn(f'found {count}', result.stderr)
                        self.assertEqual(key.read_text(), before)

                    for required in (gcc, apk):
                        duplicate = repo / (required.stem + '0.apk')
                        duplicate.touch()
                        rejected(2)
                        duplicate.unlink()
                        required.unlink()
                        rejected(0)
                        required.touch()

    def test_glibc32_configure_uses_matching_c_and_cxx(self):
        makefile = r'''
qstrip = $(subst ",,$(1))
CONFIG_GCC_VERSION := "17.1.0"
REAL_GNU_TARGET_NAME := x86_64-test-linux-gnu
include package/libs/glibc/multilib.mk
define check
flags:
	$(Glibc32/Configure)
endef
$(eval $(check))
'''
        command = subprocess.check_output(['make', '-nrRs', '-f', '-', 'flags'], cwd=REPO_ROOT,
                                          input=makefile, text=True)
        # Capture the environment just before configure, outside the checkout.
        script = shlex.split(command)[-1].split('/work/src/configure', 1)[0] + 'env'
        with tempfile.TemporaryDirectory() as cwd:
            for arch in ('x86-64', 'x86-64-v2', 'x86-64-v3', 'x86-64-v4'):
                flags = dict(PATH=os.defpath, CFLAGS=f'-march={arch} -O2 -pipe',
                             CXXFLAGS=f'-O2 -march={arch} -mtune=generic')
                output = subprocess.check_output(['sh', '-ec', script], cwd=cwd, text=True, env=flags)
                values = dict(line.split('=', 1) for line in output.splitlines())
                self.assertEqual(values['CFLAGS'].split(), ['-O2', '-pipe'])
                self.assertEqual(values['CXXFLAGS'].split(), ['-O2', '-mtune=generic'])
                for driver in ('CC', 'CXX'):
                    self.assertIn('-m32 -march=i686', values[driver])
                    self.assertIn('-B/work/gcc32/usr/lib/gcc/x86_64-test-linux-gnu/17/32/', values[driver])
                self.assertIn('-isystem /work/gcc32/usr/include/c++/17/x86_64-test-linux-gnu/32',
                              values['CXX'])

    def _dump(self, rel_dir: str, native: bool = False, extra: tuple[str, ...] = ()) -> str:
        cmd = ['make', '-s', '-C', str(REPO_ROOT / rel_dir), f'TOPDIR={REPO_ROOT}', 'DUMP=1']
        if native:
            cmd.append('NATIVE_BUILD=1')
        cmd.extend(extra)
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return res.stdout

    def test_gcc16_complete_profile_inputs_and_producers(self):
        if not (REPO_ROOT / 'package/feeds/packages/gcc/Makefile').is_file():
            self.skipTest('requires installed feeds')
        hashes = set()
        for profile in ('router', 'router-dev', 'desktop', 'full'):
            config = REPO_ROOT / f'configs/x86-64-native-{profile}.config'
            result = recipes.effective_build_inputs(REPO_ROOT, config, (recipes.m2_1_spec(),))
            hashes.add(result['sha256'])
            gcc = result['packages'][recipes.m2_1_spec().target]
            selected = gcc['gcc_config']
            self.assertEqual(set(selected['languages'].split(',')), {'c', 'c++', *gcc_config.FRONTENDS})
            self.assertEqual(selected['multilib-list'], 'm64,m32')
            self.assertEqual(selected['arch_32'], 'i686')
            self.assertEqual(selected['arch_64'], 'x86-64')
            self.assertEqual(selected['offload-targets'], 'nvptx-none,amdgcn-amdhsa')
            self.assertEqual(selected['libgcobol'], 'no')
            self.assertEqual(selected['tls'], 'gnu2')
            for name in ('isl', 'libsanitizer', 'libitm', 'decimal-float', 'cet',
                         'libstdcxx-backtrace', 'offload-defaulted'):
                self.assertEqual(selected[name], 'yes')
            self.assertIn('i686-openwrt-linux-gnu', gcc['handoff_i686'][-1])
        self.assertEqual(len(hashes), 1)
        names = set()
        for name in ('gcc-gcobol', 'gcc-offload-amdgcn', 'gcc-offload-nvptx', *recipes.GCC_LATE_PLUGINS):
            lines = self._dump('package/devel/' + name, native=True).splitlines()
            if name.startswith('gcc-offload-'):
                deps = next(line.split() for line in lines if line.startswith('Depends: '))
                self.assertTrue({'+libgmp', '+libmpfr', '+libmpc'} <= set(deps), deps)
            for line in lines:
                if line.startswith('Package: '):
                    pkg = line.split()[1]
                    self.assertNotIn(pkg, native_m2.M2_REPO_APKS)
                    self.assertNotIn(pkg, names)
                    names.add(pkg)
        self.assertEqual(names, {'gcc-gcobol', 'libgcobol2', 'gcc-full',
                                 'gcc-offload-amdgcn', 'gcc-offload-nvptx', 'gcc-plugin-amdgcn'})

    def test_glibc_dump_isolation(self):
        non_native = self._dump('package/libs/glibc', native=False)
        self.assertEqual(non_native.strip(), '', 'non-native glibc DUMP=1 must be empty')

        native_out = self._dump('package/libs/glibc', native=True)
        ldd = native_out.split('Package: ldd\n', 1)[1].split('@@', 1)[0]
        deps = next(line for line in ldd.splitlines() if line.startswith('Depends:'))
        self.assertIn('+bash', deps.split())
        pkgs = [
            line.split(':', 1)[1].strip()
            for line in native_out.splitlines()
            if line.startswith('Package:')
        ]
        self.assertEqual(
            set(pkgs),
            {
                'libc', 'libpthread', 'librt', 'libthread-db', 'libc-dev',
                'libc-static', 'glibc-gconv', 'ldd', 'ldconfig',
                'glibc-getent', 'glibc-locale-utf8', 'glibc-extra-libs', 'libc32', 'libc32-dev',
            },
        )

    def test_gcc_native_packages_and_libquadmath1(self):
        native_out = self._dump('feeds/packages/devel/gcc', native=True)
        native_pkgs = [
            line.split(':', 1)[1].strip()
            for line in native_out.splitlines()
            if line.startswith('Package:')
        ]
        self.assertEqual(
            sorted(native_pkgs), sorted(recipes.GCC_ALL_PACKAGES),
        )
        gcc_mk = (REPO_ROOT / 'feeds/packages/devel/gcc/Makefile').read_text()
        self.assertIn('ABI_VERSION:=1', gcc_mk)
        self.assertIn('NATIVE_INPUT_FILES += $(CURDIR)/split.py', gcc_mk)
        self.assertNotIn('$(CP) $(PKG_INSTALL_DIR)/usr/lib/gcc ', gcc_mk)
        split = (REPO_ROOT / 'feeds/packages/devel/gcc/split.py').read_text()
        for tool in ('liblto_plugin.so', 'gcc-ar', 'gcc-ranlib'):
            self.assertIn(tool, split)

    def test_binutils_native_libbfd_zstd(self):
        native_out = self._dump(
            'package/devel/binutils', native=True,
            extra=('CONFIG_BINUTILS_VERSION=2.46.1', 'NATIVE_PKG_RELEASE=37'),
        )
        self.assertIn('Version: 2.46.1-r37', native_out)
        self.assertIn('+libzstd', native_out)

    def test_effective_inputs_use_the_selected_bootstrap_rules(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            spec = native_m2.PackageBuildSpec('package/split', ('libexample',), rule_file='stage.mk')
            recipe = repo / spec.target
            recipe.mkdir(parents=True)
            makefile = recipe / 'Makefile'
            makefile.write_text(
                'native-build-inputs:\n'
                '\t@printf "%s\\n" PKG_VERSION=1 PKG_HASH=abc PATCH_DIR=patches '
                'NATIVE_INPUT_FILES=$(CURDIR)/stage.mk > $(NATIVE_INPUT_OUTPUT)\n')
            rules = recipe / 'stage.mk'
            rules.write_text('initial\n')

            def inputs():
                return native_m2.effective_build_inputs(repo, repo / 'config', (spec,))

            before = inputs()
            self.assertEqual([name for name, _ in before['packages'][spec.target]['rules']],
                             ['package/split/stage.mk'])
            makefile.write_text(makefile.read_text() + '# daily packaging\n')
            self.assertEqual(before, inputs())
            rules.write_text('changed\n')
            self.assertNotEqual(before, inputs())

    def test_effective_inputs_track_binutils_and_ignore_kernel_config(self):
        if not (REPO_ROOT / 'package/feeds/packages/gcc/Makefile').is_file():
            self.skipTest('Need the installed packages feed')
        profile = (REPO_ROOT / 'configs/x86-64-native-router.config').read_text()
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / '.config'
            config.write_text(profile + '\nCONFIG_BINUTILS_VERSION="2.46.0"\n')
            older = native_m2.effective_build_inputs(REPO_ROOT, config)
            self.assertEqual(older['packages']['package/devel/binutils']['version'], '2.46.0')
            config.write_text(profile + '\nCONFIG_BINUTILS_VERSION="2.46.1"\n')
            upgraded = native_m2.effective_build_inputs(REPO_ROOT, config)
            self.assertNotEqual(older['sha256'], upgraded['sha256'])
            with config.open('a') as f:
                f.write('CONFIG_KERNEL_BUILD_USER="native-kernel-only"\n')
            self.assertEqual(upgraded, native_m2.effective_build_inputs(REPO_ROOT, config))

    def test_pkgconf_native_dump_and_m2_2_plan(self):
        native_out = self._dump('feeds/packages/devel/pkgconf', native=True,
                                extra=('NATIVE_PKG_RELEASE=37',))
        self.assertRegex(native_out, r'(?m)^Version: .+-r37$')
        pkgs = [
            line.split(':', 1)[1].strip()
            for line in native_out.splitlines()
            if line.startswith('Package:')
        ]
        self.assertEqual(pkgs, ['libpkgconf', 'pkgconf'])

        _, _, parallel_libs, _ = native_m2.m2_2_specs()
        self.assertIn(
            'package/feeds/packages/pkgconf',
            [s.target for s in parallel_libs],
        )

    def test_gcc_makefile_has_no_m1_shim_logic(self):
        gcc_mk = (REPO_ROOT / 'feeds/packages/devel/gcc/Makefile').read_text()
        self.assertNotIn('m1-crt-shim', gcc_mk)
        self.assertNotIn('/usr/lib/crti.o', gcc_mk)


if __name__ == '__main__':
    unittest.main()
