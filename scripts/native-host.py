#!/usr/bin/env python3
"""Manage isolated build_dir/native-host/ packaging tools, keys, and base config (M3.1+)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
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
native_seed = _load_module('native_seed', 'native-seed.py')

DEFAULT_HOST_REL = 'build_dir/native-host'
DEFAULT_SEED_REL = 'build_dir/native-seed'
DEFAULT_M2_REL = 'build_dir/native-m2'
DEFAULT_BASE_CONFIG_REL = 'configs/native-seed.config'
MANIFEST_NAME = 'native-host-manifest.json'
SCHEMA_VERSION = 1
OPENSSL_WRAPPER = """#!/bin/sh
bindir=${0%/*}
export OPENSSL_CONF="${OPENSSL_CONF:-$bindir/../etc/ssl/openssl.cnf}"
exec "$bindir/openssl.bin" "$@"
"""

# Minimal host packaging and image assembly binaries copied from staging_dir/host/bin.
KERNEL_HOST_BINS = ('grub-mkimage', 'iucode_tool', 'bison', 'flex', 'm4', 'pkg-config', 'pkg-config.real')
REQUIRED_HOST_BINS = (
    'apk',
    'cpio',
    'faked',
    'fakeroot',
    'flock',
    'grub-bios-setup',
    'libdeflate-gzip',
    'mcopy',
    'mkfs.fat',
    'mkhash',
    'mksquashfs4',
    'mmd',
    'openssl',
    'patch',
    'patchelf',
    'pigz',
    'ptgen',
    'quilt',
    'sed',
    'tar',
    'xz',
    'zstd',
)

HOST_BIN_ALIASES: dict[str, str] = {
    'unxz': 'xz',
    'xzcat': 'xz',
    'unzstd': 'zstd',
    'zstdcat': 'zstd',
    'zstdmt': 'zstd',
}

# Host OS commands exposed via symlinks in staging_dir/host/bin so OpenWrt packaging
# scripts and helpers find standard host utilities deterministically.
HOST_PREREQ_COMMANDS: dict[str, tuple[str, ...]] = {
    'awk': ('gawk', 'awk'),
    'bash': ('bash',),
    'bzip2': ('bzip2',),
    'cp': ('cp',),
    'diff': ('diff',),
    'egrep': ('egrep',),
    'file': ('file',),
    'g++': ('g++',),
    'gcc': ('cc', 'gcc'),
    'getopt': ('getopt',),
    'git': ('git',),
    'grep': ('grep',),
    'gzip': ('gzip',),
    'install': ('install',),
    'perl': ('perl',),
    'python': ('python3',),
    'python3': ('python3',),
    'realpath': ('realpath',),
    'rsync': ('rsync',),
    'seq': ('seq',),
    'stat': ('stat',),
    'unzip': ('unzip',),
    'wget': ('wget',),
    'which': ('which',),
    'xorriso': ('xorriso',),
}

# Text scripts in staging_dir/host whose fallback prefix should be relocated away from native-seed.
RELOCATABLE_TEXT_FILES = (
    'bin/fakeroot',
    'bin/quilt',
    'share/quilt/mail',
    'share/quilt/scripts/edmail',
    'share/quilt/scripts/remove-trailing-ws',
    'share/quilt/scripts/backup-files',
    'share/quilt/scripts/patchfns',
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _read_m2_pubkey_sha256(m2_dir: Path) -> str | None:
    manifest = m2_dir / 'm2-manifest.json'
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    val = data.get('public_key_sha256')
    return str(val) if isinstance(val, str) and len(val) == 64 else None


def _derive_pubkey_from_privkey(openssl_bin: Path, priv_key: Path) -> str:
    env = os.environ.copy()
    cnf = openssl_bin.parent.parent / 'etc/ssl/openssl.cnf'
    if cnf.is_file():
        env['OPENSSL_CONF'] = str(cnf)
    out = subprocess.check_output(
        [str(openssl_bin), 'pkey', '-in', str(priv_key), '-pubout'],
        text=True,
        env=env,
    )
    return out


def _verify_keypair_match(openssl_bin: Path, priv_key: Path, pub_key: Path) -> list[str]:
    errors: list[str] = []
    if not priv_key.is_file():
        errors.append(f'missing private key: {priv_key}')
        return errors
    if not pub_key.is_file():
        errors.append(f'missing public key: {pub_key}')
        return errors
    mode = stat.S_IMODE(priv_key.stat().st_mode)
    if mode != 0o600:
        errors.append(f'private key {priv_key} must have mode 0600 (got {oct(mode)})')
    try:
        derived = _derive_pubkey_from_privkey(openssl_bin, priv_key).strip()
        actual = pub_key.read_text().strip()
        if derived != actual:
            errors.append(f'public key {pub_key} does not match private key {priv_key}')
    except subprocess.CalledProcessError as exc:
        errors.append(f'openssl failed to validate private key {priv_key}: {exc}')
    return errors


def _relocate_text_file(path: Path, old_prefix: str, new_prefix: str) -> None:
    if not path.is_file():
        return
    try:
        data = path.read_text()
    except UnicodeDecodeError:
        return
    if old_prefix in data:
        mode = stat.S_IMODE(path.stat().st_mode)
        path.write_text(data.replace(old_prefix, new_prefix))
        os.chmod(path, mode)


def _install_prereq_symlinks(repo: Path, dst_bin: Path) -> dict[str, str]:
    links: dict[str, str] = {}
    for name, candidates in HOST_PREREQ_COMMANDS.items():
        target = dst_bin / name
        if target.exists() or target.is_symlink():
            continue
        found = None
        for cand in candidates:
            resolved = shutil.which(cand, path='/usr/bin:/bin')
            if resolved:
                found = resolved
                break
        if found:
            os.symlink(found, target)
            links[name] = found
    for name, rel_script in (('ldconfig', 'scripts/noop.sh'), ('xxd', 'scripts/xxdi.pl')):
        script_path = repo / rel_script
        target = dst_bin / name
        if script_path.is_file() and not (target.exists() or target.is_symlink()):
            os.symlink(str(script_path), target)
            links[name] = str(script_path)
    return links


def _copy_host_toolset(src_host_dir: Path, dst_host_dir: Path, repo: Path) -> dict[str, str]:
    src_bin = src_host_dir / 'bin'
    src_lib = src_host_dir / 'lib'
    src_etc = src_host_dir / 'etc'
    src_share = src_host_dir / 'share'

    dst_bin = dst_host_dir / 'bin'
    dst_lib = dst_host_dir / 'lib'
    dst_etc = dst_host_dir / 'etc'
    dst_share = dst_host_dir / 'share'
    for d in (dst_bin, dst_lib, dst_etc, dst_share):
        d.mkdir(parents=True, exist_ok=True)

    tool_hashes: dict[str, str] = {}
    for name in REQUIRED_HOST_BINS + KERNEL_HOST_BINS:
        src = src_bin / name
        if not src.is_file():
            raise FileNotFoundError(f'Missing required host tool in source tree: {src}')
        dst = dst_bin / name
        shutil.copy2(src, dst)
        os.chmod(dst, 0o755)
        tool_hashes[f'bin/{name}'] = sha256_file(dst)

    for alias, target in HOST_BIN_ALIASES.items():
        dst = dst_bin / alias
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        os.symlink(target, dst)

    # Copy libfakeroot shared libraries only.
    fakeroot_libs = sorted(src_lib.glob('libfakeroot*.so*'))
    if not fakeroot_libs:
        raise FileNotFoundError(f'Missing libfakeroot*.so* in {src_lib}')
    for item in fakeroot_libs:
        dst = dst_lib / item.name
        if item.is_symlink():
            os.symlink(os.readlink(item), dst)
        else:
            shutil.copy2(item, dst)
            os.chmod(dst, 0o755)
            tool_hashes[f'lib/{item.name}'] = sha256_file(dst)

    # Copy quilt runtime assets.
    quilt_rc = src_etc / 'quilt.quiltrc'
    if not quilt_rc.is_file():
        raise FileNotFoundError(f'Missing quilt config: {quilt_rc}')
    shutil.copy2(quilt_rc, dst_etc / 'quilt.quiltrc')
    tool_hashes['etc/quilt.quiltrc'] = sha256_file(dst_etc / 'quilt.quiltrc')

    openssl_cnf = dst_etc / 'ssl/openssl.cnf'
    openssl_cnf.parent.mkdir()
    shutil.copy2(src_etc / 'ssl/openssl.cnf', openssl_cnf)
    openssl = dst_bin / 'openssl'
    openssl.replace(dst_bin / 'openssl.bin')
    openssl.write_text(OPENSSL_WRAPPER)
    openssl.chmod(0o755)
    for rel in ('bin/openssl', 'bin/openssl.bin', 'etc/ssl/openssl.cnf'):
        tool_hashes[rel] = sha256_file(dst_host_dir / rel)

    # GRUB generates its parser outside Kbuild. rules.mk exports M4 and
    # BISON_PKGDATADIR relative to this relocated host staging directory.
    shutil.copytree(src_share / 'bison', dst_share / 'bison')
    for item in (dst_share / 'bison').rglob('*'):
        if item.is_file():
            tool_hashes[item.relative_to(dst_host_dir).as_posix()] = sha256_file(item)
    quilt_share = src_share / 'quilt'
    if not quilt_share.is_dir():
        raise FileNotFoundError(f'Missing quilt share directory: {quilt_share}')
    shutil.copytree(quilt_share, dst_share / 'quilt', symlinks=True)

    # Relocate fallback paths in text scripts away from src_host_dir to dst_host_dir.
    old_prefix = str(src_host_dir.resolve())
    new_prefix = str(dst_host_dir.resolve())
    for rel in RELOCATABLE_TEXT_FILES:
        p = dst_host_dir / rel
        _relocate_text_file(p, old_prefix, new_prefix)
        if rel in tool_hashes and p.is_file():
            tool_hashes[rel] = sha256_file(p)

    _install_prereq_symlinks(repo, dst_bin)
    return tool_hashes


def _install_keys(
    keys_dir: Path,
    openssl_bin: Path,
    priv_src: Path | None,
    pub_src: Path | None,
    generate_new: bool,
    m2_pubkey_sha256: str | None,
) -> tuple[str, str]:
    keys_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(keys_dir, 0o700)
    dst_priv = keys_dir / 'private-key.pem'
    dst_pub = keys_dir / 'public-key.pem'

    if generate_new:
        if m2_pubkey_sha256 is not None:
            raise RuntimeError(
                'Refusing --generate-new-keys while existing m2-manifest.json is present '
                f'(expected public_key_sha256={m2_pubkey_sha256}). '
                'Pass --key-dir <DIR> with the M2 signing keypair, or remove build_dir/native-m2 '
                'to start a fresh trust chain from M2.'
            )
        subprocess.run(
            [str(openssl_bin), 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', str(dst_priv)],
            check=True,
        )
        os.chmod(dst_priv, 0o600)
        subprocess.run(
            [str(openssl_bin), 'pkey', '-in', str(dst_priv), '-pubout', '-out', str(dst_pub)],
            check=True,
        )
        os.chmod(dst_pub, 0o644)
    else:
        if priv_src is None or pub_src is None:
            raise RuntimeError(
                'Missing signing keypair: specify --key-dir <DIR> (or NATIVE_KEY_APK_SEC / '
                'NATIVE_KEY_APK_PUB), use --from-seed, or pass --generate-new-keys for a fresh chain'
            )
        if not priv_src.is_file():
            raise FileNotFoundError(f'Missing private key: {priv_src}')
        if not pub_src.is_file():
            raise FileNotFoundError(f'Missing public key: {pub_src}')
        shutil.copyfile(priv_src, dst_priv)
        os.chmod(dst_priv, 0o600)
        shutil.copyfile(pub_src, dst_pub)
        os.chmod(dst_pub, 0o644)

    errs = _verify_keypair_match(openssl_bin, dst_priv, dst_pub)
    if errs:
        raise RuntimeError('; '.join(errs))

    pub_sha = sha256_file(dst_pub)
    if m2_pubkey_sha256 is not None and pub_sha != m2_pubkey_sha256:
        raise RuntimeError(
            f'Public key SHA-256 mismatch against m2-manifest.json: '
            f'got {pub_sha}, expected {m2_pubkey_sha256}'
        )
    return pub_sha, sha256_file(dst_priv)


def _check_elf_deps_and_rpath(staging_host: Path) -> list[str]:
    errors: list[str] = []
    patchelf = staging_host / 'bin/patchelf'
    if not patchelf.is_file():
        return [f'missing patchelf: {patchelf}']
    elf_paths: list[Path] = [
        staging_host / 'bin' / ('openssl.bin' if name == 'openssl' else name)
        for name in REQUIRED_HOST_BINS
    ]
    for lib_item in sorted((staging_host / 'lib').glob('libfakeroot*.so*')):
        if lib_item.is_file() and not lib_item.is_symlink():
            elf_paths.append(lib_item)
    forbidden_substrings = ('/tmp/', 'native-seed', 'kernel-tree', 'staging_dir/target-')
    for p in elf_paths:
        if not p.is_file():
            continue
        with p.open('rb') as f:
            magic = f.read(4)
        if magic != b'\x7fELF':
            continue
        res = subprocess.run(
            [str(patchelf), '--print-rpath', str(p)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            errors.append(f'patchelf --print-rpath failed for {p}: {res.stderr.strip()}')
        else:
            rpath = res.stdout.strip()
            if rpath:
                errors.append(f'host tool {p} has non-empty RPATH/RUNPATH: {rpath}')
        ldd_res = subprocess.run(
            ['ldd', str(p)],
            capture_output=True,
            text=True,
            check=False,
        )
        if ldd_res.returncode != 0:
            errors.append(f'ldd failed for {p}: {ldd_res.stderr.strip() or ldd_res.stdout.strip()}')
            continue
        for line in ldd_res.stdout.splitlines():
            if 'not found' in line:
                errors.append(f'host tool {p} has unresolved shared library: {line.strip()}')
            elif '=>' in line:
                rhs = line.split('=>', 1)[1].strip().split(' ', 1)[0]
                for bad in forbidden_substrings:
                    if bad in rhs:
                        errors.append(f'host tool {p} links forbidden library path {rhs}')
    return errors


def _check_symlinks(staging_host: Path) -> list[str]:
    errors: list[str] = []
    bin_dir = staging_host / 'bin'
    forbidden_substrings = ('/tmp/', 'native-seed', 'kernel-tree')
    for entry in sorted(bin_dir.iterdir()):
        if not entry.is_symlink():
            continue
        if not entry.exists():
            errors.append(f'broken host tool symlink: {entry} -> {os.readlink(entry)}')
            continue
        resolved = str(entry.resolve())
        for bad in forbidden_substrings:
            if bad in resolved:
                errors.append(f'host tool symlink {entry} resolves to forbidden path {resolved}')
    return errors


def _bootstrap_host_tools_from_source(repo: Path, jobs: int, verbose: bool, work_root: Path) -> None:
    """Build OpenWrt host packaging and image assembly tool subset in a temporary topdir."""
    topdir = work_root / 'topdir'
    topdir.mkdir(parents=True, exist_ok=True)
    for entry in repo.iterdir():
        if entry.name in ('.git', '.openwrt-checkout.lock', 'bin', 'build_dir', 'staging_dir',
                          'tmp', 'logs', '.config', '.config.old'):
            continue
        os.symlink(entry, topdir / entry.name)
    (topdir / 'build_dir').mkdir()
    (topdir / 'staging_dir').mkdir()
    (topdir / 'tmp').mkdir()
    (topdir / 'logs').mkdir()
    shutil.copyfile(repo / DEFAULT_BASE_CONFIG_REL, topdir / '.config')

    # The temporary topdir is a separate top-level build using the OpenWrt host-tools track.
    env = native_seed._clean_make_env()
    env['TOPDIR'] = str(topdir)
    env['NATIVE_KERNEL_TRACK'] = '1'

    v_args = ['V=s'] if verbose else []
    track_args = ['NATIVE_KERNEL_TRACK=1']
    subprocess.run(['make', '-C', str(topdir), *track_args, 'defconfig'], env=env, check=True)
    subprocess.run(['make', '-C', str(topdir), *track_args, 'prereq'], env=env, check=True)
    tool_targets = [
        'tools/flock/compile',
        'tools/libdeflate/compile',
        'tools/cpio/compile',
        'tools/zstd/compile',
        'tools/zlib/compile',
        'tools/lz4/compile',
        'tools/sed/compile',
        'tools/patch/compile',
        'tools/tar/compile',
        'tools/xz/compile',
        'tools/fakeroot/compile',
        'tools/patchelf/compile',
        'tools/quilt/compile',
        'tools/libressl/compile',
        'tools/bison/compile',
        'tools/m4/compile',
        'tools/pkgconf/compile',
        'tools/flex/compile',
        'tools/squashfs4/compile',
        'tools/firmware-utils/compile',
        'tools/dosfstools/compile',
        'tools/mtools/compile',
        'tools/pigz/compile',
        'package/system/apk/host/compile',
    ]
    subprocess.run(
        ['make', '-C', str(topdir), f'-j{jobs}', *track_args, *v_args, *tool_targets],
        env=env,
        check=True,
    )
    # Build host-side grub-bios-setup via OpenWrt's package/boot/grub2 host recipe.
    subprocess.run(
        [
            'make', '-C', str(topdir), f'-j{jobs}', *track_args, *v_args,
            'TARGET_RANLIB=ranlib',
            'package/boot/grub2/host/compile',
            'package/system/iucode-tool/host/compile',
        ],
        env=env,
        check=True,
    )


def build_native_host(
    repo: Path,
    output_dir: Path,
    mode: str,
    seed_dir: Path,
    m2_dir: Path,
    key_dir: Path | None = None,
    generate_new_keys: bool = False,
    jobs: int = 8,
    verbose: bool = False,
) -> dict:
    repo = repo.resolve()
    output_dir = output_dir.resolve()
    seed_dir = seed_dir.resolve()
    m2_dir = m2_dir.resolve()
    m2_pubkey_sha256 = _read_m2_pubkey_sha256(m2_dir)

    bootstrap_tmp: Path | None = None
    try:
        if mode == 'from-seed':
            src_topdir = seed_dir / 'topdir'
            src_host_dir = src_topdir / 'staging_dir/host'
            src_config = src_topdir / '.config'
            if not src_host_dir.is_dir():
                raise FileNotFoundError(f'Missing M1 host staging_dir: {src_host_dir}')
            if not src_config.is_file():
                src_config = repo / DEFAULT_BASE_CONFIG_REL
            priv_src = key_dir / 'private-key.pem' if key_dir else src_topdir / 'private-key.pem'
            pub_src = key_dir / 'public-key.pem' if key_dir else src_topdir / 'public-key.pem'
        elif mode == 'bootstrap-from-source':
            bootstrap_tmp = Path(tempfile.mkdtemp(prefix='openwrt-native-host-bootstrap-'))
            _bootstrap_host_tools_from_source(repo, jobs, verbose, bootstrap_tmp)
            src_topdir = bootstrap_tmp / 'topdir'
            src_host_dir = src_topdir / 'staging_dir/host'
            src_config = src_topdir / '.config'
            env_sec = os.environ.get('NATIVE_KEY_APK_SEC')
            env_pub = os.environ.get('NATIVE_KEY_APK_PUB')
            if key_dir is not None:
                priv_src = key_dir / 'private-key.pem'
                pub_src = key_dir / 'public-key.pem'
            elif env_sec and env_pub:
                priv_src = Path(env_sec)
                pub_src = Path(env_pub)
            elif (output_dir / 'keys/private-key.pem').is_file() and (output_dir / 'keys/public-key.pem').is_file():
                priv_src = output_dir / 'keys/private-key.pem'
                pub_src = output_dir / 'keys/public-key.pem'
            else:
                priv_src = None
                pub_src = None
        else:
            raise ValueError(f'Unsupported mode: {mode}')

        output_dir.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix='.native-host-staging-', dir=output_dir.parent))
        try:
            dst_host_dir = staging / 'staging_dir/host'
            tool_hashes = _copy_host_toolset(src_host_dir, dst_host_dir, repo)
            # Re-relocate text files to final output_dir/staging_dir/host path.
            final_host_dir = output_dir / 'staging_dir/host'
            for rel in RELOCATABLE_TEXT_FILES:
                p = dst_host_dir / rel
                _relocate_text_file(p, str(dst_host_dir.resolve()), str(final_host_dir.resolve()))
                if rel in tool_hashes and p.is_file():
                    tool_hashes[rel] = sha256_file(p)

            rpath_errs = _check_elf_deps_and_rpath(dst_host_dir)
            rpath_errs.extend(_check_symlinks(dst_host_dir))
            if rpath_errs:
                raise RuntimeError('Host tool ELF/symlink check failed: ' + '; '.join(rpath_errs))

            pub_sha, _ = _install_keys(
                keys_dir=staging / 'keys',
                openssl_bin=dst_host_dir / 'bin/openssl',
                priv_src=priv_src,
                pub_src=pub_src,
                generate_new=generate_new_keys,
                m2_pubkey_sha256=m2_pubkey_sha256,
            )

            dst_cfg = staging / 'native-base.config'
            shutil.copyfile(src_config, dst_cfg)
            os.chmod(dst_cfg, 0o644)
            cfg_sha = sha256_file(dst_cfg)

            manifest = {
                'schema_version': SCHEMA_VERSION,
                'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'source_mode': mode,
                'public_key_sha256': pub_sha,
                'm2_public_key_sha256': m2_pubkey_sha256,
                'config_sha256': cfg_sha,
                'tools': tool_hashes,
            }
            (staging / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')

            backup = output_dir.with_name(f'.{output_dir.name}.old.{os.getpid()}')
            if output_dir.exists():
                os.replace(output_dir, backup)
            try:
                os.replace(staging, output_dir)
                errors = verify_native_host(repo, output_dir, m2_dir)
                if errors:
                    raise RuntimeError('native-host verification failed: ' + ', '.join(errors))
            except BaseException:
                if output_dir.exists() and not staging.exists():
                    os.replace(output_dir, staging)
                if backup.exists() and not output_dir.exists():
                    os.replace(backup, output_dir)
                raise
            if backup.exists():
                shutil.rmtree(backup)
            return manifest
        except BaseException:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            raise
    finally:
        if bootstrap_tmp is not None and bootstrap_tmp.exists():
            shutil.rmtree(bootstrap_tmp, ignore_errors=True)


def verify_native_host(repo: Path, output_dir: Path, m2_dir: Path | None = None) -> list[str]:
    repo = repo.resolve()
    output_dir = output_dir.resolve()
    m2_dir = (m2_dir or (repo / DEFAULT_M2_REL)).resolve()
    errors: list[str] = []

    manifest_path = output_dir / MANIFEST_NAME
    staging_host = output_dir / 'staging_dir/host'
    keys_dir = output_dir / 'keys'
    priv_key = keys_dir / 'private-key.pem'
    pub_key = keys_dir / 'public-key.pem'
    base_cfg = output_dir / 'native-base.config'

    if not manifest_path.is_file():
        return [f'missing native-host manifest: {manifest_path}']
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return [f'invalid native-host manifest {manifest_path}: {exc}']

    if manifest.get('schema_version') != SCHEMA_VERSION:
        errors.append(f'unexpected schema_version: {manifest.get("schema_version")}')

    if not staging_host.is_dir():
        errors.append(f'missing staging_dir/host: {staging_host}')
    if not base_cfg.is_file():
        errors.append(f'missing native-base.config: {base_cfg}')
    elif sha256_file(base_cfg) != manifest.get('config_sha256'):
        errors.append('native-base.config SHA-256 mismatch against manifest')

    # A legacy host remains usable while the unified backend is opt-in.
    kernel_bins = KERNEL_HOST_BINS if (os.environ.get('NATIVE_KERNEL_BACKEND') == 'unified'
                                      or any(f'bin/{n}' in manifest.get('tools', {}) for n in KERNEL_HOST_BINS)) else ()
    for name in REQUIRED_HOST_BINS + kernel_bins:
        p = staging_host / 'bin' / name
        if not p.is_file() or p.is_symlink():
            errors.append(f'missing required host binary: {p}')
        elif not os.access(p, os.X_OK):
            errors.append(f'host binary is not executable: {p}')
    for alias in HOST_BIN_ALIASES:
        p = staging_host / 'bin' / alias
        if not p.is_symlink():
            errors.append(f'missing host binary alias symlink: {p}')

    if not list((staging_host / 'lib').glob('libfakeroot*.so*')):
        errors.append(f'missing libfakeroot*.so* in {staging_host / "lib"}')
    if not (staging_host / 'etc/quilt.quiltrc').is_file():
        errors.append('missing staging_dir/host/etc/quilt.quiltrc')
    if not (staging_host / 'share/quilt').is_dir():
        errors.append('missing staging_dir/host/share/quilt')

    tools = manifest.get('tools') or {}
    required = {f'bin/{name}' for name in REQUIRED_HOST_BINS + kernel_bins}
    if kernel_bins:
        required.update(('share/bison/m4sugar/m4sugar.m4', 'share/bison/skeletons/yacc.c'))
    required.update(('bin/openssl.bin', 'etc/ssl/openssl.cnf', 'etc/quilt.quiltrc'))
    if missing := sorted(required - tools.keys()):
        errors.append(f'missing required tool digests: {", ".join(missing)}')
    for rel, expected_sha in sorted(tools.items()):
        p = staging_host / rel
        if not p.is_file():
            errors.append(f'manifest tool missing: {p}')
        elif sha256_file(p) != expected_sha:
            errors.append(f'manifest tool SHA-256 mismatch: {rel}')

    for rel in RELOCATABLE_TEXT_FILES:
        p = staging_host / rel
        if p.is_file():
            try:
                if 'native-seed' in p.read_text():
                    errors.append(f'residual native-seed reference in {p}')
            except UnicodeDecodeError:
                pass

    errors.extend(_check_elf_deps_and_rpath(staging_host))
    errors.extend(_check_symlinks(staging_host))

    openssl_bin = staging_host / 'bin/openssl'
    if openssl_bin.is_file():
        errors.extend(_verify_keypair_match(openssl_bin, priv_key, pub_key))
    if pub_key.is_file():
        pub_sha = sha256_file(pub_key)
        if pub_sha != manifest.get('public_key_sha256'):
            errors.append('public-key.pem SHA-256 mismatch against manifest')
        m2_pub_sha = _read_m2_pubkey_sha256(m2_dir)
        if m2_pub_sha is not None and pub_sha != m2_pub_sha:
            errors.append(
                f'public-key.pem SHA-256 ({pub_sha}) does not match m2-manifest.json ({m2_pub_sha})'
            )

    # Smoke-test key host tools with STAGING_DIR_HOST set.
    if not errors:
        env = {
            'PATH': f'{staging_host / "bin"}:/usr/bin:/bin',
            'STAGING_DIR_HOST': str(staging_host),
            'LC_ALL': 'C',
            'LANG': 'C',
        }
        smoke_cmds = [
            [str(staging_host / 'bin/apk'), '--version'],
            [str(staging_host / 'bin/fakeroot'), '--version'],
            [str(staging_host / 'bin/quilt'), '--version'],
            [str(staging_host / 'bin/mkhash'), 'sha256', '/dev/null'],
            [str(staging_host / 'bin/patchelf'), '--version'],
            [str(staging_host / 'bin/mksquashfs4'), '-version'],
            [str(staging_host / 'bin/mkfs.fat'), '--help'],
            [str(staging_host / 'bin/mcopy'), '--version'],
            [str(staging_host / 'bin/mmd'), '--version'],
            [str(staging_host / 'bin/pigz'), '--version'],
            [str(staging_host / 'bin/grub-bios-setup'), '--version'],
            [str(staging_host / 'bin/openssl'), 'req', '-new', '-key', str(priv_key),
             '-subj', '/CN=native-host verification', '-out', '/dev/null'],
        ]
        smoke_cmds.extend([str(staging_host / 'bin' / name), '--version'] for name in kernel_bins)
        for cmd in smoke_cmds:
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                errors.append(f'host tool smoke failed ({cmd[0]}): rc={res.returncode} {res.stderr.strip()}')
        ptgen_res = subprocess.run(
            [str(staging_host / 'bin/ptgen'), '-?'],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if 'Usage:' not in (ptgen_res.stdout + ptgen_res.stderr):
            errors.append(
                f'host tool smoke failed ({staging_host / "bin/ptgen"}): '
                f'rc={ptgen_res.returncode} {ptgen_res.stderr.strip()}'
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--seed-dir', type=Path, default=None)
    parser.add_argument('--m2-dir', type=Path, default=None)
    parser.add_argument('--key-dir', type=Path, default=None)
    parser.add_argument('--from-seed', action='store_true')
    parser.add_argument('--bootstrap-from-source', action='store_true')
    parser.add_argument('--generate-new-keys', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 8)
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    output_dir = (args.output_dir or (repo / DEFAULT_HOST_REL)).resolve()
    seed_dir = (args.seed_dir or (repo / DEFAULT_SEED_REL)).resolve()
    m2_dir = (args.m2_dir or (repo / DEFAULT_M2_REL)).resolve()

    if args.from_seed and args.bootstrap_from_source:
        print('native-host ERROR: specify at most one of --from-seed or --bootstrap-from-source', file=sys.stderr)
        return 2

    if args.verify:
        errors = verify_native_host(repo, output_dir, m2_dir=m2_dir)
        if errors:
            for err in errors:
                print(f'native-host verify ERROR: {err}', file=sys.stderr)
            return 1
        print(f'native-host verify OK: {output_dir}')
        return 0

    mode = 'from-seed' if args.from_seed else 'bootstrap-from-source'
    try:
        with checkout_lock.acquire_checkout_lock(repo):
            manifest = build_native_host(
                repo=repo,
                output_dir=output_dir,
                mode=mode,
                seed_dir=seed_dir,
                m2_dir=m2_dir,
                key_dir=args.key_dir.resolve() if args.key_dir else None,
                generate_new_keys=args.generate_new_keys,
                jobs=args.jobs,
                verbose=args.verbose,
            )
            errors = verify_native_host(repo, output_dir, m2_dir=m2_dir)
            if errors:
                for err in errors:
                    print(f'native-host verify ERROR: {err}', file=sys.stderr)
                return 1
    except BaseException as exc:
        print(f'native-host ERROR: {exc}', file=sys.stderr)
        return 1

    print(
        f'native-host OK ({mode}): {output_dir} '
        f'(tools={len(manifest["tools"])}, pubkey={manifest["public_key_sha256"][:16]}...)'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
