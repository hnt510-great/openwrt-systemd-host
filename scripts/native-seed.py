#!/usr/bin/env python3
"""Build, audit, and verify the stage-0 temporary native bootstrap root (M1)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


DEFAULT_SEED_CONFIG = 'configs/native-seed.config'
DEFAULT_OUTPUT_REL = 'build_dir/native-seed'
SEED_ROOT_NAME = 'seed-root-m1'
MANIFEST_NAME = 'seed-manifest.json'
HOST_GCC_M2_MANIFEST = 'm2-inputs.json'
HOST_GCC_M3_MANIFEST = 'scaffold-manifest.json'
REPO_DIR_NAME = 'repo'
TOPDIR_NAME = 'topdir'
LOGS_DIR_NAME = 'logs'

M1_COMPILE_TARGETS = [
    'package/libs/toolchain/compile',
    'package/libs/zlib/compile',
    'package/feeds/packages/zstd/compile',
    'package/devel/binutils/compile',
    'package/feeds/packages/gcc/compile',
    'package/feeds/packages/make/compile',
    'package/feeds/packages/bash/compile',
    'package/feeds/packages/coreutils/compile',
    'package/feeds/packages/sed/compile',
    'package/feeds/packages/grep/compile',
    'package/feeds/packages/gawk/compile',
    'package/feeds/packages/diffutils/compile',
    'package/feeds/packages/findutils/compile',
    'package/feeds/packages/m4/compile',
    'package/feeds/packages/tar/compile',
    'package/feeds/packages/gzip/compile',
    'package/feeds/packages/bison/compile',
    'package/feeds/packages/perl/compile',
    'package/feeds/packages/python3/compile',
]

# Blacklisted package names / prefixes strictly forbidden in M1 config, logs, and APKs.
FORBIDDEN_EXACT = {
    'apk-mbedtls',
    'apk-openssl',
    'busybox',
    'libpam',
    'openssl',
    'libopenssl',
    'mbedtls',
    'libmbedtls',
    'lua',
    'liblua',
    'libubox',
    'ubus',
    'ubusd',
    'uci',
    'libuci',
    'ucode',
    'libucode',
    'procd',
    'procd-ujail',
    'netifd',
    'firewall4',
    'systemd',
    'systemd-openwrt',
    'systemd-openwrt-services',
    'systemd-udev',
    'libsystemd',
    'libudev-systemd',
    'bluez',
    'bluez-libs',
    'bluez-daemon',
    'bluez-utils',
    'glib2',
    'dbus',
    'libdbus',
    'sqlite3',
    'libsqlite3',
    'gdbm',
    'libgdbm',
    'libical',
    'mesa',
    'shadow',
}

FORBIDDEN_PREFIXES = (
    'apk-mbedtls',
    'apk-openssl',
    'shadow-',
    'bluez-',
    'llvm',
    'libllvm',
    'mesa',
    'libmesa',
    'qt6',
    'gtk',
    'libgtk',
    'systemd-',
    'procd-',
)

TOPDIR_SYMLINK_ENTRIES = (
    'BSDmakefile',
    'Config.in',
    'Makefile',
    'config',
    'configs',
    'feeds',
    'feeds.conf.default',
    'include',
    'package',
    'patches',
    'rules.mk',
    'target',
    'toolchain',
    'tools',
    'version',
    'version.date',
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def parse_rebuild_gate(env: dict[str, str] | None = None) -> bool:
    """Enforce exact equality to '1' for NATIVE_REBUILD / NATIVE_SEED_FORCE."""
    source = os.environ if env is None else env
    rebuild = False
    for var in ('NATIVE_REBUILD', 'NATIVE_SEED_FORCE'):
        val = source.get(var)
        if val is None or val == '':
            continue
        if val == '1':
            rebuild = True
        else:
            raise ValueError(
                f'{var}={val!r} is invalid; only exact "1" is accepted to force rebuild'
            )
    return rebuild


def is_forbidden_pkg(name: str) -> bool:
    if name in FORBIDDEN_EXACT:
        return True
    for prefix in FORBIDDEN_PREFIXES:
        if name.startswith(prefix):
            return True
    return False


def apk_package_name(filename: str) -> str:
    """Extract package name from '<name>-<version>.apk'."""
    stem = filename[:-4] if filename.endswith('.apk') else filename
    # APK versions contain no hyphen other than the optional trailing -rN.
    name, _, version = re.sub(r'-r[0-9]+$', '', stem).rpartition('-')
    return name if name and re.match(r'[0-9]', version) else stem


def check_config_blacklist(config_path: Path) -> list[str]:
    violations = []
    for line in config_path.read_text(errors='replace').splitlines():
        m = re.match(r'^CONFIG_PACKAGE_([A-Za-z0-9_.+-]+)=([ym])$', line.strip())
        if not m:
            continue
        pkg = m.group(1)
        if is_forbidden_pkg(pkg):
            violations.append(f'{pkg}={m.group(2)}')
    return sorted(violations)


def read_kernel_uapi_version(repo: Path) -> str:
    kernel_mk = repo / 'target/linux/generic/kernel-7.3'
    text = kernel_mk.read_text()
    m = re.search(r'^LINUX_VERSION-7\.3\s*=\s*(\S+)', text, re.MULTILINE)
    if not m:
        raise ValueError(f'Unable to parse LINUX_VERSION-7.3 from {kernel_mk}')
    suffix = m.group(1).strip()
    return f'7.3{suffix}'


def compute_tree_sha256(root: Path) -> str:
    """Compute a deterministic digest over all entries (paths, types, modes, symlinks, contents)."""
    h = hashlib.sha256()
    root = root.resolve()
    entries: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        dpath = Path(dirpath)
        for name in dirnames:
            entries.append(dpath / name)
        for name in filenames:
            entries.append(dpath / name)

    entries.sort(key=lambda p: p.relative_to(root).as_posix())
    for entry in entries:
        rel = entry.relative_to(root).as_posix()
        st = os.lstat(entry)
        mode = stat.S_IMODE(st.st_mode)
        if stat.S_ISLNK(st.st_mode):
            target = os.readlink(entry)
            h.update(f'L {rel} -> {target}\n'.encode('utf-8'))
        elif stat.S_ISDIR(st.st_mode):
            h.update(f'D {rel} {mode:04o}\n'.encode('utf-8'))
        elif stat.S_ISREG(st.st_mode):
            digest = sha256_file(entry)
            h.update(f'F {rel} {mode:04o} {digest}\n'.encode('utf-8'))
        else:
            h.update(f'O {rel} {st.st_mode:o}\n'.encode('utf-8'))
    return h.hexdigest()


def make_tree_writable(root: Path) -> None:
    if not root.exists() and not root.is_symlink():
        return
    stack: list[Path] = [root]
    while stack:
        cur = stack.pop()
        try:
            st = os.lstat(cur)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            continue
        if stat.S_ISDIR(st.st_mode):
            try:
                os.chmod(cur, stat.S_IMODE(st.st_mode) | 0o700)
            except OSError:
                pass
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        stack.append(Path(entry.path))
            except OSError:
                continue
        else:
            try:
                os.chmod(cur, stat.S_IMODE(st.st_mode) | 0o200)
            except OSError:
                pass


def freeze_tree_readonly(root: Path) -> None:
    """Remove write bits on all directories in root (bottom-up)."""
    dirs: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dpath = Path(dirpath)
        dirs.append(dpath)
        for name in filenames:
            fpath = dpath / name
            st = os.lstat(fpath)
            if stat.S_ISREG(st.st_mode):
                os.chmod(fpath, stat.S_IMODE(st.st_mode) & ~0o222)
    for dpath in reversed(dirs):
        st = os.lstat(dpath)
        if stat.S_ISDIR(st.st_mode):
            os.chmod(dpath, stat.S_IMODE(st.st_mode) & ~0o222)


def _normalize_merged_usr_link(link_path: str) -> str:
    if link_path.startswith('/bin/'):
        return '/usr' + link_path
    if link_path.startswith('/sbin/'):
        return '/usr' + link_path
    if link_path.startswith('/lib/'):
        return '/usr' + link_path
    return link_path


def apply_openwrt_alternatives(staging: Path) -> list[tuple[str, str]]:
    """Apply OpenWrt /usr/lib/apk/packages/*.alternatives symlinks and /usr/bin/sh -> bash."""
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
                link_path = _normalize_merged_usr_link(parts[1])
                target = _normalize_merged_usr_link(parts[2])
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

    # Ensure /usr/bin/sh -> bash so /bin/sh resolves to /usr/bin/bash.
    sh_link = staging / 'usr/bin/sh'
    if sh_link.is_symlink() or sh_link.exists():
        sh_link.unlink()
    os.symlink('bash', sh_link)
    applied.append(('/usr/bin/sh', 'bash'))
    return applied


def _scan_for_private_keys(root: Path) -> list[str]:
    found = []
    for dirpath, _, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            fpath = Path(dirpath) / name
            st = os.lstat(fpath)
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = fpath.relative_to(root).as_posix()
            if 'private-key' in name or name.endswith('.key'):
                found.append(rel)
                continue
            if name.endswith('.pem') and st.st_size < 65536:
                data = fpath.read_bytes()
                if b'PRIVATE KEY' in data:
                    found.append(rel)
    return found


def verify_seed_root(output_dir: Path, check_apk_verify: bool = True) -> list[str]:
    """Pure read-only audit of seed-root-m1, repo, and seed-manifest.json. Returns errors."""
    errors: list[str] = []
    manifest_path = output_dir / MANIFEST_NAME
    seed_root = output_dir / SEED_ROOT_NAME
    repo_dir = output_dir / REPO_DIR_NAME

    if not manifest_path.is_file():
        return [f'Missing manifest: {manifest_path}']
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid manifest JSON: {exc}']

    if manifest.get('mode', 'historical') != 'historical':
        errors.append(f'Unexpected legacy M1 mode: {manifest.get("mode")!r}')
    if manifest.get('stage') != 'm1':
        errors.append(f'Unexpected manifest stage: {manifest.get("stage")!r}')
    if not seed_root.is_dir():
        errors.append(f'Missing seed root directory: {seed_root}')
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
        p = seed_root / rel
        if not p.is_symlink():
            errors.append(f'Expected symlink {rel} -> {target}')
        elif os.readlink(p) != target:
            errors.append(f'Symlink {rel} points to {os.readlink(p)!r}, expected {target!r}')

    # 2. Verify /bin/sh resolves to /usr/bin/bash inside seed_root.
    sh_path = seed_root / 'usr/bin/sh'
    bash_path = seed_root / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file():
        errors.append('Missing /usr/bin/sh symlink or /usr/bin/bash binary')
    else:
        resolved = sh_path.resolve()
        if resolved != bash_path.resolve():
            errors.append(f'/bin/sh resolves to {resolved}, expected {bash_path.resolve()}')

    # 3. Verify no /usr/bin/apk, no /etc/apk/repositories*, and /etc/apk only has arch, world, keys.
    if (seed_root / 'usr/bin/apk').exists() or (seed_root / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk exists in seed-root-m1')
    etc_apk = seed_root / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk directory in seed-root-m1')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    # 4. Verify no private keys in seed_root.
    priv_keys = _scan_for_private_keys(seed_root)
    if priv_keys:
        errors.append(f'Private key files found inside seed-root-m1: {priv_keys}')

    # 5. Verify /etc/apk/keys contains only public-key.pem, hash matches manifest,
    #    and APK installed DB + effective topdir/.config match manifest.
    keys_dir = seed_root / 'etc/apk/keys'
    if not keys_dir.is_dir():
        errors.append('Missing /etc/apk/keys directory in seed-root-m1')
    else:
        key_entries = sorted(p.name for p in keys_dir.iterdir())
        if key_entries != ['public-key.pem']:
            errors.append(f'/etc/apk/keys entries {key_entries} != [public-key.pem]')

    pub_in_root = keys_dir / 'public-key.pem'
    if not pub_in_root.is_file():
        errors.append('Missing /etc/apk/keys/public-key.pem in seed-root-m1')
    elif sha256_file(pub_in_root) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against manifest')

    if not (seed_root / 'usr/lib/apk/db/installed').is_file():
        errors.append('Missing /usr/lib/apk/db/installed in seed-root-m1')

    expected_cfg_sha = manifest.get('config_effective_sha256')
    if not expected_cfg_sha:
        errors.append('Manifest missing config_effective_sha256')
    else:
        topdir_cfg = output_dir / TOPDIR_NAME / '.config'
        if not topdir_cfg.is_file():
            errors.append(f'Missing effective seed config: {topdir_cfg}')
        elif sha256_file(topdir_cfg) != expected_cfg_sha:
            errors.append('topdir/.config SHA-256 mismatch against manifest config_effective_sha256')

    # 6. Verify repo index, APKs, and blacklist.
    index_path = repo_dir / 'packages.adb'
    if not index_path.is_file():
        errors.append(f'Missing repo index: {index_path}')
    elif sha256_file(index_path) != manifest.get('index_sha256'):
        errors.append('packages.adb SHA-256 mismatch against manifest')

    manifest_apks = manifest.get('apks') or {}
    if not isinstance(manifest_apks, dict) or not manifest_apks:
        errors.append('Manifest has empty apks map')
    else:
        actual_apks = sorted(p.name for p in repo_dir.glob('*.apk'))
        if actual_apks != sorted(manifest_apks.keys()):
            errors.append('Repo APK set does not match manifest')
        for apk_name, expected_hash in sorted(manifest_apks.items()):
            pkg = apk_package_name(apk_name)
            if is_forbidden_pkg(pkg):
                errors.append(f'Forbidden package in repo: {apk_name}')
            apk_path = repo_dir / apk_name
            if not apk_path.is_file():
                errors.append(f'Missing APK in repo: {apk_name}')
            elif sha256_file(apk_path) != expected_hash:
                errors.append(f'APK SHA-256 mismatch: {apk_name}')

    # 7. Verify full root tree SHA-256.
    actual_tree_hash = compute_tree_sha256(seed_root)
    if actual_tree_hash != manifest.get('root_tree_sha256'):
        errors.append(
            f'seed-root-m1 tree SHA-256 mismatch: {actual_tree_hash} != {manifest.get("root_tree_sha256")}'
        )

    # 8. Mandatory read-only host apk verify when check_apk_verify is enabled.
    if check_apk_verify and not errors:
        host_apk = output_dir / TOPDIR_NAME / 'staging_dir/host/bin/apk'
        if not host_apk.is_file():
            errors.append(f'Missing host apk binary for signature verification: {host_apk}')
        else:
            res = subprocess.run(
                [
                    str(host_apk), 'verify',
                    '--keys-dir', str(seed_root / 'etc/apk/keys'),
                    str(index_path),
                    *[str(repo_dir / name) for name in sorted(manifest_apks.keys())],
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                detail = res.stderr.strip() or res.stdout.strip() or f'exit {res.returncode}'
                errors.append(f'host apk verify failed: {detail}')

    return errors


def host_tool_mount_receipt(directory):
    paths = json.loads((directory / 'host-tool-mounts.json').read_text())
    result = {}
    for src, dest in paths:
        source = Path(src)
        if not source.is_absolute() or not Path(dest).is_absolute() or dest in result:
            raise ValueError(f'Invalid M1 host tool mount: {dest}')
        result[dest] = {'path': src, 'sha256': compute_tree_sha256(source) if source.is_dir() else sha256_file(source)}
    return result


def verify_host_gcc_seed(output_dir: Path, config: Path, *, check_payload: bool = True,
                        formal_libc: bool = False) -> list[str]:
    """Verify the independent M2 sysroot and M3 scaffold identities."""
    manifests = {}
    errors = []
    for filename, kind in ((HOST_GCC_M2_MANIFEST, 'm1-host-gcc-m2'),
                           (HOST_GCC_M3_MANIFEST, 'm1-host-gcc-scaffold')):
        path = output_dir / filename
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            errors.append(f'M1 host-gcc requires {path}: {exc}')
            continue
        if not isinstance(record, dict) or record.get('kind') != kind or record.get('schema_version') != (2 if filename == HOST_GCC_M2_MANIFEST else 1):
            errors.append(f'Invalid M1 host-gcc manifest format: {path}')
            continue
        manifests[filename] = record
        if not config.is_file() or sha256_file(config) != record.get('config_sha256'):
            errors.append(f'M1 host-gcc effective configuration mismatch: {path}')
    if errors:
        return errors

    sysroot = output_dir / SEED_ROOT_NAME
    key_dir = sysroot / 'etc/apk/keys'
    public_key = key_dir / 'public-key.pem'
    if not sysroot.is_dir() or sysroot.resolve() != output_dir.resolve() / 'sysroot':
        errors.append(f'M1 host-gcc invalid sysroot location: {sysroot}')
    if not public_key.is_file():
        errors.append(f'M1 host-gcc missing public key: {public_key}')
    elif any(record.get('public_key_sha256') != sha256_file(public_key)
             for record in manifests.values()):
        errors.append(f'M1 host-gcc signing identity mismatch: {public_key}')
    driver = output_dir / 'stage1-driver'
    for file in (sysroot / 'usr/lib/Scrt1.o', sysroot / 'usr/lib/libc_nonshared.a',
                 sysroot / 'usr/include/linux/version.h', driver / 'bin/gcc', driver / 'bin/g++'):
        if not file.is_file():
            errors.append(f'M1 host-gcc missing required file: {file}')
    for name in ('gcc', 'g++'):
        if (sysroot / 'usr/bin' / name).exists() or (sysroot / 'usr/bin' / name).is_symlink():
            errors.append(f'M1 host-gcc unexpected packaged compiler: {name}')

    scaffold = manifests[HOST_GCC_M3_MANIFEST]
    m2 = manifests[HOST_GCC_M2_MANIFEST]
    repository = output_dir / REPO_DIR_NAME
    index = repository / 'packages.adb'
    files = sorted(repository.glob('*.apk'))
    apks = scaffold.get('apks')
    if not isinstance(apks, dict) or not files or set(apks) != {p.name for p in files}:
        errors.append(f'M1 host-gcc scaffold APK set mismatch: {repository}')
    elif check_payload:
        for path in files:
            if sha256_file(path) != apks[path.name]:
                errors.append(f'M1 host-gcc scaffold APK digest mismatch: {path}')
    if not index.is_file() or sha256_file(index) != scaffold.get('index_sha256'):
        errors.append(f'M1 host-gcc scaffold index digest mismatch: {index}')
    scaffold_digest = scaffold.get('index_sha256')
    if m2.get('scaffold_index_sha256') != scaffold_digest:
        errors.append('M1 host-gcc sysroot and scaffold manifests describe different builds')
    if formal_libc and not (output_dir / 'm2-tools-root/usr/bin/make').is_file():
        errors.append(f'M1 host-gcc tools layer missing: {output_dir / "m2-tools-root"}')

    identity = m2.get('build_input_identity') or {}
    sources = m2.get('sources') or {}
    recipes = {src.partition(':')[2] for src in sources if ':' in src}
    archive_names = {src for src in sources if ':' not in src}
    if (not all(identity.get(key) for key in ('tools', 'revisions', 'bootstrap_script_sha256'))
            or not all(any(name.startswith(prefix) for name in archive_names)
                       for prefix in ('linux-', 'gcc-', 'glibc-', 'binutils-', 'Python-', 'zlib-', 'zstd-'))
            or not all(re.fullmatch('[0-9a-f]{64}', rec.get('source_sha256', '')) for rec in sources.values())):
        errors.append('M1 host-gcc missing locked source or host tool identities')
    closures = output_dir / 'scaffold-closures.json'
    if not closures.is_file() or sha256_file(closures) != m2.get('scaffold_closures_sha256'):
        errors.append('M1 host-gcc missing or invalid recipe dependency closures')
    elif set(json.loads(closures.read_text())) != recipes or not recipes:
        errors.append('M1 host-gcc recipe sources do not match dependency closures')
    if not m2.get('host_tool_mounts'):
        errors.append('M1 host-gcc missing host tool and runtime mount identities')
    elif check_payload:
        try:
            if host_tool_mount_receipt(output_dir) != m2['host_tool_mounts']:
                errors.append('M1 host tool mount identity mismatch')
        except (OSError, ValueError) as error:
            errors.append(f'Invalid M1 host tool mount receipt: {error}')
    if not m2.get('file_inventory_sha256'):
        errors.append('M1 host-gcc missing input file inventory identity')
    if check_payload and not errors:
        if 'file_inventory_sha256' in m2:
            inventory = output_dir / 'm2-input-files.json'
            if not inventory.is_file() or sha256_file(inventory) != m2['file_inventory_sha256']:
                errors.append(f'M1 host-gcc file inventory digest mismatch: {inventory}')
        if not errors:
            expected = json.loads(inventory.read_text())
            for name, tree in (('stage1_sysroot', sysroot), ('stage1_host_driver', driver),
                               ('formal_libc_build_tools', output_dir / 'm2-tools-root')):
                actual = {str(path.relative_to(tree)): ({'link': str(path.readlink())} if path.is_symlink()
                          else {'sha256': sha256_file(path)}) for path in tree.rglob('*')
                          if path.is_symlink() or path.is_file()}
                if actual != expected.get(name):
                    errors.append(f'M1 host-gcc per-file inventory mismatch: {name}')
        for path, field in ((sysroot, 'root_tree_sha256'), (driver, 'stage1_driver_tree_sha256')):
            if compute_tree_sha256(path) != m2.get(field):
                errors.append(f'M1 host-gcc tree digest mismatch: {path}')
        if compute_tree_sha256(output_dir / 'm2-tools-root') != m2.get('m2_tools_tree_sha256'):
            errors.append(f'M1 host-gcc tools layer identity mismatch: {output_dir / "m2-tools-root"}')
        if _scan_for_private_keys(sysroot):
            errors.append(f'M1 host-gcc misplaced private key in {sysroot}')
        apk = output_dir / TOPDIR_NAME / 'staging_dir/host/bin/apk'
        if not apk.is_file():
            errors.append(f'M1 host-gcc missing APK verifier: {apk}')
        else:
            completed = subprocess.run([str(apk), 'verify', '--keys-dir', str(key_dir),
                                        str(index), *map(str, files)], capture_output=True, text=True)
            if completed.returncode:
                errors.append(f'M1 host-gcc scaffold signature verification failed: {completed.stderr}')
    return errors


def _clean_make_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in (
        'OPENWRT_BUILD',
        'TOPDIR',
        'MAKELEVEL',
        'MAKEFLAGS',
        'MFLAGS',
        'MAKE_JOBSERVER',
        'NATIVE_PREP_MODE',
        'STAGING_DIR',
        'STAGING_DIR_HOST',
        'STAGING_DIR_HOSTPKG',
        'TOOLCHAIN_DIR',
        'TARGET_CROSS',
        'PKG_CONFIG_PATH',
        'CFLAGS',
        'CXXFLAGS',
        'LDFLAGS',
        'CPPFLAGS',
        'NATIVE_ROOT',
    ):
        env.pop(key, None)
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    env['TZ'] = 'UTC'
    return env


def _run_logged(cmd: list[str], cwd: Path, log_path: Path, env: dict[str, str]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('wb') as lf:
        lf.write(f'+ {" ".join(cmd)}\n'.encode('utf-8'))
        lf.flush()
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            lf.write(line)
            sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f'Command failed (exit {rc}): {" ".join(cmd)} (see {log_path})')


def prepare_seed_topdir(repo: Path, topdir: Path, seed_config: Path) -> None:
    """Create an isolated OpenWrt TOPDIR referencing repo sources read-only and sharing dl/."""
    if topdir.exists():
        make_tree_writable(topdir)
        shutil.rmtree(topdir)
    topdir.mkdir(parents=True, exist_ok=True)

    for entry in TOPDIR_SYMLINK_ENTRIES:
        src = repo / entry
        if src.exists():
            os.symlink(src, topdir / entry)

    # Share verified download cache only.
    dl_dir = repo / 'dl'
    dl_dir.mkdir(parents=True, exist_ok=True)
    os.symlink(dl_dir, topdir / 'dl')

    # scripts/config is compiled in-place; copy only scripts/config and symlink the rest of scripts/.
    scripts_dir = topdir / 'scripts'
    scripts_dir.mkdir(parents=True, exist_ok=True)
    for item in sorted((repo / 'scripts').iterdir()):
        if item.name == 'config':
            shutil.copytree(item, scripts_dir / 'config')
        else:
            os.symlink(item, scripts_dir / item.name)

    for empty_dir in ('tmp', 'build_dir', 'staging_dir', 'bin', 'logs'):
        (topdir / empty_dir).mkdir(parents=True, exist_ok=True)

    shutil.copyfile(seed_config, topdir / '.config')


def _git_head(path: Path) -> str:
    res = subprocess.run(
        ['git', '-C', str(path), 'rev-parse', 'HEAD'],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    return res.stdout.strip() if res.returncode == 0 else 'unknown'


def verify_gawk_sanity(seed_root: Path) -> list[str]:
    """Run an isolated bwrap check ensuring seed-root gawk lacks the 5.4.1 --disable-mpfr bug."""
    gawk_bin = seed_root / 'usr/bin/gawk'
    if not gawk_bin.is_file():
        return [f'Missing /usr/bin/gawk inside {seed_root}']
    probe = 'BEGIN { if (a["x"] == "") ; a["x"] = a["x"] "ok"; print a["x"] }'
    res = subprocess.run(
        [
            'bwrap',
            '--unshare-all',
            '--clearenv',
            '--setenv', 'PATH', '/usr/bin:/bin',
            '--setenv', 'LC_ALL', 'C',
            '--ro-bind', str(seed_root), '/',
            '--dev', '/dev',
            '--proc', '/proc',
            '--tmpfs', '/tmp',
            '--',
            '/usr/bin/gawk',
            probe,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        detail = res.stderr.strip() or res.stdout.strip() or f'exit {res.returncode}'
        return [f'gawk sanity probe failed: {detail}']
    if res.stdout != 'ok\n':
        return [
            f'gawk uninitialized-array concat regression detected: expected "ok", got {res.stdout!r}'
        ]
    return []


def _assemble_seed_root(
    repo: Path,
    output_dir: Path,
    seed_config: Path,
    topdir: Path,
    env: dict[str, str],
) -> None:
    """Merge M1 APKs, re-sign index, cleanly install into empty staging root, audit, and freeze."""
    repo_dir = output_dir / REPO_DIR_NAME
    logs_dir = output_dir / LOGS_DIR_NAME
    seed_root = output_dir / SEED_ROOT_NAME
    manifest_path = output_dir / MANIFEST_NAME
    effective_cfg = topdir / '.config'
    priv_key = topdir / 'private-key.pem'
    pub_key = topdir / 'public-key.pem'

    if repo_dir.exists():
        make_tree_writable(repo_dir)
        shutil.rmtree(repo_dir)

    # 5. Merge APKs and build self-signed packages.adb via scripts/apk-index.py.
    apk_dirs: list[Path] = []
    bin_systemd = topdir / 'bin/systemd'
    for sub in sorted(bin_systemd.glob('packages/*/*')):
        if sub.is_dir():
            apk_dirs.append(sub)
    for sub in sorted(bin_systemd.glob('targets/*/*/packages')):
        if sub.is_dir():
            apk_dirs.append(sub)
    if not apk_dirs:
        raise RuntimeError(f'No APK output directories found under {bin_systemd}')

    apk_index_py = repo / 'scripts/apk-index.py'
    _run_logged(
        [sys.executable, str(apk_index_py), 'merge', '--dest', str(repo_dir), *[str(d) for d in apk_dirs]],
        topdir,
        logs_dir / '07-apk-merge.log',
        env,
    )

    # Blacklist check on merged APKs.
    merged_apks = sorted(repo_dir.glob('*.apk'))
    if not merged_apks:
        raise RuntimeError(f'No APKs merged into {repo_dir}')
    bad_apks = [p.name for p in merged_apks if is_forbidden_pkg(apk_package_name(p.name))]
    if bad_apks:
        raise RuntimeError(f'Forbidden APKs produced in M1 repo: {bad_apks}')

    host_apk = topdir / 'staging_dir/host/bin/apk'
    with tempfile.TemporaryDirectory(dir=output_dir, prefix='.idx-keys.') as tmp_k:
        tmp_k_path = Path(tmp_k)
        keys_dir = tmp_k_path / 'etc/apk/keys'
        keys_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        _run_logged(
            [
                sys.executable, str(apk_index_py), 'index',
                '--dir', str(repo_dir),
                '--apk', str(host_apk),
                '--root', str(tmp_k_path),
                '--keys-dir', str(keys_dir),
                '--sign', str(priv_key),
                '--make-index-json', str(repo / 'scripts/make-index-json.py'),
                '--arch', 'x86_64',
                '--force',
            ],
            topdir,
            logs_dir / '08-apk-index.log',
            env,
        )

    # 6. Build merged-/usr staging root, verify signatures, and offline install all M1 packages.
    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix='.seed-root-m1.staging.'))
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

        index_path = repo_dir / 'packages.adb'
        _run_logged(
            [
                str(host_apk), 'verify',
                '--keys-dir', str(staging / 'etc/apk/keys'),
                str(index_path),
                *[str(p) for p in merged_apks],
            ],
            topdir,
            logs_dir / '09-apk-verify.log',
            env,
        )

        # Install all non-src packages from our verified M1 index.
        idx_data = json.loads((repo_dir / 'index.json').read_text())
        install_pkgs = sorted(
            pkg for pkg in idx_data.get('packages', {}).keys()
            if not pkg.endswith('-src')
        )
        if not install_pkgs:
            raise RuntimeError('No packages found in M1 index.json')

        _run_logged(
            [
                'unshare', '--user', '--map-root-user', '--net', '--',
                str(host_apk),
                '--root', str(staging),
                '--initdb',
                '--arch', 'x86_64',
                '--keys-dir', str(staging / 'etc/apk/keys'),
                '--no-network',
                '--no-cache',
                '--no-logfile',
                '--repositories-file', '/dev/null',
                '--repository', f'file://{index_path}',
                'add', '--no-scripts',
                *install_pkgs,
            ],
            topdir,
            logs_dir / '10-apk-install.log',
            env,
        )

        # Clean /etc/apk so only arch, world, keys remain.
        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink()

        apply_openwrt_alternatives(staging)

        # Host apk audit and apk audit --full (under userns uid 0 since audit rejects usermode).
        _run_logged(
            ['unshare', '--user', '--map-root-user', '--net', '--', str(host_apk), '--root', str(staging), 'audit'],
            topdir,
            logs_dir / '11-apk-audit.log',
            env,
        )
        _run_logged(
            ['unshare', '--user', '--map-root-user', '--net', '--', str(host_apk), '--root', str(staging), 'audit', '--full'],
            topdir,
            logs_dir / '12-apk-audit-full.log',
            env,
        )

        gawk_errors = verify_gawk_sanity(staging)
        if gawk_errors:
            raise RuntimeError('Staging gawk sanity check failed:\n  ' + '\n  '.join(gawk_errors))

        freeze_tree_readonly(staging)
        tree_sha256 = compute_tree_sha256(staging)
        apks_map = {p.name: sha256_file(p) for p in merged_apks}
        index_sha256 = sha256_file(index_path)
        pub_sha256 = sha256_file(pub_key)
        cfg_src_sha = sha256_file(seed_config)
        cfg_eff_sha = sha256_file(effective_cfg)
        gen_hash = hashlib.sha256(
            f'{cfg_eff_sha}:{index_sha256}:{tree_sha256}'.encode('utf-8')
        ).hexdigest()[:16]

        manifest = {
            'schema_version': 1,
            'stage': 'm1',
            'generation_id': f'm1-{gen_hash}',
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'repo_commit': _git_head(repo),
            'packages_feed_commit': _git_head(repo / 'feeds/packages'),
            'kernel_uapi_version': read_kernel_uapi_version(repo),
            'config_source': str(seed_config),
            'config_source_sha256': cfg_src_sha,
            'config_effective_sha256': cfg_eff_sha,
            'public_key_sha256': pub_sha256,
            'index_sha256': index_sha256,
            'apks': apks_map,
            'installed_packages': install_pkgs,
            'top_level_requests': M1_COMPILE_TARGETS,
            'root_tree_sha256': tree_sha256,
            'seed_root_rel': SEED_ROOT_NAME,
        }

        if seed_root.exists():
            make_tree_writable(seed_root)
            shutil.rmtree(seed_root)
        os.replace(staging, seed_root)
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    except BaseException:
        if staging.exists():
            make_tree_writable(staging)
            shutil.rmtree(staging, ignore_errors=True)
        raise

    errors = verify_seed_root(output_dir, check_apk_verify=True)
    if errors:
        raise RuntimeError('Post-build seed verification failed:\n  ' + '\n  '.join(errors))


def refresh_seed_targets(
    repo: Path,
    output_dir: Path,
    seed_config: Path,
    targets: list[str],
    jobs: int,
    verbose: bool,
) -> None:
    """Incrementally rebuild selected M1_COMPILE_TARGETS in existing topdir and cleanly re-assemble seed-root-m1."""
    allowed = set(M1_COMPILE_TARGETS)
    invalid = [t for t in targets if t not in allowed]
    if invalid:
        raise ValueError(f'--refresh-target only accepts entries from M1_COMPILE_TARGETS: {invalid}')

    topdir = output_dir / TOPDIR_NAME
    logs_dir = output_dir / LOGS_DIR_NAME
    for required in (
        topdir / '.config',
        topdir / 'staging_dir/host/bin/apk',
        topdir / 'private-key.pem',
        topdir / 'public-key.pem',
    ):
        if not required.is_file():
            raise RuntimeError(f'Cannot refresh M1 seed; missing existing topdir artifact: {required}')

    env = _clean_make_env()
    v_args = ['V=s'] if verbose else []

    # Refresh package metadata & verify config blacklist before compiling.
    _run_logged(['make', 'defconfig'], topdir, logs_dir / '01-defconfig.log', env)
    effective_cfg = topdir / '.config'
    violations = check_config_blacklist(effective_cfg)
    if violations:
        raise RuntimeError(f'Effective seed .config contains forbidden packages: {violations}')
    shutil.copyfile(effective_cfg, logs_dir / 'effective-native-seed.config')

    clean_targets = [t[:-len('/compile')] + '/clean' for t in targets]
    _run_logged(
        ['make', f'-j{jobs}', *v_args, *clean_targets],
        topdir,
        logs_dir / '06a-m1-refresh-clean.log',
        env,
    )
    _run_logged(
        ['make', f'-j{jobs}', *v_args, *targets],
        topdir,
        logs_dir / '06b-m1-refresh-compile.log',
        env,
    )

    _assemble_seed_root(repo, output_dir, seed_config, topdir, env)


def build_seed(repo: Path, output_dir: Path, seed_config: Path, jobs: int, verbose: bool) -> None:
    topdir = output_dir / TOPDIR_NAME
    logs_dir = output_dir / LOGS_DIR_NAME

    if output_dir.exists():
        make_tree_writable(output_dir)
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    prepare_seed_topdir(repo, topdir, seed_config)
    env = _clean_make_env()
    v_args = ['V=s'] if verbose else []

    # 1. Normalize .config with defconfig and audit against blacklist.
    _run_logged(['make', 'defconfig'], topdir, logs_dir / '01-defconfig.log', env)
    effective_cfg = topdir / '.config'
    violations = check_config_blacklist(effective_cfg)
    if violations:
        raise RuntimeError(f'Effective seed .config contains forbidden packages: {violations}')
    shutil.copyfile(effective_cfg, logs_dir / 'effective-native-seed.config')

    # 2. Build host tools, cross toolchain, and host apk.
    _run_logged(
        ['make', f'-j{jobs}', *v_args, 'tools/compile'],
        topdir,
        logs_dir / '02-tools-compile.log',
        env,
    )
    _run_logged(
        ['make', f'-j{jobs}', *v_args, 'toolchain/compile'],
        topdir,
        logs_dir / '03-toolchain-compile.log',
        env,
    )
    _run_logged(
        ['make', f'-j{jobs}', *v_args, 'package/system/apk/host/compile'],
        topdir,
        logs_dir / '04-apk-host-compile.log',
        env,
    )

    # 3. Generate isolated ECDSA prime256v1 signing keypair inside seed TOPDIR.
    host_openssl = topdir / 'staging_dir/host/bin/openssl'
    priv_key = topdir / 'private-key.pem'
    pub_key = topdir / 'public-key.pem'
    _run_logged(
        [str(host_openssl), 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', str(priv_key)],
        topdir,
        logs_dir / '05-keygen.log',
        env,
    )
    os.chmod(priv_key, 0o600)
    with pub_key.open('wb') as pf:
        subprocess.run(
            [str(host_openssl), 'ec', '-in', str(priv_key), '-pubout'],
            stdout=pf,
            check=True,
        )

    # 4. Explicitly compile M1 target packages (never world / package/compile).
    (logs_dir / 'top-level-requests.txt').write_text('\n'.join(M1_COMPILE_TARGETS) + '\n')
    _run_logged(
        ['make', f'-j{jobs}', *v_args, *M1_COMPILE_TARGETS],
        topdir,
        logs_dir / '06-m1-packages-compile.log',
        env,
    )

    _assemble_seed_root(repo, output_dir, seed_config, topdir, env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--config', type=Path, default=None)
    parser.add_argument('--jobs', type=int, default=max(1, os.cpu_count() or 4))
    parser.add_argument('--verify', action='store_true', help='Read-only audit of existing seed-root-m1')
    parser.add_argument('--dry-run', action='store_true', help='Print planned actions with zero writes')
    parser.add_argument('--verbose', action='store_true', help='Pass V=s to OpenWrt make')
    parser.add_argument(
        '--refresh-target',
        action='append',
        default=[],
        help='Incrementally rebuild one or more M1_COMPILE_TARGETS in existing topdir and cleanly re-install seed-root-m1',
    )
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    output_dir = (args.output_dir or (repo / DEFAULT_OUTPUT_REL)).resolve()
    seed_config = (args.config or (repo / DEFAULT_SEED_CONFIG)).resolve()

    if args.verify:
        errors = verify_seed_root(output_dir, check_apk_verify=True)
        if not errors:
            errors = verify_gawk_sanity(output_dir / SEED_ROOT_NAME)
        if errors:
            for err in errors:
                print(f'native-seed verify ERROR: {err}', file=sys.stderr)
            return 1
        print(f'native-seed verify OK: {output_dir / SEED_ROOT_NAME}')
        return 0

    try:
        rebuild = parse_rebuild_gate()
    except ValueError as exc:
        print(f'native-seed ERROR: {exc}', file=sys.stderr)
        return 2

    if args.dry_run:
        if args.refresh_target:
            mode = f'refresh({",".join(args.refresh_target)})'
        else:
            mode = 'rebuild' if rebuild else 'idempotent-build'
        print(f'native-seed dry-run ({mode}): repo={repo} output={output_dir} config={seed_config}')
        return 0

    if args.refresh_target:
        refresh_seed_targets(
            repo,
            output_dir,
            seed_config,
            targets=args.refresh_target,
            jobs=args.jobs,
            verbose=args.verbose,
        )
        print(f'native-seed: refreshed and verified {output_dir / SEED_ROOT_NAME}')
        return 0

    if not rebuild and (output_dir / SEED_ROOT_NAME).is_dir():
        errors = verify_seed_root(output_dir, check_apk_verify=True)
        if not errors:
            print(f'native-seed: reusing verified {output_dir / SEED_ROOT_NAME}')
            return 0
        print(
            'native-seed: existing seed-root-m1 failed verification; rebuilding:\n  '
            + '\n  '.join(errors),
            file=sys.stderr,
        )

    build_seed(repo, output_dir, seed_config, jobs=args.jobs, verbose=args.verbose)
    print(f'native-seed: built and verified {output_dir / SEED_ROOT_NAME}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
