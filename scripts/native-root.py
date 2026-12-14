#!/usr/bin/env python3
"""Bootstrap root assembly, M2 baseline seeding, and Make-to-APK helpers (M3+)."""

from __future__ import annotations

import argparse
import base64
from contextlib import nullcontext
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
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


native_seed = _load_module('native_seed', 'native-seed.py')
checkout_lock = _load_module('checkout_lock', 'checkout-lock.py')

DEFAULT_M3_REL = 'build_dir/native-m3'
DEFAULT_NATIVE_ROOT_REL = 'build_dir/native-root'
DEFAULT_NATIVE_ROOT_MANIFEST_REL = 'build_dir/native-root.manifest.json'
DEFAULT_UNIFIED_REPO_REL = 'bin/systemd/packages/x86_64'
DEFAULT_NATIVE_WORK_REL = 'build_dir/native'
PRODUCERS_LEDGER_NAME = '.repo-producers.json'
VALID_TRACKS = frozenset({'m2', 'kernel', 'userspace'})
BOOTSTRAP_ROOT_NAME = 'm3-wave1-bootstrap-root'
BOOTSTRAP_MANIFEST_NAME = 'm3-wave1-bootstrap-manifest.json'
WAVE1_ROOT_NAME = 'm3-wave1-root'
WAVE1_MANIFEST_NAME = 'm3-wave1-manifest.json'
WAVE1_REPO_NAME = 'm3-wave1-repo'
M3_ROOT_NAME = 'seed-root-m3'
M3_MANIFEST_NAME = 'm3-manifest.json'
M3_REPO_NAME = 'repo'

# Zero-M1 Wave 2 runtime & build-tool packages installed into seed-root-m3
# alongside M2 (28) and Wave 1 (65). All *-dev packages remain strictly repo-only.
WAVE2_ROOT_PACKAGES = (
    # Wave 2a
    'libcrypt-compat',
    'perl',
    'libopenssl3',
    'libopenssl-conf',
    'openssl-util',
    'bison',
    'gperf',
    'nasm',
    # Wave 2b
    'autoconf',
    'autoconf-archive',
    'missing-macros',
    'automake',
    'libtool',
    'flex',
    'libpython3-3.14',
    'python3',
    'ninja',
    'cmake',
    # Wave 2c
    'libxml2-16',
    'gettext-tools',
    # Wave 2d
    'python3-flit-core',
    'python3-installer',
    'python3-packaging',
    'python3-pyproject-hooks',
    'python3-build',
    'python3-wheel',
    'python3-setuptools',
    'meson',
    'python3-markupsafe',
    'python3-jinja2',
)

M3_PACKAGE_MIGRATIONS = {
    'coreutils-*': {'action': 'merged', 'replacement': ['coreutils']},
    'perlbase-*': {'action': 'merged', 'replacement': ['perl']},
    'python3-base': {'action': 'merged', 'replacement': ['libpython3-3.14', 'python3']},
    'python3-light': {'action': 'merged', 'replacement': ['libpython3-3.14', 'python3']},
    'python3-*-src': {'action': 'removed', 'replacement': ['python3']},
    'findutils-find': {'action': 'merged', 'replacement': ['findutils']},
    'findutils-xargs': {'action': 'merged', 'replacement': ['findutils']},
    'xz-utils': {'action': 'split', 'replacement': ['liblzma', 'liblzma-dev', 'xz']},
    'bzip2': {'action': 'split', 'replacement': ['libbz2-1.0', 'libbz2-dev', 'bzip2']},
    'libtool-bin': {'action': 'replaced', 'replacement': ['libtool', 'libltdl7', 'libltdl-dev']},
    'cmake-bin': {'action': 'replaced', 'replacement': ['cmake']},
    'libintl-full': {'action': 'removed', 'replacement': ['libc', 'gettext-tools']},
    'libiconv-full': {'action': 'removed', 'replacement': ['libc']},
    'libxcrypt': {'action': 'replaced', 'replacement': ['libcrypt-compat', 'libcrypt-compat-dev']},
}

# Zero-M1 Wave 1 runtime & GNU/Shell packages installed into m3-wave1-root
# alongside the 28 M2 base packages. All *-dev packages remain strictly repo-only.
WAVE1_ROOT_PACKAGES = (
    # Wave 1a runtime libraries & core CLI
    'libpcre2',
    'terminfo',
    'libncurses6',
    'libreadline8',
    'libattr',
    'libacl',
    'libcap',
    'libgmp10',
    'libmpfr6',
    'libmpc3',
    'libffi',
    'libexpat',
    'libbz2-1.0',
    'bzip2',
    'liblzma',
    'xz',
    'liblz4-1',
    'lz4',
    'libmd0',
    'libbsd0',
    'libunistring',
    'libsqlite3-0',
    'sqlite3-cli',
    'libgdbm',
    'libelf1',
    'libdw1',
    'libasm1',
    'elfutils',
    'libuuid1',
    'libblkid1',
    'libmount1',
    'libsmartcols1',
    'libfdisk1',
    'getopt',
    'flock',
    'hexdump',
    'mount-utils',
    'blkid',
    'lsblk',
    'fdisk',
    'setsid',
    'taskset',
    'logger',
    'column',
    'rev',
    'uuidgen',
    # Wave 1b GNU tools & Shell
    'm4',
    'sed',
    'grep',
    'diffutils',
    'patch',
    'findutils',
    'coreutils',
    'bash',
    'gawk',
    'bc',
    'less',
    'tar',
    'gzip',
    'zstd',
    'which',
    'libmagic',
    'file',
)

CORE_ROOT_PACKAGES = tuple(sorted(set(WAVE1_ROOT_PACKAGES) | set(WAVE2_ROOT_PACKAGES)))

# M1 pure Shell/GNU scaffolding allowed in the temporary Wave 1 bootstrap root.
# Strictly excludes all M1 toolchain/C-lib/headers, perl, python3, bison, and locate.
M1_SCAFFOLD_EXACT = (
    'bash',
    'coreutils',
    'sed',
    'grep',
    'gawk',
    'diffutils',
    'findutils-find',
    'findutils-xargs',
    'm4',
    'tar',
    'gzip',
    'bzip2',
    'xz',
    'xz-utils',
    'libpcre2',
    'libncurses6',
    'terminfo',
    'libreadline8',
    'libattr',
    'libacl',
    'libcap',
    'libgmp10',
    'libbz2-1.0',
    'liblzma',
)

# 7 legacy unversioned development symlinks shipped inside M1 runtime library APKs.
M1_LEGACY_DEV_SO_LINKS = (
    'usr/lib/libpcre2-8.so',
    'usr/lib/libpcre2-posix.so',
    'usr/lib/libacl.so',
    'usr/lib/libattr.so',
    'usr/lib/libcap.so',
    'usr/lib/libreadline.so',
    'usr/lib/libhistory.so',
)

# Packages strictly forbidden in m3-wave1-bootstrap-root (on top of M1's global blacklist).
BOOTSTRAP_FORBIDDEN_EXACT = {
    'perl',
    'bison',
    'findutils-locate',
    'python3',
    'python3-base',
    'python3-light',
    'libpython3',
    'zlib-dev',
    'libzstd-dev',
    'libc-static',
    'glibc-extra-libs',
}

BOOTSTRAP_FORBIDDEN_PREFIXES = (
    'perlbase-',
    'python3-',
    'libpython3',
)

STATIC_PASSWD = (
    'root:x:0:0:root:/root:/usr/bin/bash\n'
    'builder:x:1000:1000:OpenWrt Native Builder:/work:/usr/bin/bash\n'
    'nobody:x:65534:65534:nobody:/nonexistent:/usr/bin/false\n'
)

STATIC_GROUP = (
    'root:x:0:\n'
    'builder:x:1000:\n'
    'nogroup:x:65534:\n'
)

STATIC_SHELLS = (
    '/bin/sh\n'
    '/bin/bash\n'
    '/usr/bin/sh\n'
    '/usr/bin/bash\n'
)

STATIC_HOSTS = (
    '127.0.0.1 localhost\n'
    '::1 localhost\n'
)


def native_host_root(repo: Path) -> Path:
    return Path(os.environ.get('NATIVE_HOST_ROOT') or repo / 'build_dir/native-host').resolve()


def find_host_apk(repo: Path, seed_dir: Path | None = None) -> Path:
    host_root = native_host_root(repo)
    candidates = [host_root / 'staging_dir/host/bin/apk']
    if os.environ.get('NATIVE_HOST_ROOT'):
        if candidates[0].is_file():
            return candidates[0].resolve()
        raise FileNotFoundError(f'Missing host apk binary: {candidates[0]}')
    candidates.append(host_root / 'bin/apk')
    if seed_dir is not None:
        candidates.append(seed_dir / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk')
    candidates.append(
        repo / native_seed.DEFAULT_OUTPUT_REL / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk'
    )
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    raise FileNotFoundError(f'Missing host apk binary (checked: {[str(c) for c in candidates]})')


def _rm_tree(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    native_seed.make_tree_writable(path)
    try:
        shutil.rmtree(path)
    except PermissionError:
        subprocess.run(
            ['unshare', '--user', '--map-root-user', '--', 'rm', '-rf', str(path)],
            check=True,
        )


def parse_apk_installed_db(installed_path: Path) -> dict[str, str]:
    """Parse /usr/lib/apk/db/installed -> {pkg_name: version}."""
    pkgs: dict[str, str] = {}
    cur_pkg: str | None = None
    cur_ver: str | None = None
    for raw in installed_path.read_text(errors='replace').splitlines():
        if not raw:
            if cur_pkg and cur_ver:
                pkgs[cur_pkg] = cur_ver
            cur_pkg = None
            cur_ver = None
            continue
        if raw.startswith('P:'):
            cur_pkg = raw[2:]
        elif raw.startswith('V:'):
            cur_ver = raw[2:]
    if cur_pkg and cur_ver:
        pkgs[cur_pkg] = cur_ver
    return pkgs


def _adbdump_json(host_apk: Path, path: Path) -> dict:
    out = subprocess.check_output(
        [str(host_apk), 'adbdump', '--format', 'json', str(path)],
        text=True,
    )
    return json.loads(out)


def _repo_pkg_versions(host_apk: Path, repo_dir: Path) -> dict[str, str]:
    data = _adbdump_json(host_apk, repo_dir / 'packages.adb')
    return {p['name']: p['version'] for p in data.get('packages', [])}


def _compare_apk_versions(host_apk: Path, candidate: str, published: str) -> str:
    return subprocess.check_output(
        [str(host_apk), 'version', '-t', candidate, published], text=True,
    ).strip()


def _index_apk_files(host_apk: Path, keys_dir: Path, apks: list[Path]) -> dict:
    with tempfile.TemporaryDirectory(prefix='apk-index-check.') as td:
        rebuilt = Path(td) / 'packages.adb'
        subprocess.run(
            [str(host_apk), 'mkndx', '--keys-dir', str(keys_dir), '--output', str(rebuilt), *map(str, apks)],
            stdout=subprocess.DEVNULL, check=True,
        )
        return _adbdump_json(host_apk, rebuilt)


def verify_signed_apk_repo(host_apk: Path, repo_dir: Path, keys_dir: Path) -> dict:
    index = repo_dir / 'packages.adb'
    apks = sorted(repo_dir.glob('*.apk'))
    if not index.is_file() or not apks:
        raise RuntimeError(f'{repo_dir}: missing signed index or APKs')
    _verify_signed_apk_files(host_apk, keys_dir, [index])
    indexed = _adbdump_json(host_apk, index)
    indexed_names = {f"{p['name']}-{p['version']}.apk" for p in indexed['packages']}
    if indexed_names != {apk.name for apk in apks}:
        raise RuntimeError(f'{repo_dir}: signed index does not match APK filenames')
    _verify_signed_apk_files(host_apk, keys_dir, apks)
    # Compare both metadata and payload hashes against the authenticated index.
    if indexed != _index_apk_files(host_apk, keys_dir, apks):
        raise RuntimeError(f'{repo_dir}: signed index does not match APK contents')
    return indexed


def _verify_signed_apk_files(host_apk: Path, keys_dir: Path, apks: list[Path]) -> None:
    res = subprocess.run(
        [str(host_apk), 'verify', '--keys-dir', str(keys_dir), *map(str, apks)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f'APK signature verification failed:\n{res.stdout}')


def _is_m3_forbidden(pkg: str) -> bool:
    if pkg.endswith('-dev') and pkg != 'libc-dev':
        return True
    if pkg in (
        'libc-static', 'glibc-extra-libs', 'findutils-locate',
        'libltdl7', 'libxml2-utils', 'libintl-full',
        'apk', 'apk-mbedtls', 'apk-openssl', 'busybox', 'systemd', 'kmod',
        'python3-base', 'python3-light',
    ):
        return True
    if pkg.startswith(('perlbase-', 'coreutils-')) or pkg.endswith('-src'):
        return True
    return False


def _is_wave1_forbidden(pkg: str) -> bool:
    if (pkg.endswith('-dev') and pkg != 'libc-dev') or pkg in BOOTSTRAP_FORBIDDEN_EXACT:
        return True
    if any(pkg.startswith(pfx) for pfx in BOOTSTRAP_FORBIDDEN_PREFIXES):
        return True
    if pkg in ('apk', 'apk-mbedtls', 'apk-openssl', 'busybox', 'systemd', 'kmod'):
        return True
    return False


def _is_bootstrap_forbidden(pkg: str) -> bool:
    if native_seed.is_forbidden_pkg(pkg):
        return True
    if pkg in BOOTSTRAP_FORBIDDEN_EXACT:
        return True
    return any(pkg.startswith(pfx) for pfx in BOOTSTRAP_FORBIDDEN_PREFIXES)


def _collect_protected_file_sets(root: Path) -> dict[str, set[str]]:
    """Collect relative paths under protected dev/header/lib categories."""
    sets: dict[str, set[str]] = {
        'usr_include': set(),
        'usr_lib_pkgconfig': set(),
        'usr_lib_cmake': set(),
        'usr_lib_static_a': set(),
        'usr_lib_unversioned_so': set(),
    }
    root = root.resolve()

    inc = root / 'usr/include'
    if inc.is_dir():
        for dp, dns, fns in os.walk(inc, followlinks=False):
            dp_path = Path(dp)
            for name in list(dns) + fns:
                p = dp_path / name
                if p.is_symlink() or p.is_file():
                    sets['usr_include'].add(p.relative_to(root).as_posix())

    for key, sub in (
        ('usr_lib_pkgconfig', 'usr/lib/pkgconfig'),
        ('usr_lib_cmake', 'usr/lib/cmake'),
    ):
        d = root / sub
        if d.is_dir():
            for dp, dns, fns in os.walk(d, followlinks=False):
                dp_path = Path(dp)
                for name in list(dns) + fns:
                    p = dp_path / name
                    if p.is_symlink() or p.is_file():
                        sets[key].add(p.relative_to(root).as_posix())

    usr_lib = root / 'usr/lib'
    if usr_lib.is_dir():
        for dp, dns, fns in os.walk(usr_lib, followlinks=False):
            dp_path = Path(dp)
            for name in list(dns) + fns:
                p = dp_path / name
                if (p.is_symlink() or p.is_file()) and name.endswith('.a'):
                    sets['usr_lib_static_a'].add(p.relative_to(root).as_posix())
        for entry in usr_lib.iterdir():
            if (entry.is_symlink() or entry.is_file()) and re.match(r'^lib.*\.so$', entry.name):
                # elfutils and gettext-tools name versioned runtime libraries lib<name>-<ver>.so.
                runtime = re.fullmatch(r'(lib(?:asm|dw|elf))-\d+(?:\.\d+)+\.so', entry.name)
                if runtime and entry.is_file() and not entry.is_symlink():
                    soname_link = usr_lib / f'{runtime[1]}.so.1'
                    if soname_link.is_symlink() and os.readlink(soname_link) == entry.name:
                        continue
                if re.fullmatch(r'libgettext(?:lib|src)-\d+(?:\.\d+)+\.so', entry.name) and entry.is_file() and not entry.is_symlink():
                    continue
                sets['usr_lib_unversioned_so'].add(entry.relative_to(root).as_posix())

    return sets


def audit_bootstrap_root_files(root_dir: Path, m2_root_dir: Path, uapi: dict | None = None) -> list[str]:
    """Assert all headers, pkgconfig, cmake, static .a, and unversioned .so strictly match frozen M2."""
    errors: list[str] = []
    allowed = _collect_protected_file_sets(m2_root_dir)
    if uapi is not None:
        allowed['usr_include'].difference_update(uapi['m2_files'])
        allowed['usr_include'].update(uapi['files'])
    actual = _collect_protected_file_sets(root_dir)
    for key in sorted(allowed.keys()):
        extra = sorted(actual[key] - allowed[key])
        if extra:
            sample = ', '.join(extra[:10])
            more = f' (+{len(extra) - 10} more)' if len(extra) > 10 else ''
            errors.append(f'Bootstrap root whitelist violation in {key}: {sample}{more}')
    for rel in M1_LEGACY_DEV_SO_LINKS:
        p = root_dir / rel
        if p.exists() or p.is_symlink():
            errors.append(f'M1 legacy unversioned .so still present: /{rel}')
    return errors
def _write_text_atomic(path: Path, content: str, mode: int = 0o644) -> bool:
    """Write content atomically only when changed; returns True if updated."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        try:
            if path.read_text() == content:
                return False
        except OSError:
            pass
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(content)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    return True


def _apply_bootstrap_base_files(staging: Path) -> list[tuple[str, str]]:
    """Install Contract A static /etc files, GNU/binutils alternatives, /usr/bin/sh, and bzip2 aliases."""
    (staging / 'root').mkdir(parents=True, exist_ok=True)
    os.chmod(staging / 'root', 0o700)
    (staging / 'etc').mkdir(parents=True, exist_ok=True)
    for rel, content in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        target = staging / rel
        target.write_text(content)
        os.chmod(target, 0o644)

    applied = native_seed.apply_openwrt_alternatives(staging)

    # Ensure bunzip2 and bzcat aliases exist alongside bzip2.
    if (staging / 'usr/bin/bzip2').is_file():
        for alias in ('bunzip2', 'bzcat'):
            link = staging / 'usr/bin' / alias
            if not link.exists() and not link.is_symlink():
                os.symlink('bzip2', link)
                applied.append((f'/usr/bin/{alias}', 'bzip2'))
    return applied


def builder_m2_packages(manifest):
    # The builder has bash for ldd and uses the UTF-8 locale for package builds.
    return sorted(set(manifest['installed_packages']) | {'glibc-locale-utf8', 'ldd'})


def assemble_bootstrap_root(
    repo: Path,
    m2_dir: Path,
    m1_dir: Path,
    output_dir: Path,
    force: bool = False,
) -> dict:
    """Assemble temporary m3-wave1-bootstrap-root from frozen M2 + whitelisted M1 Shell/GNU."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    m1_dir = m1_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_dir = output_dir / BOOTSTRAP_ROOT_NAME
    manifest_path = output_dir / BOOTSTRAP_MANIFEST_NAME
    if not force and manifest_path.is_file() and root_dir.is_dir():
        errs = verify_bootstrap_root(output_dir, m2_dir=m2_dir, check_tree_hash=False)
        if not errs:
            return json.loads(manifest_path.read_text())

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    m1_manifest_path = m1_dir / native_seed.HOST_GCC_M3_MANIFEST
    m1_repo_dir = m1_dir / native_seed.REPO_DIR_NAME
    for req in (m2_manifest_path, m2_root_dir, m2_repo_dir / 'packages.adb',
                m1_manifest_path, m1_repo_dir / 'packages.adb'):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for bootstrap root assembly: {req}')

    m2_manifest = json.loads(m2_manifest_path.read_text())
    m1_manifest = json.loads(m1_manifest_path.read_text())
    host_apk = find_host_apk(repo, seed_dir=m1_dir)
    pub_key = m2_root_dir / 'etc/apk/keys/public-key.pem'
    if not pub_key.is_file():
        raise RuntimeError(f'Missing M2 public key: {pub_key}')

    # 1. Exact version-pinned M2 package set: 27 root packages + glibc-locale-utf8.
    m2_versions = _repo_pkg_versions(host_apk, m2_repo_dir)

    m2_install_names = builder_m2_packages(m2_manifest)
    m2_pinned: list[str] = []
    for pkg in m2_install_names:
        ver = m2_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'M2 repo missing APK version for {pkg}')
        m2_pinned.append(f'{pkg}={ver}')

    # 2. Exact version-pinned M1 pure Shell/GNU scaffolding.
    m1_versions = _repo_pkg_versions(host_apk, m1_repo_dir)

    m1_install_names = sorted(
        set(M1_SCAFFOLD_EXACT)
        | {p for p in m1_versions if p.startswith('coreutils-')}
    )
    m2_all_names = set(m2_versions.keys())
    overlap = sorted(set(m1_install_names) & m2_all_names)
    if overlap:
        raise RuntimeError(f'M1 scaffold overlaps M2 package set: {overlap}')

    m1_pinned: list[str] = []
    for pkg in m1_install_names:
        if _is_bootstrap_forbidden(pkg):
            raise RuntimeError(f'Forbidden package in M1 scaffold list: {pkg}')
        ver = m1_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'M1 manifest missing APK version for {pkg}')
        m1_pinned.append(f'{pkg}={ver}')

    # 3. Clean offline install from empty staging dir.
    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{BOOTSTRAP_ROOT_NAME}.staging.'))
    try:
        for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
            (staging / rel).mkdir(parents=True, exist_ok=True)
        os.chmod(staging / 'tmp', 0o1777)
        os.symlink('usr/bin', staging / 'bin')
        os.symlink('usr/sbin', staging / 'sbin')
        os.symlink('usr/lib', staging / 'lib')
        os.symlink('usr/lib', staging / 'lib64')
        os.symlink('lib', staging / 'usr/lib64')

        shutil.copyfile(pub_key, staging / 'etc/apk/keys/public-key.pem')
        os.chmod(staging / 'etc/apk/keys/public-key.pem', 0o644)

        cmd = [
            'unshare', '--user', '--map-root-user', '--net', '--',
            str(host_apk),
            '--root', str(staging.resolve()),
            '--initdb',
            '--arch', 'x86_64',
            '--keys-dir', str((staging / 'etc/apk/keys').resolve()),
            '--no-network',
            '--no-cache',
            '--no-logfile',
            '--repositories-file', '/dev/null',
            '--repository', f"file://{(m2_repo_dir / 'packages.adb').resolve()}",
            '--repository', f"file://{(m1_repo_dir / 'packages.adb').resolve()}",
            'add', '--no-scripts',
            *m2_pinned,
            *m1_pinned,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'Bootstrap root apk add failed (exit {res.returncode}):\n{res.stdout}')

        # Clean /etc/apk so only arch, world, keys remain.
        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                _rm_tree(item)

        # Keep M2 packages version-pinned in /etc/apk/world, but unpin temporary M1
        # scaffolding packages so per-package overlays can cleanly upgrade M1 runtime
        # libs (e.g. libattr/libacl/libpcre2) to freshly built native M3 versions.
        world_path = etc_apk / 'world'
        m2_set = set(m2_install_names)
        new_world_lines: list[str] = []
        for raw_line in world_path.read_text().splitlines():
            line = raw_line.strip()
            if not line:
                continue
            pkg_base = line.split('=', 1)[0]
            if pkg_base in m2_set:
                new_world_lines.append(line)
            else:
                new_world_lines.append(pkg_base)
        world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
        os.chmod(world_path, 0o644)

        # Remove the 7 legacy M1 unversioned development .so symlinks.
        removed_dev_so: list[str] = []
        for rel in M1_LEGACY_DEV_SO_LINKS:
            target = staging / rel
            if target.exists() or target.is_symlink():
                target.unlink()
                removed_dev_so.append(rel)

        _apply_bootstrap_base_files(staging)

        # Verify installed DB matches exact M2 + M1 expectations (zero leaks).
        installed_db = staging / 'usr/lib/apk/db/installed'
        installed = parse_apk_installed_db(installed_db)
        expected_all = {p: m2_versions[p] for p in m2_install_names}
        for p in m1_install_names:
            expected_all[p] = m1_versions[p]

        extra_pkgs = sorted(set(installed.keys()) - set(expected_all.keys()))
        missing_pkgs = sorted(set(expected_all.keys()) - set(installed.keys()))
        bad_vers = sorted(
            f'{p}: got {installed[p]}, expected {expected_all[p]}'
            for p in expected_all
            if p in installed and installed[p] != expected_all[p]
        )
        forbidden_pkgs = sorted(p for p in installed if _is_bootstrap_forbidden(p))
        if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
            raise RuntimeError(
                f'Bootstrap root installed DB mismatch: extra={extra_pkgs} '
                f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
            )

        # Full-root actual file whitelist scan against frozen m2-toolchain-root.
        file_errors = audit_bootstrap_root_files(staging, m2_root_dir)
        if file_errors:
            raise RuntimeError('Bootstrap root file audit failed:\n  ' + '\n  '.join(file_errors))

        tree_sha = native_seed.compute_tree_sha256(staging)
        manifest = {
            'schema_version': 1,
            'stage': 'm3-wave1-bootstrap',
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'root_rel': BOOTSTRAP_ROOT_NAME,
            'root_tree_sha256': tree_sha,
            'public_key_sha256': native_seed.sha256_file(staging / 'etc/apk/keys/public-key.pem'),
            'm2_generation_id': m2_manifest.get('generation_id'),
            'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
            'm1_generation_id': m1_manifest.get('generation_id'),
            'm2_packages': {p: m2_versions[p] for p in m2_install_names},
            'm1_scaffold_packages': {p: m1_versions[p] for p in m1_install_names},
            'installed_packages': dict(sorted(installed.items())),
            'removed_m1_dev_so': sorted(removed_dev_so),
        }

        # Atomic swap of root dir + manifest.
        old_root: Path | None = None
        if root_dir.exists():
            old_root = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{BOOTSTRAP_ROOT_NAME}.old.'))
            old_root.rmdir()
            os.replace(root_dir, old_root)
        try:
            os.replace(staging, root_dir)
            _write_text_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        except BaseException:
            if old_root is not None and old_root.exists() and not root_dir.exists():
                os.replace(old_root, root_dir)
            raise
        if old_root is not None and old_root.exists():
            _rm_tree(old_root)
        return manifest
    except BaseException:
        if staging.exists():
            _rm_tree(staging)
        raise


def verify_bootstrap_root(
    output_dir: Path,
    m2_dir: Path | None = None,
    check_tree_hash: bool = True,
) -> list[str]:
    """Read-only verification of m3-wave1-bootstrap-root and its manifest."""
    errors: list[str] = []
    output_dir = output_dir.resolve()
    manifest_path = output_dir / BOOTSTRAP_MANIFEST_NAME
    root_dir = output_dir / BOOTSTRAP_ROOT_NAME

    if not manifest_path.is_file():
        return [f'Missing bootstrap manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing bootstrap root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid bootstrap manifest: {exc}']

    if manifest.get('stage') != 'm3-wave1-bootstrap':
        errors.append(f"Unexpected stage {manifest.get('stage')!r}, expected 'm3-wave1-bootstrap'")

    for rel, target in (
        ('bin', 'usr/bin'),
        ('sbin', 'usr/sbin'),
        ('lib', 'usr/lib'),
        ('lib64', 'usr/lib'),
        ('usr/lib64', 'lib'),
    ):
        p = root_dir / rel
        if not p.is_symlink() or os.readlink(p) != target:
            errors.append(f'Expected symlink {rel} -> {target}')

    sh_path = root_dir / 'usr/bin/sh'
    bash_path = root_dir / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        errors.append('/usr/bin/sh does not resolve to /usr/bin/bash')

    for rel, expected in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        p = root_dir / rel
        if not p.is_file() or p.read_text() != expected:
            errors.append(f'Static /{rel} missing or does not match Contract A')

    if not (root_dir / 'etc/nsswitch.conf').is_file():
        errors.append('Missing /etc/nsswitch.conf inherited from M2 libc')

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk present in bootstrap root')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    keys_dir = root_dir / 'etc/apk/keys'
    pub_key = keys_dir / 'public-key.pem'
    if not keys_dir.is_dir() or sorted(p.name for p in keys_dir.iterdir()) != ['public-key.pem']:
        errors.append('/etc/apk/keys must contain only public-key.pem')
    elif native_seed.sha256_file(pub_key) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against bootstrap manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('Bootstrap installed APK DB does not match manifest')
        for pkg in installed:
            if _is_bootstrap_forbidden(pkg):
                errors.append(f'Forbidden package installed in bootstrap root: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir))
        else:
            errors.append(f'Missing M2 root for whitelist audit: {m2_root_dir}')

    if check_tree_hash:
        priv_keys = native_seed._scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside bootstrap root: {priv_keys}')
        actual_sha = native_seed.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'Bootstrap root tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors


def _expected_wave1_audit_added_paths(root_dir: Path, applied_alts: list[tuple[str, str]]) -> set[str]:
    expected = {
        'bin',
        'sbin',
        'lib',
        'lib64',
        'usr/lib64',
        'dev',
        'proc',
        'tmp',
        'work',
        'root',
        'etc/passwd',
        'etc/group',
        'etc/shells',
        'etc/hosts',
        'etc/apk/keys/public-key.pem',
    }
    for link_path, _ in applied_alts:
        expected.add(link_path.lstrip('/'))
    # Also include any parent dirs of added files if apk audit --full reports them.
    for p in list(expected):
        parts = p.split('/')
        for i in range(1, len(parts)):
            expected.add('/'.join(parts[:i]))
    return expected


def audit_apk_root(
    host_apk: Path,
    root_dir: Path,
    expected_added_paths: set[str],
) -> tuple[list[str], dict]:
    """Run apk audit --system and --full inside userns uid 0."""
    errors: list[str] = []
    root_dir = root_dir.resolve()
    base_cmd = [
        'unshare', '--user', '--map-root-user', '--net', '--',
        str(host_apk), '--root', str(root_dir), '--no-network', '--no-cache', '--no-logfile',
    ]

    sys_res = subprocess.run(
        [*base_cmd, 'audit', '--system'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    sys_lines = [l for l in sys_res.stdout.splitlines() if l.strip()]
    if sys_res.returncode != 0:
        errors.append(f'apk audit --system exited {sys_res.returncode}: {sys_res.stderr.strip()}')
    if sys_lines:
        errors.append(f'apk audit --system reported {len(sys_lines)} unexpected entries: {sys_lines[:10]}')

    full_res = subprocess.run(
        [*base_cmd, 'audit', '--full'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    full_lines = [l for l in full_res.stdout.splitlines() if l.strip()]
    if full_res.returncode != 0:
        errors.append(f'apk audit --full exited {full_res.returncode}: {full_res.stderr.strip()}')

    allowed_dirs = {'usr/lib/apk/db/', 'work/', 'dev/', 'proc/', 'tmp/', 'root/'}
    unexpected_full: list[str] = []
    for line in full_lines:
        parts = line.split(None, 1)
        if len(parts) != 2:
            unexpected_full.append(line)
            continue
        code, rel = parts[0], parts[1].lstrip('/')
        if code == 'A' and rel in expected_added_paths:
            continue
        if code == 'D' and rel in allowed_dirs:
            continue
        unexpected_full.append(line)
    if unexpected_full:
        errors.append(
            f'apk audit --full reported {len(unexpected_full)} unexpected entries: {unexpected_full[:15]}'
        )

    evidence = {
        'system_rc': sys_res.returncode,
        'system_stdout_lines': len(sys_lines),
        'full_rc': full_res.returncode,
        'full_stdout_lines': len(full_lines),
        'full_unexpected_lines': len(unexpected_full),
    }
    return errors, evidence


def assemble_wave1_root(
    repo: Path,
    m2_dir: Path,
    stage_packages_dir: Path,
    output_dir: Path,
    force: bool = False,
) -> dict:
    """Assemble zero-M1 m3-wave1-root strictly from m2-toolchain-repo + m3-wave1-repo."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    stage_packages_dir = stage_packages_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_dir = output_dir / WAVE1_ROOT_NAME
    manifest_path = output_dir / WAVE1_MANIFEST_NAME
    wave1_repo_dir = output_dir / WAVE1_REPO_NAME
    if not force and manifest_path.is_file() and root_dir.is_dir():
        errs = verify_wave1_root(output_dir, m2_dir=m2_dir, repo=repo)
        if not errs:
            return json.loads(manifest_path.read_text())

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    for req in (m2_manifest_path, m2_root_dir, m2_repo_dir / 'packages.adb', stage_packages_dir / 'packages.adb'):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for m3-wave1-root assembly: {req}')

    host_apk = find_host_apk(repo)
    pub_key = m2_root_dir / 'etc/apk/keys/public-key.pem'
    if not pub_key.is_file():
        raise RuntimeError(f'Missing M2 public key: {pub_key}')

    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f'.{WAVE1_REPO_NAME}.staging.') as td:
        repo_staging = Path(td)
        for apk in sorted(stage_packages_dir.glob('*.apk')):
            shutil.copy2(apk, repo_staging / apk.name)
        shutil.copy2(stage_packages_dir / 'packages.adb', repo_staging / 'packages.adb')
        verify_signed_apk_repo(host_apk, repo_staging, pub_key.parent)
        incoming = _repo_pkg_versions(host_apk, repo_staging)
        # Compare against the published APKs even when repairing a missing index.
        for published in sorted(wave1_repo_dir.glob('*.apk')):
            apk = repo_staging / published.name
            if apk.is_file():
                if native_seed.sha256_file(published) != native_seed.sha256_file(apk):
                    raise RuntimeError(f'Wave 1 APK already published with different bytes: {apk.name}; bump PKG_RELEASE')
                continue

            info = _adbdump_json(host_apk, published)['info']
            name, old_version = info['name'], info['version']
            new_version = incoming.get(name)
            if new_version and _compare_apk_versions(host_apk, new_version, old_version) == '<':
                raise RuntimeError(f'Wave 1 downgrade refused for {name}: {old_version} -> {new_version}')
        return _assemble_wave1_snapshot(host_apk, pub_key, m2_dir, output_dir, repo_staging)


def _assemble_wave1_snapshot(
    host_apk: Path, pub_key: Path, m2_dir: Path, output_dir: Path, repo_staging: Path,
) -> dict:
    m2_manifest = json.loads((m2_dir / 'm2-manifest.json').read_text())
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    root_dir = output_dir / WAVE1_ROOT_NAME
    manifest_path = output_dir / WAVE1_MANIFEST_NAME
    wave1_repo_dir = output_dir / WAVE1_REPO_NAME
    m2_versions = _repo_pkg_versions(host_apk, m2_repo_dir)
    w1_versions = _repo_pkg_versions(host_apk, repo_staging)

    m2_install_names = builder_m2_packages(m2_manifest)
    m2_pinned: list[str] = []
    for pkg in m2_install_names:
        ver = m2_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'M2 repo missing APK version for {pkg}')
        m2_pinned.append(f'{pkg}={ver}')

    w1_install_names = sorted(set(WAVE1_ROOT_PACKAGES))
    overlap = sorted(w1_versions.keys() & m2_versions.keys())
    if overlap:
        raise RuntimeError(f'Wave 1 root package set overlaps M2 repo: {overlap}')

    w1_pinned: list[str] = []
    for pkg in w1_install_names:
        if _is_wave1_forbidden(pkg):
            raise RuntimeError(f'Forbidden package in Wave 1 root list: {pkg}')
        ver = w1_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'm3-wave1-repo missing APK version for {pkg}')
        w1_pinned.append(f'{pkg}={ver}')

    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{WAVE1_ROOT_NAME}.staging.'))
    try:
        for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
            (staging / rel).mkdir(parents=True, exist_ok=True)
        os.chmod(staging / 'tmp', 0o1777)
        os.symlink('usr/bin', staging / 'bin')
        os.symlink('usr/sbin', staging / 'sbin')
        os.symlink('usr/lib', staging / 'lib')
        os.symlink('usr/lib', staging / 'lib64')
        os.symlink('lib', staging / 'usr/lib64')

        shutil.copyfile(pub_key, staging / 'etc/apk/keys/public-key.pem')
        os.chmod(staging / 'etc/apk/keys/public-key.pem', 0o644)

        cmd = [
            'unshare', '--user', '--map-root-user', '--net', '--',
            str(host_apk),
            '--root', str(staging.resolve()),
            '--initdb',
            '--arch', 'x86_64',
            '--keys-dir', str((staging / 'etc/apk/keys').resolve()),
            '--no-network',
            '--no-cache',
            '--no-logfile',
            '--repositories-file', '/dev/null',
            '--repository', f"file://{(m2_repo_dir / 'packages.adb').resolve()}",
            '--repository', f"file://{(repo_staging / 'packages.adb').resolve()}",
            'add', '--no-scripts',
            *m2_pinned,
            *w1_pinned,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'm3-wave1-root apk add failed (exit {res.returncode}):\n{res.stdout}')

        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                _rm_tree(item)

        # Keep M2 packages version-pinned in /etc/apk/world; unpin Wave 1 packages so
        # future upgrades/overlays work smoothly.
        world_path = etc_apk / 'world'
        m2_set = set(m2_install_names)
        new_world_lines: list[str] = []
        for raw_line in world_path.read_text().splitlines():
            line = raw_line.strip()
            if not line:
                continue
            pkg_base = line.split('=', 1)[0]
            new_world_lines.append(line if pkg_base in m2_set else pkg_base)
        world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
        os.chmod(world_path, 0o644)

        applied_alts = _apply_bootstrap_base_files(staging)

        installed_db = staging / 'usr/lib/apk/db/installed'
        installed = parse_apk_installed_db(installed_db)
        expected_all = {p: m2_versions[p] for p in m2_install_names}
        for p in w1_install_names:
            expected_all[p] = w1_versions[p]

        extra_pkgs = sorted(set(installed.keys()) - set(expected_all.keys()))
        missing_pkgs = sorted(set(expected_all.keys()) - set(installed.keys()))
        bad_vers = sorted(
            f'{p}: got {installed[p]}, expected {expected_all[p]}'
            for p in expected_all
            if p in installed and installed[p] != expected_all[p]
        )
        forbidden_pkgs = sorted(
            p for p in installed if _is_wave1_forbidden(p)
        )
        if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
            raise RuntimeError(
                f'm3-wave1-root installed DB mismatch: extra={extra_pkgs} '
                f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
            )

        file_errors = audit_bootstrap_root_files(staging, m2_root_dir)
        if file_errors:
            raise RuntimeError('m3-wave1-root file whitelist audit failed:\n  ' + '\n  '.join(file_errors))

        expected_added = _expected_wave1_audit_added_paths(staging, applied_alts)
        audit_errs, audit_evidence = audit_apk_root(host_apk, staging, expected_added)
        if audit_errs:
            raise RuntimeError('m3-wave1-root apk audit failed:\n  ' + '\n  '.join(audit_errs))

        tree_sha = native_seed.compute_tree_sha256(staging)
        manifest = {
            'schema_version': 1,
            'stage': 'm3-wave1',
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'root_rel': WAVE1_ROOT_NAME,
            'repo_rel': WAVE1_REPO_NAME,
            'root_tree_sha256': tree_sha,
            'public_key_sha256': native_seed.sha256_file(staging / 'etc/apk/keys/public-key.pem'),
            'm2_generation_id': m2_manifest.get('generation_id'),
            'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
            'm1_packages_count': 0,
            'm2_packages': {p: m2_versions[p] for p in m2_install_names},
            'wave1_packages': {p: w1_versions[p] for p in w1_install_names},
            'installed_packages': dict(sorted(installed.items())),
            'applied_alternatives': [[a, b] for a, b in applied_alts],
            'apk_audit': audit_evidence,
        }

        old_repo: Path | None = None
        if wave1_repo_dir.exists():
            old_repo = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{WAVE1_REPO_NAME}.old.'))
            old_repo.rmdir()
            os.replace(wave1_repo_dir, old_repo)
        try:
            os.replace(repo_staging, wave1_repo_dir)
        except BaseException:
            if old_repo is not None:
                os.replace(old_repo, wave1_repo_dir)
            raise
        if old_repo is not None:
            _rm_tree(old_repo)

        old_root: Path | None = None
        if root_dir.exists():
            old_root = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{WAVE1_ROOT_NAME}.old.'))
            old_root.rmdir()
            os.replace(root_dir, old_root)
        try:
            os.replace(staging, root_dir)
            _write_text_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        except BaseException:
            if old_root is not None and old_root.exists() and not root_dir.exists():
                os.replace(old_root, root_dir)
            raise
        if old_root is not None and old_root.exists():
            _rm_tree(old_root)
        return manifest
    except BaseException:
        if staging.exists():
            _rm_tree(staging)
        raise


def verify_wave1_root(
    output_dir: Path,
    m2_dir: Path | None = None,
    repo: Path | None = None,
    check_tree_hash: bool = True,
    check_apk_audit: bool = True,
) -> list[str]:
    """Read-only verification of zero-M1 m3-wave1-root and its manifest."""
    errors: list[str] = []
    output_dir = output_dir.resolve()
    manifest_path = output_dir / WAVE1_MANIFEST_NAME
    root_dir = output_dir / WAVE1_ROOT_NAME

    if not manifest_path.is_file():
        return [f'Missing m3-wave1 manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing m3-wave1 root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid m3-wave1 manifest: {exc}']

    if manifest.get('stage') != 'm3-wave1':
        errors.append(f"Unexpected stage {manifest.get('stage')!r}, expected 'm3-wave1'")
    if manifest.get('m1_packages_count') != 0:
        errors.append(f"Expected m1_packages_count=0, got {manifest.get('m1_packages_count')!r}")

    for rel, target in (
        ('bin', 'usr/bin'),
        ('sbin', 'usr/sbin'),
        ('lib', 'usr/lib'),
        ('lib64', 'usr/lib'),
        ('usr/lib64', 'lib'),
    ):
        p = root_dir / rel
        if not p.is_symlink() or os.readlink(p) != target:
            errors.append(f'Expected symlink {rel} -> {target}')

    sh_path = root_dir / 'usr/bin/sh'
    bash_path = root_dir / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        errors.append('/usr/bin/sh does not resolve to /usr/bin/bash')

    for rel, expected in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        p = root_dir / rel
        if not p.is_file() or p.read_text() != expected:
            errors.append(f'Static /{rel} missing or does not match Contract A')

    if not (root_dir / 'etc/nsswitch.conf').is_file():
        errors.append('Missing /etc/nsswitch.conf inherited from M2 libc')

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk present in m3-wave1-root')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    keys_dir = root_dir / 'etc/apk/keys'
    pub_key = keys_dir / 'public-key.pem'
    if not keys_dir.is_dir() or sorted(p.name for p in keys_dir.iterdir()) != ['public-key.pem']:
        errors.append('/etc/apk/keys must contain only public-key.pem')
    elif native_seed.sha256_file(pub_key) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against m3-wave1 manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('m3-wave1 installed APK DB does not match manifest')
        for pkg in installed:
            if _is_wave1_forbidden(pkg):
                errors.append(f'Forbidden package installed in m3-wave1-root: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir))
        else:
            errors.append(f'Missing M2 root for whitelist audit: {m2_root_dir}')

    if check_apk_audit:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk = find_host_apk(base_repo)
        wave1_repo = output_dir / WAVE1_REPO_NAME
        try:
            verify_signed_apk_repo(host_apk, wave1_repo, keys_dir)
            versions = _repo_pkg_versions(host_apk, wave1_repo)
            if {p: versions.get(p) for p in WAVE1_ROOT_PACKAGES} != manifest.get('wave1_packages'):
                errors.append('m3-wave1-root package versions do not match signed Wave 1 repository')
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            errors.append(str(exc))
        applied_alts = [(a, b) for a, b in (manifest.get('applied_alternatives') or [])]
        expected_added = _expected_wave1_audit_added_paths(root_dir, applied_alts)
        audit_errs, _ = audit_apk_root(host_apk, root_dir, expected_added)
        errors.extend(audit_errs)

    if check_tree_hash:
        priv_keys = native_seed._scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside m3-wave1-root: {priv_keys}')
        actual_sha = native_seed.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'm3-wave1-root tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors


def _merge_and_index_m3_repo(
    host_apk: Path,
    sign_key: Path,
    pub_key: Path,
    source_repo_dirs: list[Path],
    dest_staging: Path,
) -> dict[str, str]:
    """Keep the newest APK for each package, taking equal versions from later inputs."""
    dest_staging.mkdir(parents=True, exist_ok=True)
    chosen: dict[str, tuple[str, Path]] = {}
    for sdir in source_repo_dirs:
        if not sdir.is_dir():
            continue
        for apk in sorted(sdir.glob('*.apk')):
            dump = _adbdump_json(host_apk, apk)
            info = dump.get('info') or {}
            name = info.get('name')
            ver = info.get('version')
            if not name or not ver:
                continue
            previous = chosen.get(name)
            if previous is not None:
                if _compare_apk_versions(host_apk, ver, previous[0]) == '<':
                    continue
            chosen[name] = (ver, apk)

    if not chosen:
        raise RuntimeError(f'No APKs found across source repos: {source_repo_dirs}')

    apk_paths: list[Path] = []
    for name in sorted(chosen.keys()):
        _, src_apk = chosen[name]
        dst_apk = dest_staging / src_apk.name
        shutil.copy2(src_apk, dst_apk)
        apk_paths.append(dst_apk)

    with tempfile.TemporaryDirectory(dir=dest_staging, prefix='.m3-idx.') as td:
        td_path = Path(td)
        keys_dir = td_path / 'etc/apk/keys'
        keys_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        tmp_adb = td_path / 'packages.adb'
        subprocess.run(
            [
                str(host_apk), 'mkndx',
                '--root', str(td_path),
                '--keys-dir', str(keys_dir),
                '--allow-untrusted',
                '--sign', str(sign_key.resolve()),
                '--output', str(tmp_adb),
                *[p.name for p in apk_paths],
            ],
            cwd=dest_staging,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        os.replace(tmp_adb, dest_staging / 'packages.adb')

    verify_signed_apk_repo(host_apk, dest_staging, pub_key.parent)
    return {name: ver for name, (ver, _) in chosen.items()}


def assemble_m3_root(
    repo: Path,
    m2_dir: Path,
    source_repo_dirs: list[Path],
    output_dir: Path,
    extra_root_packages: list[str] | None = None,
    force: bool = False,
) -> dict:
    """Assemble/refresh mutable-on-disk seed-root-m3 and signed m3-tools-repo with atomic backup/rollback."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_dir = output_dir / M3_ROOT_NAME
    manifest_path = output_dir / M3_MANIFEST_NAME
    m3_repo_dir = output_dir / M3_REPO_NAME
    if not force and not extra_root_packages and manifest_path.is_file() and root_dir.is_dir():
        errs = verify_m3_root(output_dir, m2_dir=m2_dir, repo=repo)
        if not errs:
            return json.loads(manifest_path.read_text())

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    host_dir = native_host_root(repo)
    sign_key = host_dir / 'keys/private-key.pem'
    pub_key = host_dir / 'keys/public-key.pem'
    for req in (m2_manifest_path, m2_root_dir, m2_repo_dir / 'packages.adb', sign_key, pub_key):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for seed-root-m3 assembly: {req}')

    host_apk = find_host_apk(repo)
    m2_manifest = json.loads(m2_manifest_path.read_text())
    m2_versions = _repo_pkg_versions(host_apk, m2_repo_dir)

    prev_extras: list[str] = []
    if manifest_path.is_file():
        try:
            prev_extras = list(json.loads(manifest_path.read_text()).get('extra_root_packages') or [])
        except (OSError, ValueError):
            prev_extras = []
    merged_extras = sorted(set(prev_extras) | {p for p in (extra_root_packages or []) if p})

    repo_staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{M3_REPO_NAME}.staging.'))
    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{M3_ROOT_NAME}.staging.'))
    try:
        m3_versions = _merge_and_index_m3_repo(host_apk, sign_key, pub_key, source_repo_dirs, repo_staging)

        m2_install_names = builder_m2_packages(m2_manifest)
        m2_pinned: list[str] = []
        for pkg in m2_install_names:
            ver = m2_versions.get(pkg)
            if not ver:
                raise RuntimeError(f'M2 repo missing APK version for {pkg}')
            m2_pinned.append(f'{pkg}={ver}')

        overlap = sorted(m3_versions.keys() & m2_versions.keys())
        if overlap:
            raise RuntimeError(f'M3 repo overlaps M2 repo packages: {overlap}')

        m3_install_names = sorted(set(WAVE1_ROOT_PACKAGES) | set(WAVE2_ROOT_PACKAGES) | set(merged_extras))
        m3_pinned: list[str] = []
        for pkg in m3_install_names:
            if _is_m3_forbidden(pkg):
                raise RuntimeError(f'Forbidden package in seed-root-m3 install list: {pkg}')
            ver = m3_versions.get(pkg)
            if not ver:
                raise RuntimeError(f'm3-tools-repo missing APK version for {pkg}')
            m3_pinned.append(f'{pkg}={ver}')

        for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
            (staging / rel).mkdir(parents=True, exist_ok=True)
        os.chmod(staging / 'tmp', 0o1777)
        os.symlink('usr/bin', staging / 'bin')
        os.symlink('usr/sbin', staging / 'sbin')
        os.symlink('usr/lib', staging / 'lib')
        os.symlink('usr/lib', staging / 'lib64')
        os.symlink('lib', staging / 'usr/lib64')

        shutil.copyfile(pub_key, staging / 'etc/apk/keys/public-key.pem')
        os.chmod(staging / 'etc/apk/keys/public-key.pem', 0o644)

        cmd = [
            'unshare', '--user', '--map-root-user', '--net', '--',
            str(host_apk),
            '--root', str(staging.resolve()),
            '--initdb',
            '--arch', 'x86_64',
            '--keys-dir', str((staging / 'etc/apk/keys').resolve()),
            '--no-network',
            '--no-cache',
            '--no-logfile',
            '--repositories-file', '/dev/null',
            '--repository', f"file://{(m2_repo_dir / 'packages.adb').resolve()}",
            '--repository', f"file://{(repo_staging / 'packages.adb').resolve()}",
            'add', '--no-scripts',
            *m2_pinned,
            *m3_pinned,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'seed-root-m3 apk add failed (exit {res.returncode}):\n{res.stdout}')

        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                _rm_tree(item)

        world_path = etc_apk / 'world'
        m2_set = set(m2_install_names)
        new_world_lines: list[str] = []
        for raw_line in world_path.read_text().splitlines():
            line = raw_line.strip()
            if not line:
                continue
            pkg_base = line.split('=', 1)[0]
            new_world_lines.append(line if pkg_base in m2_set else pkg_base)
        world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
        os.chmod(world_path, 0o644)

        applied_alts = _apply_bootstrap_base_files(staging)

        installed_db = staging / 'usr/lib/apk/db/installed'
        installed = parse_apk_installed_db(installed_db)
        expected_all = {p: m2_versions[p] for p in m2_install_names}
        for p in m3_install_names:
            expected_all[p] = m3_versions[p]

        extra_pkgs = sorted(set(installed.keys()) - set(expected_all.keys()))
        missing_pkgs = sorted(set(expected_all.keys()) - set(installed.keys()))
        bad_vers = sorted(
            f'{p}: got {installed[p]}, expected {expected_all[p]}'
            for p in expected_all
            if p in installed and installed[p] != expected_all[p]
        )
        forbidden_pkgs = sorted(p for p in installed if _is_m3_forbidden(p))
        if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
            raise RuntimeError(
                f'seed-root-m3 installed DB mismatch: extra={extra_pkgs} '
                f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
            )

        file_errors = audit_bootstrap_root_files(staging, m2_root_dir)
        if file_errors:
            raise RuntimeError('seed-root-m3 file whitelist audit failed:\n  ' + '\n  '.join(file_errors))

        expected_added = _expected_wave1_audit_added_paths(staging, applied_alts)
        audit_errs, audit_evidence = audit_apk_root(host_apk, staging, expected_added)
        if audit_errs:
            raise RuntimeError('seed-root-m3 apk audit failed:\n  ' + '\n  '.join(audit_errs))

        tree_sha = native_seed.compute_tree_sha256(staging)
        generation_id = f'm3-{tree_sha[:16]}'
        manifest = {
            'schema_version': 1,
            'stage': 'm3',
            'generation_id': generation_id,
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'root_rel': M3_ROOT_NAME,
            'repo_rel': M3_REPO_NAME,
            'mutable_on_disk': True,
            'root_tree_sha256': tree_sha,
            'public_key_sha256': native_seed.sha256_file(staging / 'etc/apk/keys/public-key.pem'),
            'm2_generation_id': m2_manifest.get('generation_id'),
            'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
            'm1_packages_count': 0,
            'm2_packages': {p: m2_versions[p] for p in m2_install_names},
            'wave1_packages': {p: m3_versions[p] for p in sorted(WAVE1_ROOT_PACKAGES)},
            'wave2_packages': {p: m3_versions[p] for p in sorted(WAVE2_ROOT_PACKAGES)},
            'extra_root_packages': merged_extras,
            'installed_packages': dict(sorted(installed.items())),
            'repo_packages': dict(sorted(m3_versions.items())),
            'package_migrations': M3_PACKAGE_MIGRATIONS,
            'applied_alternatives': [[a, b] for a, b in applied_alts],
            'apk_audit': audit_evidence,
        }

        # Readers use the checkout lock, so all three paths form one snapshot.
        backup = Path(tempfile.mkdtemp(dir=output_dir, prefix='.m3-backup.'))
        touched: list[tuple[Path, Path]] = []
        try:
            next_manifest = backup / M3_MANIFEST_NAME
            _write_text_atomic(next_manifest, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
            for new_path, live_path in ((repo_staging, m3_repo_dir), (staging, root_dir)):
                old_path = backup / live_path.name
                if live_path.exists():
                    os.replace(live_path, old_path)
                touched.append((live_path, old_path))
                os.replace(new_path, live_path)
            os.replace(next_manifest, manifest_path)
        except BaseException:
            for live_path, old_path in reversed(touched):
                _rm_tree(live_path)
                if old_path.exists():
                    os.replace(old_path, live_path)
            _rm_tree(backup)
            raise
        _rm_tree(backup)
        return manifest
    except BaseException:
        if staging.exists():
            _rm_tree(staging)
        if repo_staging.exists():
            _rm_tree(repo_staging)
        raise


def verify_m3_root(
    output_dir: Path,
    m2_dir: Path | None = None,
    repo: Path | None = None,
    check_tree_hash: bool = True,
    check_apk_audit: bool = True,
) -> list[str]:
    """Read-only verification of zero-M1 seed-root-m3, m3-tools-repo, and m3-manifest.json."""
    errors: list[str] = []
    output_dir = output_dir.resolve()
    manifest_path = output_dir / M3_MANIFEST_NAME
    root_dir = output_dir / M3_ROOT_NAME

    if not manifest_path.is_file():
        return [f'Missing m3 manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing seed-root-m3 directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid m3 manifest: {exc}']

    if manifest.get('stage') != 'm3':
        errors.append(f"Unexpected stage {manifest.get('stage')!r}, expected 'm3'")
    if manifest.get('m1_packages_count') != 0:
        errors.append(f"Expected m1_packages_count=0, got {manifest.get('m1_packages_count')!r}")
    if not str(manifest.get('generation_id', '')).startswith('m3-'):
        errors.append(f"Invalid generation_id: {manifest.get('generation_id')!r}")

    for rel, target in (
        ('bin', 'usr/bin'),
        ('sbin', 'usr/sbin'),
        ('lib', 'usr/lib'),
        ('lib64', 'usr/lib'),
        ('usr/lib64', 'lib'),
    ):
        p = root_dir / rel
        if not p.is_symlink() or os.readlink(p) != target:
            errors.append(f'Expected symlink {rel} -> {target}')

    sh_path = root_dir / 'usr/bin/sh'
    bash_path = root_dir / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        errors.append('/usr/bin/sh does not resolve to /usr/bin/bash')

    for rel, expected in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        p = root_dir / rel
        if not p.is_file() or p.read_text() != expected:
            errors.append(f'Static /{rel} missing or does not match Contract A')

    if not (root_dir / 'etc/nsswitch.conf').is_file():
        errors.append('Missing /etc/nsswitch.conf inherited from M2 libc')

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk present in seed-root-m3')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    keys_dir = root_dir / 'etc/apk/keys'
    pub_key = keys_dir / 'public-key.pem'
    if not keys_dir.is_dir() or sorted(p.name for p in keys_dir.iterdir()) != ['public-key.pem']:
        errors.append('/etc/apk/keys must contain only public-key.pem')
    elif native_seed.sha256_file(pub_key) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against m3 manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('seed-root-m3 installed APK DB does not match manifest')
        for pkg in installed:
            if _is_m3_forbidden(pkg):
                errors.append(f'Forbidden package installed in seed-root-m3: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir))
        else:
            errors.append(f'Missing M2 root for whitelist audit: {m2_root_dir}')

    if check_apk_audit:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk = find_host_apk(base_repo)
        m3_repo = output_dir / M3_REPO_NAME
        try:
            verify_signed_apk_repo(host_apk, m3_repo, keys_dir)
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            errors.append(str(exc))
        applied_alts = [(a, b) for a, b in (manifest.get('applied_alternatives') or [])]
        expected_added = _expected_wave1_audit_added_paths(root_dir, applied_alts)
        audit_errs, _ = audit_apk_root(host_apk, root_dir, expected_added)
        errors.extend(audit_errs)

    if check_tree_hash:
        priv_keys = native_seed._scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside seed-root-m3: {priv_keys}')
        actual_sha = native_seed.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'seed-root-m3 tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors


def seed_m3_baseline(repo: Path, seed_dir: Path, stage_dir: Path) -> None:
    """Pre-seed m3-tools-repo APK metadata into stage PKG_INFO_DIR and STAGING_DIR_ROOT."""
    repo = repo.resolve()
    seed_dir = seed_dir.resolve()
    stage_dir = stage_dir.resolve()
    m3_repo_dir = seed_dir / M3_REPO_NAME
    m3_index = m3_repo_dir / 'packages.adb'
    if not m3_index.is_file():
        return

    stamp_path = stage_dir / '.m3-baseline.stamp'
    stamp_val = f"{m3_repo_dir}\t{native_seed.sha256_file(m3_index)}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    if stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir():
        return

    host_apk = find_host_apk(repo)
    apks = sorted(p.name for p in m3_repo_dir.glob('*.apk'))
    _seed_apk_repo_metadata(host_apk, m3_repo_dir, apks, pkg_info_dir, staging_root)
    _write_text_atomic(stamp_path, stamp_val)


def seed_kernel_baseline(repo: Path, kernel_manifest_path: Path, stage_dir: Path) -> None:
    """Verify Track 1 kernel-manifest APKs and pre-seed their metadata into stage PKG_INFO_DIR."""
    repo = repo.resolve()
    kernel_manifest_path = kernel_manifest_path.resolve()
    stage_dir = stage_dir.resolve()
    if not kernel_manifest_path.is_file():
        raise RuntimeError(f'Missing Track 1 kernel manifest: {kernel_manifest_path}')

    if kernel_manifest_path.with_name(kernel_manifest_path.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    manifest_sha = native_seed.sha256_file(kernel_manifest_path)
    stamp_path = stage_dir / '.kernel-baseline.stamp'
    stamp_val = f"{kernel_manifest_path}\t{manifest_sha}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    data = json.loads(kernel_manifest_path.read_text())
    if data.get('schema_version') in (2, 3):
        kt = _load_module('native_kernel_track', 'native-kernel-track.py')
        data = kt.verify_assets(repo, kernel_manifest_path, native_host_root(repo) / 'keys/public-key.pem',
                                find_host_apk(repo))
    pkg_dir = Path(data['packages_dir'])
    if not pkg_dir.is_absolute():
        pkg_dir = (kernel_manifest_path.parent / pkg_dir).resolve()
    pkgs = data.get('packages') or {}
    if not isinstance(pkgs, dict) or not pkgs:
        raise RuntimeError(f'Kernel manifest has no packages: {kernel_manifest_path}')

    host_apk = find_host_apk(repo)
    pub_key = native_host_root(repo) / 'keys/public-key.pem'
    if native_seed.sha256_file(pub_key) != data.get('public_key_sha256'):
        raise RuntimeError(f'Track 1 public key mismatch: {pub_key}')
    index = pkg_dir / 'packages.adb'
    if native_seed.sha256_file(index) != data.get('index_sha256'):
        raise RuntimeError(f'Track 1 index SHA-256 mismatch: {index}')

    apk_names: list[str] = []
    apk_paths: list[Path] = []
    for pkg_name, entry in sorted(pkgs.items()):
        fname = entry.get('filename')
        expected_sha = entry.get('sha256')
        if not fname or not expected_sha:
            raise RuntimeError(f'Kernel manifest entry malformed for package {pkg_name}')
        apath = pkg_dir / fname
        if not apath.is_file():
            raise RuntimeError(f'Missing Track 1 signed APK for {pkg_name}: {apath}')
        actual_sha = native_seed.sha256_file(apath)
        if actual_sha != expected_sha:
            raise RuntimeError(
                f'Track 1 APK SHA-256 mismatch for {pkg_name} ({fname}): '
                f'got {actual_sha}, expected {expected_sha}'
            )
        apk_names.append(fname)
        apk_paths.append(apath)

    with tempfile.TemporaryDirectory(prefix='native-track1-keys.') as keys_dir:
        shutil.copyfile(pub_key, Path(keys_dir) / pub_key.name)
        res = subprocess.run(
            [str(host_apk), 'verify', '--keys-dir', keys_dir, str(index), *map(str, apk_paths)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(f'Track 1 APK signature verification failed:\n{res.stdout}')

    indexed = _adbdump_json(host_apk, index)
    index_packages = {
        pkg['name']: (pkg['version'], pkg['arch']) for pkg in indexed['packages']
    }
    for name, entry in pkgs.items():
        expected_version_arch = (entry.get('version'), entry.get('arch'))
        if index_packages.get(name) != expected_version_arch:
            raise RuntimeError(f'Track 1 signed index disagrees with the manifest for {name}')
    if index_packages.keys() != pkgs.keys():
        raise RuntimeError(f'Track 1 manifest package set differs from signed index: {index}')

    _write_text_atomic(stage_dir / '.kernel-packages-dir', f'{pkg_dir}\n')

    if stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir():
        return

    _seed_apk_repo_metadata(host_apk, pkg_dir, apk_names, pkg_info_dir, staging_root)
    _write_text_atomic(stamp_path, stamp_val)


def compute_idir_dev_hash(idir: Path) -> str:
    """Compute deterministic content hash of payload files in IDIR_<pkg> (ignoring APK metadata & timestamps)."""
    idir = idir.resolve()
    lines: list[str] = []
    if idir.is_dir():
        entries: list[Path] = []
        for dp, dns, fns in os.walk(idir, followlinks=False):
            dp_path = Path(dp)
            rel_dp = dp_path.relative_to(idir).as_posix()
            # Exclude OpenWrt/APK package metadata directory so repack timestamps/lists don't cause churn.
            if rel_dp in ('usr/lib/apk/packages', 'lib/apk/packages') or rel_dp.startswith(
                ('usr/lib/apk/packages/', 'lib/apk/packages/')
            ):
                dns[:] = []
                continue
            for name in dns:
                p = dp_path / name
                if p.is_symlink():
                    entries.append(p)
            for name in fns:
                entries.append(dp_path / name)

        entries.sort(key=lambda p: p.relative_to(idir).as_posix())
        for p in entries:
            rel = p.relative_to(idir).as_posix()
            if rel.startswith(('usr/lib/apk/packages/', 'lib/apk/packages/')):
                continue
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                lines.append(f'L {rel} -> {os.readlink(p)}')
            elif stat.S_ISREG(st.st_mode):
                mode = stat.S_IMODE(st.st_mode)
                digest = native_seed.sha256_file(p)
                lines.append(f'F {rel} {mode:04o} {digest}')
            else:
                lines.append(f'O {rel} {st.st_mode:o}')

    payload = ('\n'.join(lines) + '\n') if lines else ''
    digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()
    return f'{digest}\n'


# Keep in sync with native_dev_packages in include/native-package.mk.
def is_dev_package(name: str) -> bool:
    return name.endswith('-dev') or name in {
        'libc-static', 'linux-uapi-headers', 'spirv-headers', 'vulkan-headers',
        'xorgproto', 'xcb-proto', 'xtrans', 'util-macros', 'spice-protocol',
    }


def write_dev_hash(idir: Path, output: Path) -> bool:
    """Write deterministic .dev-hash atomically; preserve mtime if unchanged."""
    content = compute_idir_dev_hash(idir)
    return _write_text_atomic(output, content, mode=0o644)


def _strip_abi_suffix(pkg_name: str, abi_version: str) -> str:
    if not abi_version:
        return pkg_name
    if pkg_name.endswith('-' + abi_version):
        cand = pkg_name[: -(len(abi_version) + 1)]
        if cand and cand[-1].isdigit():
            return cand
    if pkg_name.endswith(abi_version):
        return pkg_name[: -len(abi_version)]
    return pkg_name


def _seed_apk_repo_metadata(
    host_apk: Path,
    repo_dir: Path,
    apk_names: list[str],
    pkg_info_dir: Path,
    staging_root: Path,
    *,
    write_provides: bool = True,
    keys_dir: Path | None = None,
    legacy_apks: frozenset[str] = frozenset(),
) -> dict[str, dict]:
    pkg_info_dir.mkdir(parents=True, exist_ok=True)
    (staging_root / 'usr/lib/apk/packages').mkdir(parents=True, exist_ok=True)
    (staging_root / 'stamp').mkdir(parents=True, exist_ok=True)

    extracted_meta: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix='repo-baseline-seed.') as td:
        tmp_base = Path(td)
        for apk_name in apk_names:
            apk_path = repo_dir / apk_name
            if not apk_path.is_file():
                raise RuntimeError(f'Missing baseline APK: {apk_path}')
            dump = _adbdump_json(host_apk, apk_path)
            info = dump.get('info') or {}
            pkg_full = info['name']
            pkg_ver = info['version']
            abi_version = _package_abi(info)
            base_name = _strip_abi_suffix(pkg_full, abi_version)
            legacy_abi = apk_name in legacy_apks

            extract_dir = tmp_base / pkg_full
            extract_dir.mkdir(parents=True, exist_ok=True)
            trust_opts = ['--keys-dir', str(keys_dir)] if keys_dir is not None else ['--allow-untrusted']
            subprocess.run(
                [str(host_apk), 'extract', *trust_opts, '--destination', str(extract_dir), str(apk_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                check=True,
            )

            # Collect direct shared libraries & kmods for .provides
            so_files: set[str] = set()
            for dp, _, fns in os.walk(extract_dir, followlinks=False):
                for fn in fns:
                    if (fn.startswith('lib') and '.so' in fn) or fn.endswith('.ko'):
                        so_files.add(fn)
                dp_path = Path(dp)
                for entry in dp_path.iterdir():
                    if entry.is_symlink() and ((entry.name.startswith('lib') and '.so' in entry.name) or entry.name.endswith('.ko')):
                        so_files.add(entry.name)

            names_for_provides = {base_name, pkg_full}
            for prov in (info.get('provides') or []):
                if isinstance(prov, str) and not prov.startswith('so:'):
                    names_for_provides.add(prov.split('=', 1)[0])
            if legacy_abi:
                names_for_provides = {pkg_full}

            pkg_deps: list[str] = []
            for dep in (info.get('depends') or []):
                if not isinstance(dep, str) or dep.startswith(('so:', '!', '/')):
                    continue
                dep_base = re.split(r'[<>=~]', dep, maxsplit=1)[0].strip()
                if dep_base:
                    pkg_deps.append(dep_base)

            if write_provides:
                provides_content = ('\n'.join(sorted(so_files)) + '\n') if so_files else ''
                for pname in sorted(names_for_provides):
                    _write_text_atomic(pkg_info_dir / f'{pname}.provides', provides_content)

            # Copy .elf.json into staging_root and compute .sonames / .private.
            elf_json_src = extract_dir / 'usr/lib/apk/packages' / f'{pkg_full}.elf.json'
            priv_content = private_abi(info, elf_json_src)
            if elf_json_src.is_file():
                dst_elf = staging_root / 'usr/lib/apk/packages' / f'{pkg_full}.elf.json'
                shutil.copyfile(elf_json_src, dst_elf)
            expected_files = [f'{pkg_full}.provides']
            if not legacy_abi:
                write_abi_stamps(pkg_info_dir, base_name, info, priv_content)
                expected_files += [f'{base_name}.provides', f'{base_name}.sonames', f'{base_name}.private']
                if is_dev_package(base_name):
                    write_dev_hash(extract_dir, pkg_info_dir / f'{base_name}.dev-hash')
                    expected_files.append(f'{base_name}.dev-hash')
            extracted_meta[apk_name] = {
                'base_name': base_name,
                'pkg_full': pkg_full,
                'provides_names': sorted(names_for_provides),
                'direct_so': sorted(so_files),
                'depends': sorted(set(pkg_deps)),
                'expected_files': sorted(set(expected_files)),
                'legacy_abi': legacy_abi,
                'private_abi': priv_content,
            }
    return extracted_meta


def seed_m2_baseline(repo: Path, m2_dir: Path, stage_dir: Path) -> None:
    """Pre-seed M2's 32 APKs metadata into stage PKG_INFO_DIR and STAGING_DIR_ROOT."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    stage_dir = stage_dir.resolve()
    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_repo_dir = m2_dir / 'repo'
    if not m2_manifest_path.is_file():
        raise RuntimeError(f'Missing M2 manifest: {m2_manifest_path}')

    m2_manifest = json.loads(m2_manifest_path.read_text())
    stamp_path = stage_dir / '.m2-baseline.stamp'
    stamp_val = f"{m2_manifest.get('generation_id', '')}\t{m2_manifest.get('index_sha256', '')}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    if stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir():
        return

    host_apk = find_host_apk(repo)
    apks = sorted(m2_manifest.get('apks', {}).keys())
    _seed_apk_repo_metadata(host_apk, m2_repo_dir, apks, pkg_info_dir, staging_root)
    _write_text_atomic(stamp_path, stamp_val)


def seed_wave1_baseline(repo: Path, base_dir: Path, stage_dir: Path) -> None:
    """Pre-seed m3-wave1-repo APK metadata into stage PKG_INFO_DIR and STAGING_DIR_ROOT."""
    repo = repo.resolve()
    base_dir = base_dir.resolve()
    stage_dir = stage_dir.resolve()
    w1_repo_dir = base_dir / WAVE1_REPO_NAME
    w1_index = w1_repo_dir / 'packages.adb'
    if not w1_index.is_file():
        return

    stamp_path = stage_dir / '.wave1-baseline.stamp'
    stamp_val = f"{native_seed.sha256_file(w1_index)}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    if stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir():
        return

    host_apk = find_host_apk(repo)
    apks = sorted(p.name for p in w1_repo_dir.glob('*.apk'))
    _seed_apk_repo_metadata(host_apk, w1_repo_dir, apks, pkg_info_dir, staging_root)
    _write_text_atomic(stamp_path, stamp_val)


def _read_repo_index_manifest(
    manifest_file: Path,
) -> tuple[dict[str, tuple[int, int, str]], str | None]:
    """Read cached (size, mtime_ns, sha256) entries and @sign line from .repo-index.manifest."""
    entries: dict[str, tuple[int, int, str]] = {}
    sign_line: str | None = None
    if not manifest_file.is_file():
        return entries, sign_line
    try:
        for raw in manifest_file.read_text().splitlines():
            if not raw:
                continue
            if raw.startswith('@sign\t'):
                sign_line = raw
                continue
            parts = raw.split('\t')
            if len(parts) != 4:
                continue
            name, size_s, mtime_s, sha = parts
            entries[name] = (int(size_s), int(mtime_s), sha)
    except (OSError, ValueError):
        return {}, None
    return entries, sign_line


def _format_repo_index_manifest(
    entries: dict[str, tuple[int, int, str]],
    sign_line: str,
) -> str:
    lines = [
        f'{name}\t{size}\t{mtime_ns}\t{sha}'
        for name, (size, mtime_ns, sha) in sorted(entries.items())
    ]
    lines.append(sign_line)
    return '\n'.join(lines) + '\n'


def _link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def _package_abi(info: dict) -> str:
    for tag in info.get('tags') or ():
        if isinstance(tag, str) and tag.startswith('openwrt:abiversion='):
            return tag.split('=', 1)[1]
    return ''


def _apk_base_name(host_apk: Path, apk_path: Path) -> str | None:
    try:
        info = _adbdump_json(host_apk, apk_path).get('info') or {}
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None
    pkg_full = info.get('name')
    if not pkg_full:
        return None
    return _strip_abi_suffix(pkg_full, _package_abi(info))


def _find_stale_apks(
    host_apk: Path,
    package_dir: Path,
    apk_specs: list[tuple[str, Path, Path]],
    staged_info: dict[str, dict],
    existing_stats: dict[str, os.stat_result],
    cached_entries: dict[str, tuple[int, int, str]],
) -> set[str]:
    """Find superseded APKs, retaining old ABI providers still needed after the update."""
    new_dest_names = {dest.name for _, _, dest in apk_specs}
    base_names = sorted({base for base, _, _ in apk_specs if base})
    if not base_names:
        return set()

    candidates: list[str] = []
    for name in sorted(existing_stats):
        if name in new_dest_names:
            continue
        for base in base_names:
            if name.startswith(base) and len(name) > len(base) and (
                name[len(base)] == '-' or name[len(base)].isdigit()
            ):
                candidates.append(name)
                break

    incoming_by_base = {base: staged_info[dest.name]['name'] for base, _, dest in apk_specs}
    stale: set[str] = set()
    retired: dict[str, dict] = {}
    for name in candidates:
        info = _adbdump_json(host_apk, package_dir / name)['info']
        package = info['name']
        base = _strip_abi_suffix(package, _package_abi(info))
        if base in incoming_by_base:
            stale.add(name)
            if package != incoming_by_base[base]:
                retired[name] = info

    if not retired:
        return stale

    # An ABI change can outlive the configuration that built its consumers.
    # Check the post-update repository, including recipes absent from this build.
    index = package_dir / 'packages.adb'
    indexed = {}
    if index.is_file():
        indexed = {f"{p['name']}-{p['version']}.apk": p
                   for p in _adbdump_json(host_apk, index)['packages']}
    remaining = list(staged_info.values())
    for name in existing_stats.keys() - stale - new_dest_names:
        st = existing_stats[name]
        cached = cached_entries.get(name)
        info = indexed.get(name)
        if info is None or cached is None or cached[:2] != (st.st_size, st.st_mtime_ns):
            info = _adbdump_json(host_apk, package_dir / name)['info']
        remaining.append(info)

    def dep_name(spec: str) -> str:
        return re.split(r'[<>=~]', spec, maxsplit=1)[0]

    def provided(info: dict) -> set[str]:
        return {info['name'], *(dep_name(p) for p in info.get('provides', ())
                                if p.startswith('so:'))}

    def required(info: dict) -> set[str]:
        return {dep_name(p) for p in info.get('depends', ()) if not p.startswith('!')}

    available = set().union(*(provided(info) for info in remaining))
    needed = set().union(*(required(info) for info in remaining))
    # Keeping a retired library may also require keeping its own providers.
    while True:
        kept = {name for name, info in retired.items() if (provided(info) - available) & needed}
        if not kept:
            break
        for name in kept:
            info = retired.pop(name)
            available.update(provided(info))
            needed.update(required(info))
        stale.difference_update(kept)
    return stale


def _parse_apk_spec(spec: str) -> tuple[str, Path, Path]:
    """Parse 'BASE_NAME:STAGED_APK:DEST_APK' spec."""
    parts = spec.split(':', 2)
    if len(parts) != 3 or not all(parts):
        raise ValueError(f'Invalid --apk spec (expected BASE:STAGED:DEST): {spec!r}')
    return parts[0], Path(parts[1]), Path(parts[2])


def _parse_dev_hash_spec(spec: str) -> tuple[Path, Path]:
    """Parse 'IDIR:OUTPUT' spec."""
    parts = spec.split(':', 1)
    if len(parts) != 2 or not all(parts):
        raise ValueError(f'Invalid --dev-hash spec (expected IDIR:OUTPUT): {spec!r}')
    return Path(parts[0]), Path(parts[1])


def refresh_repo_index(
    repo: Path,
    package_dir: Path,
    lock_file: Path,
    sign_key: Path,
    pub_key: Path,
    force: bool = False,
) -> bool:
    """Atomically rebuild signed packages.adb under LOCK_EX using incremental SHA-256 and apk mkndx -x."""
    repo = repo.resolve()
    package_dir = package_dir.resolve()
    lock_file = lock_file.resolve()
    package_dir.mkdir(parents=True, exist_ok=True)
    lock_file.parent.mkdir(parents=True, exist_ok=True)

    host_apk = find_host_apk(repo)
    pub_key_sha = native_seed.sha256_file(pub_key)
    sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}'

    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        existing_stats: dict[str, os.stat_result] = {}
        with os.scandir(package_dir) as it:
            for entry in it:
                if entry.name.endswith('.apk') and entry.is_file():
                    existing_stats[entry.name] = entry.stat()
        apks = sorted(existing_stats.keys())
        adb = package_dir / 'packages.adb'
        manifest_file = package_dir / '.repo-index.manifest'

        if not apks:
            adb.unlink(missing_ok=True)
            manifest_file.unlink(missing_ok=True)
            return False

        cached_entries, cached_sign_line = _read_repo_index_manifest(manifest_file)
        new_entries: dict[str, tuple[int, int, str]] = {}
        changed_names: set[str] = set()
        for name in apks:
            st = existing_stats[name]
            cached = cached_entries.get(name)
            if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
                new_entries[name] = cached
            else:
                new_entries[name] = (st.st_size, st.st_mtime_ns, native_seed.sha256_file(package_dir / name))
                changed_names.add(name)

        removed_names = set(cached_entries.keys()) - set(apks)
        if (
            not force
            and not changed_names
            and not removed_names
            and cached_sign_line == sign_line
            and adb.is_file()
            and adb.stat().st_size > 0
        ):
            return False

        manifest_text = _format_repo_index_manifest(new_entries, sign_line)
        with tempfile.TemporaryDirectory(dir=package_dir, prefix='.idx-tmp.') as td:
            td_path = Path(td)
            apks_dir = td_path / 'apks'
            apks_dir.mkdir(parents=True, exist_ok=True)
            keys_dir = td_path / 'etc/apk/keys'
            keys_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
            tmp_adb = td_path / 'packages.adb'

            use_prev = (
                not force
                and adb.is_file()
                and adb.stat().st_size > 0
                and (cached_sign_line is None or cached_sign_line == sign_line)
            )
            mkndx_args: list[str] = []
            for name in apks:
                arg_name = f'{name}.staged' if (use_prev and name in changed_names) else name
                _link_or_copy(package_dir / name, apks_dir / arg_name)
                mkndx_args.append(arg_name)

            cmd = [
                str(host_apk), 'mkndx',
                '--root', str(td_path),
                '--keys-dir', str(keys_dir),
                '--allow-untrusted',
                '--sign', str(sign_key.resolve()),
                '--output', str(tmp_adb),
            ]
            if use_prev:
                cmd.extend(['-x', str(adb)])
            cmd.extend(mkndx_args)
            subprocess.run(cmd, cwd=apks_dir, stdout=subprocess.DEVNULL, check=True)
            if not tmp_adb.is_file() or tmp_adb.stat().st_size == 0:
                raise RuntimeError(f'apk mkndx produced empty index in {package_dir}')
            os.replace(tmp_adb, adb)
            max_mtime_ns = max(st.st_mtime_ns for st in existing_stats.values())
            if adb.stat().st_mtime_ns < max_mtime_ns:
                os.utime(adb, ns=(max_mtime_ns, max_mtime_ns))
            _write_text_atomic(manifest_file, manifest_text)
        return True


def _read_producers_ledger(package_dir: Path) -> dict[str, dict]:
    """Read package -> producer ownership map from .repo-producers.json."""
    ledger_path = package_dir / PRODUCERS_LEDGER_NAME
    if not ledger_path.is_file():
        return {}
    try:
        data = json.loads(ledger_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f'Corrupt producer ledger {ledger_path}: {exc}') from exc
    if not isinstance(data, dict):
        raise RuntimeError(f'Invalid producer ledger format in {ledger_path}')
    pkgs = data.get('packages')
    return dict(pkgs) if isinstance(pkgs, dict) else {}


def _write_producers_ledger(package_dir: Path, producers: dict[str, dict]) -> None:
    payload = {
        'schema_version': 1,
        'packages': dict(sorted(producers.items())),
    }
    _write_text_atomic(
        package_dir / PRODUCERS_LEDGER_NAME,
        json.dumps(payload, indent=2, sort_keys=True) + '\n',
        mode=0o644,
    )


def _validate_producer_ownership(
    producers: dict[str, dict],
    pkg_name: str,
    track: str,
    source: str,
) -> None:
    if track not in VALID_TRACKS:
        raise ValueError(f'Invalid producer track {track!r}; expected one of {sorted(VALID_TRACKS)}')
    existing = producers.get(pkg_name)
    if not existing:
        return
    existing_track = str(existing.get('track', ''))
    existing_source = str(existing.get('source', ''))
    if existing_track and existing_track != track:
        raise RuntimeError(
            f"Cross-track producer conflict for package '{pkg_name}': "
            f"existing track={existing_track!r} ({existing_source!r}) vs incoming track={track!r} ({source!r})"
        )
    if (
        existing_source
        and source
        and existing_source != 'userspace-seed'
        and source != 'userspace-seed'
        and existing_source != source
    ):
        raise RuntimeError(
            f"Producer source conflict for package '{pkg_name}' on track '{track}': "
            f"existing source={existing_source!r} vs incoming source={source!r}"
        )


def _verify_apk_files_signed(host_apk: Path, pub_key: Path, apk_paths: list[Path]) -> None:
    if not apk_paths:
        return
    with tempfile.TemporaryDirectory(prefix='apk-sig-verify.') as td:
        keys_dir = Path(td)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        _verify_signed_apk_files(host_apk, keys_dir, apk_paths)


def write_abi_stamps(pkg_info: Path, base: str, info: dict, private: str) -> None:
    version = _package_abi(info).lstrip('-')
    provides = info.get('provides') or []
    versioned = {entry.split('=', 1)[0] for entry in provides if '=' in entry}
    aliases = {entry for entry in provides if '=' not in entry
               and entry + ('-' if entry[-1:].isdigit() else '') + version in versioned}
    aliases -= {base, info['name']}
    alias_file = pkg_info / f'{base}.version.aliases'
    previous = set(alias_file.read_text().split()) if alias_file.is_file() else set()
    current = aliases if version else set()
    for name in sorted(previous | current | {base}):
        path = pkg_info / f'{name}.version'
        value = version if name == base or name in current else ''
        if value or path.exists():
            _write_text_atomic(path, value + '\n')
    if current or alias_file.exists():
        _write_text_atomic(alias_file, ' '.join(sorted(current)) + '\n')
    _write_text_atomic(pkg_info / f'{base}.sonames',
                       '\n'.join(sorted(entry for entry in provides if entry.startswith('so:'))) + '\n')
    _write_text_atomic(pkg_info / f'{base}.private', private)


def private_abi(info: dict, inventory: Path) -> str:
    if inventory.is_file():
        files = json.loads(inventory.read_text())['files']
        if any(os.path.dirname(path) not in ('/usr/lib', '/usr/lib64')
               and '.so' in (item.get('soname') or os.path.basename(path))
               for path, item in files.items()):
            return f"{info['name']}={info['version']}\n"
    return ''


def publish_apks(
    repo: Path,
    package_dir: Path,
    lock_file: Path,
    apk_specs: list[tuple[str, Path, Path]],
    dev_hash_specs: list[tuple[Path, Path]] | None = None,
    auto_index: bool = False,
    sign_key: Path | None = None,
    pub_key: Path | None = None,
    track: str = 'userspace',
    source: str = '',
    verify_signatures: bool = True,
    abi_pkg_info_dir: Path | None = None,
    abi_payloads: dict[str, Path] | None = None,
) -> bool:
    """Atomically publish a batch of staged APKs (and incremental packages.adb via mkndx -x).

    Enforces producer track/source ownership via .repo-producers.json under LOCK_EX.
    All expensive work (signature check, SHA-256 of newly staged APKs, .dev-hash calculation,
    and copying staged APKs onto package_dir's filesystem) runs OUTSIDE LOCK_EX.

    If verification or index generation fails, no final APK, stale APK, packages.adb,
    producer ledger, or .dev-hash is modified.
    """
    repo = repo.resolve()
    package_dir = package_dir.resolve()
    lock_file = lock_file.resolve()

    if not apk_specs:
        raise ValueError('publish-apks requires at least one --apk spec')
    if track not in VALID_TRACKS:
        raise ValueError(f'Invalid publish track {track!r}')
    if auto_index and (sign_key is None or pub_key is None):
        raise ValueError('publish-apks --auto-index requires both --sign-key and --pub-key')

    norm_specs: list[tuple[str, Path, Path]] = []
    seen_dests: set[str] = set()
    for base_name, staged_apk, dest_apk in apk_specs:
        staged_res = staged_apk.resolve()
        dest_res = dest_apk.resolve()
        if not staged_res.is_file() or staged_res.stat().st_size == 0:
            raise RuntimeError(f'Staged APK is missing or empty: {staged_res}')
        if dest_res.parent != package_dir or not dest_res.name.endswith('.apk'):
            raise ValueError(
                f'Destination APK {dest_res} must be a .apk directly inside package_dir {package_dir}'
            )
        if dest_res.name in seen_dests:
            raise ValueError(f'Duplicate destination APK in batch: {dest_res.name}')
        seen_dests.add(dest_res.name)
        norm_specs.append((base_name, staged_res, dest_res))

    # Phase 1 (OUTSIDE LOCK_EX): validate keys, verify staged APK signatures & metadata,
    # hash ONLY the newly staged APKs, compute dev-hash payloads, and stage copies.
    host_apk = find_host_apk(repo)
    pub_key_sha = ''
    sign_line = ''
    if auto_index:
        assert sign_key is not None and pub_key is not None
        pub_key_sha = native_seed.sha256_file(pub_key)
        sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}'

    if verify_signatures and pub_key is not None:
        _verify_apk_files_signed(host_apk, pub_key, [s for _, s, _ in norm_specs])

    staged_info: dict[str, dict] = {}
    for _, staged_res, dest_res in norm_specs:
        info = (_adbdump_json(host_apk, staged_res).get('info') or {})
        pkg_name = str(info.get('name') or '')
        pkg_ver = str(info.get('version') or '')
        if not pkg_name or not pkg_ver:
            raise RuntimeError(f'Unable to parse APK name/version from {staged_res}')
        if dest_res.name != f'{pkg_name}-{pkg_ver}.apk':
            raise ValueError(f'APK name/version {pkg_name}-{pkg_ver} does not match destination {dest_res.name}')
        staged_info[dest_res.name] = info

    abi_updates = []
    if abi_pkg_info_dir is not None:
        for base, _, dest in norm_specs:
            info = staged_info[dest.name]
            payload = (abi_payloads or {})[base]
            inv = payload / 'usr/lib/apk/packages' / (info['name'] + '.elf.json')
            abi_updates.append((base, info, private_abi(info, inv)))

    staged_sha: dict[str, str] = {
        dest_res.name: native_seed.sha256_file(staged_res)
        for _, staged_res, dest_res in norm_specs
    }
    dev_hash_contents: list[tuple[Path, str]] = [
        (out.resolve(), compute_idir_dev_hash(idir))
        for idir, out in (dev_hash_specs or [])
    ]

    package_dir.mkdir(parents=True, exist_ok=True)
    lock_file.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=package_dir, prefix='.pub-tmp.') as td:
        td_path = Path(td)
        apks_dir = td_path / 'apks'
        apks_dir.mkdir(parents=True, exist_ok=True)
        staged_copies: dict[str, Path] = {}
        for _, staged_res, dest_res in norm_specs:
            staged_copy = apks_dir / f'{dest_res.name}.staged'
            shutil.copyfile(staged_res, staged_copy)
            os.chmod(staged_copy, 0o644)
            staged_copies[dest_res.name] = staged_copy

        keys_dir = td_path / 'etc/apk/keys'
        if auto_index:
            assert pub_key is not None
            keys_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pub_key, keys_dir / 'public-key.pem')

        # Phase 2 (INSIDE LOCK_EX): ownership check + incremental manifest + mkndx -x + atomic commit.
        with lock_file.open('a') as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            producers = _read_producers_ledger(package_dir)
            for _, _, dest_res in norm_specs:
                pkg_name = staged_info[dest_res.name]['name']
                _validate_producer_ownership(producers, pkg_name, track, source)

            adb = package_dir / 'packages.adb'
            manifest_file = package_dir / '.repo-index.manifest'
            cached_entries, cached_sign_line = _read_repo_index_manifest(manifest_file)

            existing_stats: dict[str, os.stat_result] = {}
            with os.scandir(package_dir) as it:
                for entry in it:
                    if entry.name.endswith('.apk') and entry.is_file():
                        existing_stats[entry.name] = entry.stat()

            stale_names = _find_stale_apks(
                host_apk, package_dir, norm_specs, staged_info, existing_stats, cached_entries,
            )
            for _, _, dest_res in norm_specs:
                pkg_name = staged_info[dest_res.name]['name']
                prev_rec = producers.get(pkg_name)
                if prev_rec:
                    prev_fname = prev_rec.get('filename')
                    if isinstance(prev_fname, str) and prev_fname != dest_res.name and prev_fname in existing_stats:
                        stale_names.add(prev_fname)

            changed_specs: list[tuple[str, Path, Path]] = []
            for spec in norm_specs:
                _, _, dest_res = spec
                st = existing_stats.get(dest_res.name)
                cached = cached_entries.get(dest_res.name)
                if (
                    st is not None
                    and cached is not None
                    and cached[0] == st.st_size
                    and cached[1] == st.st_mtime_ns
                    and cached[2] == staged_sha[dest_res.name]
                ):
                    continue
                changed_specs.append(spec)
            changed_names = {dest.name for _, _, dest in changed_specs}

            new_entries: dict[str, tuple[int, int, str]] = {}
            untracked_changed: set[str] = set()
            unchanged_existing = sorted(
                name
                for name in existing_stats
                if name not in changed_names and name not in stale_names
            )
            for name in unchanged_existing:
                st = existing_stats[name]
                cached = cached_entries.get(name)
                if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
                    new_entries[name] = cached
                else:
                    new_entries[name] = (
                        st.st_size,
                        st.st_mtime_ns,
                        native_seed.sha256_file(package_dir / name),
                    )
                    untracked_changed.add(name)

            removed_from_manifest = set(cached_entries.keys()) - set(unchanged_existing) - changed_names
            need_index = auto_index and (
                bool(changed_specs)
                or bool(stale_names)
                or bool(untracked_changed)
                or bool(removed_from_manifest)
                or cached_sign_line != sign_line
                or not adb.is_file()
                or adb.stat().st_size == 0
            )

            tmp_adb: Path | None = None
            if need_index:
                assert sign_key is not None
                use_prev = (
                    adb.is_file()
                    and adb.stat().st_size > 0
                    and (cached_sign_line is None or cached_sign_line == sign_line)
                )
                all_logical_names = sorted([*unchanged_existing, *changed_names])
                mkndx_args: list[str] = []
                for name in all_logical_names:
                    if name in changed_names:
                        # Newly staged APK is already at apks_dir/<name>.staged; its non-matching
                        # filename guarantees apk mkndx -x never reuses a stale same-version entry.
                        mkndx_args.append(f'{name}.staged')
                    elif use_prev and name in untracked_changed:
                        arg_name = f'{name}.staged'
                        _link_or_copy(package_dir / name, apks_dir / arg_name)
                        mkndx_args.append(arg_name)
                    else:
                        _link_or_copy(package_dir / name, apks_dir / name)
                        mkndx_args.append(name)

                tmp_adb = td_path / 'packages.adb'
                cmd = [
                    str(host_apk), 'mkndx',
                    '--root', str(td_path),
                    '--keys-dir', str(keys_dir),
                    '--allow-untrusted',
                    '--sign', str(sign_key.resolve()),
                    '--output', str(tmp_adb),
                ]
                if use_prev:
                    cmd.extend(['-x', str(adb)])
                cmd.extend(mkndx_args)
                subprocess.run(cmd, cwd=apks_dir, stdout=subprocess.DEVNULL, check=True)
                if not tmp_adb.is_file() or tmp_adb.stat().st_size == 0:
                    raise RuntimeError(f'apk mkndx produced empty index in {package_dir}')

            producers = {name: rec for name, rec in producers.items()
                         if rec.get('filename') not in stale_names}
            for _, _, dest_res in norm_specs:
                info = staged_info[dest_res.name]
                pkg_name, pkg_ver = info['name'], info['version']
                effective_source = source or (producers.get(pkg_name) or {}).get('source', '')
                producers[pkg_name] = {
                    'track': track,
                    'source': effective_source,
                    'filename': dest_res.name,
                    'version': pkg_ver,
                    'sha256': staged_sha[dest_res.name],
                }
            _commit_apk_repo(
                package_dir, td_path, tmp_adb, new_entries, sign_line, producers,
                {dest.name: (staged_copies[dest.name], staged_sha[dest.name]) for _, _, dest in changed_specs},
                stale_names,
            )

            for base, info, private in abi_updates:
                write_abi_stamps(abi_pkg_info_dir, base, info, private)

            for out_path, content in dev_hash_contents:
                _write_text_atomic(out_path, content, mode=0o644)

    return True


def _commit_apk_repo(
    repo_dir: Path,
    staging_dir: Path,
    new_index: Path | None,
    entries: dict[str, tuple[int, int, str]],
    sign_line: str,
    producers: dict[str, dict],
    replacements: dict[str, tuple[Path, str]],
    stale_names: set[str],
) -> None:
    """Commit a staged APK batch under the write lock and restore it on error."""
    index = repo_dir / 'packages.adb'
    manifest = repo_dir / '.repo-index.manifest'
    paths = [repo_dir / name for name in sorted(replacements.keys() | stale_names)]
    paths.append(repo_dir / PRODUCERS_LEDGER_NAME)
    if new_index is not None:
        paths.extend((manifest, index))

    backup_dir = staging_dir / 'rollback'
    backup_dir.mkdir()
    backups: dict[Path, Path | None] = {}
    for path in paths:
        backup = None
        if path.exists():
            backup = backup_dir / path.name
            _link_or_copy(path, backup)
        backups[path] = backup

    # Publish the index last so an interrupted writer leaves no active index.
    if new_index is not None:
        index.unlink(missing_ok=True)
    try:
        for name, (staged, sha256) in replacements.items():
            dest = repo_dir / name
            os.replace(staged, dest)
            st = dest.stat()
            entries[name] = (st.st_size, st.st_mtime_ns, sha256)
        for name in sorted(stale_names):
            (repo_dir / name).unlink(missing_ok=True)
        _write_producers_ledger(repo_dir, producers)
        if new_index is not None:
            max_mtime_ns = max((entry[1] for entry in entries.values()), default=0)
            if new_index.stat().st_mtime_ns < max_mtime_ns:
                os.utime(new_index, ns=(max_mtime_ns, max_mtime_ns))
            _write_text_atomic(manifest, _format_repo_index_manifest(entries, sign_line))
            os.replace(new_index, index)
    except BaseException:
        # The old index is restored after all of its APKs and metadata.
        for path, backup in backups.items():
            if backup is None:
                path.unlink(missing_ok=True)
            else:
                os.rename(backup, path)
        raise


def remove_apks(
    repo: Path,
    package_dir: Path,
    lock_file: Path,
    pkg_names: list[str],
    *,
    track: str = 'userspace',
    source: str = '',
    auto_index: bool = True,
    sign_key: Path | None = None,
    pub_key: Path | None = None,
) -> bool:
    """Atomically remove owned APKs for a recipe under LOCK_EX and update/re-sign packages.adb."""
    repo = repo.resolve()
    package_dir = package_dir.resolve()
    lock_file = lock_file.resolve()
    if track not in VALID_TRACKS:
        raise ValueError(f'Invalid track {track!r}')
    target_names = {p.strip() for p in pkg_names if p and p.strip()}
    if not target_names or not package_dir.is_dir():
        return False
    if auto_index and (sign_key is None or pub_key is None):
        raise ValueError('remove_apks with auto_index=True requires sign_key and pub_key')

    host_apk = find_host_apk(repo)
    pub_key_sha = native_seed.sha256_file(pub_key) if pub_key is not None else ''
    sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}' if sign_key is not None else ''
    source_recipe = source.split(':', 1)[0] if source else ''

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)

        existing_apks = sorted(p for p in package_dir.glob('*.apk') if p.is_file())
        if not existing_apks:
            return False

        producers = _read_producers_ledger(package_dir)
        producer_by_file: dict[str, tuple[str, dict]] = {}
        for pname, pmeta in producers.items():
            fname = pmeta.get('filename')
            if isinstance(fname, str):
                producer_by_file[fname] = (pname, pmeta)

        stale_names: set[str] = set()
        removed_producer_keys: set[str] = set()
        for apk_path in existing_apks:
            fname = apk_path.name
            prod_entry = producer_by_file.get(fname)
            if prod_entry is not None:
                exact_name, pmeta = prod_entry
                p_track = pmeta.get('track', '')
                if p_track != track:
                    continue
                p_source = str(pmeta.get('source', '') or '')
                p_recipe = p_source.split(':', 1)[0] if p_source else ''
                if source_recipe and p_recipe and p_recipe != source_recipe:
                    continue
                matched = exact_name in target_names
                if not matched:
                    base_name = _apk_base_name(host_apk, apk_path)
                    matched = base_name in target_names if base_name else False
                if matched:
                    stale_names.add(fname)
                    removed_producer_keys.add(exact_name)
            else:
                if track != 'userspace':
                    continue
                base_name = _apk_base_name(host_apk, apk_path)
                if base_name and base_name in target_names:
                    stale_names.add(fname)

        if not stale_names:
            return False

        for k in removed_producer_keys:
            producers.pop(k, None)

        adb = package_dir / 'packages.adb'
        manifest_path = package_dir / '.repo-index.manifest'
        cached_entries, cached_sign_line = _read_repo_index_manifest(manifest_path)

        existing_stats: dict[str, os.stat_result] = {
            p.name: p.stat() for p in existing_apks if p.name not in stale_names
        }
        remaining_names = sorted(existing_stats.keys())
        new_entries: dict[str, tuple[int, int, str]] = {}
        untracked_changed: set[str] = set()
        for name in remaining_names:
            st = existing_stats[name]
            cached = cached_entries.get(name)
            if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
                new_entries[name] = cached
            else:
                new_entries[name] = (
                    st.st_size,
                    st.st_mtime_ns,
                    native_seed.sha256_file(package_dir / name),
                )
                untracked_changed.add(name)

        with tempfile.TemporaryDirectory(dir=package_dir, prefix='.native-remove.') as td:
            td_path = Path(td)
            tmp_adb: Path | None = None
            if auto_index and remaining_names:
                assert sign_key is not None and pub_key is not None
                apks_dir = td_path / 'apks'
                keys_dir = td_path / 'keys'
                apks_dir.mkdir()
                keys_dir.mkdir()
                shutil.copyfile(pub_key, keys_dir / pub_key.name)
                use_prev = (
                    adb.is_file()
                    and adb.stat().st_size > 0
                    and (cached_sign_line is None or cached_sign_line == sign_line)
                )
                mkndx_args: list[str] = []
                for name in remaining_names:
                    if use_prev and name in untracked_changed:
                        arg_name = f'{name}.staged'
                        _link_or_copy(package_dir / name, apks_dir / arg_name)
                        mkndx_args.append(arg_name)
                    else:
                        _link_or_copy(package_dir / name, apks_dir / name)
                        mkndx_args.append(name)

                tmp_adb = td_path / 'packages.adb'
                cmd = [
                    str(host_apk), 'mkndx',
                    '--root', str(td_path),
                    '--keys-dir', str(keys_dir),
                    '--allow-untrusted',
                    '--sign', str(sign_key.resolve()),
                    '--output', str(tmp_adb),
                ]
                if use_prev:
                    cmd.extend(['-x', str(adb)])
                cmd.extend(mkndx_args)
                subprocess.run(cmd, cwd=apks_dir, stdout=subprocess.DEVNULL, check=True)
                if not tmp_adb.is_file() or tmp_adb.stat().st_size == 0:
                    raise RuntimeError(f'apk mkndx produced empty index in {package_dir}')
                _verify_apk_files_signed(host_apk, pub_key, [tmp_adb])

            if auto_index and not remaining_names:
                backup_dir = td_path / 'rollback'
                backup_dir.mkdir()
                paths = [package_dir / name for name in sorted(stale_names)]
                paths.extend([package_dir / PRODUCERS_LEDGER_NAME, manifest_path, adb])
                backups: dict[Path, Path | None] = {}
                for path in paths:
                    backup = None
                    if path.exists():
                        backup = backup_dir / path.name
                        _link_or_copy(path, backup)
                    backups[path] = backup
                try:
                    adb.unlink(missing_ok=True)
                    for name in sorted(stale_names):
                        (package_dir / name).unlink(missing_ok=True)
                    _write_producers_ledger(package_dir, producers)
                    _write_text_atomic(manifest_path, _format_repo_index_manifest({}, sign_line))
                except BaseException:
                    for path, backup in backups.items():
                        if backup is None:
                            path.unlink(missing_ok=True)
                        else:
                            os.rename(backup, path)
                    raise
            else:
                _commit_apk_repo(
                    package_dir, td_path, tmp_adb, new_entries, sign_line, producers,
                    {}, stale_names,
                )

    return True


def import_track_apks(
    repo: Path,
    repo_dir: Path,
    lock_file: Path,
    track: str,
    entries: list[tuple[str, Path, str]],
    sign_key: Path,
    pub_key: Path,
    *,
    prune_missing_for_track: bool = False,
    keep_existing: bool = False,
    previous_uapi_sha256: str | None = None,
    held_lock=None,
) -> bool:
    """Idempotently import verified APKs for a track into the unified signed repo under LOCK_EX."""
    repo = repo.resolve()
    repo_dir = repo_dir.resolve()
    lock_file = lock_file.resolve()
    if track not in VALID_TRACKS:
        raise ValueError(f'Invalid track {track!r}')
    if not entries:
        raise ValueError('import_track_apks requires at least one APK entry')

    host_apk = find_host_apk(repo)
    pub_key_sha = native_seed.sha256_file(pub_key)
    sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}'

    # Outside LOCK_EX: verify signatures, inspect metadata, hash incoming APKs.
    resolved_entries: list[tuple[str, Path, str, str, str]] = []
    seen_pkgs: set[str] = set()
    seen_names: set[str] = set()
    src_paths: list[Path] = []
    for req_name, src_path, source_id in entries:
        sp = src_path.resolve()
        if not sp.is_file() or sp.stat().st_size == 0:
            raise FileNotFoundError(f'Missing or empty APK to import: {sp}')
        src_paths.append(sp)
    _verify_apk_files_signed(host_apk, pub_key, src_paths)

    for req_name, src_path, source_id in entries:
        sp = src_path.resolve()
        info = (_adbdump_json(host_apk, sp).get('info') or {})
        pkg_name = str(info.get('name') or '')
        pkg_ver = str(info.get('version') or '')
        if not pkg_name or not pkg_ver:
            raise RuntimeError(f'Unable to parse APK metadata from {sp}')
        if req_name and req_name != pkg_name:
            raise RuntimeError(f'APK name mismatch for {sp}: expected {req_name}, got {pkg_name}')
        if sp.name != f'{pkg_name}-{pkg_ver}.apk':
            raise ValueError(f'APK name/version {pkg_name}-{pkg_ver} does not match filename {sp.name}')
        if pkg_name in seen_pkgs or sp.name in seen_names:
            raise RuntimeError(f'Duplicate package in import batch: {pkg_name} ({sp.name})')
        seen_pkgs.add(pkg_name)
        seen_names.add(sp.name)
        resolved_entries.append((pkg_name, sp, source_id, pkg_ver, native_seed.sha256_file(sp)))

    repo_dir.mkdir(parents=True, exist_ok=True)
    lock_file.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=repo_dir, prefix='.imp-tmp.') as td:
        td_path = Path(td)
        apks_dir = td_path / 'apks'
        apks_dir.mkdir(parents=True, exist_ok=True)
        keys_dir = td_path / 'etc/apk/keys'
        keys_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')

        staged_copies: dict[str, Path] = {}
        for _, sp, _, _, _ in resolved_entries:
            dst_stage = apks_dir / f'{sp.name}.staged'
            shutil.copyfile(sp, dst_stage)
            os.chmod(dst_stage, 0o644)
            staged_copies[sp.name] = dst_stage

        with (lock_file.open('a') if held_lock is None else nullcontext(held_lock)) as lf:
            if held_lock is None:
                fcntl.flock(lf, fcntl.LOCK_EX)
            elif not os.path.samestat(os.fstat(lf.fileno()), lock_file.stat()):
                raise ValueError('Held lock does not belong to the APK repository')
            producers = _read_producers_ledger(repo_dir)
            for pkg_name, _, source_id, _, _ in resolved_entries:
                previous = producers.get(pkg_name, {})
                if (pkg_name == 'linux-uapi-headers' and track == 'userspace'
                    and source_id == 'package/devel/linux-uapi-headers'
                    and previous.get('track') == 'm2' and previous_uapi_sha256
                    and previous.get('sha256') == previous_uapi_sha256
                    and native_seed.sha256_file(repo_dir / previous['filename']) == previous_uapi_sha256):
                    continue
                _validate_producer_ownership(producers, pkg_name, track, source_id)
            if keep_existing:
                # Experimental M2 outputs retain ownership in their isolated repo.
                # Fill missing baselines without reverting the previous experiment.
                resolved_entries = [
                    entry for entry in resolved_entries
                    if not (repo_dir / producers.get(entry[0], {}).get('filename', '')).is_file()
                ]

            adb = repo_dir / 'packages.adb'
            manifest_file = repo_dir / '.repo-index.manifest'
            cached_entries, cached_sign_line = _read_repo_index_manifest(manifest_file)

            existing_stats: dict[str, os.stat_result] = {}
            with os.scandir(repo_dir) as it:
                for entry in it:
                    if entry.name.endswith('.apk') and entry.is_file():
                        existing_stats[entry.name] = entry.stat()

            stale_names: set[str] = set()
            pruned_pkgs: set[str] = set()
            for pkg_name, sp, _, _, _ in resolved_entries:
                prev = producers.get(pkg_name)
                if prev and prev.get('filename') and prev['filename'] != sp.name and prev['filename'] in existing_stats:
                    stale_names.add(prev['filename'])
            if prune_missing_for_track:
                for pkg_name, rec in list(producers.items()):
                    if rec.get('track') == track and pkg_name not in seen_pkgs:
                        pruned_pkgs.add(pkg_name)
                        fn = rec.get('filename')
                        if isinstance(fn, str) and fn in existing_stats:
                            stale_names.add(fn)

            changed_entries: list[tuple[str, Path, str, str, str]] = []
            producer_changed = bool(pruned_pkgs)
            for item in resolved_entries:
                pkg_name, sp, source_id, pkg_ver, sha = item
                st = existing_stats.get(sp.name)
                cached = cached_entries.get(sp.name)
                if (
                    st is None
                    or cached is None
                    or cached[0] != st.st_size
                    or cached[1] != st.st_mtime_ns
                    or cached[2] != sha
                ):
                    changed_entries.append(item)
                prev = producers.get(pkg_name)
                if not prev or prev.get('track') != track or prev.get('filename') != sp.name or prev.get('sha256') != sha or (
                    source_id and prev.get('source') != source_id
                ):
                    producer_changed = True

            changed_names = {item[1].name for item in changed_entries}
            new_entries: dict[str, tuple[int, int, str]] = {}
            untracked_changed: set[str] = set()
            unchanged_existing = sorted(
                name
                for name in existing_stats
                if name not in changed_names and name not in stale_names
            )
            for name in unchanged_existing:
                st = existing_stats[name]
                cached = cached_entries.get(name)
                if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
                    new_entries[name] = cached
                else:
                    new_entries[name] = (
                        st.st_size,
                        st.st_mtime_ns,
                        native_seed.sha256_file(repo_dir / name),
                    )
                    untracked_changed.add(name)

            removed_from_manifest = set(cached_entries.keys()) - set(unchanged_existing) - changed_names
            need_index = (
                bool(changed_entries)
                or bool(stale_names)
                or bool(untracked_changed)
                or bool(removed_from_manifest)
                or cached_sign_line != sign_line
                or not adb.is_file()
                or adb.stat().st_size == 0
            )
            if not need_index and not producer_changed:
                return False

            tmp_adb: Path | None = None
            if need_index:
                use_prev = (
                    adb.is_file()
                    and adb.stat().st_size > 0
                    and (cached_sign_line is None or cached_sign_line == sign_line)
                )
                all_logical_names = sorted([*unchanged_existing, *changed_names])
                mkndx_args: list[str] = []
                for name in all_logical_names:
                    if name in changed_names:
                        mkndx_args.append(f'{name}.staged')
                    elif use_prev and name in untracked_changed:
                        arg_name = f'{name}.staged'
                        _link_or_copy(repo_dir / name, apks_dir / arg_name)
                        mkndx_args.append(arg_name)
                    else:
                        _link_or_copy(repo_dir / name, apks_dir / name)
                        mkndx_args.append(name)

                tmp_adb = td_path / 'packages.adb'
                cmd = [
                    str(host_apk), 'mkndx',
                    '--root', str(td_path),
                    '--keys-dir', str(keys_dir),
                    '--allow-untrusted',
                    '--sign', str(sign_key.resolve()),
                    '--output', str(tmp_adb),
                ]
                if use_prev:
                    cmd.extend(['-x', str(adb)])
                cmd.extend(mkndx_args)
                subprocess.run(cmd, cwd=apks_dir, stdout=subprocess.DEVNULL, check=True)
                if not tmp_adb.is_file() or tmp_adb.stat().st_size == 0:
                    raise RuntimeError(f'apk mkndx produced empty index in {repo_dir}')

            for pruned in pruned_pkgs:
                producers.pop(pruned, None)
            for pkg_name, sp, source_id, pkg_ver, sha in resolved_entries:
                effective_source = source_id or (producers.get(pkg_name) or {}).get('source', '')
                producers[pkg_name] = {
                    'track': track,
                    'source': effective_source,
                    'filename': sp.name,
                    'version': pkg_ver,
                    'sha256': sha,
                }
            _commit_apk_repo(
                repo_dir, td_path, tmp_adb, new_entries, sign_line, producers,
                {sp.name: (staged_copies[sp.name], sha) for _, sp, _, _, sha in changed_entries},
                stale_names,
            )
    return True


def _lookup_packageinfo_sources(packageinfo_path: Path) -> dict[str, str]:
    """Map package name -> 'package/<subdir>' (or 'package/<subdir>:<variant>') from .packageinfo."""
    mapping: dict[str, str] = {}
    if not packageinfo_path.is_file():
        return mapping
    cur_src = ''
    cur_pkg = ''
    cur_variant = ''
    for raw in packageinfo_path.read_text(errors='replace').splitlines():
        if raw.startswith('Source-Makefile:'):
            if cur_pkg and cur_src:
                mapping[cur_pkg] = f'{cur_src}:{cur_variant}' if cur_variant else cur_src
            mk = raw.split(':', 1)[1].strip()
            cur_src = mk[:-len('/Makefile')] if mk.endswith('/Makefile') else mk
            cur_pkg = ''
            cur_variant = ''
        elif raw.startswith('Package:'):
            if cur_pkg and cur_src:
                mapping[cur_pkg] = f'{cur_src}:{cur_variant}' if cur_variant else cur_src
            cur_pkg = raw.split(':', 1)[1].strip()
            cur_variant = ''
        elif raw.startswith('Build-Variant:'):
            cur_variant = raw.split(':', 1)[1].strip()
    if cur_pkg and cur_src:
        mapping[cur_pkg] = f'{cur_src}:{cur_variant}' if cur_variant else cur_src
    return mapping


def import_m2_to_repo(
    repo: Path,
    m2_dir: Path,
    repo_dir: Path,
    sign_key: Path,
    pub_key: Path,
    *,
    keep_existing: bool = False,
    bootstrap_uapi: bool = False,
) -> bool:
    """Verify all M2 APK digests and import the packages owned by M2."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    repo_dir = repo_dir.resolve()
    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_repo_dir = m2_dir / 'repo'
    if not m2_manifest_path.is_file():
        raise FileNotFoundError(f'Missing frozen M2 manifest: {m2_manifest_path}')
    m2_manifest = json.loads(m2_manifest_path.read_text())
    if native_seed.sha256_file(pub_key) != m2_manifest.get('public_key_sha256'):
        raise RuntimeError(f'Public key {pub_key} does not match frozen M2 public_key_sha256')
    apks_map = m2_manifest.get('apks') or {}
    if len(apks_map) != 32:
        raise RuntimeError(f'Expected 32 frozen M2 APKs, got {len(apks_map)}')

    entries: list[tuple[str, Path, str]] = []
    for fname, expected_sha in sorted(apks_map.items()):
        ap = m2_repo_dir / fname
        if not ap.is_file():
            raise FileNotFoundError(f'Missing frozen M2 APK: {ap}')
        actual_sha = native_seed.sha256_file(ap)
        if actual_sha != expected_sha:
            raise RuntimeError(f'Frozen M2 APK SHA-256 mismatch for {fname}: {actual_sha} != {expected_sha}')
        if bootstrap_uapi or not fname.startswith('linux-uapi-headers-'):
            entries.append(('', ap, 'm2'))

    return import_track_apks(
        repo=repo,
        repo_dir=repo_dir,
        lock_file=repo_dir / '.repo-index.flock',
        track='m2',
        entries=entries,
        sign_key=sign_key,
        pub_key=pub_key,
        keep_existing=keep_existing,
    )


def import_m3_root_closure_to_repo(
    repo: Path,
    m3_dir: Path,
    repo_dir: Path,
    sign_key: Path,
    pub_key: Path,
    packageinfo_path: Path | None = None,
) -> dict:
    """One-time migration import of ONLY the signed tool closure needed to assemble native-root."""
    repo = repo.resolve()
    m3_dir = m3_dir.resolve()
    repo_dir = repo_dir.resolve()
    m3_manifest_path = m3_dir / M3_MANIFEST_NAME
    m3_repo_dir = m3_dir / M3_REPO_NAME
    if not m3_manifest_path.is_file() or not m3_repo_dir.is_dir():
        raise FileNotFoundError(f'Missing accepted M3 manifest or repo under {m3_dir}')
    m3_manifest = json.loads(m3_manifest_path.read_text())
    installed = m3_manifest.get('installed_packages') or {}
    m2_pkgs = set((m3_manifest.get('m2_packages') or {}).keys())
    tool_pkgs = sorted(p for p in installed if p not in m2_pkgs)
    forbidden = [p for p in tool_pkgs if _is_m3_forbidden(p)]
    if forbidden:
        raise RuntimeError(f'Forbidden package(s) in M3 tool closure: {forbidden}')

    pkginfo = packageinfo_path or (repo / DEFAULT_NATIVE_WORK_REL / 'tmp/.packageinfo')
    source_map = _lookup_packageinfo_sources(pkginfo)

    entries: list[tuple[str, Path, str]] = []
    for pkg in tool_pkgs:
        ver = installed[pkg]
        fname = f'{pkg}-{ver}.apk'
        ap = m3_repo_dir / fname
        if not ap.is_file():
            raise FileNotFoundError(f'Missing M3 root tool APK: {ap}')
        src_id = source_map.get(pkg, 'userspace-seed')
        entries.append((pkg, ap, src_id))

    updated = import_track_apks(
        repo=repo,
        repo_dir=repo_dir,
        lock_file=repo_dir / '.repo-index.flock',
        track='userspace',
        entries=entries,
        sign_key=sign_key,
        pub_key=pub_key,
        prune_missing_for_track=False,
    )
    return {
        'imported_count': len(entries),
        'updated': updated,
        'packages': tool_pkgs,
    }


def sync_repo_metadata_to_workspace(
    repo: Path,
    repo_dir: Path,
    lock_file: Path,
    work_dir: Path,
) -> int:
    """Recover ABI, .provides, .elf.json, and .dev-hash in work_dir from actual APKs in unified repo."""
    repo = repo.resolve()
    repo_dir = repo_dir.resolve()
    lock_file = lock_file.resolve()
    work_dir = work_dir.resolve()
    pkg_info_dir = work_dir / 'staging_dir/pkginfo'
    staging_root = work_dir / 'staging_root'
    meta_cache_path = work_dir / '.repo-metadata.json'

    pkg_info_dir.mkdir(parents=True, exist_ok=True)
    (staging_root / 'usr/lib/apk/packages').mkdir(parents=True, exist_ok=True)
    (staging_root / 'stamp').mkdir(parents=True, exist_ok=True)

    host_apk = find_host_apk(repo)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf, tempfile.TemporaryDirectory(prefix='repo-metadata-keys.') as td:
        fcntl.flock(lf, fcntl.LOCK_SH)
        keys_dir = Path(td)
        shutil.copyfile(native_host_root(repo) / 'keys/public-key.pem', keys_dir / 'public-key.pem')
        indexed = verify_signed_apk_repo(host_apk, repo_dir, keys_dir)
        index_info = {f"{p['name']}-{p['version']}.apk": p for p in indexed['packages']}
        apk_hashes = {f"{p['name']}-{p['version']}.apk": p['hashes'] for p in indexed['packages']}
        apks = [repo_dir / name for name in sorted(apk_hashes)]
        preferred_abis: dict[str, dict] = {}
        legacy_apks: set[str] = set()
        for info in indexed['packages']:
            package = info['name']
            base = _strip_abi_suffix(package, _package_abi(info))
            preferred = preferred_abis.get(base)
            if preferred is None:
                preferred_abis[base] = info
                continue
            if _compare_apk_versions(host_apk, info['version'], preferred['version']) != '<':
                preferred_abis[base] = info
                info = preferred
            legacy_apks.add(f"{info['name']}-{info['version']}.apk")
        prev_schema = 0
        prev_cache: dict[str, dict] = {}
        if meta_cache_path.is_file():
            try:
                raw_cache = json.loads(meta_cache_path.read_text())
                prev_schema = int(raw_cache.get('schema_version', 0))
                if prev_schema == 2:
                    prev_cache = raw_cache.get('apks', {})
            except (OSError, ValueError, json.JSONDecodeError):
                prev_cache = {}

        to_extract: list[str] = []
        new_cache: dict[str, dict] = {}
        for ap in apks:
            st = ap.stat()
            cached = prev_cache.get(ap.name)
            if (
                isinstance(cached, dict)
                and cached.get('size') == st.st_size
                and cached.get('mtime_ns') == st.st_mtime_ns
                and cached.get('index_hashes') == apk_hashes[ap.name]
                and cached.get('legacy_abi', False) == (ap.name in legacy_apks)
                and 'direct_so' in cached
                and 'private_abi' in cached
                and isinstance(cached.get('base_name'), str)
                and (
                    not is_dev_package(cached['base_name'])
                    or f"{cached['base_name']}.dev-hash" in cached.get('expected_files', ())
                )
                and all((pkg_info_dir / rel).is_file() for rel in cached.get('expected_files', []))
            ):
                new_cache[ap.name] = cached
            else:
                to_extract.append(ap.name)

        if to_extract or prev_schema != 2 or set(prev_cache.keys()) != {ap.name for ap in apks}:
            if to_extract:
                extracted = _seed_apk_repo_metadata(
                    host_apk, repo_dir, to_extract, pkg_info_dir, staging_root,
                    write_provides=False, keys_dir=keys_dir, legacy_apks=frozenset(legacy_apks),
                )
                for name in to_extract:
                    ap = repo_dir / name
                    st = ap.stat()
                    meta = extracted[name]
                    new_cache[name] = {
                        'size': st.st_size,
                        'mtime_ns': st.st_mtime_ns,
                        'index_hashes': apk_hashes[name],
                        **meta,
                    }

            # Compute transitive .provides closure across APK depends (matching include/package-pack.mk).
            name_to_apks: dict[str, list[str]] = {}
            for apk_name, meta in new_cache.items():
                for pname in meta.get('provides_names', ()):
                    name_to_apks.setdefault(pname, []).append(apk_name)

            transitive_so: dict[str, set[str]] = {
                apk_name: set(meta.get('direct_so', ()))
                for apk_name, meta in new_cache.items()
            }
            changed = True
            while changed:
                changed = False
                for apk_name, meta in new_cache.items():
                    cur_set = transitive_so[apk_name]
                    before = len(cur_set)
                    for dep in meta.get('depends', ()):
                        for dep_apk in name_to_apks.get(dep, ()):
                            cur_set.update(transitive_so[dep_apk])
                    if len(cur_set) != before:
                        changed = True

            for apk_name, meta in new_cache.items():
                so_list = sorted(transitive_so[apk_name])
                provides_content = ('\n'.join(so_list) + '\n') if so_list else ''
                for pname in meta.get('provides_names', ()):
                    _write_text_atomic(pkg_info_dir / f'{pname}.provides', provides_content)

        for filename, meta in new_cache.items():
            if not meta['legacy_abi']:
                write_abi_stamps(pkg_info_dir, meta['base_name'], index_info[filename], meta['private_abi'])
        removed_bases = {meta['base_name'] for meta in prev_cache.values()} - {
            meta['base_name'] for meta in new_cache.values()
        }
        for base in sorted(removed_bases):
            write_abi_stamps(pkg_info_dir, base, {'name': base}, '')

        _write_text_atomic(
            meta_cache_path,
            json.dumps({'schema_version': 2, 'apks': dict(sorted(new_cache.items()))}, indent=2, sort_keys=True) + '\n',
        )
        return len(to_extract)


def _apk_header_paths(host_apk: Path, apk: Path) -> list[str]:
    paths = _adbdump_json(host_apk, apk)['paths']
    return sorted(f'{entry["name"]}/{item["name"]}' for entry in paths
                  if entry.get('name', '').startswith('usr/include')
                  for item in entry.get('files', []))


def assemble_native_root(
    repo: Path,
    m2_dir: Path,
    repo_dir: Path,
    root_dir: Path,
    manifest_path: Path,
    *,
    extra_root_packages: list[str] | None = None,
    force: bool = False,
) -> dict:
    """Assemble or refresh build_dir/native-root/ strictly from the unified signed repo."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    repo_dir = repo_dir.resolve()
    root_dir = root_dir.resolve()
    manifest_path = manifest_path.resolve()

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    pub_key = native_host_root(repo) / 'keys/public-key.pem'
    lock_file = repo_dir / '.repo-index.flock'
    for req in (m2_manifest_path, m2_root_dir, pub_key, repo_dir / 'packages.adb'):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for native-root assembly: {req}')

    host_apk = find_host_apk(repo)
    m2_manifest = json.loads(m2_manifest_path.read_text())
    pub_sha = native_seed.sha256_file(pub_key)
    if pub_sha != m2_manifest.get('public_key_sha256'):
        raise RuntimeError(f'Public key {pub_key} does not match frozen M2 public_key_sha256')

    prev_extras: list[str] = []
    prev_manifest: dict | None = None
    if manifest_path.is_file():
        try:
            prev_manifest = json.loads(manifest_path.read_text())
            prev_extras = list(prev_manifest.get('extra_root_packages') or [])
        except (OSError, ValueError):
            prev_manifest = None
            prev_extras = []
    merged_extras = sorted(set(prev_extras) | {p for p in (extra_root_packages or []) if p})

    m2_install_names = builder_m2_packages(m2_manifest)
    core_install_names = sorted(set(CORE_ROOT_PACKAGES) | set(merged_extras))
    all_root_names = sorted(set(m2_install_names) | set(core_install_names))
    for pkg in core_install_names:
        if _is_m3_forbidden(pkg):
            raise RuntimeError(f'Forbidden package in native-root install list: {pkg}')

    root_dir.parent.mkdir(parents=True, exist_ok=True)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        index_path = repo_dir / 'packages.adb'
        if not index_path.is_file():
            raise RuntimeError(f'Unified repo missing packages.adb: {index_path}')

        with tempfile.TemporaryDirectory(prefix='native-root-keys.') as kd:
            kd_path = Path(kd)
            shutil.copyfile(pub_key, kd_path / 'public-key.pem')
            res_idx = subprocess.run(
                [str(host_apk), 'verify', '--keys-dir', str(kd_path), str(index_path)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
            )
            if res_idx.returncode != 0:
                raise RuntimeError(f'Unified repo index signature verification failed:\n{res_idx.stdout}')

            indexed_pkgs = {
                p['name']: p for p in _adbdump_json(host_apk, index_path)['packages']
            }
            m2_repo_versions = _repo_pkg_versions(host_apk, m2_dir / 'repo')

            pinned_specs: list[str] = []
            expected_versions: dict[str, str] = {}
            installed_apks: dict[str, dict] = {}
            apks_to_verify: list[Path] = []
            for pkg in all_root_names:
                if pkg not in indexed_pkgs:
                    raise RuntimeError(f'Unified repo {repo_dir} missing required root package: {pkg}')
                ver = indexed_pkgs[pkg]['version']
                if pkg != 'linux-uapi-headers' and pkg in m2_install_names and m2_repo_versions.get(pkg) and ver != m2_repo_versions[pkg]:
                    raise RuntimeError(
                        f'Unified repo M2 package version mismatch for {pkg}: {ver} != {m2_repo_versions[pkg]}'
                    )
                apk_fname = f'{pkg}-{ver}.apk'
                apk_path = repo_dir / apk_fname
                if not apk_path.is_file():
                    raise RuntimeError(f'Unified repo missing APK file {apk_path}')
                apks_to_verify.append(apk_path)
                pinned_specs.append(f'{pkg}={ver}')
                expected_versions[pkg] = ver
                installed_apks[pkg] = {
                    'filename': apk_fname,
                    'version': ver,
                    'sha256': native_seed.sha256_file(apk_path),
                }
                if pkg != 'linux-uapi-headers' and pkg in m2_install_names:
                    if installed_apks[pkg]['sha256'] != m2_manifest['apks'].get(apk_fname):
                        raise RuntimeError(f'Unified repo M2 APK does not match selected toolchain: {apk_fname}')

            res_apks = subprocess.run(
                [str(host_apk), 'verify', '--keys-dir', str(kd_path), *map(str, apks_to_verify)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
            )
            if res_apks.returncode != 0:
                raise RuntimeError(f'Unified repo root APK signature verification failed:\n{res_apks.stdout}')
            rebuilt = _index_apk_files(host_apk, kd_path, apks_to_verify)
            if {p['name']: p for p in rebuilt['packages']} != {p: indexed_pkgs[p] for p in all_root_names}:
                raise RuntimeError(f'Unified repo {repo_dir}: signed index does not match root APK contents')

        # If existing root already matches identical APK digests and passes verification, keep generation_id.
        if (
            not force
            and prev_manifest is not None
            and root_dir.is_dir()
            and prev_manifest.get('installed_apks') == installed_apks
            and prev_manifest.get('extra_root_packages') == merged_extras
        ):
            errs = verify_native_root(root_dir, manifest_path, m2_dir=m2_dir, repo=repo, check_apk_audit=False)
            if not errs:
                return prev_manifest

        staging = Path(tempfile.mkdtemp(dir=root_dir.parent, prefix='.native-root.staging.'))
        try:
            for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
                (staging / rel).mkdir(parents=True, exist_ok=True)
            os.chmod(staging / 'tmp', 0o1777)
            os.symlink('usr/bin', staging / 'bin')
            os.symlink('usr/sbin', staging / 'sbin')
            os.symlink('usr/lib', staging / 'lib')
            os.symlink('usr/lib', staging / 'lib64')
            os.symlink('lib', staging / 'usr/lib64')

            shutil.copyfile(pub_key, staging / 'etc/apk/keys/public-key.pem')
            os.chmod(staging / 'etc/apk/keys/public-key.pem', 0o644)

            cmd = [
                'unshare', '--user', '--map-root-user', '--net', '--',
                str(host_apk),
                '--root', str(staging.resolve()),
                '--initdb',
                '--arch', 'x86_64',
                '--keys-dir', str((staging / 'etc/apk/keys').resolve()),
                '--no-network',
                '--no-cache',
                '--no-logfile',
                '--repositories-file', '/dev/null',
                '--repository', f'file://{index_path.resolve()}',
                'add', '--no-scripts',
                *pinned_specs,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if res.returncode != 0:
                raise RuntimeError(f'native-root apk add failed (exit {res.returncode}):\n{res.stdout}')

            etc_apk = staging / 'etc/apk'
            for item in list(etc_apk.iterdir()):
                if item.name not in ('arch', 'world', 'keys'):
                    _rm_tree(item)

            world_path = etc_apk / 'world'
            m2_set = set(m2_install_names) - {'linux-uapi-headers'}
            new_world_lines: list[str] = []
            for raw_line in world_path.read_text().splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                pkg_base = line.split('=', 1)[0]
                new_world_lines.append(line if pkg_base in m2_set else pkg_base)
            world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
            os.chmod(world_path, 0o644)

            applied_alts = _apply_bootstrap_base_files(staging)

            installed_db = staging / 'usr/lib/apk/db/installed'
            installed = parse_apk_installed_db(installed_db)
            extra_pkgs = sorted(set(installed.keys()) - set(expected_versions.keys()))
            missing_pkgs = sorted(set(expected_versions.keys()) - set(installed.keys()))
            bad_vers = sorted(
                f'{p}: got {installed[p]}, expected {expected_versions[p]}'
                for p in expected_versions
                if p in installed and installed[p] != expected_versions[p]
            )
            forbidden_pkgs = sorted(p for p in installed if _is_m3_forbidden(p))
            if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
                raise RuntimeError(
                    f'native-root installed DB mismatch: extra={extra_pkgs} '
                    f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
                )

            uapi = dict(installed_apks['linux-uapi-headers'])
            uapi['files'] = _apk_header_paths(host_apk, repo_dir / uapi['filename'])
            m2_uapi = f"linux-uapi-headers-{m2_repo_versions['linux-uapi-headers']}.apk"
            uapi['m2_files'] = _apk_header_paths(host_apk, m2_dir / 'repo' / m2_uapi)
            file_errors = audit_bootstrap_root_files(staging, m2_root_dir, uapi)
            if file_errors:
                raise RuntimeError('native-root Plan A whitelist audit failed:\n  ' + '\n  '.join(file_errors))

            expected_added = _expected_wave1_audit_added_paths(staging, applied_alts)
            audit_errs, audit_evidence = audit_apk_root(host_apk, staging, expected_added)
            if audit_errs:
                raise RuntimeError('native-root apk audit failed:\n  ' + '\n  '.join(audit_errs))

            sh_path = staging / 'bin/sh'
            bash_path = staging / 'usr/bin/bash'
            if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
                raise RuntimeError('/bin/sh does not resolve to /usr/bin/bash in assembled native-root')

            priv_keys = native_seed._scan_for_private_keys(staging)
            if priv_keys:
                raise RuntimeError(f'Private keys found inside assembled native-root: {priv_keys}')

            tree_sha = native_seed.compute_tree_sha256(staging)
            generation_id = f'root-{tree_sha[:16]}'
            manifest = {
                'schema_version': 2,
                'kind': 'native-root',
                'generation_id': generation_id,
                'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'root_dir': str(root_dir),
                'repo_dir': str(repo_dir),
                'repo_index_sha256': native_seed.sha256_file(index_path),
                'root_tree_sha256': tree_sha,
                'public_key_sha256': pub_sha,
                'm2_generation_id': m2_manifest.get('generation_id'),
                'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
                'm2_packages': {p: expected_versions[p] for p in sorted(m2_set)},
                'uapi': uapi,
                'core_packages': {p: expected_versions[p] for p in sorted(CORE_ROOT_PACKAGES)},
                'extra_root_packages': merged_extras,
                'installed_packages': dict(sorted(installed.items())),
                'installed_apks': dict(sorted(installed_apks.items())),
                'applied_alternatives': [[a, b] for a, b in applied_alts],
                'apk_audit': audit_evidence,
            }

            # If refreshed content produces the exact same tree hash & installed APKs as existing root,
            # preserve existing generation and skip swapping unnecessarily when not forced;
            # even when swapped, generation_id is content-addressed so unchanged content keeps identical generation_id.
            backup = Path(tempfile.mkdtemp(dir=root_dir.parent, prefix='.native-root-backup.'))
            touched: list[tuple[Path, Path]] = []
            try:
                next_manifest = backup / manifest_path.name
                _write_text_atomic(next_manifest, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
                old_root = backup / root_dir.name
                if root_dir.exists():
                    os.replace(root_dir, old_root)
                touched.append((root_dir, old_root))
                os.replace(staging, root_dir)
                old_manifest = backup / (manifest_path.name + '.old')
                if manifest_path.exists():
                    os.replace(manifest_path, old_manifest)
                touched.append((manifest_path, old_manifest))
                os.replace(next_manifest, manifest_path)
            except BaseException:
                for live_path, old_path in reversed(touched):
                    _rm_tree(live_path)
                    if old_path.exists():
                        os.replace(old_path, live_path)
                _rm_tree(backup)
                raise
            _rm_tree(backup)
            return manifest
        except BaseException:
            if staging.exists():
                _rm_tree(staging)
            raise


def verify_native_root(
    root_dir: Path,
    manifest_path: Path,
    m2_dir: Path | None = None,
    repo: Path | None = None,
    check_tree_hash: bool = True,
    check_apk_audit: bool = True,
) -> list[str]:
    """Read-only verification of unified build_dir/native-root/ and native-root.manifest.json."""
    errors: list[str] = []
    root_dir = root_dir.resolve()
    manifest_path = manifest_path.resolve()

    if not manifest_path.is_file():
        return [f'Missing native-root manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing native-root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid native-root manifest: {exc}']

    if manifest.get('kind') != 'native-root':
        errors.append(f"Unexpected manifest kind {manifest.get('kind')!r}, expected 'native-root'")
    if not str(manifest.get('generation_id', '')).startswith('root-'):
        errors.append(f"Invalid generation_id: {manifest.get('generation_id')!r}")

    for rel, target in (
        ('bin', 'usr/bin'),
        ('sbin', 'usr/sbin'),
        ('lib', 'usr/lib'),
        ('lib64', 'usr/lib'),
        ('usr/lib64', 'lib'),
    ):
        p = root_dir / rel
        if not p.is_symlink() or os.readlink(p) != target:
            errors.append(f'Expected symlink {rel} -> {target}')

    sh_path = root_dir / 'bin/sh'
    bash_path = root_dir / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        errors.append('/bin/sh does not resolve to /usr/bin/bash')

    for rel, expected in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        p = root_dir / rel
        if not p.is_file() or p.read_text() != expected:
            errors.append(f'Static /{rel} missing or does not match Contract A')

    if not (root_dir / 'etc/nsswitch.conf').is_file():
        errors.append('Missing /etc/nsswitch.conf inherited from M2 libc')

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk present in native-root')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    keys_dir = root_dir / 'etc/apk/keys'
    pub_key = keys_dir / 'public-key.pem'
    if not keys_dir.is_dir() or sorted(p.name for p in keys_dir.iterdir()) != ['public-key.pem']:
        errors.append('/etc/apk/keys must contain only public-key.pem')
    elif native_seed.sha256_file(pub_key) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against native-root manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('native-root installed APK DB does not match manifest')
        missing_core = sorted(set(CORE_ROOT_PACKAGES) - set(installed.keys()))
        if missing_core:
            errors.append(f'native-root missing required core package(s): {missing_core}')
        for pkg in installed:
            if _is_m3_forbidden(pkg):
                errors.append(f'Forbidden package installed in native-root: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            record_path = m2_dir / 'm2-manifest.json'
            if record_path.is_file():
                try:
                    toolchain = json.loads(record_path.read_text())
                except (OSError, ValueError) as error:
                    errors.append(f'Invalid selected M2 manifest: {error}')
                else:
                    if (manifest.get('m2_generation_id') != toolchain.get('generation_id')
                        or manifest.get('m2_root_tree_sha256') != toolchain.get('root_tree_sha256')):
                        errors.append('native-root is not assembled against the selected M2 generation')
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir, manifest.get('uapi')))
        else:
            errors.append(f'Missing M2 root for Plan A whitelist audit: {m2_root_dir}')

    if check_apk_audit:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk = find_host_apk(base_repo)
        applied_alts = [(a, b) for a, b in (manifest.get('applied_alternatives') or [])]
        expected_added = _expected_wave1_audit_added_paths(root_dir, applied_alts)
        audit_errs, _ = audit_apk_root(host_apk, root_dir, expected_added)
        errors.extend(audit_errs)

    if check_tree_hash:
        priv_keys = native_seed._scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside native-root: {priv_keys}')
        actual_sha = native_seed.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'native-root tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors


def prepare_workspace(
    repo: Path,
    m2_dir: Path,
    root_dir: Path,
    root_manifest: Path,
    repo_dir: Path,
    work_dir: Path,
    kernel_manifest: Path | None = None,
    m2_experimental: bool = False,
) -> None:
    """Daily workspace prep: idempotent M2/kernel import, native-root verification, metadata recovery."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    root_dir = root_dir.resolve()
    root_manifest = root_manifest.resolve()
    repo_dir = repo_dir.resolve()
    work_dir = work_dir.resolve()

    if m2_experimental:
        protected = [
            (repo / DEFAULT_UNIFIED_REPO_REL).resolve(),
            (repo / DEFAULT_NATIVE_WORK_REL).resolve(),
            native_host_root(repo),
            (repo / 'build_dir/kernel-tree').resolve(),
            m2_dir,
            root_dir,
        ]
        if kernel_manifest is not None:
            protected.append(kernel_manifest.resolve().parent)
        for output, other in ((repo_dir, work_dir), (work_dir, repo_dir)):
            if any(output.is_relative_to(path) or path.is_relative_to(output) for path in (*protected, other)):
                raise ValueError('NATIVE_ALLOW_M2_EXPERIMENTAL=1 requires isolated NATIVE_REPO_DIR and NATIVE_WORK_DIR')

    # Validate the root payload once before generating the dependency graph or
    # launching any package worker under the same checkout lock.
    errs = verify_native_root(root_dir, root_manifest, m2_dir=m2_dir, repo=repo, check_apk_audit=False)
    if errs:
        raise RuntimeError('native-root verification failed:\n  ' + '\n  '.join(errs))

    host_root = native_host_root(repo)
    sign_key = host_root / 'keys/private-key.pem'
    pub_key = host_root / 'keys/public-key.pem'
    for req in (sign_key, pub_key):
        if not req.is_file():
            raise FileNotFoundError(f'Missing native-host signing key: {req}')

    # 1. Idempotently import frozen M2 (32 APKs).
    import_m2_to_repo(repo, m2_dir, repo_dir, sign_key, pub_key, keep_existing=m2_experimental)

    # 2. If Track 1 kernel manifest is present, verify and idempotently import into unified repo.
    if kernel_manifest is not None and kernel_manifest.is_file():
        kt = _load_module('native_kernel_track', 'native-kernel-track.py')
        host_apk = find_host_apk(repo)
        manifest = kt.collect_and_verify_track1(
            repo, kernel_manifest.parent, sign_key, pub_key, host_apk, build_index=False, manifest_path=kernel_manifest,
        )
        kt.sync_track1_to_unified_repo(repo, manifest, repo_dir, sign_key, pub_key)

    # Recover ABI, .provides, .elf.json, and .dev-hash from actual unified repo APKs.
    sync_repo_metadata_to_workspace(repo, repo_dir, repo_dir / '.repo-index.flock', work_dir)


def apk_db_identity(info: dict) -> str:
    return 'Q1' + base64.b64encode(bytes.fromhex(info['hashes'])[:20]).decode()


def installed_apk_identities(path: Path) -> dict[str, str]:
    identities = {}
    for record in path.read_text().split('\n\n'):
        fields = dict(line.split(':', 1) for line in record.splitlines()
                      if line.startswith(('P:', 'C:')))
        if 'P' in fields:
            identities[fields['P']] = fields['C']
    return identities


def write_overlay_tool_inputs(repo: Path, root_dir: Path, repo_dir: Path,
                              lock_file: Path, output: Path, tools: list[str]) -> None:
    """Record concrete tool selections without preparing an overlay."""
    installed_db = root_dir / 'usr/lib/apk/db/installed'
    installed = parse_apk_installed_db(installed_db)
    identities = installed_apk_identities(installed_db)
    inputs = {name: {'version': installed[name], 'identity': identities[name], 'source': 'native-root'}
              for name in sorted(set(tools) & installed.keys())}
    requested = sorted(set(tools) - installed.keys())
    if requested:
        with lock_file.open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            host_apk = find_host_apk(repo)
            keys = root_dir / 'etc/apk/keys'
            index = repo_dir / 'packages.adb'
            _verify_signed_apk_files(host_apk, keys, [index])
            packages = _adbdump_json(host_apk, index)['packages']
            producers = _read_producers_ledger(repo_dir)
            files = []
            for name in requested:
                choices = [info for info in packages if info['name'] == name
                           and info['arch'] in ('x86_64', 'noarch')]
                if len(choices) != 1:
                    raise RuntimeError(f'Expected one signed overlay tool APK for {name}, found {len(choices)}')
                info, = choices
                version = info['version']
                apk = repo_dir / f'{name}-{version}.apk'
                producer = producers.get(name, {})
                if (producer.get('filename') != apk.name or producer.get('version') != version
                        or native_seed.sha256_file(apk) != producer.get('sha256')):
                    raise RuntimeError(f'Overlay tool APK does not match the producer ledger: {apk.name}')
                files.append(apk)
                inputs[name] = {'version': version, 'identity': apk_db_identity(info), 'source': 'unified-repo'}
            _verify_signed_apk_files(host_apk, keys, files)
    _write_text_atomic(output, json.dumps(inputs, indent=2, sort_keys=True) + '\n')


def overlay_install_unified(*args, **kwargs):
    if not os.environ.get('NATIVE_OVERLAY_TICKET') or not kwargs.get('build_only'):
        return _overlay_install_unified(*args, **kwargs)
    import native_overlay
    state = kwargs['state_dir'].resolve()
    overlay = state / 'overlay'
    overlay.mkdir(parents=True, exist_ok=True)
    with native_overlay.locked(overlay):
        native_overlay.checked_paths(state.parent.parent, overlay)
        generation = native_overlay.read(kwargs['root_manifest'])['generation_id']
        native_overlay.begin(state, kwargs['repo_dir'].resolve(), generation)
        return _overlay_install_unified(*args, **kwargs)


def _overlay_install_unified(
    repo: Path,
    root_dir: Path,
    root_manifest: Path,
    state_dir: Path,
    repo_dir: Path,
    pkg_info_dir: Path,
    lock_file: Path,
    dev_depends: list[str],
    tool_depends: list[str],
    build_only: bool = False,
    tool_inputs: Path | None = None,
) -> bool:
    """Install NATIVE_DEV_DEPENDS and non-root NATIVE_TOOL_DEPENDS from unified repo under LOCK_SH."""
    repo = repo.resolve()
    root_dir = root_dir.resolve()
    root_manifest = root_manifest.resolve()
    state_dir = state_dir.resolve()
    repo_dir = repo_dir.resolve()
    pkg_info_dir = pkg_info_dir.resolve()
    lock_file = lock_file.resolve()

    dev_pkgs = sorted({p for p in dev_depends if p})
    tool_pkgs = sorted({p for p in tool_depends if p})
    selected_tools = json.loads(tool_inputs.read_text()) if tool_inputs is not None else {}

    overlay_dir = state_dir / 'overlay'
    upper_dir = overlay_dir / 'upper'
    work_dir = overlay_dir / 'work'
    synced_stamp = overlay_dir / '.synced'
    installed_stamp = overlay_dir / '.installed'
    closure_dep_file = overlay_dir / 'dev-closure.d'
    digest_file = overlay_dir / '.digest'
    sources_file = overlay_dir / 'tool-sources.json'
    overlay_dir.mkdir(parents=True, exist_ok=True)

    # Make workers inherit the lock held by prepare-workspace. A direct
    # invocation must check the root payload itself before trusting its tools.
    lock_path = checkout_lock.checkout_lock_path(repo)
    inherited_fd = checkout_lock.inherited_lock_matches(lock_path)
    errs = verify_native_root(
        root_dir, root_manifest, m2_dir=Path(os.environ.get('NATIVE_M2_DIR') or repo / 'build_dir/native-m2'), repo=repo,
        check_tree_hash=inherited_fd is None, check_apk_audit=False,
    )
    if errs:
        raise RuntimeError('native-root verification failed during overlay-install:\n  ' + '\n  '.join(errs))

    manifest_data = json.loads(root_manifest.read_text())
    root_gen = str(manifest_data.get('generation_id', ''))
    root_apks = manifest_data.get('installed_apks') or {}
    base_db = root_dir / 'usr/lib/apk/db/installed'
    base_installed = parse_apk_installed_db(base_db)
    base_identities = installed_apk_identities(base_db)

    root_tools: dict[str, dict] = {}
    overlay_tool_pkgs: list[str] = []
    for t in tool_pkgs:
        if t in base_installed:
            root_tools[t] = {
                'source': 'native-root',
                'version': base_installed[t],
                'generation_id': root_gen,
                'apk': root_apks.get(t),
            }
        else:
            overlay_tool_pkgs.append(t)

    overlay_req_pkgs = sorted(set(dev_pkgs) | set(overlay_tool_pkgs))

    if not overlay_req_pkgs:
        if upper_dir.exists():
            _rm_tree(upper_dir)
        if work_dir.exists():
            _rm_tree(work_dir)
        if not build_only:
            _write_text_atomic(closure_dep_file, '')
        _write_text_atomic(
            sources_file,
            json.dumps(
                {
                    'mode': 'ro-bind',
                    'root_generation_id': root_gen,
                    'root_tools': root_tools,
                    'overlay_packages': {},
                },
                indent=2,
                sort_keys=True,
            ) + '\n',
        )
        if build_only:
            return True
        new_digest = f"MODE:ro-bind\nTOOLS:{' '.join(tool_pkgs)}\nDEV_REQ:\n"
        prev_digest = digest_file.read_text() if digest_file.is_file() else None
        if prev_digest != new_digest or not installed_stamp.is_file():
            _write_text_atomic(digest_file, new_digest)
            installed_stamp.touch()
            return True
        return False

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        if not (repo_dir / 'packages.adb').is_file():
            raise RuntimeError(f'Unified repo missing signed packages.adb: {repo_dir}')

        host_apk = find_host_apk(repo)
        index = repo_dir / 'packages.adb'
        _verify_signed_apk_files(host_apk, root_dir / 'etc/apk/keys', [index])
        indexed = {(info['name'], info['version']): info
                   for info in _adbdump_json(host_apk, index)['packages']}
        producers = _read_producers_ledger(repo_dir)
        replacements = {}
        for pkg in dev_pkgs:
            ver = base_installed.get(pkg)
            info = indexed.get((pkg, ver))
            if info is not None and apk_db_identity(info) != base_identities.get(pkg):
                replacements[pkg] = str(repo_dir / f'{pkg}-{ver}.apk')

        tmp_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.new.'))
        tmp_work = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.work.new.'))
        try:
            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / 'native-run.py'),
                '--repo', str(repo),
                '--root-dir', str(root_dir),
                '--root-manifest', str(root_manifest),
                '--apk-overlay-install',
                '--apk-upgrade',
                '--overlay-upper', str(tmp_upper),
                '--overlay-work', str(tmp_work),
                '--repo-dir', str(repo_dir),
            ]
            if replacements:
                cmd.append('--apk-force-reinstall')
            for pkg in overlay_req_pkgs:
                selected = selected_tools.get(pkg)
                request = f"{pkg}><{selected['identity']}" if selected else pkg
                cmd.extend(['--apk-pkg', replacements.get(pkg, request)])

            pass_fds = (inherited_fd,) if inherited_fd is not None else ()
            res = subprocess.run(cmd, pass_fds=pass_fds)
            if res.returncode != 0:
                raise RuntimeError(f'Overlay apk install failed (exit {res.returncode}) for {overlay_req_pkgs}')

            upper_db = tmp_upper / 'usr/lib/apk/db/installed'
            if not upper_db.is_file():
                upper_db = tmp_upper / 'lib/apk/db/installed'
            if not upper_db.is_file():
                raise RuntimeError(f'Overlay install did not write installed APK DB under {tmp_upper}')
            after_installed = parse_apk_installed_db(upper_db)

            after_identities = installed_apk_identities(upper_db)
            for name, selected in selected_tools.items():
                if (after_installed.get(name) != selected['version']
                        or after_identities.get(name) != selected['identity']):
                    raise RuntimeError(f'Installed tool differs from the configured input: {name}')
            overlay_added: dict[str, dict] = {}
            dev_closure: list[str] = []
            for pkg, ver in sorted(after_installed.items()):
                identity = after_identities.get(pkg)
                if pkg not in replacements and base_installed.get(pkg) == ver and base_identities.get(pkg) == identity:
                    continue
                info = indexed.get((pkg, ver))
                if info is None or identity != apk_db_identity(info):
                    raise RuntimeError(f'Installed APK identity does not match the signed index: {pkg}-{ver}')
                apk_fname = f'{pkg}-{ver}.apk'
                apk_path = repo_dir / apk_fname
                digest = native_seed.sha256_file(apk_path)
                record = producers.get(pkg)
                if record is None or record['filename'] != apk_fname or record['sha256'] != digest:
                    raise RuntimeError(f'Installed APK does not match the producer ledger: {apk_fname}')
                overlay_added[pkg] = {
                    'source': 'unified-repo',
                    'version': ver,
                    'filename': apk_fname,
                    'sha256': digest,
                }
                root_tools.pop(pkg, None)
                if not build_only and (is_dev_package(pkg) or pkg in dev_pkgs):
                    dev_closure.append(pkg)
            if not build_only:
                for pkg in dev_pkgs:
                    if pkg not in dev_closure:
                        dev_closure.append(pkg)
                dev_closure = sorted(set(dev_closure))

                digest_lines: list[str] = [
                    'MODE:ro-overlay',
                    'TOOLS:' + ' '.join(tool_pkgs),
                    'DEV_REQ:' + ' '.join(dev_pkgs),
                ]
                dep_targets: list[str] = []
                for dp in dev_closure:
                    dh_path = pkg_info_dir / f'{dp}.dev-hash'
                    if dh_path.is_file():
                        dh_val = dh_path.read_text().strip()
                        dep_targets.append(str(dh_path))
                    else:
                        dh_val = f'apk-ver:{after_installed.get(dp, "unknown")}'
                    digest_lines.append(f'DEV:{dp}={dh_val}')
                new_digest = '\n'.join(digest_lines) + '\n'

            old_upper: Path | None = None
            if upper_dir.exists():
                old_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.old.'))
                old_upper.rmdir()
                os.replace(upper_dir, old_upper)
            try:
                os.replace(tmp_upper, upper_dir)
                _write_text_atomic(
                    sources_file,
                    json.dumps(
                        {
                            'mode': 'ro-overlay',
                            'root_generation_id': root_gen,
                            'root_tools': root_tools,
                            'overlay_packages': overlay_added,
                        },
                        indent=2,
                        sort_keys=True,
                    ) + '\n',
                )

            except BaseException:
                if upper_dir.exists():
                    os.replace(upper_dir, tmp_upper)
                if old_upper is not None:
                    os.replace(old_upper, upper_dir)
                raise
            if old_upper is not None and old_upper.exists():
                _rm_tree(old_upper)
            if work_dir.exists():
                _rm_tree(work_dir)
            _rm_tree(tmp_work)

            if not build_only:
                dep_line = f'{synced_stamp}: {" ".join(dep_targets)}\n' if dep_targets else ''
                _write_text_atomic(closure_dep_file, dep_line)
            if build_only:
                return True
            prev_digest = digest_file.read_text() if digest_file.is_file() else None
            if prev_digest != new_digest or not installed_stamp.is_file():
                _write_text_atomic(digest_file, new_digest)
                installed_stamp.touch()
                return True
            return False
        except BaseException:
            if tmp_upper.exists():
                _rm_tree(tmp_upper)
            if tmp_work.exists():
                _rm_tree(tmp_work)
            raise


def overlay_install(
    repo: Path,
    root_stage: str,
    seed_dir: Path | None,
    state_dir: Path,
    package_dir: Path,
    m2_repo_dir: Path,
    pkg_info_dir: Path,
    lock_file: Path,
    dev_depends: list[str],
    tool_depends: list[str],
    extra_repo_dirs: list[Path] | None = None,
) -> bool:
    """Install NATIVE_DEV_DEPENDS + NATIVE_TOOL_DEPENDS into private overlay under LOCK_SH and emit dev-closure.d."""
    repo = repo.resolve()
    state_dir = state_dir.resolve()
    package_dir = package_dir.resolve()
    m2_repo_dir = m2_repo_dir.resolve()
    pkg_info_dir = pkg_info_dir.resolve()
    lock_file = lock_file.resolve()

    dev_pkgs = sorted({p for p in dev_depends if p})
    tool_pkgs = sorted({p for p in tool_depends if p})
    all_pkgs = sorted(set(dev_pkgs) | set(tool_pkgs))

    overlay_dir = state_dir / 'overlay'
    upper_dir = overlay_dir / 'upper'
    work_dir = overlay_dir / 'work'
    installed_stamp = overlay_dir / '.installed'
    synced_stamp = overlay_dir / '.synced'
    closure_dep_file = overlay_dir / 'dev-closure.d'
    digest_file = overlay_dir / '.digest'

    overlay_dir.mkdir(parents=True, exist_ok=True)
    if not all_pkgs:
        _write_text_atomic(closure_dep_file, '')
        if not installed_stamp.exists():
            installed_stamp.touch()
        return False

    # Determine base root installed DB so we can isolate overlay-added packages accurately.
    native_run = _load_module('native_run', 'native-run.py')
    _, _, base_root = native_run.resolve_stage_root(repo, root_stage, seed_dir)
    base_installed = parse_apk_installed_db(base_root / 'usr/lib/apk/db/installed')

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)

        # Build into a fresh staging overlay so removed/changed deps leave zero stale files.
        tmp_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.new.'))
        tmp_work = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.work.new.'))
        try:
            # Prefer local stage package_dir if it has packages.adb, then base root's paired repo
            # (m3-wave1-repo for m3-wave1, repo for m3), then m2_repo_dir, then explicit extras.
            repo_dirs: list[Path] = []
            if (package_dir / 'packages.adb').is_file():
                repo_dirs.append(package_dir)
            if root_stage == 'm3-wave1':
                w1_repo = base_root.parent / WAVE1_REPO_NAME
                if (w1_repo / 'packages.adb').is_file() and w1_repo not in repo_dirs:
                    repo_dirs.append(w1_repo)
            elif root_stage == 'm3':
                m3_repo = base_root.parent / 'repo'
                if (m3_repo / 'packages.adb').is_file() and m3_repo not in repo_dirs:
                    repo_dirs.append(m3_repo)
            if (m2_repo_dir / 'packages.adb').is_file() and m2_repo_dir not in repo_dirs:
                repo_dirs.append(m2_repo_dir)
            for er in (extra_repo_dirs or []):
                er_res = er.resolve()
                if not (er_res / 'packages.adb').is_file():
                    raise RuntimeError(f'Extra overlay repo missing signed packages.adb: {er_res}')
                if er_res not in repo_dirs:
                    repo_dirs.append(er_res)
            if not repo_dirs:
                raise RuntimeError(
                    f'No packages.adb available for overlay install (checked {package_dir} and {m2_repo_dir})'
                )

            primary_repo = repo_dirs[0]
            extra_repos = repo_dirs[1:]

            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / 'native-run.py'),
                '--repo', str(repo),
                '--stage', root_stage,
                '--apk-overlay-install',
                '--apk-upgrade',
                '--overlay-upper', str(tmp_upper),
                '--overlay-work', str(tmp_work),
                '--repo-dir', str(primary_repo),
            ]
            if seed_dir is not None:
                cmd.extend(['--seed-dir', str(seed_dir.resolve())])
            for er in extra_repos:
                cmd.extend(['--extra-repo-dir', str(er)])
            for pkg in all_pkgs:
                cmd.extend(['--apk-pkg', pkg])

            lock_path = checkout_lock.checkout_lock_path(repo)
            inherited_fd = checkout_lock.inherited_lock_matches(lock_path)
            pass_fds = (inherited_fd,) if inherited_fd is not None else ()
            res = subprocess.run(cmd, pass_fds=pass_fds)
            if res.returncode != 0:
                raise RuntimeError(f'Overlay apk install failed (exit {res.returncode}) for {all_pkgs}')

            # Inspect installed DB inside overlay upper to find all added/upgraded packages.
            upper_db = tmp_upper / 'usr/lib/apk/db/installed'
            if not upper_db.is_file():
                upper_db = tmp_upper / 'lib/apk/db/installed'
            if not upper_db.is_file():
                raise RuntimeError(f'Overlay install did not write installed APK DB under {tmp_upper}')
            after_installed = parse_apk_installed_db(upper_db)

            # Determine full transitive -dev closure installed in the overlay (excluding base root -dev like libc-dev).
            dev_closure: list[str] = []
            for pkg, ver in sorted(after_installed.items()):
                if pkg in base_installed and base_installed[pkg] == ver:
                    continue
                if is_dev_package(pkg) or pkg in dev_pkgs:
                    dev_closure.append(pkg)
            for pkg in dev_pkgs:
                if pkg not in dev_closure:
                    dev_closure.append(pkg)
            dev_closure = sorted(set(dev_closure))

            # Build content digest:
            # - Requested tool package NAMES only (not versions, per Contract B §3.1 #4)
            # - Full transitive -dev closure names + each .dev-hash content
            digest_lines: list[str] = [
                'TOOLS:' + ' '.join(tool_pkgs),
                'DEV_REQ:' + ' '.join(dev_pkgs),
            ]
            dep_targets: list[str] = []
            for dp in dev_closure:
                dh_path = pkg_info_dir / f'{dp}.dev-hash'
                if dh_path.is_file():
                    dh_val = dh_path.read_text().strip()
                    dep_targets.append(str(dh_path))
                else:
                    dh_val = f'apk-ver:{after_installed.get(dp, "unknown")}'
                digest_lines.append(f'DEV:{dp}={dh_val}')
            new_digest = '\n'.join(digest_lines) + '\n'

            # Atomically replace overlay/upper and clean work dir.
            old_upper: Path | None = None
            if upper_dir.exists():
                old_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.old.'))
                old_upper.rmdir()
                os.replace(upper_dir, old_upper)
            try:
                os.replace(tmp_upper, upper_dir)
            except BaseException:
                if old_upper is not None and old_upper.exists() and not upper_dir.exists():
                    os.replace(old_upper, upper_dir)
                raise
            if old_upper is not None and old_upper.exists():
                _rm_tree(old_upper)
            if work_dir.exists():
                _rm_tree(work_dir)
            _rm_tree(tmp_work)

            # Write standard Make depfile (dev-closure.d) tracking full transitive -dev closure.
            dep_line = f'{synced_stamp}: {" ".join(dep_targets)}\n' if dep_targets else ''
            _write_text_atomic(closure_dep_file, dep_line)

            # Refresh .installed mtime ONLY if combined closure content digest changed or stamp missing.
            prev_digest = digest_file.read_text() if digest_file.is_file() else None
            if prev_digest != new_digest or not installed_stamp.is_file():
                _write_text_atomic(digest_file, new_digest)
                installed_stamp.touch()
                return True
            return False
        except BaseException:
            if tmp_upper.exists():
                _rm_tree(tmp_upper)
            if tmp_work.exists():
                _rm_tree(tmp_work)
            raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_asm = sub.add_parser('assemble-bootstrap')
    p_asm.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_asm.add_argument('--m2-dir', type=Path, default=None)
    p_asm.add_argument('--m1-dir', type=Path, default=None)
    p_asm.add_argument('--output-dir', type=Path, default=None)
    p_asm.add_argument('--force', action='store_true')

    p_ver = sub.add_parser('verify-bootstrap')
    p_ver.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_ver.add_argument('--m2-dir', type=Path, default=None)
    p_ver.add_argument('--output-dir', type=Path, default=None)
    p_ver.add_argument('--fast', action='store_true')

    p_seed = sub.add_parser('seed-m2-baseline')
    p_seed.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_seed.add_argument('--m2-dir', type=Path, default=None)
    p_seed.add_argument('--stage-dir', type=Path, required=True)

    p_w1 = sub.add_parser('assemble-wave1')
    p_w1.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_w1.add_argument('--m2-dir', type=Path, default=None)
    p_w1.add_argument('--stage-packages-dir', type=Path, default=None)
    p_w1.add_argument('--output-dir', type=Path, default=None)
    p_w1.add_argument('--force', action='store_true')

    p_vw1 = sub.add_parser('verify-wave1')
    p_vw1.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_vw1.add_argument('--m2-dir', type=Path, default=None)
    p_vw1.add_argument('--output-dir', type=Path, default=None)
    p_vw1.add_argument('--fast', action='store_true')

    p_m3 = sub.add_parser('assemble-m3')
    p_m3.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_m3.add_argument('--m2-dir', type=Path, default=None)
    p_m3.add_argument('--source-repo', type=Path, action='append', default=[])
    p_m3.add_argument('--output-dir', type=Path, default=None)
    p_m3.add_argument('--add-pkg', action='append', default=[])
    p_m3.add_argument('--force', action='store_true')

    p_vm3 = sub.add_parser('verify-m3')
    p_vm3.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_vm3.add_argument('--m2-dir', type=Path, default=None)
    p_vm3.add_argument('--output-dir', type=Path, default=None)
    p_vm3.add_argument('--fast', action='store_true')

    p_ref = sub.add_parser('refresh-m3')
    p_ref.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_ref.add_argument('--m2-dir', type=Path, default=None)
    p_ref.add_argument('--stage-packages-dir', type=Path, action='append', default=[])
    p_ref.add_argument('--output-dir', type=Path, default=None)
    p_ref.add_argument('--add-pkg', action='append', default=[])

    p_prep = sub.add_parser('prepare-stage')
    p_prep.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_prep.add_argument('--m2-dir', type=Path, default=None)
    p_prep.add_argument('--m1-dir', type=Path, default=None)
    p_prep.add_argument('--base-dir', type=Path, default=None)
    p_prep.add_argument('--seed-dir', type=Path, default=None)
    p_prep.add_argument('--kernel-manifest', type=Path, default=None)
    p_prep.add_argument('--stage-dir', type=Path, required=True)
    p_prep.add_argument('--root-stage', default='m3-wave1-bootstrap')

    p_dh = sub.add_parser('write-dev-hash')
    p_dh.add_argument('--idir', type=Path, required=True)
    p_dh.add_argument('--output', type=Path, required=True)

    p_idx = sub.add_parser('refresh-repo-index')
    p_idx.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_idx.add_argument('--package-dir', type=Path, required=True)
    p_idx.add_argument('--lock-file', type=Path, required=True)
    p_idx.add_argument('--sign-key', type=Path, required=True)
    p_idx.add_argument('--pub-key', type=Path, required=True)
    p_idx.add_argument('--force', action='store_true')

    p_pub = sub.add_parser('publish-apks')
    p_pub.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_pub.add_argument('--package-dir', type=Path, required=True)
    p_pub.add_argument('--lock-file', type=Path, required=True)
    p_pub.add_argument('--apk', action='append', default=[], required=True)
    p_pub.add_argument('--abi-pkg-info-dir', type=Path)
    p_pub.add_argument('--abi-payload', action='append', default=[])
    p_pub.add_argument('--dev-hash', action='append', default=[])
    p_pub.add_argument('--auto-index', action='store_true')
    p_pub.add_argument('--sign-key', type=Path, default=None)
    p_pub.add_argument('--pub-key', type=Path, default=None)
    p_pub.add_argument('--track', choices=sorted(VALID_TRACKS), default='userspace')
    p_pub.add_argument('--source', default='')
    p_pub.add_argument('--no-verify-signatures', action='store_true')

    p_rm = sub.add_parser('remove-apks')
    p_rm.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_rm.add_argument('--package-dir', type=Path, required=True)
    p_rm.add_argument('--lock-file', type=Path, required=True)
    p_rm.add_argument('--pkg', action='append', default=[])
    p_rm.add_argument('--pkgs', default='')
    p_rm.add_argument('--auto-index', action='store_true')
    p_rm.add_argument('--sign-key', type=Path, default=None)
    p_rm.add_argument('--pub-key', type=Path, default=None)
    p_rm.add_argument('--track', choices=sorted(VALID_TRACKS), default='userspace')
    p_rm.add_argument('--source', default='')

    p_srm = sub.add_parser('sync-repo-metadata')
    p_srm.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_srm.add_argument('--repo-dir', type=Path, default=None)
    p_srm.add_argument('--work-dir', type=Path, default=None)

    p_tool_inputs = sub.add_parser('overlay-tool-inputs')
    p_tool_inputs.add_argument('--repo', type=Path, required=True)
    p_tool_inputs.add_argument('--root-dir', type=Path, required=True)
    p_tool_inputs.add_argument('--repo-dir', type=Path, required=True)
    p_tool_inputs.add_argument('--lock-file', type=Path, required=True)
    p_tool_inputs.add_argument('--output', type=Path, required=True)
    p_tool_inputs.add_argument('tools', nargs='+')

    p_ovl = sub.add_parser('overlay-install')
    p_ovl.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_ovl.add_argument('--root-dir', type=Path, default=None)
    p_ovl.add_argument('--root-manifest', type=Path, default=None)
    p_ovl.add_argument('--repo-dir', type=Path, default=None)
    p_ovl.add_argument('--root-stage', default=None)
    p_ovl.add_argument('--seed-dir', type=Path, default=None)
    p_ovl.add_argument('--state-dir', type=Path, required=True)
    p_ovl.add_argument('--package-dir', type=Path, default=None)
    p_ovl.add_argument('--m2-repo-dir', type=Path, default=None)
    p_ovl.add_argument('--pkg-info-dir', type=Path, required=True)
    p_ovl.add_argument('--lock-file', type=Path, required=True)
    p_ovl.add_argument('--dev-depends', default='')
    p_ovl.add_argument('--tool-depends', default='')
    p_ovl.add_argument('--tool-inputs', type=Path)
    p_ovl.add_argument('--build-only', action='store_true')
    p_ovl.add_argument('--extra-repo-dir', type=Path, action='append', default=[])

    p_im2 = sub.add_parser('import-m2')
    p_im2.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_im2.add_argument('--m2-dir', type=Path, default=None)
    p_im2.add_argument('--repo-dir', type=Path, default=None)

    p_im3 = sub.add_parser('migrate-m3-closure')
    p_im3.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_im3.add_argument('--m3-dir', type=Path, default=None)
    p_im3.add_argument('--repo-dir', type=Path, default=None)
    p_im3.add_argument('--packageinfo', type=Path, default=None)

    for cname in ('assemble-root', 'refresh-root'):
        p_ar = sub.add_parser(cname)
        p_ar.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
        p_ar.add_argument('--m2-dir', type=Path, default=None)
        p_ar.add_argument('--repo-dir', type=Path, default=None)
        p_ar.add_argument('--root-dir', type=Path, default=None)
        p_ar.add_argument('--root-manifest', type=Path, default=None)
        p_ar.add_argument('--add-pkg', action='append', default=[])
        p_ar.add_argument('--force', action='store_true')
        p_ar.add_argument('--nonblocking', action='store_true')

    p_vr = sub.add_parser('verify-root')
    p_vr.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_vr.add_argument('--m2-dir', type=Path, default=None)
    p_vr.add_argument('--root-dir', type=Path, default=None)
    p_vr.add_argument('--root-manifest', type=Path, default=None)
    p_vr.add_argument('--fast', action='store_true')
    p_vr.add_argument('--no-apk-audit', action='store_true')

    p_pw = sub.add_parser('prepare-workspace')
    p_pw.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    p_pw.add_argument('--m2-dir', type=Path, default=None)
    p_pw.add_argument('--root-dir', type=Path, default=None)
    p_pw.add_argument('--root-manifest', type=Path, default=None)
    p_pw.add_argument('--repo-dir', type=Path, default=None)
    p_pw.add_argument('--work-dir', type=Path, default=None)
    p_pw.add_argument('--kernel-manifest', type=Path, default=None)
    p_pw.add_argument('--m2-experimental', action='store_true')

    args = parser.parse_args(argv)
    try:
        if args.cmd == 'assemble-bootstrap':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            m1_dir = (args.m1_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            manifest = assemble_bootstrap_root(repo, m2_dir, m1_dir, out_dir, force=args.force)
            print(
                f"bootstrap root OK: {out_dir / BOOTSTRAP_ROOT_NAME} "
                f"({len(manifest['installed_packages'])} pkgs, tree={manifest['root_tree_sha256'][:16]}...)"
            )
            return 0
        if args.cmd == 'verify-bootstrap':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            errs = verify_bootstrap_root(out_dir, m2_dir=m2_dir, check_tree_hash=not args.fast)
            if errs:
                for e in errs:
                    print(f'native-root ERROR: {e}', file=sys.stderr)
                return 1
            print(f'bootstrap root verify OK: {out_dir / BOOTSTRAP_ROOT_NAME}')
            return 0
        if args.cmd == 'assemble-wave1':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            stage_pkgs = (args.stage_packages_dir or (out_dir / 'stages/m3/packages')).resolve()
            with checkout_lock.acquire_checkout_lock(repo):
                manifest = assemble_wave1_root(repo, m2_dir, stage_pkgs, out_dir, force=args.force)
            print(
                f"m3-wave1-root OK: {out_dir / WAVE1_ROOT_NAME} "
                f"({len(manifest['installed_packages'])} pkgs, 0 M1, "
                f"apk_audit={manifest['apk_audit']}, tree={manifest['root_tree_sha256'][:16]}...)"
            )
            return 0
        if args.cmd == 'verify-wave1':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            errs = verify_wave1_root(
                out_dir,
                m2_dir=m2_dir,
                repo=repo,
                check_tree_hash=not args.fast,
                check_apk_audit=not args.fast,
            )
            if errs:
                for e in errs:
                    print(f'native-root ERROR: {e}', file=sys.stderr)
                return 1
            print(f'm3-wave1-root verify OK: {out_dir / WAVE1_ROOT_NAME}')
            return 0
        if args.cmd == 'assemble-m3':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            src_repos = [p.resolve() for p in args.source_repo] if args.source_repo else [
                out_dir / WAVE1_REPO_NAME,
                out_dir / 'stages/m3-wave2/packages',
            ]
            with checkout_lock.acquire_checkout_lock(repo):
                manifest = assemble_m3_root(
                    repo, m2_dir, src_repos, out_dir,
                    extra_root_packages=args.add_pkg, force=args.force,
                )
            print(
                f"seed-root-m3 OK: {out_dir / M3_ROOT_NAME} "
                f"(gen={manifest['generation_id']}, {len(manifest['installed_packages'])} pkgs, 0 M1, "
                f"apk_audit={manifest['apk_audit']})"
            )
            return 0
        if args.cmd == 'verify-m3':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            with checkout_lock.acquire_checkout_lock(repo):
                errs = verify_m3_root(
                    out_dir,
                    m2_dir=m2_dir,
                    repo=repo,
                    check_tree_hash=not args.fast,
                    check_apk_audit=not args.fast,
                )
            if errs:
                for e in errs:
                    print(f'native-root ERROR: {e}', file=sys.stderr)
                return 1
            print(f'seed-root-m3 verify OK: {out_dir / M3_ROOT_NAME}')
            return 0
        if args.cmd == 'refresh-m3':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
            src_repos: list[Path] = []
            if (out_dir / M3_REPO_NAME).is_dir():
                src_repos.append(out_dir / M3_REPO_NAME)
            elif (out_dir / WAVE1_REPO_NAME).is_dir():
                src_repos.append(out_dir / WAVE1_REPO_NAME)
            if args.stage_packages_dir:
                src_repos.extend(p.resolve() for p in args.stage_packages_dir)
            else:
                for default_stage in ('m3', 'm3-wave2'):
                    cand = out_dir / 'stages' / default_stage / 'packages'
                    if cand.is_dir():
                        src_repos.append(cand)
            with checkout_lock.acquire_checkout_lock(repo):
                manifest = assemble_m3_root(
                    repo, m2_dir, src_repos, out_dir,
                    extra_root_packages=args.add_pkg, force=True,
                )
            print(
                f"seed-root-m3 refresh OK: {out_dir / M3_ROOT_NAME} "
                f"(gen={manifest['generation_id']}, {len(manifest['installed_packages'])} pkgs)"
            )
            return 0
        if args.cmd == 'seed-m2-baseline':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            seed_m2_baseline(repo, m2_dir, args.stage_dir.resolve())
            return 0
        if args.cmd == 'prepare-stage':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            m1_dir = (args.m1_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
            base_dir = (args.base_dir or (repo / DEFAULT_M3_REL)).resolve()
            seed_dir = (args.seed_dir or base_dir).resolve()
            if args.root_stage == 'm3-wave1-bootstrap':
                assemble_bootstrap_root(repo, m2_dir, m1_dir, base_dir, force=False)
            seed_m2_baseline(repo, m2_dir, args.stage_dir.resolve())
            if args.root_stage == 'm3-wave1':
                seed_wave1_baseline(repo, seed_dir, args.stage_dir.resolve())
            elif args.root_stage == 'm3':
                seed_m3_baseline(repo, seed_dir, args.stage_dir.resolve())
            if args.kernel_manifest is not None:
                seed_kernel_baseline(repo, args.kernel_manifest, args.stage_dir.resolve())
            return 0
        if args.cmd == 'write-dev-hash':
            write_dev_hash(args.idir, args.output)
            return 0
        if args.cmd == 'refresh-repo-index':
            refresh_repo_index(
                repo=args.repo,
                package_dir=args.package_dir,
                lock_file=args.lock_file,
                sign_key=args.sign_key,
                pub_key=args.pub_key,
                force=args.force,
            )
            return 0
        if args.cmd == 'publish-apks':
            publish_apks(
                repo=args.repo,
                package_dir=args.package_dir,
                lock_file=args.lock_file,
                apk_specs=[_parse_apk_spec(s) for s in args.apk],
                dev_hash_specs=[_parse_dev_hash_spec(s) for s in args.dev_hash],
                auto_index=args.auto_index,
                sign_key=args.sign_key,
                pub_key=args.pub_key,
                track=args.track,
                source=args.source,
                verify_signatures=not args.no_verify_signatures,
                abi_pkg_info_dir=args.abi_pkg_info_dir,
                abi_payloads={name: Path(path) for name, path in
                              (entry.split(':', 1) for entry in args.abi_payload)},
            )
            return 0
        if args.cmd == 'remove-apks':
            pkgs = list(args.pkg) + args.pkgs.split()
            remove_apks(
                repo=args.repo,
                package_dir=args.package_dir,
                lock_file=args.lock_file,
                pkg_names=pkgs,
                track=args.track,
                source=args.source,
                auto_index=args.auto_index,
                sign_key=args.sign_key,
                pub_key=args.pub_key,
            )
            return 0
        if args.cmd == 'sync-repo-metadata':
            repo = args.repo.resolve()
            repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
            work_dir = (args.work_dir or (repo / DEFAULT_NATIVE_WORK_REL)).resolve()
            sync_repo_metadata_to_workspace(
                repo, repo_dir, repo_dir / '.repo-index.flock', work_dir,
            )
            return 0
        if args.cmd == 'overlay-tool-inputs':
            write_overlay_tool_inputs(args.repo, args.root_dir, args.repo_dir, args.lock_file, args.output, args.tools)
            return 0
        if args.cmd == 'overlay-install':
            if args.root_dir is not None or args.root_stage is None:
                repo = args.repo.resolve()
                overlay_install_unified(
                    repo=repo,
                    root_dir=(args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)),
                    root_manifest=(args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)),
                    state_dir=args.state_dir,
                    repo_dir=(args.repo_dir or args.package_dir or (repo / DEFAULT_UNIFIED_REPO_REL)),
                    pkg_info_dir=args.pkg_info_dir,
                    lock_file=args.lock_file,
                    dev_depends=args.dev_depends.split(),
                    tool_depends=args.tool_depends.split(),
                    build_only=args.build_only,
                    tool_inputs=args.tool_inputs,
                )
                return 0
            overlay_install(
                repo=args.repo,
                root_stage=args.root_stage,
                seed_dir=args.seed_dir,
                state_dir=args.state_dir,
                package_dir=args.package_dir,
                m2_repo_dir=args.m2_repo_dir,
                pkg_info_dir=args.pkg_info_dir,
                lock_file=args.lock_file,
                dev_depends=args.dev_depends.split(),
                tool_depends=args.tool_depends.split(),
                extra_repo_dirs=args.extra_repo_dir,
            )
            return 0
        if args.cmd == 'import-m2':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
            host_root = native_host_root(repo)
            sign_key = host_root / 'keys/private-key.pem'
            pub_key = host_root / 'keys/public-key.pem'
            updated = import_m2_to_repo(repo, m2_dir, repo_dir, sign_key, pub_key)
            print(f'import-m2 OK: repo={repo_dir} updated={updated}')
            return 0
        if args.cmd == 'migrate-m3-closure':
            repo = args.repo.resolve()
            m3_dir = (args.m3_dir or (repo / DEFAULT_M3_REL)).resolve()
            repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
            host_root = native_host_root(repo)
            sign_key = host_root / 'keys/private-key.pem'
            pub_key = host_root / 'keys/public-key.pem'
            res = import_m3_root_closure_to_repo(
                repo, m3_dir, repo_dir, sign_key, pub_key, packageinfo_path=args.packageinfo,
            )
            print(f"migrate-m3-closure OK: repo={repo_dir} count={res['imported_count']} updated={res['updated']}")
            return 0
        if args.cmd in ('assemble-root', 'refresh-root'):
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
            root_dir = (args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)).resolve()
            root_manifest = (args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)).resolve()
            with checkout_lock.acquire_checkout_lock(repo, nonblocking=args.nonblocking):
                manifest = assemble_native_root(
                    repo=repo,
                    m2_dir=m2_dir,
                    repo_dir=repo_dir,
                    root_dir=root_dir,
                    manifest_path=root_manifest,
                    extra_root_packages=args.add_pkg,
                    force=args.force,
                )
            print(
                f"native-root OK: {root_dir} (gen={manifest['generation_id']}, "
                f"pkgs={len(manifest['installed_packages'])}, tree={manifest['root_tree_sha256'][:16]}...)"
            )
            return 0
        if args.cmd == 'verify-root':
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
            root_dir = (args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)).resolve()
            root_manifest = (args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)).resolve()
            errs = verify_native_root(
                root_dir, root_manifest, m2_dir=m2_dir, repo=repo,
                check_tree_hash=not args.fast,
                check_apk_audit=not (args.fast or args.no_apk_audit),
            )
            if errs:
                for e in errs:
                    print(f'native-root ERROR: {e}', file=sys.stderr)
                return 1
            print(f'native-root verify OK: {root_dir}')
            return 0
        if args.cmd == 'prepare-workspace':
            repo = args.repo.resolve()
            prepare_workspace(
                repo=repo,
                m2_dir=(args.m2_dir or (repo / 'build_dir/native-m2')),
                root_dir=(args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)),
                root_manifest=(args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)),
                repo_dir=(args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)),
                work_dir=(args.work_dir or (repo / DEFAULT_NATIVE_WORK_REL)),
                kernel_manifest=args.kernel_manifest,
                m2_experimental=args.m2_experimental,
            )
            return 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f'native-root ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
