#!/usr/bin/env python3
"""Orchestrate M2 native toolchain bootstrap (M2.1 single 3-stage GCC -> M2.2 base tools -> frozen m2-toolchain-root)."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime
import fnmatch
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile


SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))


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


checkout_lock = _load_module('checkout_lock', 'checkout-lock.py')
native_run = _load_module('native_run', 'native-run.py')
native_seed = _load_module('native_seed', 'native-seed.py')


DEFAULT_OUTPUT_REL = 'build_dir/native-m2'
M2_ROOT_NAME = 'm2-toolchain-root'
M2_MANIFEST_NAME = 'm2-manifest.json'
M2_REPO_DIR_NAME = 'repo'
M2_COMPARE_REPORT_NAME = 'stage2-stage3-compare.json'

M2_FINAL_STAGE = 'm2-final'


M2_MIN_COMPARE_OBJECTS = 500
M2_GCC_COMPARE_EXCLUSION_PATTERNS = ('gcc/cc*-checksum.o',)

GLIBC_CORE_PACKAGES = (
    'libc',
    'libpthread',
    'librt',
    'libthread-db',
    'libc-dev',
    'glibc-gconv',
    'ldd',
    'ldconfig',
    'glibc-getent',
)

GLIBC_ALL_PACKAGES = GLIBC_CORE_PACKAGES + (
    'libc-static',
    'glibc-locale-utf8',
    'glibc-extra-libs',
)

GCC_ALL_PACKAGES = (
    'libgcc',
    'libstdcpp',
    'libatomic',
    'libquadmath',
    'libgomp',
    'gcc',
)

GCC_APK_NAMES = (
    'libgcc1',
    'libstdcpp6',
    'libatomic1',
    'libquadmath1',
    'libgomp1',
    'gcc',
)

BINUTILS_ALL_PACKAGES = (
    'libbfd',
    'libctf',
    'libopcodes',
    'objdump',
    'ar',
    'binutils',
)

ZLIB_ALL_PACKAGES = ('zlib', 'zlib-dev')
ZSTD_ALL_PACKAGES = ('libzstd', 'libzstd-dev')
PKGCONF_ALL_PACKAGES = ('libpkgconf', 'pkgconf')
MAKE_ALL_PACKAGES = ('make',)

M2_ROOT_APKS = (
    'linux-uapi-headers',
    *GLIBC_CORE_PACKAGES,
    *GCC_APK_NAMES,
    *BINUTILS_ALL_PACKAGES,
    'zlib',
    'libzstd',
    *MAKE_ALL_PACKAGES,
    *PKGCONF_ALL_PACKAGES,
)

M2_REPO_ONLY_APKS = (
    'libc-static',
    'glibc-locale-utf8',
    'glibc-extra-libs',
    'zlib-dev',
    'libzstd-dev',
)

M2_REPO_APKS = M2_ROOT_APKS + M2_REPO_ONLY_APKS
M2_NON_GCC_REPO_APKS = tuple(p for p in M2_REPO_APKS if p not in GCC_APK_NAMES)

M2_PLAN_A_FORBIDDEN_ROOT_PATHS = (
    'usr/include/zlib.h',
    'usr/include/zstd.h',
    'usr/lib/pkgconfig/zlib.pc',
    'usr/lib/pkgconfig/libzstd.pc',
)

M2_ROOT_AUDIT_FULL_ALLOWED = frozenset({
    'A bin',
    'A sbin',
    'A lib',
    'A lib64',
    'A usr/lib64',
    'A usr/bin/strings',
    'D work/',
    'D usr/lib/apk/db/',
})

M2_REQUIRED_CONFIG_CHECKS = (
    'build_triple',
    'host_triple',
    'target_triple',
    'enable_bootstrap',
    'build_config_no',
    'out_of_tree',
)

M2_REQUIRED_LOG_CHECKS = (
    'comparing_stages_2_and_3',
    'comparison_successful',
    'no_comparison_failure',
    'comparison_order_valid',
)

M2_REQUIRED_PROVENANCE_KEYS = (
    'cc1',
    'cc1plus',
    'lto1',
    'lto-wrapper',
    'collect2',
    'gcc',
    'g++',
    'cpp',
    'gcov',
    'gcov-dump',
    'gcov-tool',
    'lto-dump',
    'gcc-ar',
    'gcc-nm',
    'gcc-ranlib',
    'liblto_plugin.so',
    'libgcc_s.so.1',
    'libstdc++.so.6',
    'libatomic.so.1',
    'libquadmath.so.0',
    'libgomp.so.1',
)

M2_GCC_TARGET_TRIPLE = 'x86_64-openwrt-linux-gnu'
M2_GCC_VERSION = '15.3.0'
M2_GCC_POST_COMPARE_HOST_COMPONENTS = frozenset({'fixincludes'})
M1_CRT_SHIM_FILES = (
    'crt1.o', 'crti.o', 'crtn.o',
    'Scrt1.o', 'Mcrt1.o', 'gcrt1.o', 'grcrt1.o', 'rcrt1.o',
    'libc.so', 'libc_nonshared.a',
    'libm.so', 'libm.a', 'libmvec.so', 'libmvec.so.1',
    'libpthread.a', 'libdl.a', 'librt.a', 'libutil.a', 'libanl.a',
    'libresolv.so', 'libresolv.so.2',
)

M2_PHASE_CHOICES = (
    'm2.1',
    'm2.2',
    'm2-assemble',
    'all',
)


class PackageBuildSpec:
    __slots__ = ('target', 'select_packages', 'extra_make_vars')

    def __init__(
        self,
        target: str,
        select_packages: tuple[str, ...],
        extra_make_vars: dict[str, str] | None = None,
    ) -> None:
        self.target = target
        self.select_packages = select_packages
        self.extra_make_vars = dict(extra_make_vars) if extra_make_vars else {}


def validate_rebuild_env(env: dict[str, str] | None = None) -> bool:
    """Validate NATIVE_REBUILD env var: unset -> False, '1' -> True, anything else -> ValueError."""
    source = os.environ if env is None else env
    if 'NATIVE_REBUILD' not in source:
        return False
    val = source['NATIVE_REBUILD']
    if val == '1':
        return True
    raise ValueError(f'NATIVE_REBUILD must be exactly "1" when set, got {val!r}')


def _inherited_pass_fds(repo: Path) -> tuple[int, ...]:
    lock_path = checkout_lock.checkout_lock_path(repo)
    fd = checkout_lock.inherited_lock_matches(lock_path)
    return (fd,) if fd is not None else ()


def _run_logged(
    cmd: list[str],
    cwd: Path,
    log_path: Path,
    repo: Path,
    env: dict[str, str] | None = None,
) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    pass_fds = _inherited_pass_fds(repo)
    with log_path.open('w') as log_file:
        log_file.write('$ ' + ' '.join(shlex.quote(tok) for tok in cmd) + '\n')
        log_file.flush()
        res = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            pass_fds=pass_fds,
            check=False,
        )
    if res.returncode != 0:
        raise RuntimeError(
            f'Command failed (exit {res.returncode}); see {log_path}: '
            + ' '.join(shlex.quote(tok) for tok in cmd)
        )


def _rm_tree_with_userns(path: Path) -> None:
    """Remove a directory tree that may be read-only or contain OverlayFS whiteout devices."""
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    native_seed.make_tree_writable(path)
    try:
        shutil.rmtree(path)
        return
    except PermissionError:
        pass
    subprocess.run(
        ['unshare', '--user', '--map-root-user', 'rm', '-rf', str(path)],
        check=True,
    )


def _make_env() -> dict[str, str]:
    """Return deterministic Make environment matching top-level Makefile defaults."""
    env = dict(os.environ)
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    env['TZ'] = 'UTC'
    env['GREP_OPTIONS'] = ''
    env['CDPATH'] = ''
    env.pop('OPENWRT_BUILD', None)
    return env


def build_make_cmd(
    repo: Path,
    seed_dir: Path,
    output_dir: Path,
    stage: str,
    spec: PackageBuildSpec,
    jobs: int,
    overlay_upper: Path | None = None,
    elf_abi_bootstrap_root: Path | None = None,
    root_stage: str = 'm1',
    config: Path | None = None,
) -> list[str]:
    repo_root = repo.resolve()
    pkg_dir = repo_root / spec.target
    dotconfig_candidates = [
        (repo_root / 'build_dir/native-host/native-base.config').resolve(),
        (seed_dir / native_seed.TOPDIR_NAME / '.config').resolve(),
        (repo_root / native_seed.DEFAULT_SEED_CONFIG).resolve(),
    ]
    dotconfig = config or next((p for p in dotconfig_candidates if p.is_file()), dotconfig_candidates[1])
    cmd = [
        'make',
        '-r',
        '-C', str(pkg_dir),
        f'TOPDIR={repo_root}',
        f'BUILD_SUBDIR={spec.target}',
        f'DOTCONFIG={dotconfig}',
        'NATIVE_BUILD=1',
        f'NATIVE_WORK_DIR={output_dir.resolve() / "stages" / stage}',
        f'NATIVE_REPO_DIR={output_dir.resolve() / "stages" / stage / "packages"}',
        f'NATIVE_BOOTSTRAP_SEED={seed_dir.resolve()}',
        f'NATIVE_BOOTSTRAP_STAGE={root_stage}',
        'NATIVE_AUTO_INDEX=0',
        f'NATIVE_JOBS={jobs}',
        f'NATIVE_SELECT_PACKAGES={" ".join(spec.select_packages)}',
    ]
    if overlay_upper is not None:
        cmd.append(f'NATIVE_BOOTSTRAP_UPPER={overlay_upper.resolve()}')
    abi_root = elf_abi_bootstrap_root or (seed_dir / native_seed.SEED_ROOT_NAME)
    cmd.append(f'NATIVE_ELF_ABI_BOOTSTRAP_ROOT={abi_root.resolve()}')
    for key in sorted(spec.extra_make_vars.keys()):
        cmd.append(f'{key}={spec.extra_make_vars[key]}')
    cmd.extend(['compile', 'V=s'])
    return cmd


def effective_build_inputs(
    repo: Path, config: Path, specs: tuple[PackageBuildSpec, ...] | None = None,
) -> dict:
    """Inspect resolved Make inputs, excluding Linux UAPI from the rebuild decision."""
    if specs is None:
        _, glibc, libs, tools = m2_2_specs()
        specs = (m2_1_spec(), glibc, *libs, *tools)
    packages = {}
    with tempfile.TemporaryDirectory(prefix='native-m2-inputs.') as temp:
        scratch = Path(temp)
        for spec in specs:
            manifest = scratch / 'inputs'
            cmd = build_make_cmd(repo, scratch, scratch, M2_FINAL_STAGE, spec, 1, config=config)
            subprocess.run(cmd[:-2] + [f'NATIVE_INPUT_OUTPUT={manifest}', 'native-build-inputs'],
                           cwd=repo, env=native_seed._clean_make_env(), check=True,
                           stdout=subprocess.DEVNULL)
            values = manifest.read_text().splitlines()
            fields = dict(line.split('=', 1) for line in values if '=' in line and not line[0].isspace())
            if not fields.get('PKG_VERSION') or not (fields.get('PKG_HASH') or fields.get('PKG_MIRROR_HASH')):
                raise RuntimeError(f'Missing source version or checksum for {spec.target}')
            source = (repo / spec.target).resolve()
            patch_dir = (source / fields['PATCH_DIR']).resolve()
            series = patch_dir / 'series'
            patches = []
            if series.is_file():
                patches = [name for line in series.read_text().splitlines()
                           if (name := line.split('#', 1)[0].strip())]
            elif patch_dir.is_dir():
                patches = sorted(p.name for p in patch_dir.iterdir() if p.is_file() and not p.name.startswith('.'))
            extra_files = [Path(p) for p in fields.get('NATIVE_INPUT_FILES', '').split()]
            rule_files = extra_files + ([] if source.name == 'zstd' else [source / 'Makefile'])
            packages[spec.target] = {
                'version': fields['PKG_VERSION'],
                'source_sha256': fields.get('PKG_HASH') or fields['PKG_MIRROR_HASH'],
                'make': '\n'.join(line.replace(str(repo) + '/', '').replace(str(scratch) + '/', '')
                                  for line in values),
                'patches': [(line, native_seed.sha256_file(patch_dir / line.split()[0])) for line in patches],
                'rules': [(str(path.resolve().relative_to(repo)), native_seed.sha256_file(path))
                          for path in rule_files],
            }
    digest = hashlib.sha256(json.dumps(packages, sort_keys=True).encode()).hexdigest()
    return {'sha256': digest, 'packages': packages}


def select_stage_apks(stage_packages_dir: Path, apk_pkg_names: tuple[str, ...]) -> list[Path]:
    """Select exactly one APK per requested APK package name from a stage packages directory."""
    if not stage_packages_dir.is_dir():
        raise RuntimeError(f'Missing stage packages directory: {stage_packages_dir}')
    by_pkg: dict[str, list[Path]] = {}
    for apk_path in sorted(stage_packages_dir.glob('*.apk')):
        pkg = native_seed.apk_package_name(apk_path.name)
        by_pkg.setdefault(pkg, []).append(apk_path)

    selected: list[Path] = []
    missing: list[str] = []
    ambiguous: list[str] = []
    for pkg in apk_pkg_names:
        matches = by_pkg.get(pkg, [])
        if not matches:
            missing.append(pkg)
        elif len(matches) > 1:
            ambiguous.append(f'{pkg}: {[p.name for p in matches]}')
        else:
            selected.append(matches[0])
    if missing:
        raise RuntimeError(f'Missing expected APKs in {stage_packages_dir}: {missing}')
    if ambiguous:
        raise RuntimeError(f'Ambiguous APKs in {stage_packages_dir}: {ambiguous}')
    return selected


def assemble_and_index_repo(
    repo: Path,
    seed_dir: Path,
    dest_repo_dir: Path,
    apk_paths: list[Path],
    log_path: Path,
) -> list[Path]:
    """Copy exact selected APKs into dest_repo_dir, generate signed packages.adb, and verify."""
    topdir = seed_dir / native_seed.TOPDIR_NAME
    host_apk = topdir / 'staging_dir/host/bin/apk'
    priv_key = topdir / 'private-key.pem'
    pub_key = topdir / 'public-key.pem'
    for req in (host_apk, priv_key, pub_key):
        if not req.is_file():
            raise RuntimeError(f'Missing required host signing/APK asset: {req}')

    if dest_repo_dir.exists():
        _rm_tree_with_userns(dest_repo_dir)
    dest_repo_dir.mkdir(parents=True, exist_ok=True)

    copied: list[Path] = []
    seen_names: set[str] = set()
    for src in apk_paths:
        if src.name in seen_names:
            raise RuntimeError(f'Duplicate APK name when assembling {dest_repo_dir}: {src.name}')
        seen_names.add(src.name)
        dst = dest_repo_dir / src.name
        shutil.copy2(src, dst)
        copied.append(dst)

    apk_index_py = repo / 'scripts/apk-index.py'
    with tempfile.TemporaryDirectory(dir=dest_repo_dir.parent, prefix='.idx-keys.') as tmp_k:
        tmp_k_path = Path(tmp_k)
        keys_dir = tmp_k_path / 'etc/apk/keys'
        keys_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')

        _run_logged(
            [
                sys.executable, str(apk_index_py), 'index',
                '--dir', str(dest_repo_dir.resolve()),
                '--apk', str(host_apk.resolve()),
                '--root', str(tmp_k_path.resolve()),
                '--keys-dir', str(keys_dir.resolve()),
                '--sign', str(priv_key.resolve()),
                '--make-index-json', str((repo / 'scripts/make-index-json.py').resolve()),
                '--arch', 'x86_64',
                '--force',
            ],
            cwd=repo,
            log_path=log_path,
            repo=repo,
        )

        index_path = dest_repo_dir / 'packages.adb'
        verify_log = log_path.with_name(log_path.stem + '-verify.log')
        _run_logged(
            [
                str(host_apk.resolve()), 'verify',
                '--keys-dir', str(keys_dir.resolve()),
                str(index_path.resolve()),
                *[str(p.resolve()) for p in sorted(copied)],
            ],
            cwd=repo,
            log_path=verify_log,
            repo=repo,
        )

    return sorted(copied)


def parse_apk_audit_system_output(stdout_text: str) -> list[str]:
    """Validate `apk audit --system` stdout: a clean root must emit 0 lines."""
    errors: list[str] = []
    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if line:
            errors.append(f'apk audit --system reported integrity finding: {line}')
    return errors


def parse_apk_audit_full_output(
    stdout_text: str,
    allowed_entries: frozenset[str] = M2_ROOT_AUDIT_FULL_ALLOWED,
) -> list[str]:
    """Validate `apk audit --full` stdout against the exact clean zero-M1 root allowlist."""
    errors: list[str] = []
    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(' ', 1)
        if len(parts) != 2 or len(parts[0]) != 1:
            errors.append(f'apk audit --full emitted unparseable line: {line}')
            continue
        code = parts[0]
        if code not in ('A', 'D'):
            errors.append(f'apk audit --full reported integrity violation ({code}): {line}')
            continue
        if line not in allowed_entries:
            errors.append(f'apk audit --full reported unexpected untracked entry: {line}')
    return errors


def _run_logged_capture(
    cmd: list[str],
    *,
    cwd: Path,
    log_path: Path,
    repo: Path,
    env: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    """Run cmd, record command + stdout/stderr to log_path, and return (rc, stdout, stderr)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    pass_fds = _inherited_pass_fds(repo)
    res = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        pass_fds=pass_fds,
        check=False,
    )
    with log_path.open('w') as log_file:
        log_file.write('$ ' + ' '.join(shlex.quote(tok) for tok in cmd) + '\n')
        if res.stdout:
            log_file.write(res.stdout)
            if not res.stdout.endswith('\n'):
                log_file.write('\n')
        if res.stderr:
            log_file.write(res.stderr)
            if not res.stderr.endswith('\n'):
                log_file.write('\n')
    return res.returncode, res.stdout, res.stderr


def audit_overlay_layer(
    repo: Path,
    seed_dir: Path,
    overlay_upper: Path,
    log_path: Path,
) -> None:
    """Run host `apk audit --system` against seed-root-m1 + overlay_upper and assert 0 findings."""
    seed_root = seed_dir / native_seed.SEED_ROOT_NAME
    host_apk = _find_host_apk(None, repo=repo, seed_dir=seed_dir)
    if host_apk is None:
        raise RuntimeError('Missing host apk for M2 overlay audit')
    with tempfile.TemporaryDirectory(prefix='native-m2-audit.') as mnt:
        cmd = [
            'bwrap',
            '--unshare-user',
            '--uid', '0',
            '--gid', '0',
            '--unshare-net',
            '--ro-bind', '/', '/',
            '--dev', '/dev',
            '--proc', '/proc',
            '--overlay-src', str(seed_root.resolve()),
            '--overlay-src', str(overlay_upper.resolve()),
            '--ro-overlay', mnt,
            '--',
            str(host_apk.resolve()),
            '--root', mnt,
            '--arch', 'x86_64',
            '--no-network',
            '--no-cache',
            '--no-logfile',
            'audit',
            '--system',
        ]
        rc, stdout, stderr = _run_logged_capture(cmd, cwd=repo, log_path=log_path, repo=repo)
        if rc != 0:
            detail = stderr.strip() or stdout.strip() or f'exit {rc}'
            raise RuntimeError(f'Overlay apk audit --system failed (exit {rc}); see {log_path}: {detail}')
        audit_errors = parse_apk_audit_system_output(stdout)
        if audit_errors:
            raise RuntimeError(
                f'Overlay apk audit --system found modified/missing tracked files; see {log_path}: '
                + '; '.join(audit_errors[:10])
            )


def install_overlay_layer(
    repo: Path,
    seed_dir: Path,
    layer_dir: Path,
    layer_repo_dir: Path,
    apk_pkg_names: tuple[str, ...],
    log_path: Path,
) -> Path:
    """Build a fresh single OverlayFS upper layer on top of seed-root-m1 via atomic apk add."""
    upper = layer_dir / 'upper'
    work = layer_dir / 'work'
    _rm_tree_with_userns(layer_dir)
    upper.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / 'native-run.py'),
        '--repo', str(repo.resolve()),
        '--stage', 'm1',
        '--seed-dir', str(seed_dir.resolve()),
        '--apk-overlay-install',
        '--apk-upgrade',
        '--overlay-upper', str(upper.resolve()),
        '--overlay-work', str(work.resolve()),
        '--repo-dir', str(layer_repo_dir.resolve()),
    ]
    # The bootstrap root may contain a higher revision of the same upstream
    # package. Select the candidate APKs together so file ownership transfers
    # from that root's GCC to the new libc and UAPI packages.
    selected = select_stage_apks(layer_repo_dir, apk_pkg_names)
    for name, archive in zip(apk_pkg_names, selected, strict=True):
        version = archive.stem.removeprefix(name + '-')
        cmd.extend(['--apk-pkg', f'{name}={version}'])

    _run_logged(cmd, cwd=repo, log_path=log_path, repo=repo)
    audit_overlay_layer(
        repo=repo,
        seed_dir=seed_dir,
        overlay_upper=upper,
        log_path=log_path.with_name(log_path.stem + '-audit.log'),
    )
    return upper


def m2_1_spec() -> PackageBuildSpec:
    return PackageBuildSpec(
        target='package/feeds/packages/gcc',
        select_packages=GCC_ALL_PACKAGES,
        extra_make_vars={
            'NATIVE_GCC_BOOTSTRAP': '1',
        },
    )


def m2_2_specs() -> tuple[
    PackageBuildSpec,
    PackageBuildSpec,
    list[PackageBuildSpec],
    list[PackageBuildSpec],
]:
    uapi_spec = PackageBuildSpec(
        target='package/devel/linux-uapi-headers',
        select_packages=('linux-uapi-headers',),
    )
    glibc_spec = PackageBuildSpec(
        target='package/libs/glibc',
        select_packages=GLIBC_ALL_PACKAGES,
    )
    parallel_libs = [
        PackageBuildSpec(
            target='package/libs/zlib',
            select_packages=ZLIB_ALL_PACKAGES,
        ),
        PackageBuildSpec(
            target='package/feeds/packages/zstd',
            select_packages=ZSTD_ALL_PACKAGES,
        ),
        PackageBuildSpec(
            target='package/feeds/packages/pkgconf',
            select_packages=PKGCONF_ALL_PACKAGES,
        ),
    ]
    parallel_tools = [
        PackageBuildSpec(
            target='package/devel/binutils',
            select_packages=BINUTILS_ALL_PACKAGES,
        ),
        PackageBuildSpec(
            target='package/feeds/packages/make',
            select_packages=MAKE_ALL_PACKAGES,
        ),
    ]
    return uapi_spec, glibc_spec, parallel_libs, parallel_tools


def _populate_m1_crt_symlinks(seed_root: Path, upper: Path) -> bool:
    """Populate /usr/lib/<crt|linker-script> symlinks into an OverlayFS upper dir for M1 legacy GCC layout.

    M1's cross-built gcc APK places crt*.o/libc.so/libm.so under /usr/lib/gcc/<triple>/<ver>/
    rather than /usr/lib/. Exposing them at standard /usr/lib/ via a read-only overlay upper
    lets Stage 1/2/3 xgcc/xg++ and glibc configure find them natively while leaving seed-root-m1
    completely untouched and feeds/packages/devel/gcc/Makefile free of M1 layout assumptions.
    """
    if (seed_root / 'usr/lib/crti.o').is_file():
        return False
    legacy_sub = Path('gcc') / M2_GCC_TARGET_TRIPLE / M2_GCC_VERSION
    legacy_dir = seed_root / 'usr/lib' / legacy_sub
    if not (legacy_dir / 'crti.o').is_file():
        return False

    upper_lib = upper / 'usr/lib'
    upper_lib.mkdir(parents=True, exist_ok=True)
    for fname in M1_CRT_SHIM_FILES:
        if (seed_root / 'usr/lib' / fname).exists() or (seed_root / 'usr/lib' / fname).is_symlink():
            continue
        if (upper_lib / fname).exists() or (upper_lib / fname).is_symlink():
            continue
        src = legacy_dir / fname
        if src.exists() or src.is_symlink():
            (upper_lib / fname).symlink_to(f'{legacy_sub.as_posix()}/{fname}')
    return True


def prepare_m1_crt_overlay(seed_dir: Path, layer_dir: Path) -> Path | None:
    """Create a minimal read-only OverlayFS upper dir exposing M1 legacy CRT/libc linker files at /usr/lib/."""
    seed_root = seed_dir / native_seed.SEED_ROOT_NAME
    if (seed_root / 'usr/lib/crti.o').is_file():
        return None
    legacy_dir = seed_root / 'usr/lib/gcc' / M2_GCC_TARGET_TRIPLE / M2_GCC_VERSION
    if not (legacy_dir / 'crti.o').is_file():
        return None

    if layer_dir.exists():
        _rm_tree_with_userns(layer_dir)
    upper = layer_dir / 'upper'
    upper.mkdir(parents=True, exist_ok=True)
    _populate_m1_crt_symlinks(seed_root, upper)
    return upper


def _extract_apks_into_upper(
    repo: Path,
    seed_dir: Path,
    apk_paths: list[Path],
    upper: Path,
    log_path: Path,
) -> None:
    """Verify and extract signed APKs into an OverlayFS upper directory without mutating seed-root-m1."""
    topdir = seed_dir / native_seed.TOPDIR_NAME
    host_apk = topdir / 'staging_dir/host/bin/apk'
    pub_key = topdir / 'public-key.pem'
    for req in (host_apk, pub_key):
        if not req.is_file():
            raise RuntimeError(f'Missing required host asset for APK extraction: {req}')

    upper.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='m2-extract-keys.') as ktd:
        keys_dir = Path(ktd)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        _run_logged(
            [
                str(host_apk.resolve()), 'verify',
                '--keys-dir', str(keys_dir.resolve()),
                *[str(p.resolve()) for p in apk_paths],
            ],
            cwd=repo,
            log_path=log_path.with_name(log_path.stem + '-verify.log'),
            repo=repo,
        )
        for idx, apk_path in enumerate(apk_paths, start=1):
            _run_logged(
                [
                    str(host_apk.resolve()),
                    '--keys-dir', str(keys_dir.resolve()),
                    'extract', '--no-chown',
                    '--destination', str(upper.resolve()),
                    str(apk_path.resolve()),
                ],
                cwd=repo,
                log_path=log_path.with_name(f'{log_path.stem}-{idx:02d}-{native_seed.apk_package_name(apk_path.name)}.log'),
                repo=repo,
            )


def _compare_objects_ignore_16(file_a: Path, file_b: Path) -> bool:
    """Byte-for-byte ELF object comparison skipping the first 16 bytes (cmp --ignore-initial=16)."""
    try:
        size_a = file_a.stat().st_size
        size_b = file_b.stat().st_size
    except OSError:
        return False
    if size_a <= 16 or size_a != size_b:
        return False
    chunk_size = 65536
    with file_a.open('rb') as fa, file_b.open('rb') as fb:
        hdr_a = fa.read(16)
        hdr_b = fb.read(16)
        if len(hdr_a) < 16 or len(hdr_b) < 16:
            return False
        if not (hdr_a.startswith(b'\x7fELF') and hdr_b.startswith(b'\x7fELF')):
            return False
        while True:
            ba = fa.read(chunk_size)
            bb = fb.read(chunk_size)
            if ba != bb:
                return False
            if not ba:
                return True


def _is_gcc_compare_excluded(rel_path: str) -> bool:
    return any(fnmatch.fnmatch(rel_path, pat) for pat in M2_GCC_COMPARE_EXCLUSION_PATTERNS)


def _resolve_stage3_target_lib(
    build_dir: Path,
    install_lib_dir: Path,
    soname: str,
    build_subdir_rel: str,
) -> tuple[Path, Path]:
    """Resolve an installed runtime .so (following symlinks inside install_lib_dir) and its stage3 build path."""
    inst_entry = install_lib_dir / soname
    real_name = soname
    if inst_entry.is_symlink():
        resolved = inst_entry.resolve()
        if resolved.is_relative_to(install_lib_dir.resolve()):
            inst_entry = resolved
            real_name = resolved.name
    candidates = [
        build_dir / f'stage3-{M2_GCC_TARGET_TRIPLE}' / build_subdir_rel / real_name,
        build_dir / M2_GCC_TARGET_TRIPLE / build_subdir_rel / real_name,
    ]
    src_path = next((p for p in candidates if p.is_file()), candidates[-1])
    return src_path, inst_entry


def audit_gcc_bootstrap_compare(
    gcc_build_dir: Path,
    *,
    label: str = 'gcc-bootstrap',
    gcc_install_dir: Path | None = None,
    compile_log: Path | None = None,
    min_objects: int = M2_MIN_COMPARE_OBJECTS,
) -> dict[str, object]:
    """Independently verify GCC 15.3.0 strict 3-stage bootstrap and stage2 == stage3 objects."""
    errors: list[str] = []
    build_dir = gcc_build_dir.resolve()
    result: dict[str, object] = {
        'label': label,
        'build_dir': str(build_dir),
        'passed': False,
        'status': 'fail',
        'errors': errors,
        'stage_current': None,
        'stage_final': None,
        'stage_last': None,
        'compare_marker_exists': False,
        'bad_compare_exists': False,
        'stage2_lean_exists': False,
        'layout': None,
        'compared_components': [],
        'skipped_post_compare_host_components': [],
        'skipped_post_compare_target_subdirs': [],
        'compared_objects': 0,
        'differing_objects': 0,
        'differing_files': [],
        'excluded_differing_files': [],
        'missing_stage2': 0,
        'missing_stage2_files': [],
        'missing_stage3': 0,
        'missing_stage3_files': [],
        'config_checks': {},
        'log_checks': {},
        'stage3_binary_provenance': {},
    }

    if not build_dir.is_dir():
        errors.append(f'Missing GCC build directory: {build_dir}')
        return result

    # 1. Check config.log for out-of-tree configure, exact autoconf triple assignments,
    #    --enable-bootstrap (without --disable-bootstrap), and BUILD_CONFIG=''.
    config_log = build_dir / 'config.log'
    config_checks: dict[str, bool] = {}
    if not config_log.is_file():
        errors.append(f'Missing GCC config.log: {config_log}')
    else:
        cfg_text = config_log.read_text(errors='replace')
        triple = M2_GCC_TARGET_TRIPLE
        m_inv = re.search(r'^\s*\$\s+(\S+)\s+(.*)$', cfg_text, re.MULTILINE)
        inv_prog = m_inv.group(1) if m_inv else ''
        inv_args = m_inv.group(2) if m_inv else ''
        inv_tokens = inv_args.split()
        config_checks['out_of_tree'] = bool(
            inv_prog.endswith('/configure')
            and inv_prog != './configure'
            and not (build_dir / 'configure').exists()
        )
        config_checks['build_triple'] = bool(
            re.search(rf"^build='{re.escape(triple)}'$", cfg_text, re.MULTILINE)
        )
        config_checks['host_triple'] = bool(
            re.search(rf"^host='{re.escape(triple)}'$", cfg_text, re.MULTILINE)
        )
        config_checks['target_triple'] = bool(
            re.search(rf"^target='{re.escape(triple)}'$", cfg_text, re.MULTILINE)
        )
        has_disable_bootstrap = '--disable-bootstrap' in inv_tokens or '--enable-bootstrap=no' in inv_tokens
        has_enable_bootstrap = (
            '--enable-bootstrap' in inv_tokens
            or '--enable-bootstrap=yes' in inv_tokens
            or bool(re.search(r"^enable_bootstrap=['\"]?yes['\"]?$", cfg_text, re.MULTILINE))
        )
        config_checks['enable_bootstrap'] = has_enable_bootstrap and not has_disable_bootstrap
        config_checks['build_config_no'] = bool(
            re.search(r"^BUILD_CONFIG=''$", cfg_text, re.MULTILINE)
        )
        for key, ok in config_checks.items():
            if not ok:
                errors.append(f'GCC config.log check failed: {key}')
    result['config_checks'] = config_checks

    # 2. Check GCC bootstrap stage marker files.
    stage_current_file = build_dir / 'stage_current'
    stage_final_file = build_dir / 'stage_final'
    stage_last_file = build_dir / 'stage_last'
    stage_current = stage_current_file.read_text().strip() if stage_current_file.is_file() else None
    stage_final = stage_final_file.read_text().strip() if stage_final_file.is_file() else None
    stage_last = stage_last_file.read_text().strip() if stage_last_file.is_file() else None
    compare_exists = (build_dir / 'compare').is_file()
    bad_compare_exists = (build_dir / '.bad_compare').exists()
    stage2_lean_exists = (build_dir / 'stage2-lean').exists()

    result['stage_current'] = stage_current
    result['stage_final'] = stage_final
    result['stage_last'] = stage_last
    result['compare_marker_exists'] = compare_exists
    result['bad_compare_exists'] = bad_compare_exists
    result['stage2_lean_exists'] = stage2_lean_exists

    if stage_final != 'stage3':
        errors.append(f'stage_final={stage_final!r}, expected "stage3"')
    if not compare_exists:
        errors.append('Missing GCC compare marker file')
    if bad_compare_exists:
        errors.append('Found forbidden .bad_compare marker file')
    if stage2_lean_exists:
        errors.append('Found forbidden stage2-lean marker file (bootstrap-lean is forbidden)')

    # 3. Check compile log if supplied.
    log_checks: dict[str, bool] = {}
    if compile_log is not None:
        if not compile_log.is_file():
            errors.append(f'Missing GCC compile log: {compile_log}')
        else:
            log_text = compile_log.read_text(errors='replace')
            idx_start = log_text.rfind('Comparing stages 2 and 3')
            idx_ok = log_text.find('Comparison successful.', idx_start) if idx_start != -1 else -1
            log_checks['comparing_stages_2_and_3'] = idx_start != -1
            log_checks['comparison_successful'] = 'Comparison successful.' in log_text
            log_checks['no_comparison_failure'] = 'Bootstrap comparison failure!' not in log_text
            log_checks['comparison_order_valid'] = idx_start != -1 and idx_ok > idx_start
            for key, ok in log_checks.items():
                if not ok:
                    errors.append(f'GCC compile log check failed: {key}')
    result['log_checks'] = log_checks

    # 4. Discover stage2 vs stage3 component pairs.
    # After `make bootstrap`, GCC ends unstaged: stage3 is `<comp>/`, stage2 is `prev-<comp>/`.
    # If explicitly staged (e.g. `make stage`), stage3 is `stage3-<comp>/`, stage2 is `stage2-<comp>/`.
    staged_s3_dirs = sorted(p for p in build_dir.glob('stage3-*') if p.is_dir())
    pairs: list[tuple[str, Path, Path]] = []
    if staged_s3_dirs:
        result['layout'] = 'staged'
        if stage_last != 'stage3' and stage_current != 'stage3':
            errors.append(f'Staged layout expected stage_last/stage_current == "stage3", got {stage_last!r}/{stage_current!r}')
        s3_comps: set[str] = set()
        for s3_dir in staged_s3_dirs:
            comp = s3_dir.name[len('stage3-'):]
            s3_comps.add(comp)
            s2_dir = build_dir / f'stage2-{comp}'
            pairs.append((comp, s2_dir, s3_dir))
        for s2_dir in sorted(p for p in build_dir.glob('stage2-*') if p.is_dir()):
            comp = s2_dir.name[len('stage2-'):]
            if comp not in s3_comps:
                errors.append(f'Missing stage3 component directory for stage2-{comp}: {build_dir / ("stage3-" + comp)}')
    else:
        result['layout'] = 'unstaged'
        if stage_current != 'stage3':
            errors.append(f'stage_current={stage_current!r}, expected "stage3"')
        prev_dirs = sorted(p for p in build_dir.glob('prev-*') if p.is_dir())
        for s2_dir in prev_dirs:
            comp = s2_dir.name[len('prev-'):]
            s3_dir = build_dir / comp
            if not s3_dir.is_dir():
                errors.append(f'Missing stage3 component directory for prev-{comp}: {s3_dir}')
                continue
            pairs.append((comp, s2_dir, s3_dir))

    compared_components: list[str] = []
    skipped_host_components: list[str] = []
    skipped_target_subdirs: list[str] = []
    compared_objects = 0
    differing_files: list[str] = []
    excluded_differing_files: list[str] = []
    missing_stage2_files: list[str] = []
    missing_stage3_files: list[str] = []

    if not any(comp == 'gcc' for comp, _, _ in pairs):
        errors.append('No stage2/stage3 gcc component directory pair found for comparison')

    for comp, s2_dir, s3_dir in pairs:
        if not s2_dir.is_dir():
            errors.append(f'Missing stage2 component directory for {comp}: {s2_dir}')
            continue
        if comp in M2_GCC_POST_COMPARE_HOST_COMPONENTS and not any(s2_dir.iterdir()):
            # With GCC's default bootstrap_fixincludes=no, stage2-start/stage3-start create an
            # empty prev-fixincludes/ directory, while fixincludes/*.o is built only in post-compare all-host.
            skipped_host_components.append(comp)
            continue
        compared_components.append(comp)

        if comp == M2_GCC_TARGET_TRIPLE:
            # Post-compare `all-target` builds non-bootstrapped target libs (e.g. libquadmath)
            # that were never compiled in stage2. Audit every bootstrapped target subdir present
            # in both stage2 and stage3, and fail if stage2 has a target subdir missing in stage3.
            s3_subdirs = {p.name: p for p in sorted(s3_dir.iterdir()) if p.is_dir()}
            s2_subdirs = {p.name: p for p in sorted(s2_dir.iterdir()) if p.is_dir()}
            for s2_only in sorted(set(s2_subdirs.keys()) - set(s3_subdirs.keys())):
                errors.append(f'Target subdir {comp}/{s2_only} present in stage2 but missing in stage3')
            for sub_name, sub in sorted(s3_subdirs.items()):
                s2_sub = s2_subdirs.get(sub_name)
                if s2_sub is None:
                    skipped_target_subdirs.append(sub_name)
                    continue
                seen_s3_rels: set[str] = set()
                for obj3 in sorted(sub.rglob('*.o')):
                    if obj3.is_symlink() or not obj3.is_file():
                        continue
                    rel_sub = obj3.relative_to(s3_dir)
                    rel_posix = rel_sub.as_posix()
                    seen_s3_rels.add(rel_posix)
                    obj2 = s2_dir / rel_sub
                    rel_id = f'{comp}/{rel_posix}'
                    if not obj2.is_file():
                        missing_stage2_files.append(rel_id)
                        continue
                    compared_objects += 1
                    if not _compare_objects_ignore_16(obj2, obj3):
                        differing_files.append(rel_id)
                for obj2 in sorted(s2_sub.rglob('*.o')):
                    if obj2.is_symlink() or not obj2.is_file():
                        continue
                    rel_sub = obj2.relative_to(s2_dir).as_posix()
                    if rel_sub not in seen_s3_rels:
                        missing_stage3_files.append(f'{comp}/{rel_sub}')
            continue

        seen_s3_rels = set()
        for obj3 in sorted(s3_dir.rglob('*.o')):
            if obj3.is_symlink() or not obj3.is_file():
                continue
            rel_obj = obj3.relative_to(s3_dir)
            rel_posix = rel_obj.as_posix()
            seen_s3_rels.add(rel_posix)
            obj2 = s2_dir / rel_obj
            rel_id = f'{comp}/{rel_posix}'
            if not obj2.is_file():
                missing_stage2_files.append(rel_id)
                continue
            compared_objects += 1
            if not _compare_objects_ignore_16(obj2, obj3):
                if _is_gcc_compare_excluded(rel_id):
                    excluded_differing_files.append(rel_id)
                else:
                    differing_files.append(rel_id)
        for obj2 in sorted(s2_dir.rglob('*.o')):
            if obj2.is_symlink() or not obj2.is_file():
                continue
            rel_posix = obj2.relative_to(s2_dir).as_posix()
            if rel_posix not in seen_s3_rels:
                missing_stage3_files.append(f'{comp}/{rel_posix}')

    result['compared_components'] = compared_components
    result['skipped_post_compare_host_components'] = skipped_host_components
    result['skipped_post_compare_target_subdirs'] = skipped_target_subdirs
    result['compared_objects'] = compared_objects
    result['differing_objects'] = len(differing_files)
    result['differing_files'] = differing_files[:50]
    result['excluded_differing_files'] = excluded_differing_files
    result['missing_stage2'] = len(missing_stage2_files)
    result['missing_stage2_files'] = missing_stage2_files[:50]
    result['missing_stage3'] = len(missing_stage3_files)
    result['missing_stage3_files'] = missing_stage3_files[:50]

    if compared_objects < min_objects:
        errors.append(
            f'Compared object count {compared_objects} < required minimum {min_objects}'
        )
    if differing_files:
        errors.append(
            f'{len(differing_files)} stage2 vs stage3 objects differed (first: {differing_files[0]})'
        )
    if missing_stage2_files:
        errors.append(
            f'{len(missing_stage2_files)} stage3 objects missing in stage2 (first: {missing_stage2_files[0]})'
        )
    if missing_stage3_files:
        errors.append(
            f'{len(missing_stage3_files)} stage2 objects missing in stage3 (first: {missing_stage3_files[0]})'
        )

    # 5. Verify installed compiler binaries, LTO plugin, and stage3 runtime libraries came directly from stage3.
    if gcc_install_dir is not None:
        s3_gcc_dir = next((s3 for comp, _, s3 in pairs if comp == 'gcc'), None)
        provenance: dict[str, dict[str, object]] = {}
        if s3_gcc_dir is None:
            errors.append('Cannot verify installed binary provenance without stage3 gcc dir')
        else:
            libexec_root = gcc_install_dir / 'usr/lib/gcc' / M2_GCC_TARGET_TRIPLE
            available = list(libexec_root.glob('*/cc1'))
            libexec = (available[0].parent.relative_to(gcc_install_dir) if len(available) == 1
                       else Path('usr/lib/gcc') / M2_GCC_TARGET_TRIPLE / M2_GCC_VERSION)
            s3_lto_plugin_candidates = [
                build_dir / 'stage3-lto-plugin/.libs/liblto_plugin.so',
                build_dir / 'lto-plugin/.libs/liblto_plugin.so',
            ]
            s3_lto_plugin = next((p for p in s3_lto_plugin_candidates if p.is_file()), s3_lto_plugin_candidates[-1])

            binary_pairs: list[tuple[str, Path, Path]] = [
                ('cc1', s3_gcc_dir / 'cc1', gcc_install_dir / libexec / 'cc1'),
                ('cc1plus', s3_gcc_dir / 'cc1plus', gcc_install_dir / libexec / 'cc1plus'),
                ('lto1', s3_gcc_dir / 'lto1', gcc_install_dir / libexec / 'lto1'),
                ('lto-wrapper', s3_gcc_dir / 'lto-wrapper', gcc_install_dir / libexec / 'lto-wrapper'),
                ('collect2', s3_gcc_dir / 'collect2', gcc_install_dir / libexec / 'collect2'),
                ('gcc', s3_gcc_dir / 'xgcc', gcc_install_dir / 'usr/bin/gcc'),
                ('g++', s3_gcc_dir / 'xg++', gcc_install_dir / 'usr/bin/g++'),
                ('cpp', s3_gcc_dir / 'cpp', gcc_install_dir / 'usr/bin/cpp'),
                ('gcov', s3_gcc_dir / 'gcov', gcc_install_dir / 'usr/bin/gcov'),
                ('gcov-dump', s3_gcc_dir / 'gcov-dump', gcc_install_dir / 'usr/bin/gcov-dump'),
                ('gcov-tool', s3_gcc_dir / 'gcov-tool', gcc_install_dir / 'usr/bin/gcov-tool'),
                ('lto-dump', s3_gcc_dir / 'lto-dump', gcc_install_dir / 'usr/bin/lto-dump'),
                ('gcc-ar', s3_gcc_dir / 'gcc-ar', gcc_install_dir / 'usr/bin/gcc-ar'),
                ('gcc-nm', s3_gcc_dir / 'gcc-nm', gcc_install_dir / 'usr/bin/gcc-nm'),
                ('gcc-ranlib', s3_gcc_dir / 'gcc-ranlib', gcc_install_dir / 'usr/bin/gcc-ranlib'),
                ('liblto_plugin.so', s3_lto_plugin, gcc_install_dir / libexec / 'liblto_plugin.so'),
            ]
            install_lib_dir = gcc_install_dir / 'usr/lib'
            for soname, build_subdir_rel in (
                ('libgcc_s.so.1', 'libgcc'),
                ('libstdc++.so.6', 'libstdc++-v3/src/.libs'),
                ('libatomic.so.1', 'libatomic/.libs'),
                ('libquadmath.so.0', 'libquadmath/.libs'),
                ('libgomp.so.1', 'libgomp/.libs'),
            ):
                src_lib, dst_lib = _resolve_stage3_target_lib(
                    build_dir, install_lib_dir, soname, build_subdir_rel
                )
                binary_pairs.append((soname, src_lib, dst_lib))

            for name, src_bin, dst_bin in binary_pairs:
                if not src_bin.is_file():
                    errors.append(f'Missing stage3 GCC artifact {name}: {src_bin}')
                    provenance[name] = {'matched': False, 'error': 'missing stage3 artifact'}
                    continue
                if not dst_bin.is_file():
                    errors.append(f'Missing installed GCC artifact {name}: {dst_bin}')
                    provenance[name] = {'matched': False, 'error': 'missing installed artifact'}
                    continue
                src_sha = native_seed.sha256_file(src_bin)
                dst_sha = native_seed.sha256_file(dst_bin)
                matched = src_sha == dst_sha
                provenance[name] = {
                    'matched': matched,
                    'stage3_sha256': src_sha,
                    'installed_sha256': dst_sha,
                }
                if not matched:
                    errors.append(
                        f'Installed {name} SHA-256 mismatch against stage3 ({dst_sha} != {src_sha})'
                    )
        result['stage3_binary_provenance'] = provenance

    if not errors:
        result['passed'] = True
        result['status'] = 'pass'
    return result


def build_compare_report(compare_rec: dict[str, object]) -> dict[str, object]:
    """Build top-level stage2==stage3 compare report for the single M2 GCC 3-stage bootstrap."""
    passed = bool(compare_rec.get('passed') is True)
    return {
        'schema_version': 3,
        'passed': passed,
        'status': 'pass' if passed else 'fail',
        'compared_objects': compare_rec.get('compared_objects', 0),
        'differing_objects': int(compare_rec.get('differing_objects', 0)),
        'missing_stage2': int(compare_rec.get('missing_stage2', 0)),
        'missing_stage3': int(compare_rec.get('missing_stage3', 0)),
        'bootstrap': compare_rec,
    }


def run_m2_1(
    repo: Path,
    seed_dir: Path,
    output_dir: Path,
    jobs: int,
    config: Path | None = None,
    gcc_version: str = M2_GCC_VERSION,
) -> tuple[Path, dict[str, object]]:
    """Execute M2.1 (single strict 3-stage GCC 15.3.0 bootstrap on seed-root-m1 + CRT overlay)."""
    logs_dir = output_dir / 'logs' / M2_FINAL_STAGE
    seed_root = seed_dir / native_seed.SEED_ROOT_NAME
    final_stage = output_dir / 'stages' / M2_FINAL_STAGE
    (final_stage / 'tmp').mkdir(parents=True, exist_ok=True)

    crt_upper = prepare_m1_crt_overlay(seed_dir, output_dir / 'layers' / 'm2-m1-crt-layer')
    gcc_spec = m2_1_spec()
    gcc_log = logs_dir / '01-gcc-bootstrap.log'

    print(f'[M2.1 1/3] Building GCC {gcc_version} strict 3-stage bootstrap (m2-final)...', flush=True)
    _run_logged(
        build_make_cmd(
            repo=repo,
            seed_dir=seed_dir,
            output_dir=output_dir,
            stage=M2_FINAL_STAGE,
            spec=gcc_spec,
            jobs=jobs,
            overlay_upper=crt_upper,
            elf_abi_bootstrap_root=seed_root,
            config=config,
        ),
        cwd=repo,
        log_path=gcc_log,
        repo=repo,
        env=_make_env(),
    )

    print('[M2.1 2/3] Auditing M2.1 stage2 == stage3 compare...', flush=True)
    compare_res = audit_gcc_bootstrap_compare(
        final_stage / 'build_dir' / f'gcc-{gcc_version}-build',
        label='m2.1',
        gcc_install_dir=final_stage / 'build_dir' / f'gcc-{gcc_version}' / 'ipkg-install',
        compile_log=gcc_log,
    )
    (logs_dir / '02-stage2-stage3-compare.json').write_text(
        json.dumps(compare_res, indent=2, sort_keys=True) + '\n'
    )
    if not compare_res.get('passed'):
        raise RuntimeError(
            'M2.1 GCC stage2==stage3 compare audit failed: '
            + '; '.join(str(e) for e in compare_res.get('errors', []))
        )

    # Extract verified Stage 3 GCC APKs into a temporary read-only overlay upper (preserving M1
    # /usr/include and CRT symlinks without whiteout until linux-uapi-headers + glibc are built).
    print('[M2.1 3/3] Staging Stage 3 GCC overlay for M2.2 base toolchain build...', flush=True)
    gcc_apks = select_stage_apks(final_stage / 'packages', GCC_APK_NAMES)
    stage3_layer_dir = output_dir / 'layers' / 'm2-stage3-gcc-layer'
    if stage3_layer_dir.exists():
        _rm_tree_with_userns(stage3_layer_dir)
    stage3_upper = stage3_layer_dir / 'upper'
    _extract_apks_into_upper(
        repo=repo,
        seed_dir=seed_dir,
        apk_paths=gcc_apks,
        upper=stage3_upper,
        log_path=logs_dir / '03-stage3-gcc-extract.log',
    )
    _populate_m1_crt_symlinks(seed_root, stage3_upper)
    return stage3_upper, compare_res


def run_m2_2(
    repo: Path,
    seed_dir: Path,
    output_dir: Path,
    jobs: int,
    config: Path | None = None,
) -> Path:
    """Execute M2.2 (build all 26 final base toolchain APKs directly under Stage 3 GCC)."""
    logs_dir = output_dir / 'logs' / M2_FINAL_STAGE
    stage3_upper = output_dir / 'layers' / 'm2-stage3-gcc-layer' / 'upper'
    if not stage3_upper.is_dir():
        raise RuntimeError(f'Missing m2-stage3-gcc-layer upper at {stage3_upper}; run M2.1 first')

    final_stage = output_dir / 'stages' / M2_FINAL_STAGE
    final_pkgs_dir = final_stage / 'packages'
    (final_stage / 'tmp').mkdir(parents=True, exist_ok=True)

    uapi_spec, glibc_spec, parallel_libs, parallel_tools = m2_2_specs()

    # Step 1: Build linux-uapi-headers under Stage 3 GCC and expose fresh UAPI headers in overlay.
    print('[M2.2 1/5] Building package/devel/linux-uapi-headers (m2-final)...', flush=True)
    _run_logged(
        build_make_cmd(
            repo=repo,
            seed_dir=seed_dir,
            output_dir=output_dir,
            stage=M2_FINAL_STAGE,
            spec=uapi_spec,
            jobs=jobs,
            overlay_upper=stage3_upper,
            elf_abi_bootstrap_root=None,
            config=config,
        ),
        cwd=repo,
        log_path=logs_dir / '04-linux-uapi-headers.log',
        repo=repo,
        env=_make_env(),
    )
    uapi_apks = select_stage_apks(final_pkgs_dir, ('linux-uapi-headers',))
    _extract_apks_into_upper(
        repo=repo,
        seed_dir=seed_dir,
        apk_paths=uapi_apks,
        upper=stage3_upper,
        log_path=logs_dir / '04b-uapi-extract.log',
    )

    # Step 2: Build full glibc (all 12 packages) directly under Stage 3 GCC.
    print('[M2.2 2/5] Building package/libs/glibc (all 12 packages, m2-final)...', flush=True)
    _run_logged(
        build_make_cmd(
            repo=repo,
            seed_dir=seed_dir,
            output_dir=output_dir,
            stage=M2_FINAL_STAGE,
            spec=glibc_spec,
            jobs=jobs,
            overlay_upper=stage3_upper,
            elf_abi_bootstrap_root=None,
            config=config,
        ),
        cwd=repo,
        log_path=logs_dir / '05-glibc.log',
        repo=repo,
        env=_make_env(),
    )

    # Step 3: Atomic apk ownership switch onto seed-root-m1 (whiteouts M1 legacy GCC CRT/headers)
    # so zlib, zstd, pkgconf, binutils, and make build 100% against Stage 3 GCC + final glibc.
    base_pkgs = ('linux-uapi-headers',) + GLIBC_CORE_PACKAGES + GCC_APK_NAMES
    libc_layer_apks = select_stage_apks(final_pkgs_dir, base_pkgs)
    libc_layer_repo = output_dir / 'layers' / 'm2-final-libc-layer-repo'
    assemble_and_index_repo(
        repo=repo,
        seed_dir=seed_dir,
        dest_repo_dir=libc_layer_repo,
        apk_paths=libc_layer_apks,
        log_path=logs_dir / '05b-libc-layer-repo-index.log',
    )
    print('[M2.2 3/5] Installing atomic m2-final-libc-layer onto seed-root-m1...', flush=True)
    libc_upper = install_overlay_layer(
        repo=repo,
        seed_dir=seed_dir,
        layer_dir=output_dir / 'layers' / 'm2-final-libc-layer',
        layer_repo_dir=libc_layer_repo,
        apk_pkg_names=base_pkgs,
        log_path=logs_dir / '05c-libc-layer-install.log',
    )

    # Step 4: Build zlib*, libzstd* (-flto=auto), and pkgconf in parallel under Stage 3 GCC.
    lib_jobs = max(1, jobs // len(parallel_libs))
    print('[M2.2 4/5] Building zlib, zstd (-flto=auto), and pkgconf in parallel (m2-final)...', flush=True)

    def _build_parallel(spec: PackageBuildSpec, overlay: Path, per_jobs: int, prefix: str) -> None:
        name = Path(spec.target).name
        _run_logged(
            build_make_cmd(
                repo=repo,
                seed_dir=seed_dir,
                output_dir=output_dir,
                stage=M2_FINAL_STAGE,
                spec=spec,
                jobs=per_jobs,
                overlay_upper=overlay,
                elf_abi_bootstrap_root=None,
                config=config,
            ),
            cwd=repo,
            log_path=logs_dir / f'{prefix}-{name}.log',
            repo=repo,
            env=_make_env(),
        )

    with ThreadPoolExecutor(max_workers=len(parallel_libs)) as pool:
        futures = [pool.submit(_build_parallel, spec, libc_upper, lib_jobs, '06') for spec in parallel_libs]
        for fut in futures:
            fut.result()

    # Refresh clean single-layer m2-final-libs-layer onto seed-root-m1 before building binutils & make.
    libs_layer_names = base_pkgs + ZLIB_ALL_PACKAGES + ZSTD_ALL_PACKAGES + PKGCONF_ALL_PACKAGES
    libs_layer_apks = select_stage_apks(final_pkgs_dir, libs_layer_names)
    libs_layer_repo = output_dir / 'layers' / 'm2-final-libs-layer-repo'
    assemble_and_index_repo(
        repo=repo,
        seed_dir=seed_dir,
        dest_repo_dir=libs_layer_repo,
        apk_paths=libs_layer_apks,
        log_path=logs_dir / '06b-libs-layer-repo-index.log',
    )
    libs_upper = install_overlay_layer(
        repo=repo,
        seed_dir=seed_dir,
        layer_dir=output_dir / 'layers' / 'm2-final-libs-layer',
        layer_repo_dir=libs_layer_repo,
        apk_pkg_names=libs_layer_names,
        log_path=logs_dir / '06c-libs-layer-install.log',
    )

    # Step 5: Build binutils 2.46.0 and make 4.4.1 in parallel under Stage 3 GCC.
    tool_jobs = max(1, jobs // len(parallel_tools))
    print('[M2.2 5/5] Building binutils and make in parallel (m2-final)...', flush=True)
    with ThreadPoolExecutor(max_workers=len(parallel_tools)) as pool:
        futures = [pool.submit(_build_parallel, spec, libs_upper, tool_jobs, '07') for spec in parallel_tools]
        for fut in futures:
            fut.result()

    return libs_upper


def apply_m2_alternatives(staging: Path) -> list[tuple[str, str]]:
    """Apply OpenWrt /usr/lib/apk/packages/*.alternatives without creating /usr/bin/sh -> bash."""
    alts_dir = staging / 'usr/lib/apk/packages'
    best: dict[str, tuple[int, str]] = {}
    if alts_dir.is_dir():
        for alt_file in sorted(alts_dir.glob('*.alternatives')):
            tokens = alt_file.read_text(errors='replace').split()
            for tok in tokens:
                parts = tok.split(':')
                if len(parts) != 3:
                    continue
                try:
                    prio = int(parts[0])
                except ValueError:
                    continue
                link_path = native_seed._normalize_merged_usr_link(parts[1])
                target = native_seed._normalize_merged_usr_link(parts[2])
                prev = best.get(link_path)
                if prev is None or prio > prev[0]:
                    best[link_path] = (prio, target)

    applied: list[tuple[str, str]] = []
    for link_path, (_, target) in sorted(best.items()):
        rel = link_path.lstrip('/')
        dest = staging / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() or dest.exists():
            dest.unlink()
        os.symlink(target, dest)
        applied.append((link_path, target))
    return applied


def parse_apk_installed_db(installed_path: Path) -> dict[str, str]:
    """Parse /usr/lib/apk/db/installed into {package_name: version}."""
    packages: dict[str, str] = {}
    cur_pkg: str | None = None
    cur_ver: str | None = None
    for raw_line in installed_path.read_text(errors='replace').splitlines():
        if not raw_line:
            if cur_pkg is not None:
                packages[cur_pkg] = cur_ver or ''
                cur_pkg = None
                cur_ver = None
            continue
        if raw_line.startswith('P:'):
            cur_pkg = raw_line[2:]
        elif raw_line.startswith('V:'):
            cur_ver = raw_line[2:]
    if cur_pkg is not None:
        packages[cur_pkg] = cur_ver or ''
    return packages


def _find_host_apk(
    m2_dir: Path | None,
    repo: Path | None = None,
    seed_dir: Path | None = None,
) -> Path | None:
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    candidates: list[Path] = [
        Path(os.environ.get('NATIVE_HOST_ROOT') or base_repo / 'build_dir/native-host') / 'staging_dir/host/bin/apk',
    ]
    if seed_dir is not None:
        candidates.append(seed_dir.resolve() / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk')
    if m2_dir is not None:
        candidates.append(m2_dir.resolve() / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk')
    candidates.append(base_repo / native_seed.DEFAULT_OUTPUT_REL / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk')
    return next((p for p in candidates if p.is_file()), None)


def _is_strict_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_sha256_hex(val: object) -> bool:
    return isinstance(val, str) and len(val) == 64 and all(c in '0123456789abcdef' for c in val)


def _validate_compare_subrecord(name: str, sub: object, errors: list[str]) -> None:
    if not isinstance(sub, dict):
        errors.append(f'M2 compare_evidence missing {name} record')
        return
    if not (sub.get('passed') is True and sub.get('status') == 'pass'):
        errors.append(f'M2 compare_evidence.{name} did not pass')
    compared = sub.get('compared_objects')
    if not _is_strict_int(compared) or compared < M2_MIN_COMPARE_OBJECTS:
        errors.append(
            f'M2 compare_evidence.{name}.compared_objects={compared!r} < {M2_MIN_COMPARE_OBJECTS}'
        )
    diff_cnt = sub.get('differing_objects')
    if not _is_strict_int(diff_cnt) or diff_cnt != 0:
        errors.append(
            f'M2 compare_evidence.{name}.differing_objects={diff_cnt!r} != 0'
        )
    miss2 = sub.get('missing_stage2')
    if not _is_strict_int(miss2) or miss2 != 0:
        errors.append(
            f'M2 compare_evidence.{name}.missing_stage2={miss2!r} != 0'
        )
    miss3 = sub.get('missing_stage3')
    if not _is_strict_int(miss3) or miss3 != 0:
        errors.append(
            f'M2 compare_evidence.{name}.missing_stage3={miss3!r} != 0'
        )
    if sub.get('stage_final') != 'stage3':
        errors.append(f'M2 compare_evidence.{name}.stage_final={sub.get("stage_final")!r} != "stage3"')
    layout = sub.get('layout')
    if layout == 'unstaged':
        if sub.get('stage_current') != 'stage3':
            errors.append(
                f'M2 compare_evidence.{name}.stage_current={sub.get("stage_current")!r} != "stage3"'
            )
    elif layout == 'staged':
        if sub.get('stage_last') != 'stage3' and sub.get('stage_current') != 'stage3':
            errors.append(
                f'M2 compare_evidence.{name} staged layout requires stage_last/stage_current == "stage3"'
            )
    else:
        errors.append(f'M2 compare_evidence.{name}.layout={layout!r} invalid')
    if sub.get('compare_marker_exists') is not True:
        errors.append(f'M2 compare_evidence.{name}.compare_marker_exists is not True')
    if sub.get('bad_compare_exists') is not False:
        errors.append(f'M2 compare_evidence.{name}.bad_compare_exists is not False')
    if sub.get('stage2_lean_exists') is not False:
        errors.append(f'M2 compare_evidence.{name}.stage2_lean_exists is not False')

    cfg_checks = sub.get('config_checks')
    if not isinstance(cfg_checks, dict):
        errors.append(f'M2 compare_evidence.{name}.config_checks missing')
    else:
        for key in M2_REQUIRED_CONFIG_CHECKS:
            if cfg_checks.get(key) is not True:
                errors.append(f'M2 compare_evidence.{name}.config_checks.{key} is not True')

    log_checks = sub.get('log_checks')
    if not isinstance(log_checks, dict):
        errors.append(f'M2 compare_evidence.{name}.log_checks missing')
    else:
        for key in M2_REQUIRED_LOG_CHECKS:
            if log_checks.get(key) is not True:
                errors.append(f'M2 compare_evidence.{name}.log_checks.{key} is not True')

    provenance = sub.get('stage3_binary_provenance')
    if not isinstance(provenance, dict):
        errors.append(f'M2 compare_evidence.{name}.stage3_binary_provenance missing')
    else:
        for key in M2_REQUIRED_PROVENANCE_KEYS:
            entry = provenance.get(key)
            if not isinstance(entry, dict) or entry.get('matched') is not True:
                errors.append(
                    f'M2 compare_evidence.{name}.stage3_binary_provenance.{key} missing or unmatched'
                )
                continue
            s3_sha = entry.get('stage3_sha256')
            inst_sha = entry.get('installed_sha256')
            if not (_is_sha256_hex(s3_sha) and s3_sha == inst_sha):
                errors.append(
                    f'M2 compare_evidence.{name}.stage3_binary_provenance.{key} invalid or mismatched SHA-256'
                )


def verify_m2_root(
    m2_dir: Path,
    check_apk_verify: bool = True,
    check_apk_audit: bool = False,
    repo: Path | None = None,
    seed_dir: Path | None = None,
) -> list[str]:
    """Pure read-only audit of m2-toolchain-root, repo, and m2-manifest.json. Returns errors."""
    m2_dir = m2_dir.resolve()
    errors: list[str] = []
    manifest_path = m2_dir / M2_MANIFEST_NAME
    root_dir = m2_dir / M2_ROOT_NAME
    repo_dir = m2_dir / M2_REPO_DIR_NAME

    if not manifest_path.is_file():
        return [f'Missing M2 manifest: {manifest_path}']
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid M2 manifest {manifest_path}: {exc}']

    if manifest.get('stage') != 'm2':
        errors.append(f'Unexpected M2 manifest stage: {manifest.get("stage")!r}')
    gen_id = manifest.get('generation_id', '')
    if not isinstance(gen_id, str) or not gen_id.startswith('m2-'):
        errors.append(f'Invalid M2 generation_id: {gen_id!r}')
    if not root_dir.is_dir():
        errors.append(f'Missing M2 root directory: {root_dir}')
        return errors

    # 1. Verify merged-/usr symlinks.
    expected_links = {
        'bin': 'usr/bin',
        'sbin': 'usr/sbin',
        'lib': 'usr/lib',
        'lib64': 'usr/lib',
        'usr/lib64': 'lib',
    }
    for rel, target in expected_links.items():
        p = root_dir / rel
        if not p.is_symlink():
            errors.append(f'Expected symlink {rel} -> {target}')
        elif os.readlink(p) != target:
            errors.append(f'Symlink {rel} points to {os.readlink(p)!r}, expected {target!r}')

    # 2. Verify binutils-strings alternative and absence of M1 shell/apk/non-libc -dev leaks.
    strings_link = root_dir / 'usr/bin/strings'
    if not strings_link.is_symlink():
        errors.append('Missing /usr/bin/strings alternative symlink in m2-toolchain-root')
    elif os.readlink(strings_link) != '/usr/bin/binutils-strings':
        errors.append(
            f'/usr/bin/strings points to {os.readlink(strings_link)!r}, expected /usr/bin/binutils-strings'
        )

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk exists in m2-toolchain-root')
    if (root_dir / 'usr/bin/bash').exists() or (root_dir / 'usr/bin/bash').is_symlink():
        errors.append('Forbidden M1 /usr/bin/bash exists in m2-toolchain-root')
    for forbidden_rel in M2_PLAN_A_FORBIDDEN_ROOT_PATHS:
        fp = root_dir / forbidden_rel
        if fp.exists() or fp.is_symlink():
            errors.append(f'Plan A violation: /{forbidden_rel} must not exist in m2-toolchain-root')

    # 3. Verify /etc/apk contains only arch, keys, world and keys contains only public-key.pem.
    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk directory in m2-toolchain-root')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    priv_keys = native_seed._scan_for_private_keys(root_dir)
    if priv_keys:
        errors.append(f'Private key files found inside m2-toolchain-root: {priv_keys}')

    keys_dir = root_dir / 'etc/apk/keys'
    if not keys_dir.is_dir():
        errors.append('Missing /etc/apk/keys directory in m2-toolchain-root')
    else:
        key_entries = sorted(p.name for p in keys_dir.iterdir())
        if key_entries != ['public-key.pem']:
            errors.append(f'/etc/apk/keys entries {key_entries} != [public-key.pem]')

    pub_in_root = keys_dir / 'public-key.pem'
    if not pub_in_root.is_file():
        errors.append('Missing /etc/apk/keys/public-key.pem in m2-toolchain-root')
    elif native_seed.sha256_file(pub_in_root) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against M2 manifest')

    # 4. Verify repo index, APK set, hashes, and exact M2_REPO_APKS membership.
    index_path = repo_dir / 'packages.adb'
    if not index_path.is_file():
        errors.append(f'Missing M2 repo index: {index_path}')
    elif native_seed.sha256_file(index_path) != manifest.get('index_sha256'):
        errors.append('M2 packages.adb SHA-256 mismatch against manifest')

    manifest_apks = manifest.get('apks') or {}
    expected_repo_versions: dict[str, str] = {}
    if not isinstance(manifest_apks, dict) or not manifest_apks:
        errors.append('M2 manifest has empty apks map')
    else:
        actual_apks = sorted(p.name for p in repo_dir.glob('*.apk')) if repo_dir.is_dir() else []
        if actual_apks != sorted(manifest_apks.keys()):
            errors.append('M2 repo APK set does not match manifest')
        seen_repo_pkgs: set[str] = set()
        for apk_name, expected_hash in sorted(manifest_apks.items()):
            pkg = native_seed.apk_package_name(apk_name)
            if native_seed.is_forbidden_pkg(pkg):
                errors.append(f'Forbidden package in M2 repo: {apk_name}')
            if pkg not in M2_REPO_APKS:
                errors.append(f'Unexpected non-M2 package in M2 repo: {apk_name}')
            if pkg in seen_repo_pkgs:
                errors.append(f'Duplicate package {pkg} in M2 repo manifest')
            seen_repo_pkgs.add(pkg)
            stem = apk_name[:-4] if apk_name.endswith('.apk') else apk_name
            expected_repo_versions[pkg] = stem[len(pkg) + 1:] if stem.startswith(pkg + '-') else ''
            apk_path = repo_dir / apk_name
            if not apk_path.is_file():
                errors.append(f'Missing APK in M2 repo: {apk_name}')
            elif native_seed.sha256_file(apk_path) != expected_hash:
                errors.append(f'M2 APK SHA-256 mismatch: {apk_name}')
        missing_repo_pkgs = sorted(set(M2_REPO_APKS) - seen_repo_pkgs)
        if missing_repo_pkgs:
            errors.append(f'M2 repo missing expected packages: {missing_repo_pkgs}')

    # 5. Verify installed APK DB matches exact M2_ROOT_APKS (0 M1 packages, 0 non-libc -dev).
    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed in m2-toolchain-root')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_root_set = set(M2_ROOT_APKS)
        actual_root_set = set(installed.keys())
        extra_installed = sorted(actual_root_set - expected_root_set)
        missing_installed = sorted(expected_root_set - actual_root_set)
        if extra_installed:
            errors.append(f'Unexpected packages installed in m2-toolchain-root: {extra_installed}')
        if missing_installed:
            errors.append(f'Missing expected packages in m2-toolchain-root: {missing_installed}')
        for pkg, ver in sorted(installed.items()):
            repo_ver = expected_repo_versions.get(pkg)
            if repo_ver is not None and ver != repo_ver:
                errors.append(
                    f'Installed package version mismatch for {pkg}: root has {ver!r}, repo has {repo_ver!r}'
                )
        manifest_installed = manifest.get('installed_packages')
        if manifest_installed != sorted(M2_ROOT_APKS):
            errors.append('M2 manifest installed_packages does not match expected M2_ROOT_APKS')

    # 6. Verify strict 3-stage compare evidence.
    compare_ev = manifest.get('compare_evidence')
    if not isinstance(compare_ev, dict):
        errors.append('M2 manifest missing compare_evidence object')
    else:
        if not (compare_ev.get('passed') is True and compare_ev.get('status') == 'pass'):
            errors.append('M2 manifest compare_evidence did not pass')
        _validate_compare_subrecord('bootstrap', compare_ev.get('bootstrap'), errors)
        report_rel = compare_ev.get('report_rel')
        report_sha = compare_ev.get('report_sha256')
        if not isinstance(report_rel, str) or not report_rel.strip():
            errors.append('M2 compare_evidence missing report_rel')
        elif Path(report_rel).is_absolute() or '..' in Path(report_rel).parts:
            errors.append(f'M2 compare_evidence report_rel must be a safe relative path: {report_rel!r}')
        else:
            report_path = (m2_dir / report_rel).resolve()
            if not report_path.is_relative_to(m2_dir):
                errors.append(f'M2 compare_evidence report_rel escapes M2 dir: {report_rel!r}')
            elif not report_path.is_file():
                errors.append(f'Missing M2 compare evidence report: {report_path}')
            elif not _is_sha256_hex(report_sha):
                errors.append(f'M2 compare_evidence missing or invalid report_sha256: {report_sha!r}')
            elif native_seed.sha256_file(report_path) != report_sha:
                errors.append(f'M2 compare evidence report SHA-256 mismatch: {report_path}')
            else:
                try:
                    archived_report = json.loads(report_path.read_text())
                except (OSError, ValueError) as exc:
                    errors.append(f'Invalid M2 compare evidence report JSON {report_path}: {exc}')
                else:
                    if not (
                        isinstance(archived_report, dict)
                        and archived_report.get('passed') is True
                        and archived_report.get('status') == 'pass'
                    ):
                        errors.append(f'Archived M2 compare evidence report did not pass: {report_path}')
                    else:
                        _validate_compare_subrecord(
                            'report.bootstrap', archived_report.get('bootstrap'), errors
                        )

    # 7. Verify full root tree SHA-256.
    expected_sha = manifest.get('root_tree_sha256')
    if not expected_sha:
        errors.append('M2 manifest missing root_tree_sha256')
    else:
        actual_sha = native_seed.compute_tree_sha256(root_dir)
        if actual_sha != expected_sha:
            errors.append(
                f'M2 root tree hash mismatch (SHA-256 mismatch): {actual_sha} != {expected_sha}'
            )

    # 8. Host apk verify & optional apk audit / audit --full.
    if (check_apk_verify or check_apk_audit) and not errors:
        host_apk = _find_host_apk(m2_dir, repo=repo, seed_dir=seed_dir)
        if host_apk is None:
            errors.append('Missing host apk binary for M2 verification')
        else:
            if check_apk_verify:
                res = subprocess.run(
                    [
                        str(host_apk.resolve()), 'verify',
                        '--keys-dir', str(keys_dir.resolve()),
                        str(index_path.resolve()),
                        *[str((repo_dir / name).resolve()) for name in sorted(manifest_apks.keys())],
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                if res.returncode != 0:
                    detail = res.stderr.strip() or res.stdout.strip() or f'exit {res.returncode}'
                    errors.append(f'M2 host apk verify failed: {detail}')
            if check_apk_audit and not errors:
                for audit_mode in ('--system', '--full'):
                    res = subprocess.run(
                        [
                            'unshare', '--user', '--map-root-user', '--net', '--',
                            str(host_apk.resolve()),
                            '--root', str(root_dir.resolve()),
                            '--arch', 'x86_64',
                            '--no-network',
                            '--no-cache',
                            '--no-logfile',
                            'audit',
                            audit_mode,
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        check=False,
                    )
                    if res.returncode != 0:
                        detail = res.stderr.strip() or res.stdout.strip() or f'exit {res.returncode}'
                        errors.append(f'M2 host apk audit {audit_mode} failed: {detail}')
                        continue
                    if audit_mode == '--system':
                        errors.extend(parse_apk_audit_system_output(res.stdout))
                    else:
                        errors.extend(parse_apk_audit_full_output(res.stdout))

    return errors


def _replace_entry_preserving_mode(src: Path, dst: Path) -> None:
    """Move src to dst across directories even when src is a frozen read-only (0o555) directory."""
    orig_mode: int | None = None
    if not src.is_symlink() and src.is_dir():
        st = os.lstat(src)
        mode = stat.S_IMODE(st.st_mode)
        if (mode & 0o200) == 0:
            orig_mode = mode
            os.chmod(src, mode | 0o200)
    moved = False
    try:
        os.replace(src, dst)
        moved = True
    finally:
        if orig_mode is not None:
            target = dst if moved else src
            try:
                os.chmod(target, orig_mode)
            except OSError:
                pass


def _publish_m2_bundle_atomic(stage_bundle: Path, output_dir: Path) -> None:
    """Atomically swap verified M2 artifacts from stage_bundle into output_dir with rollback."""
    # Back up existing manifest first (so readers never see stale manifest with new trees),
    # then commit new data artifacts first and new manifest last as the commit marker.
    backup_order = (M2_MANIFEST_NAME, M2_ROOT_NAME, M2_REPO_DIR_NAME, M2_COMPARE_REPORT_NAME)
    commit_order = (M2_COMPARE_REPORT_NAME, M2_REPO_DIR_NAME, M2_ROOT_NAME, M2_MANIFEST_NAME)

    backup_dir = Path(tempfile.mkdtemp(dir=output_dir, prefix='.m2-publish.backup.'))
    backed_up: list[str] = []
    committed: list[str] = []
    try:
        for name in backup_order:
            live = output_dir / name
            if live.exists() or live.is_symlink():
                _replace_entry_preserving_mode(live, backup_dir / name)
                backed_up.append(name)
        for name in commit_order:
            _replace_entry_preserving_mode(stage_bundle / name, output_dir / name)
            committed.append(name)
    except BaseException:
        for name in reversed(committed):
            live = output_dir / name
            if live.exists() or live.is_symlink():
                try:
                    _replace_entry_preserving_mode(live, stage_bundle / name)
                except OSError:
                    _rm_tree_with_userns(live)
        for name in reversed(backed_up):
            bak = backup_dir / name
            if bak.exists() or bak.is_symlink():
                _replace_entry_preserving_mode(bak, output_dir / name)
        _rm_tree_with_userns(backup_dir)
        raise
    _rm_tree_with_userns(backup_dir)


def assemble_m2_toolchain_root(
    repo: Path,
    seed_dir: Path,
    output_dir: Path,
    compare_bootstrap: dict[str, object],
    build_inputs: dict | None = None,
    bootstrap_uapi_inputs: dict | None = None,
) -> dict[str, object]:
    """Assemble signed m2-toolchain-repo, install zero-M1 m2-toolchain-root, verify, then publish atomically."""
    output_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = output_dir / 'logs' / 'm2-assemble'
    final_pkgs_dir = output_dir / 'stages' / M2_FINAL_STAGE / 'packages'

    topdir = seed_dir / native_seed.TOPDIR_NAME
    host_apk = _find_host_apk(output_dir, repo=repo, seed_dir=seed_dir)
    if host_apk is None:
        raise RuntimeError('Missing host apk for M2 assembly')
    pub_key = topdir / 'public-key.pem'
    if not pub_key.is_file():
        raise RuntimeError(f'Missing required host asset for M2 assembly: {pub_key}')

    compare_report = build_compare_report(compare_bootstrap)
    if not compare_report.get('passed'):
        raise RuntimeError('Refusing to assemble m2-toolchain-root without passing compare evidence')

    stage_bundle = Path(tempfile.mkdtemp(dir=output_dir, prefix='.m2-publish.staging.'))
    staged_compare = stage_bundle / M2_COMPARE_REPORT_NAME
    staged_repo = stage_bundle / M2_REPO_DIR_NAME
    staged_root = stage_bundle / M2_ROOT_NAME
    staged_manifest = stage_bundle / M2_MANIFEST_NAME
    try:
        staged_compare.write_text(json.dumps(compare_report, indent=2, sort_keys=True) + '\n')
        compare_report_sha = native_seed.sha256_file(staged_compare)

        # 1. Select all 32 formal APKs directly from stages/m2-final/packages and index.
        print('[M2-assemble 1/4] Indexing & verifying signed m2-toolchain-repo (32 APKs)...', flush=True)
        selected_apks = select_stage_apks(final_pkgs_dir, M2_REPO_APKS)
        copied_apks = assemble_and_index_repo(
            repo=repo,
            seed_dir=seed_dir,
            dest_repo_dir=staged_repo,
            apk_paths=selected_apks,
            log_path=logs_dir / '01-repo-index.log',
        )
        index_path = staged_repo / 'packages.adb'

        # 2. Offline-install exact 27 M2_ROOT_APKS into an empty merged-/usr staging root (zero M1).
        print('[M2-assemble 2/4] Offline-installing zero-M1 m2-toolchain-root (27 APKs)...', flush=True)
        for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
            (staged_root / rel).mkdir(parents=True, exist_ok=True)
        os.chmod(staged_root / 'tmp', 0o1777)
        os.symlink('usr/bin', staged_root / 'bin')
        os.symlink('usr/sbin', staged_root / 'sbin')
        os.symlink('usr/lib', staged_root / 'lib')
        os.symlink('usr/lib', staged_root / 'lib64')
        os.symlink('lib', staged_root / 'usr/lib64')

        shutil.copyfile(pub_key, staged_root / 'etc/apk/keys/public-key.pem')
        os.chmod(staged_root / 'etc/apk/keys/public-key.pem', 0o644)

        _run_logged(
            [
                str(host_apk.resolve()), 'verify',
                '--keys-dir', str((staged_root / 'etc/apk/keys').resolve()),
                str(index_path.resolve()),
                *[str(p.resolve()) for p in copied_apks],
            ],
            cwd=repo,
            log_path=logs_dir / '02-apk-verify.log',
            repo=repo,
        )

        _run_logged(
            [
                'unshare', '--user', '--map-root-user', '--net', '--',
                str(host_apk.resolve()),
                '--root', str(staged_root.resolve()),
                '--initdb',
                '--arch', 'x86_64',
                '--keys-dir', str((staged_root / 'etc/apk/keys').resolve()),
                '--no-network',
                '--no-cache',
                '--no-logfile',
                '--repositories-file', '/dev/null',
                '--repository', f'file://{index_path.resolve()}',
                'add', '--no-scripts',
                *M2_ROOT_APKS,
            ],
            cwd=repo,
            log_path=logs_dir / '03-apk-install.log',
            repo=repo,
        )

        # Clean /etc/apk so only arch, world, keys remain.
        etc_apk = staged_root / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink()

        apply_m2_alternatives(staged_root)

        print('[M2-assemble 3/4] Running host apk audit (--system & --full) and freezing staging root...', flush=True)
        for audit_mode, log_name in (
            ('--system', '04-apk-audit-system.log'),
            ('--full', '05-apk-audit-full.log'),
        ):
            rc, stdout, stderr = _run_logged_capture(
                [
                    'unshare', '--user', '--map-root-user', '--net', '--',
                    str(host_apk.resolve()),
                    '--root', str(staged_root.resolve()),
                    '--arch', 'x86_64',
                    '--no-network',
                    '--no-cache',
                    '--no-logfile',
                    'audit',
                    audit_mode,
                ],
                cwd=repo,
                log_path=logs_dir / log_name,
                repo=repo,
            )
            if rc != 0:
                detail = stderr.strip() or stdout.strip() or f'exit {rc}'
                raise RuntimeError(f'Staged apk audit {audit_mode} failed (exit {rc}): {detail}')
            audit_errs = (
                parse_apk_audit_system_output(stdout)
                if audit_mode == '--system'
                else parse_apk_audit_full_output(stdout)
            )
            if audit_errs:
                raise RuntimeError(
                    f'Staged apk audit {audit_mode} reported unexpected findings:\n  '
                    + '\n  '.join(audit_errs[:20])
                )

        native_seed.freeze_tree_readonly(staged_root)
        tree_sha256 = native_seed.compute_tree_sha256(staged_root)
        apks_map = {p.name: native_seed.sha256_file(p) for p in copied_apks}
        index_sha256 = native_seed.sha256_file(index_path)
        pub_sha256 = native_seed.sha256_file(pub_key)

        seed_manifest = json.loads((seed_dir / native_seed.MANIFEST_NAME).read_text())
        gen_hash = hashlib.sha256(
            f'{index_sha256}:{tree_sha256}:{compare_report_sha}'.encode('utf-8')
        ).hexdigest()[:16]

        def _compact_compare(rec: dict[str, object]) -> dict[str, object]:
            return {
                'label': rec.get('label'),
                'passed': rec.get('passed'),
                'status': rec.get('status'),
                'stage_current': rec.get('stage_current'),
                'stage_final': rec.get('stage_final'),
                'stage_last': rec.get('stage_last'),
                'compare_marker_exists': rec.get('compare_marker_exists'),
                'bad_compare_exists': rec.get('bad_compare_exists'),
                'stage2_lean_exists': rec.get('stage2_lean_exists'),
                'layout': rec.get('layout'),
                'compared_objects': rec.get('compared_objects'),
                'differing_objects': rec.get('differing_objects'),
                'missing_stage2': rec.get('missing_stage2'),
                'missing_stage3': rec.get('missing_stage3'),
                'compared_components': rec.get('compared_components'),
                'config_checks': rec.get('config_checks'),
                'log_checks': rec.get('log_checks'),
                'stage3_binary_provenance': rec.get('stage3_binary_provenance'),
            }

        manifest: dict[str, object] = {
            'schema_version': 1,
            'stage': 'm2',
            'generation_id': f'm2-{gen_hash}',
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'repo_commit': native_seed._git_head(repo),
            'packages_feed_commit': native_seed._git_head(repo / 'feeds/packages'),
            'kernel_uapi_version': next(name.removeprefix('linux-uapi-headers-').rsplit('-r', 1)[0]
                                        for name in apks_map if name.startswith('linux-uapi-headers-')),
            'seed_generation_id': seed_manifest.get('generation_id'),
            'seed_root_sha256': seed_manifest.get('root_tree_sha256'),
            'public_key_sha256': pub_sha256,
            'index_sha256': index_sha256,
            'apks': apks_map,
            'installed_packages': sorted(M2_ROOT_APKS),
            'repo_only_packages': sorted(M2_REPO_ONLY_APKS),
            'compare_evidence': {
                'passed': True,
                'status': 'pass',
                'report_rel': M2_COMPARE_REPORT_NAME,
                'report_sha256': compare_report_sha,
                'compared_objects': compare_bootstrap.get('compared_objects', 0),
                'differing_objects': 0,
                'missing_stage2': 0,
                'missing_stage3': 0,
                'bootstrap': _compact_compare(compare_bootstrap),
            },
            'root_tree_sha256': tree_sha256,
            'root_rel': M2_ROOT_NAME,
        }
        if build_inputs is not None:
            manifest['build_inputs'] = build_inputs
        if bootstrap_uapi_inputs is not None:
            uapi = bootstrap_uapi_inputs['packages']['package/devel/linux-uapi-headers']
            if uapi['version'] != manifest['kernel_uapi_version']:
                raise RuntimeError('Built M2 UAPI does not match the recorded effective version')
            manifest['bootstrap_uapi_inputs'] = bootstrap_uapi_inputs
        staged_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')

        print('[M2-assemble 4/4] Verifying staged bundle before atomic publish...', flush=True)
        errors = verify_m2_root(
            stage_bundle,
            check_apk_verify=True,
            check_apk_audit=True,
            repo=repo,
            seed_dir=seed_dir,
        )
        if errors:
            raise RuntimeError('Pre-publish M2 verification failed:\n  ' + '\n  '.join(errors))

        _publish_m2_bundle_atomic(stage_bundle, output_dir)
    finally:
        if stage_bundle.exists():
            _rm_tree_with_userns(stage_bundle)

    return manifest


def format_dry_run_plan(
    repo: Path,
    seed_dir: Path,
    output_dir: Path,
    phase: str,
    jobs: int,
    rebuild: bool = False,
) -> dict[str, object]:
    plan: dict[str, object] = {
        'phase': phase,
        'rebuild': rebuild,
        'repo': str(repo.resolve()),
        'seed_dir': str(seed_dir.resolve()),
        'output_dir': str(output_dir.resolve()),
        'jobs': jobs,
        'steps': [],
    }
    steps: list[dict[str, object]] = []
    if phase in ('m2.1', 'all'):
        spec_1 = m2_1_spec()
        steps.append({
            'stage': M2_FINAL_STAGE,
            'phase': 'm2.1',
            'overlay': 'seed-root-m1 + layers/m2-m1-crt-layer/upper (ro-overlay)',
            'builds': [
                {
                    'target': spec_1.target,
                    'packages': list(spec_1.select_packages),
                    'extra': spec_1.extra_make_vars,
                },
                {'compare_audit': 'm2.1'},
            ],
            'layer': 'layers/m2-stage3-gcc-layer',
        })
    if phase in ('m2.2', 'all'):
        uapi_spec, glibc_spec, parallel_libs, parallel_tools = m2_2_specs()
        steps.append({
            'stage': M2_FINAL_STAGE,
            'phase': 'm2.2',
            'overlay': 'seed-root-m1 + layers/m2-stage3-gcc-layer/upper (ro-overlay)',
            'builds': [
                {'target': uapi_spec.target, 'packages': list(uapi_spec.select_packages)},
                {'target': glibc_spec.target, 'packages': list(glibc_spec.select_packages)},
                {'refresh_layer': 'layers/m2-final-libc-layer'},
                {
                    'parallel': [
                        {'target': s.target, 'packages': list(s.select_packages), 'extra': s.extra_make_vars}
                        for s in parallel_libs
                    ]
                },
                {'refresh_layer': 'layers/m2-final-libs-layer'},
                {
                    'parallel': [
                        {'target': s.target, 'packages': list(s.select_packages)}
                        for s in parallel_tools
                    ]
                },
            ],
        })
    if phase in ('m2-assemble', 'all'):
        steps.append({
            'stage': 'm2-assemble',
            'repo': M2_REPO_DIR_NAME,
            'repo_apks': list(M2_REPO_APKS),
            'root': M2_ROOT_NAME,
            'root_apks': list(M2_ROOT_APKS),
            'repo_only_apks': list(M2_REPO_ONLY_APKS),
            'manifest': M2_MANIFEST_NAME,
        })
    plan['steps'] = steps
    return plan


def _clean_phase_artifacts(output_dir: Path, phase: str) -> None:
    targets: list[Path] = []
    if phase in ('m2.1', 'all'):
        targets.extend([
            output_dir / 'stages' / M2_FINAL_STAGE,
            output_dir / 'layers' / 'm2-m1-crt-layer',
            output_dir / 'layers' / 'm2-stage3-gcc-layer',
        ])
    if phase in ('m2.2', 'all'):
        targets.extend([
            output_dir / 'layers' / 'm2-final-libc-layer',
            output_dir / 'layers' / 'm2-final-libc-layer-repo',
            output_dir / 'layers' / 'm2-final-libs-layer',
            output_dir / 'layers' / 'm2-final-libs-layer-repo',
        ])
    if phase in ('m2-assemble', 'all'):
        targets.extend([
            output_dir / M2_REPO_DIR_NAME,
            output_dir / M2_ROOT_NAME,
            output_dir / M2_MANIFEST_NAME,
            output_dir / M2_COMPARE_REPORT_NAME,
        ])
    for target_path in targets:
        _rm_tree_with_userns(target_path)


def _load_or_audit_compare(output_dir: Path, stage: str, label: str, log_rel: str) -> dict[str, object]:
    stage_dir = output_dir / 'stages' / stage
    return audit_gcc_bootstrap_compare(
        stage_dir / 'build_dir' / f'gcc-{M2_GCC_VERSION}-build',
        label=label,
        gcc_install_dir=stage_dir / 'build_dir' / f'gcc-{M2_GCC_VERSION}' / 'ipkg-install',
        compile_log=output_dir / 'logs' / log_rel,
    )


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        native_run.reject_unaudited_overrides(raw_argv)
        rebuild = validate_rebuild_env()
    except ValueError as exc:
        print(f'native-m2 ERROR: {exc}', file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--seed-dir', type=Path, default=None)
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    parser.add_argument('--phase', choices=M2_PHASE_CHOICES, default='all')
    parser.add_argument('--verify', action='store_true', help='Pure read-only audit of existing m2-toolchain-root')
    parser.add_argument('--clean-stages', action='store_true')
    parser.add_argument('--nonblocking', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(raw_argv)

    repo = args.repo.resolve()
    seed_dir = (args.seed_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
    output_dir = (args.output_dir or (repo / DEFAULT_OUTPUT_REL)).resolve()

    if args.verify:
        errors = verify_m2_root(
            output_dir,
            check_apk_verify=True,
            check_apk_audit=True,
            repo=repo,
            seed_dir=seed_dir,
        )
        if errors:
            for err in errors:
                print(f'native-m2 verify ERROR: {err}', file=sys.stderr)
            return 1
        manifest = json.loads((output_dir / M2_MANIFEST_NAME).read_text())
        print(
            f'native-m2 verify OK: {output_dir / M2_ROOT_NAME} '
            f'(generation={manifest.get("generation_id")}, '
            f'root_tree_sha256={manifest.get("root_tree_sha256")})'
        )
        return 0

    if args.dry_run:
        plan = format_dry_run_plan(
            repo=repo,
            seed_dir=seed_dir,
            output_dir=output_dir,
            phase=args.phase,
            jobs=args.jobs,
            rebuild=rebuild,
        )
        print(json.dumps(plan, indent=2))
        return 0

    os.umask(0o022)

    try:
        with checkout_lock.acquire_checkout_lock(repo, nonblocking=args.nonblocking) as (held_fd, lock_id, _):
            os.set_inheritable(held_fd, True)
            prev_lock_fd = os.environ.get(checkout_lock.ENV_FD)
            prev_lock_id = os.environ.get(checkout_lock.ENV_ID)
            os.environ[checkout_lock.ENV_FD] = str(held_fd)
            os.environ[checkout_lock.ENV_ID] = lock_id
            try:
                seed_errors = native_seed.verify_seed_root(seed_dir, check_apk_verify=True)
                if seed_errors:
                    print('native-m2 ERROR: seed-root-m1 verification failed:', file=sys.stderr)
                    for err in seed_errors:
                        print(f'  {err}', file=sys.stderr)
                    return 1

                manifest_before = json.loads((seed_dir / native_seed.MANIFEST_NAME).read_text())
                seed_sha_before = manifest_before.get('root_tree_sha256')

                # Idempotent skip when --phase all and an audited m2-toolchain-root already exists.
                if (
                    args.phase == 'all'
                    and not rebuild
                    and not args.clean_stages
                    and (output_dir / M2_ROOT_NAME).is_dir()
                    and (output_dir / M2_MANIFEST_NAME).is_file()
                ):
                    m2_errors = verify_m2_root(
                        output_dir,
                        check_apk_verify=True,
                        check_apk_audit=True,
                        repo=repo,
                        seed_dir=seed_dir,
                    )
                    if not m2_errors:
                        existing_manifest = json.loads((output_dir / M2_MANIFEST_NAME).read_text())
                        if existing_manifest.get('seed_root_sha256') == seed_sha_before:
                            print(
                                f'native-m2: reusing verified {output_dir / M2_ROOT_NAME} '
                                f'(generation={existing_manifest.get("generation_id")}, '
                                f'root_tree_sha256={existing_manifest.get("root_tree_sha256")})',
                                flush=True,
                            )
                            return 0
                        print(
                            'native-m2: seed-root-m1 generation changed since last M2 build; rebuilding...',
                            file=sys.stderr,
                        )
                    else:
                        print(
                            'native-m2: existing m2-toolchain-root failed verification; rebuilding:\n  '
                            + '\n  '.join(m2_errors),
                            file=sys.stderr,
                        )

                if args.clean_stages or rebuild or args.phase == 'all':
                    _clean_phase_artifacts(output_dir, args.phase)

                compare_bootstrap: dict[str, object] | None = None

                if args.phase in ('m2.1', 'all'):
                    _, compare_bootstrap = run_m2_1(
                        repo=repo, seed_dir=seed_dir, output_dir=output_dir, jobs=args.jobs
                    )
                if args.phase in ('m2.2', 'all'):
                    run_m2_2(repo=repo, seed_dir=seed_dir, output_dir=output_dir, jobs=args.jobs)
                if args.phase in ('m2-assemble', 'all'):
                    if compare_bootstrap is None:
                        compare_bootstrap = _load_or_audit_compare(
                            output_dir, M2_FINAL_STAGE, 'm2.1', f'{M2_FINAL_STAGE}/01-gcc-bootstrap.log'
                        )
                    assemble_m2_toolchain_root(
                        repo=repo,
                        seed_dir=seed_dir,
                        output_dir=output_dir,
                        compare_bootstrap=compare_bootstrap,
                    )

                seed_errors_after = native_seed.verify_seed_root(seed_dir, check_apk_verify=True)
                if seed_errors_after:
                    print('native-m2 ERROR: seed-root-m1 post-run verification failed:', file=sys.stderr)
                    for err in seed_errors_after:
                        print(f'  {err}', file=sys.stderr)
                    return 1
                actual_seed_sha = native_seed.compute_tree_sha256(seed_dir / native_seed.SEED_ROOT_NAME)
                if actual_seed_sha != seed_sha_before:
                    print(
                        f'native-m2 ERROR: seed-root-m1 root_tree_sha256 changed: '
                        f'{seed_sha_before} -> {actual_seed_sha}',
                        file=sys.stderr,
                    )
                    return 1
                print(
                    f'native-m2 phase={args.phase} OK (seed-root-m1 unchanged: {actual_seed_sha})',
                    flush=True,
                )
                return 0
            finally:
                if prev_lock_fd is None:
                    os.environ.pop(checkout_lock.ENV_FD, None)
                else:
                    os.environ[checkout_lock.ENV_FD] = prev_lock_fd
                if prev_lock_id is None:
                    os.environ.pop(checkout_lock.ENV_ID, None)
                else:
                    os.environ[checkout_lock.ENV_ID] = prev_lock_id
    except BlockingIOError as exc:
        print(f'native-m2 ERROR: checkout lock busy: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:
        print(f'native-m2 ERROR: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
