"""Orchestrate M2 native toolchain bootstrap (M2.1 single 3-stage GCC -> M2.2 base tools -> frozen m2-toolchain-root)."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime
import fnmatch
import hashlib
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
import time


from native_build.bootstrap import gcc16, parameters, seed as native_seed
from native_build.inputs import digest
from native_build.filesystem import write_text_atomic
from native_build.m2 import gcc_config, recipes
from native_build.m2.decision import decide, explain
from native_build.m2.recipes import (
    BINUTILS_ALL_PACKAGES, GCC_ALL_PACKAGES, GCC_APK_NAMES, GCC_CORE_APKS, GCC_FRONTENDS, GCC_OPTIONAL_APKS,
    GLIBC_ALL_PACKAGES, GLIBC_CORE_PACKAGES, GLIBC_MULTILIB,
    M2_FINAL_STAGE, MAKE_ALL_PACKAGES, PKGCONF_ALL_PACKAGES, ZLIB_ALL_PACKAGES, ZSTD_ALL_PACKAGES,
    PackageBuildSpec, build_make_cmd, effective_build_inputs, m2_1_spec, m2_2_specs, overlay_packages,
)
from native_build.compat import checkout_lock
from native_build.runner.environment import reject_unaudited_overrides

SCRIPTS_DIR = Path(__file__).resolve().parents[2]


DEFAULT_OUTPUT_REL = 'build_dir/native-m2'
M2_ROOT_NAME = 'm2-toolchain-root'
M2_MANIFEST_NAME = 'm2-manifest.json'
M2_REPO_DIR_NAME = 'repo'
M2_COMPARE_REPORT_NAME = 'stage2-stage3-compare.json'



M2_MIN_COMPARE_OBJECTS = 500
M2_GCC_COMPARE_EXCLUSION_PATTERNS = ('gcc/cc*-checksum.o',)

M2_ROOT_APKS = (
    'linux-uapi-headers',
    *GLIBC_CORE_PACKAGES,
    *GCC_CORE_APKS,
    *BINUTILS_ALL_PACKAGES,
    'zlib',
    'libzstd',
    *MAKE_ALL_PACKAGES,
    *PKGCONF_ALL_PACKAGES,
)

M2_REPO_ONLY_APKS = ()
M2_REPO_APKS = M2_ROOT_APKS
M2_NON_GCC_REPO_APKS = tuple(p for p in M2_ROOT_APKS if p not in GCC_CORE_APKS)
M2_SCHEMA = 2

# Schema 1 also installed getent and kept extra APKs outside the root.
_LEGACY_ROOT = M2_ROOT_APKS + ('glibc-getent',)
_LEGACY_SUPPORT = (
    'ldd', 'libc-static', 'glibc-locale-utf8', 'glibc-extra-libs', 'zlib-dev', 'libzstd-dev',
)


def manifest_repo_apks(manifest):
    inputs = manifest.get('build_inputs', manifest.get('gcc_build_inputs', {}))
    schema = manifest.get('schema_version')
    if not _is_strict_int(schema) or not isinstance(inputs, dict) or not isinstance(inputs.get('bootstrap', {}), dict):
        raise ValueError('Invalid frozen M2 manifest format')
    scope = inputs.get('bootstrap', {}).get('frozen_packages')
    if schema == M2_SCHEMA:
        if inputs and scope != 'root':
            raise ValueError('Invalid frozen M2 package scope')
        if manifest.get('repo_only_packages') != [] or manifest.get('installed_packages') != sorted(M2_ROOT_APKS):
            raise ValueError('M2 installed_packages must be the exact root set and repo_only_packages must be empty')
        uapi, glibc, libs, tools = m2_2_specs()
        for spec in (m2_1_spec(), uapi, glibc, *libs, *tools):
            section = manifest.get('bootstrap_uapi_inputs', {}) if spec is uapi else inputs
            packages = section.get('packages', {}) if isinstance(section, dict) else None
            if not isinstance(packages, dict):
                raise ValueError('Invalid frozen M2 package inputs')
            if spec.target not in packages:
                continue
            item = packages[spec.target]
            if not isinstance(item, dict) or item.get('selection') != list(spec.select_packages):
                raise ValueError(f'Unexpected frozen M2 package selection for {spec.target}')
        manifest_gcc_config(manifest)
        return M2_ROOT_APKS
    if schema != 1 or scope is not None:
        raise ValueError('Unsupported frozen M2 manifest format')
    legacy = _LEGACY_ROOT + _LEGACY_SUPPORT
    config = manifest_gcc_config(manifest)
    if config is not None and config != gcc_config.BASELINE:
        return legacy + GCC_OPTIONAL_APKS + GLIBC_MULTILIB
    return legacy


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

M2_GCC_TARGET_TRIPLE = parameters.TARGET
M2_GCC_VERSION = gcc16.VERSION
M2_GCC_POST_COMPARE_HOST_COMPONENTS = frozenset({'fixincludes'})
M2_PHASE_CHOICES = (
    'm2.1',
    'm2.2',
    'm2-assemble',
    'all',
)


def manifest_gcc_version(manifest):
    drivers = [match[1] for name in manifest.get('apks', {})
               if (match := re.fullmatch(r'gcc-([0-9]+\.[0-9]+\.[0-9]+)-r[0-9]+\.apk', name))]
    if len(drivers) != 1:
        raise ValueError(f'Expected one M2 GCC driver APK, got {drivers}')
    version = drivers[0]
    seen = set()
    for name in manifest['apks']:
        package = native_seed.apk_package_name(name)
        if package not in GCC_APK_NAMES:
            continue
        if package in seen:
            raise ValueError(f'Duplicate GCC package: {package}')
        seen.add(package)
        if not re.fullmatch(rf'{re.escape(package)}-{re.escape(version)}-r[0-9]+\.apk', name):
            raise ValueError(f'GCC {version} conflicts with {name}')
    if 'build_inputs' in manifest and manifest['build_inputs']['packages'][m2_1_spec().target]['version'] != version:
        raise ValueError(f'GCC {version} conflicts with M2 build inputs')
    return version


def manifest_gcc_config(manifest: dict) -> dict[str, str] | None:
    """Use the frozen compiler selection for both verification and repository import."""
    if manifest_gcc_version(manifest) != gcc16.VERSION:
        return None
    return _manifest_gcc_config(manifest)


def _manifest_gcc_config(manifest: dict) -> dict[str, str]:
    # Partial assembly has no full M14 receipt. Keep its GCC-only inputs separate.
    inputs = manifest.get('build_inputs', manifest.get('gcc_build_inputs'))
    if 'build_inputs' not in manifest and 'gcc_build_inputs' not in manifest:
        return gcc_config.BASELINE
    if not isinstance(inputs, dict) or inputs.get('schema') != 2:
        raise ValueError('Invalid M2 GCC input format')
    if digest({k: inputs[k] for k in ('schema', 'packages', 'bootstrap')}) != inputs['sha256']:
        raise ValueError('Invalid M2 GCC input digest')
    recipe = inputs['packages'][m2_1_spec().target]
    if recipe['version'] != gcc16.VERSION:
        raise ValueError('GCC version conflicts with M2 configure selection')
    return gcc_config.validate(recipe.get('gcc_config', gcc_config.BASELINE))


def _extra_provenance(config):
    if config is None:
        return set()
    keys = gcc_config.frontend_binaries(config)
    if 'gnat1' in keys:
        keys.update(('gnatmake', 'libgnat-16.so', 'libgnarl-16.so'))
        if config['multilib'] == 'yes':
            keys.update(('32/libgnat-16.so', '32/libgnarl-16.so'))
    if 'd21' in keys:
        keys.update(('libgphobos.so.7', 'libgdruntime.so.7'))
    if config['multilib'] == 'yes':
        keys.update(('32/libgcc_s.so.1', '32/libstdc++.so.6'))
    return keys


def compiler_identity(inputs):
    recipe = inputs['packages'][m2_1_spec().target]
    version = recipe['version']
    suffix = ' ' + recipe['sources']['date'] if version == gcc16.VERSION else ''
    return f'(OpenWrt GCC {version} native-m2) {version}{suffix}'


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
    if log_path.is_file():
        previous = log_path.with_name(f'{log_path.stem}.previous-{log_path.stat().st_mtime_ns}{log_path.suffix}')
        log_path.replace(previous)
    with log_path.open('w') as log_file:
        log_file.write('$ ' + ' '.join(shlex.quote(tok) for tok in cmd) + '\n')
        log_file.flush()
        started = time.monotonic()
        res = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            pass_fds=pass_fds,
            check=False,
        )
        log_file.write(f'\nexit={res.returncode} elapsed={time.monotonic() - started:.3f}s\n')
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


def select_stage_apks(stage_packages_dir: Path, apk_pkg_names: tuple[str, ...], *, exact=False) -> list[Path]:
    """Select exactly one APK per requested APK package name from a stage packages directory."""
    if not stage_packages_dir.is_dir():
        raise RuntimeError(f'Missing stage packages directory: {stage_packages_dir}')
    by_pkg: dict[str, list[Path]] = {}
    for apk_path in sorted(stage_packages_dir.glob('*.apk')):
        pkg = native_seed.apk_package_name(apk_path.name)
        by_pkg.setdefault(pkg, []).append(apk_path)

    if len(set(apk_pkg_names)) != len(apk_pkg_names):
        raise RuntimeError(f'Duplicate APK selection: {apk_pkg_names}')
    if exact and (extra := sorted(by_pkg.keys() - set(apk_pkg_names))):
        raise RuntimeError(f'Unexpected APKs in {stage_packages_dir}: {extra}')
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


def _extract_apks_into_upper(
    repo: Path,
    seed_dir: Path,
    apk_paths: list[Path],
    upper: Path,
    log_path: Path,
    *,
    overwrite: bool = False,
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
                    'extract', '--no-chown', *(['--force-overwrite'] if overwrite else []),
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


def _configure_invocation(cfg_text: str) -> tuple[str, list[str]]:
    match = re.search(r'^\s*\$\s+(\S+)\s+(.*)$', cfg_text, re.MULTILINE)
    return (match.group(1), match.group(2).split()) if match else ('', [])


def audit_gcc_bootstrap_compare(
    gcc_build_dir: Path,
    *,
    label: str = 'gcc-bootstrap',
    gcc_install_dir: Path | None = None,
    compile_log: Path | None = None,
    min_objects: int = M2_MIN_COMPARE_OBJECTS,
    expected_config: dict[str, str] | None = None,
) -> dict[str, object]:
    """Independently verify GCC strict 3-stage bootstrap and stage2 == stage3 objects."""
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

    version = build_dir.name.removeprefix('gcc-').removesuffix('-build')
    selected = gcc_config.BASELINE
    if version == gcc16.VERSION and expected_config is not None:
        selected = gcc_config.validate(expected_config)
    # 1. Check config.log for out-of-tree configure, exact autoconf triple assignments,
    #    --enable-bootstrap (without --disable-bootstrap), and BUILD_CONFIG=''.
    config_log = build_dir / 'config.log'
    config_checks: dict[str, bool] = {}
    if not config_log.is_file():
        errors.append(f'Missing GCC config.log: {config_log}')
    else:
        cfg_text = config_log.read_text(errors='replace')
        triple = M2_GCC_TARGET_TRIPLE
        inv_prog, inv_tokens = _configure_invocation(cfg_text)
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
        if version == gcc16.VERSION:
            try:
                actual = gcc_config.selection(inv_tokens)
            except ValueError as exc:
                errors.append(str(exc))
                config_checks['plain_bootstrap'] = False
            else:
                config_checks['plain_bootstrap'] = actual == selected
                if actual != selected:
                    errors.append(f'GCC configure mismatch: expected {selected}, got {actual}')
                if actual != gcc_config.BASELINE:
                    result['gcc_config'] = actual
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
    stage3_only = {}
    frontends = gcc_config.frontend_binaries(selected)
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
            if version == gcc16.VERSION:
                # Treat each m32 library separately. The entire 32/ tree must never be skipped.
                for stage, dirs in (('stage2', s2_subdirs), ('stage3', s3_subdirs)):
                    if 'x32' in dirs or ('32' in dirs and selected['multilib'] != 'yes'):
                        errors.append(f'Unexpected GCC ABI directory in {stage}')
                    if selected['multilib'] == 'yes':
                        multilib = dirs.pop('32', None)
                        if multilib is None or multilib.is_symlink():
                            errors.append(f'Missing GCC m32 target directory in {stage}')
                            continue
                        dirs.update((f'32/{p.name}', p) for p in multilib.iterdir() if p.is_dir())
                        for lib in ('32/libgcc', '32/libstdc++-v3'):
                            if lib not in dirs:
                                errors.append(f'Missing {stage} target library {lib}')
            for s2_only in sorted(set(s2_subdirs.keys()) - set(s3_subdirs.keys())):
                errors.append(f'Target subdir {comp}/{s2_only} present in stage2 but missing in stage3')
            for sub_name, sub in sorted(s3_subdirs.items()):
                s2_sub = s2_subdirs.get(sub_name)
                if s2_sub is None:
                    skipped_target_subdirs.append(sub_name)
                    continue
                # Only full Phobos adds modules to the shared druntime build.
                # Derive their names from the locked automake source list.
                phobos = set()
                if 'd21' in frontends and sub_name in ('libphobos', '32/libphobos'):
                    source = build_dir.with_name(build_dir.name.removesuffix('-build'))
                    makefile = source / 'libphobos/src/Makefile.in'
                    cfg2, cfg3 = s2_sub / 'config.log', sub / 'config.log'
                    if makefile.is_file() and cfg2.is_file() and cfg3.is_file():
                        # Both config.logs mention this probe, even in a full Phobos build.
                        prog2, args2 = _configure_invocation(cfg2.read_text(errors='replace'))
                        prog3, args3 = _configure_invocation(cfg3.read_text(errors='replace'))
                        option = '--with-libphobos-druntime-only'
                        if (prog2.endswith('/libphobos/configure') and prog3.endswith('/libphobos/configure')
                                and option in args2 and all(arg.split('=')[0] != option for arg in args3)):
                            phobos = set(re.findall(r'(?:etc|std)/[\w/]+\.lo\b', makefile.read_text()))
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
                        module = obj3.relative_to(sub).with_suffix('.lo').as_posix().replace('/.libs/', '/')
                        if module.startswith('src/') and module[4:] in phobos:
                            stage3_only[rel_id] = native_seed.sha256_file(obj3)
                            continue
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
                # libada and gnattools populate these only during all-target/all-host.
                if (comp == 'gcc' and 'gnat1' in frontends
                        and (rel_posix.startswith(('ada/rts/', 'ada/tools/'))
                             or (selected['multilib'] == 'yes' and rel_posix.startswith('ada/rts_32/')))
                        and compare_exists and obj3.stat().st_mtime_ns >= (build_dir / 'compare').stat().st_mtime_ns):
                    stage3_only[rel_id] = native_seed.sha256_file(obj3)
                    continue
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

    if version == gcc16.VERSION:
        required = {'gcc', 'gmp', 'mpfr', 'mpc', 'libbacktrace', 'libcody', 'libcpp',
                    'libdecnumber', 'libiberty', 'lto-plugin', M2_GCC_TARGET_TRIPLE}
        if missing := required.difference(compared_components):
            errors.append(f'Missing GCC bootstrap components: {sorted(missing)}')
        allowed = gcc_config.post_compare_libraries(selected)
        if unexpected := set(skipped_target_subdirs) - allowed:
            errors.append(f'Unexpected post-compare target libraries: {sorted(unexpected)}')
    if stage3_only:
        result['stage3_only_objects'] = {'count': len(stage3_only), 'sha256': digest(stage3_only)}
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
            private = libexec_root / gcc16.install_version(version)
            available = list(libexec_root.glob('*/cc1'))
            if available != [private / 'cc1'] or private.is_symlink() or (private / 'cc1').is_symlink():
                errors.append(f'Expected one GCC {version} frontend in {private}, got {available}')
            libexec = private.relative_to(gcc_install_dir)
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
            if 'gnat1' in frontends:
                binary_pairs.append(('gnatmake', s3_gcc_dir / 'gnatmake', gcc_install_dir / 'usr/bin/gnatmake'))
                for abi in ('', '32/') if selected['multilib'] == 'yes' else ('',):
                    rts = s3_gcc_dir / ('ada/rts_32' if abi else 'ada/rts')
                    for name in ('libgnat-16.so', 'libgnarl-16.so'):
                        binary_pairs.append((abi + name, rts / name, private / abi / 'adalib' / name))
            if 'd21' in frontends:
                for name, subdir in (('libgphobos.so.7', 'src'), ('libgdruntime.so.7', 'libdruntime')):
                    pair = _resolve_stage3_target_lib(build_dir, gcc_install_dir / 'usr/lib', name,
                                                      f'libphobos/{subdir}/.libs')
                    binary_pairs.append((name, *pair))
            for binary in sorted(frontends):
                binary_pairs.append((binary, s3_gcc_dir / binary, private / binary))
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
                if selected['multilib'] == 'yes' and soname in ('libgcc_s.so.1', 'libstdc++.so.6'):
                    # libgcc also appends MULTIDIR to the shared object output directory.
                    subdir32 = '32/libgcc/32' if soname == 'libgcc_s.so.1' else f'32/{build_subdir_rel}'
                    src32, dst32 = _resolve_stage3_target_lib(
                        build_dir, gcc_install_dir / 'usr/lib32', soname, subdir32
                    )
                    binary_pairs.append((f'32/{soname}', src32, dst32))

            for name, src_bin, dst_bin in binary_pairs:
                if name in frontends and (src_bin.is_symlink() or dst_bin.is_symlink()):
                    errors.append(f'Unexpected GCC frontend symlink: {name}')
                    provenance[name] = {'matched': False, 'error': 'frontend symlink'}
                    continue
                if not src_bin.is_file():
                    errors.append(f'Missing stage3 GCC artifact {name}: {src_bin}')
                    provenance[name] = {'matched': False, 'error': 'missing stage3 artifact'}
                    continue
                if not dst_bin.is_file():
                    errors.append(f'Missing installed GCC artifact {name}: {dst_bin}')
                    provenance[name] = {'matched': False, 'error': 'missing installed artifact'}
                    continue
                if name.startswith(('32/', 'libgnat-', 'libgnarl-')):
                    with src_bin.open('rb') as stream:
                        if not gcc_config.matches_x86_elf(stream.read(20), m32=name.startswith('32/')):
                            errors.append(f'Unexpected ELF architecture for {name}')
                            provenance[name] = {'matched': False, 'error': 'wrong ABI'}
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
    expected_config: dict[str, str] | None = None,
) -> tuple[Path, dict[str, object]]:
    """Execute M2.1 (single strict 3-stage GCC bootstrap on seed-root-m1 + CRT overlay)."""
    logs_dir = output_dir / 'logs' / M2_FINAL_STAGE
    seed_root = seed_dir / native_seed.SEED_ROOT_NAME
    final_stage = output_dir / 'stages' / M2_FINAL_STAGE
    (final_stage / 'tmp').mkdir(parents=True, exist_ok=True)

    gcc_spec = m2_1_spec()
    if expected_config and expected_config.get('multilib') == 'yes':
        gcc_spec.select_packages += overlay_packages(True)['glibc32']
    gcc_log = logs_dir / '01-gcc-bootstrap.log'
    config = config or repo / '.config'
    from native_build.bootstrap import gcc as host_gcc
    if gcc_version == gcc16.VERSION and expected_config != gcc_config.BASELINE:
        from native_build.bootstrap import gcc16_tools
        driver = seed_dir / 'stage1-driver'
        proof = json.loads((driver / 'bootstrap-rpms.json').read_text())
        if proof['rpms'] != gcc16_tools.sources(repo):
            raise RuntimeError('Stage 1 RPMs differ from the locked GCC inputs')
        gcc16_tools.verify(driver, seed_root)
    crt_upper = host_gcc.resume_stage1_handoff(output_dir, gcc_version)
    if crt_upper is None:
        stage1_command = build_make_cmd(repo, seed_dir, output_dir, M2_FINAL_STAGE,
                                        gcc_spec, jobs, config=config)
        stage1_command[-2] = 'native-gcc-stage1'
        _run_logged(stage1_command, cwd=repo, log_path=logs_dir / '00-gcc-stage1.log',
                    repo=repo, env=_make_env())
        crt_upper = host_gcc.stage1_handoff(
            repo, config, seed_dir, output_dir, gcc_version, jobs)

    if gcc_version == gcc16.VERSION:
        config_log = final_stage / 'build_dir' / f'gcc-{gcc_version}-build' / 'config.log'
        _, tokens = _configure_invocation(config_log.read_text(errors='replace'))
        receipt = json.loads((crt_upper.parent / 'inputs.json').read_text())
        selected = gcc_config.BASELINE if expected_config is None else expected_config
        gcc_config.verify_stage1(selected, receipt['stage1_files'], tokens)

    print(f'[M2.1 1/3] Building GCC {gcc_version} strict 3-stage bootstrap (m2-final)...', flush=True)
    command = build_make_cmd(
        repo=repo,
        seed_dir=seed_dir,
        output_dir=output_dir,
        stage=M2_FINAL_STAGE,
        spec=gcc_spec,
        jobs=jobs,
        overlay_upper=crt_upper,
        elf_abi_bootstrap_root=seed_root,
        config=config,
    )
    _run_logged(command, cwd=repo, log_path=gcc_log, repo=repo, env=_make_env())

    print('[M2.1 2/3] Auditing M2.1 stage2 == stage3 compare...', flush=True)
    compare_res = audit_gcc_bootstrap_compare(
        final_stage / 'build_dir' / f'gcc-{gcc_version}-build',
        label='m2.1',
        gcc_install_dir=final_stage / 'build_dir' / f'gcc-{gcc_version}' / 'ipkg-install',
        compile_log=gcc_log,
        expected_config=expected_config,
    )
    (logs_dir / '02-stage2-stage3-compare.json').write_text(
        json.dumps(compare_res, indent=2, sort_keys=True) + '\n'
    )
    if not compare_res.get('passed'):
        raise RuntimeError(
            'M2.1 GCC stage2==stage3 compare audit failed: '
            + '; '.join(str(e) for e in compare_res.get('errors', []))
        )
    # Run the packaged Stage 3 compiler with the Stage 1 startfiles until glibc is rebuilt.
    print('[M2.1 3/3] Staging Stage 3 GCC overlay for M2.2 base toolchain build...', flush=True)
    gcc_apks = select_stage_apks(final_stage / 'packages', overlay_packages()['stage3'])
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
    shutil.copytree(crt_upper, stage3_upper, dirs_exist_ok=True, symlinks=True)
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
    config = config or repo / '.config'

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

    inputs = effective_build_inputs(repo, config, (m2_1_spec(),))
    glibc32 = inputs['bootstrap']['overlay_packages'].get('glibc32')
    if glibc32:
        # Only the secondary libc build sees this signed Stage 3 subset.
        layer = output_dir / 'layers/m2-glibc32'
        if layer.exists():
            _rm_tree_with_userns(layer)
        _extract_apks_into_upper(
            repo=repo, seed_dir=seed_dir,
            apk_paths=select_stage_apks(final_pkgs_dir, glibc32),
            upper=layer / 'upper',
            log_path=logs_dir / '04c-glibc32-extract.log',
        )
    # Step 2: Build formal glibc under Stage 3 GCC.
    print('[M2.2 2/5] Building package/libs/glibc (m2-final)...', flush=True)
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
    base_pkgs = overlay_packages()['libc']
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
    def install_layer(name, indexed, packages, label):
        path = output_dir / 'layers' / name
        log = logs_dir / label
        upper = path / 'upper'
        if upper.exists():
            _rm_tree_with_userns(path)
        _extract_apks_into_upper(repo, seed_dir, select_stage_apks(indexed, packages),
                                 upper, log)
        return upper

    libc_upper = install_layer('m2-final-libc-layer', libc_layer_repo, base_pkgs,
                               '05c-libc-layer-install.log')

    # Step 4: Build zlib*, libzstd* (-flto=auto), and pkgconf in parallel under Stage 3 GCC.
    # Binutils consumes headers via the layer, never from the frozen root.
    for spec in parallel_libs:
        if spec.select_packages in (('zlib',), ('libzstd',)):
            spec.select_packages += (spec.select_packages[0] + '-dev',)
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
    libs_layer_names = overlay_packages()['libs']
    libs_layer_apks = select_stage_apks(final_pkgs_dir, libs_layer_names)
    libs_layer_repo = output_dir / 'layers' / 'm2-final-libs-layer-repo'
    assemble_and_index_repo(
        repo=repo,
        seed_dir=seed_dir,
        dest_repo_dir=libs_layer_repo,
        apk_paths=libs_layer_apks,
        log_path=logs_dir / '06b-libs-layer-repo-index.log',
    )
    libs_upper = install_layer('m2-final-libs-layer', libs_layer_repo, libs_layer_names,
                               '06c-libs-layer-install.log')

    # Step 5: Build binutils 2.46.0 and make 4.4.1 in parallel under Stage 3 GCC.
    tool_jobs = max(1, jobs // len(parallel_tools))
    print('[M2.2 5/5] Building binutils and make in parallel (m2-final)...', flush=True)
    with ThreadPoolExecutor(max_workers=len(parallel_tools)) as pool:
        futures = [pool.submit(_build_parallel, spec, libs_upper, tool_jobs, '07') for spec in parallel_tools]
        for fut in futures:
            fut.result()

    # These are intermediate inputs, not members of the final package set.
    transient = ('zlib-dev', 'libzstd-dev', *(glibc32 or ()))
    intermediate = output_dir / 'layers' / 'build-inputs'
    intermediate.mkdir(parents=True, exist_ok=True)
    for apk in select_stage_apks(final_pkgs_dir, transient):
        apk.replace(intermediate / apk.name)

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


def _validate_compare_subrecord(name: str, sub: object, errors: list[str], expected_config=None) -> None:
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

    if expected_config is not None and sub.get('gcc_config', gcc_config.BASELINE) != expected_config:
        errors.append(f'M2 compare_evidence.{name}.gcc_config conflicts with build inputs')
    if expected_config is not None and expected_config != gcc_config.BASELINE:
        skipped = sub.get('skipped_post_compare_target_subdirs')
        allowed = gcc_config.post_compare_libraries(expected_config)
        if not isinstance(skipped, list) or any(not isinstance(x, str) or x not in allowed for x in skipped):
            errors.append(f'M2 compare_evidence.{name} invalid post-compare target libraries')
    cfg_checks = sub.get('config_checks')
    if not isinstance(cfg_checks, dict):
        errors.append(f'M2 compare_evidence.{name}.config_checks missing')
    else:
        required = M2_REQUIRED_CONFIG_CHECKS + (('plain_bootstrap',) if expected_config is not None else ())
        for key in required:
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
        for key in (*M2_REQUIRED_PROVENANCE_KEYS, *sorted(_extra_provenance(expected_config))):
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
    host_apk: Path | None = None,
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

    if not isinstance(manifest, dict):
        return ['Invalid M2 manifest object']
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

    expected_config = None
    expected_repo = M2_ROOT_APKS
    manifest_apks = manifest.get('apks') or {}
    expected_repo_versions: dict[str, str] = {}
    if not isinstance(manifest_apks, dict) or not manifest_apks:
        errors.append('M2 manifest has empty apks map')
    else:
        try:
            expected_repo = manifest_repo_apks(manifest)
            expected_config = manifest_gcc_config(manifest)
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f'Invalid M2 GCC versions or inputs: {exc}')
        actual_apks = sorted(p.name for p in repo_dir.glob('*.apk')) if repo_dir.is_dir() else []
        if actual_apks != sorted(manifest_apks.keys()):
            errors.append('M2 repo APK set does not match manifest')
        seen_repo_pkgs: set[str] = set()
        for apk_name, expected_hash in sorted(manifest_apks.items()):
            pkg = native_seed.apk_package_name(apk_name)
            if native_seed.is_forbidden_pkg(pkg):
                errors.append(f'Forbidden package in M2 repo: {apk_name}')
            if pkg not in expected_repo:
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
        missing_repo_pkgs = sorted(set(expected_repo) - seen_repo_pkgs)
        if missing_repo_pkgs:
            errors.append(f'M2 repo missing expected packages: {missing_repo_pkgs}')

    expected_root_set = set(_LEGACY_ROOT if manifest.get('schema_version') == 1 else M2_ROOT_APKS)
    if manifest.get('repo_only_packages') != sorted(set(expected_repo) - expected_root_set):
        errors.append('M2 manifest repo_only_packages does not match expected M2_REPO_ONLY_APKS')

    # 5. Verify the exact installed set for this schema.
    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed in m2-toolchain-root')
    else:
        installed = parse_apk_installed_db(installed_db)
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
        if manifest_installed != sorted(expected_root_set):
            errors.append('M2 manifest installed_packages does not match expected M2_ROOT_APKS')

    # 6. Verify strict 3-stage compare evidence.
    compare_ev = manifest.get('compare_evidence')
    if not isinstance(compare_ev, dict):
        errors.append('M2 manifest missing compare_evidence object')
    else:
        if not (compare_ev.get('passed') is True and compare_ev.get('status') == 'pass'):
            errors.append('M2 manifest compare_evidence did not pass')
        _validate_compare_subrecord('bootstrap', compare_ev.get('bootstrap'), errors, expected_config)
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
                            'report.bootstrap', archived_report.get('bootstrap'), errors, expected_config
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
        host_apk = host_apk or _find_host_apk(m2_dir, repo=repo, seed_dir=seed_dir)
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
    before_publish=None,
    gcc_build_inputs: dict | None = None,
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

    install_names = M2_ROOT_APKS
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

        # Each final APK has exactly one producer in this stage.
        expected_apks = M2_ROOT_APKS
        print(f'[M2-assemble 1/4] Indexing & verifying signed m2-toolchain-repo ({len(expected_apks)} APKs)...', flush=True)
        selected_apks = select_stage_apks(final_pkgs_dir, expected_apks, exact=True)
        copied_apks = assemble_and_index_repo(
            repo=repo,
            seed_dir=seed_dir,
            dest_repo_dir=staged_repo,
            apk_paths=selected_apks,
            log_path=logs_dir / '01-repo-index.log',
        )
        index_path = staged_repo / 'packages.adb'

        # 2. Offline-install the M2 root packages into an empty merged-/usr staging root (zero M1).
        print(f'[M2-assemble 2/4] Installing {len(install_names)} signed APKs in the empty M2 root...', flush=True)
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
                *install_names,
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

        seed_manifest = json.loads((seed_dir / native_seed.HOST_GCC_M2_MANIFEST).read_text())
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
                **{key: rec[key] for key in ('gcc_config', 'skipped_post_compare_target_subdirs', 'stage3_only_objects') if key in rec},
                'log_checks': rec.get('log_checks'),
                'stage3_binary_provenance': rec.get('stage3_binary_provenance'),
            }

        manifest: dict[str, object] = {
            'schema_version': M2_SCHEMA,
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
            'installed_packages': sorted(install_names),
            'repo_only_packages': sorted(set(expected_apks) - set(install_names)),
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
        elif gcc_build_inputs is not None:
            manifest['gcc_build_inputs'] = gcc_build_inputs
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

        if before_publish:
            before_publish()
        if build_inputs is not None:
            stage = output_dir / 'stages' / M2_FINAL_STAGE
            receipt = recipes.install_receipt(stage, build_inputs, manifest['generation_id'])
            write_text_atomic(stage / 'install-trees.json', json.dumps(receipt, sort_keys=True) + '\n')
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
            output_dir / 'layers' / 'm2-stage1-crt',
            output_dir / 'layers' / 'm2-stage3-gcc-layer',
        ])
    if phase in ('m2.2', 'all'):
        targets.extend([
            output_dir / 'layers' / 'm2-glibc32',
            output_dir / 'layers' / 'm2-final-libc-layer',
            output_dir / 'layers' / 'm2-final-libc-layer-repo',
            output_dir / 'layers' / 'm2-final-libs-layer',
            output_dir / 'layers' / 'm2-final-libs-layer-repo',
        ])
    for target_path in targets:
        _rm_tree_with_userns(target_path)


def _load_or_audit_compare(output_dir: Path, stage: str, label: str, log_rel: str, *,
                           gcc_build_inputs=None) -> dict[str, object]:
    stage_dir = output_dir / 'stages' / stage
    builds = list((stage_dir / 'build_dir').glob('gcc-*-build'))
    if len(builds) != 1 or not re.fullmatch(r'gcc-\d+\.\d+\.\d+-build', builds[0].name):
        raise ValueError(f'Expected one versioned GCC build directory, got {builds}')
    version = builds[0].name.removeprefix('gcc-').removesuffix('-build')
    manifest = output_dir / M2_MANIFEST_NAME
    expected_config = None
    if gcc_build_inputs is not None:
        recipe = gcc_build_inputs['packages'][m2_1_spec().target]
        if recipe['version'] != version:
            raise ValueError(f'GCC {version} build conflicts with selected recipe')
        expected_config = recipe.get('gcc_config')
    elif manifest.is_file():
        saved = json.loads(manifest.read_text())
        if manifest_gcc_version(saved) != version:
            raise ValueError(f'GCC {version} build conflicts with M2 manifest')
        if version == gcc16.VERSION:
            expected_config = _manifest_gcc_config(saved)
    return audit_gcc_bootstrap_compare(
        stage_dir / 'build_dir' / f'gcc-{version}-build',
        label=label,
        gcc_install_dir=stage_dir / 'build_dir' / f'gcc-{version}' / 'ipkg-install',
        compile_log=output_dir / 'logs' / log_rel,
        expected_config=expected_config,
    )


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        reject_unaudited_overrides(raw_argv)
        rebuild = validate_rebuild_env()
    except ValueError as exc:
        print(f'native-m2 ERROR: {exc}', file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--config', type=Path)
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
    config = (args.config or repo / '.config').resolve()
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
                seed_errors = native_seed.verify_host_gcc_seed(seed_dir, config)
                if seed_errors:
                    print('native-m2 ERROR: seed-root-m1 verification failed:', file=sys.stderr)
                    for err in seed_errors:
                        print(f'  {err}', file=sys.stderr)
                    return 1

                manifest_before = json.loads((seed_dir / native_seed.HOST_GCC_M2_MANIFEST).read_text())
                seed_sha_before = manifest_before.get('root_tree_sha256')

                inputs = bootstrap_uapi = None
                if args.phase == 'all':
                    inputs = effective_build_inputs(repo, config)
                    if not (rebuild or args.clean_stages):
                        def verify_existing():
                            errors = verify_m2_root(output_dir, check_apk_verify=True, check_apk_audit=True,
                                                    repo=repo, seed_dir=seed_dir)
                            saved = json.loads((output_dir / M2_MANIFEST_NAME).read_text())
                            if saved.get('seed_root_sha256') != seed_sha_before:
                                errors.append('seed-root-m1 generation changed')
                            return errors

                        decision = decide(output_dir / M2_MANIFEST_NAME, inputs, verify_existing)
                        explain(decision)
                        if decision['decision'] == 'reuse':
                            return 0
                    bootstrap_uapi = effective_build_inputs(repo, config, (m2_2_specs()[0],))

                if args.clean_stages or rebuild or args.phase == 'all':
                    _clean_phase_artifacts(output_dir, args.phase)

                compare_bootstrap: dict[str, object] | None = None

                if args.phase in ('m2.1', 'all'):
                    gcc_inputs = inputs or effective_build_inputs(repo, config, (m2_1_spec(),))
                    _, compare_bootstrap = run_m2_1(
                        repo=repo, seed_dir=seed_dir, output_dir=output_dir, jobs=args.jobs, config=config,
                        gcc_version=gcc_inputs['packages'][m2_1_spec().target]['version'],
                        expected_config=gcc_inputs['packages'][m2_1_spec().target].get('gcc_config'),
                    )
                if args.phase in ('m2.2', 'all'):
                    run_m2_2(repo=repo, seed_dir=seed_dir, output_dir=output_dir, jobs=args.jobs, config=config)
                if args.phase in ('m2-assemble', 'all'):
                    if compare_bootstrap is None:
                        gcc_inputs = effective_build_inputs(repo, config, (m2_1_spec(),))
                        compare_bootstrap = _load_or_audit_compare(
                            output_dir, M2_FINAL_STAGE, 'm2.1', f'{M2_FINAL_STAGE}/01-gcc-bootstrap.log',
                            gcc_build_inputs=gcc_inputs,
                        )
                    def recheck():
                        if inputs is not None and (
                            effective_build_inputs(repo, config) != inputs or
                            effective_build_inputs(repo, config, (m2_2_specs()[0],)) != bootstrap_uapi
                        ):
                            raise RuntimeError('M2 inputs changed during build')
                        if (native_seed.verify_host_gcc_seed(seed_dir, config) or
                                native_seed.compute_tree_sha256(seed_dir / native_seed.SEED_ROOT_NAME) != seed_sha_before):
                            raise RuntimeError('M1 changed during build')

                    assemble_m2_toolchain_root(
                        repo=repo,
                        seed_dir=seed_dir,
                        output_dir=output_dir,
                        compare_bootstrap=compare_bootstrap,
                        build_inputs=inputs, bootstrap_uapi_inputs=bootstrap_uapi,
                        gcc_build_inputs=gcc_inputs if inputs is None else None,
                        before_publish=recheck,
                    )

                seed_errors_after = native_seed.verify_host_gcc_seed(seed_dir, config)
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
