#!/usr/bin/env python3
"""Deterministic unified-repo offline rootfs and x86/64 UEFI/GPT image assembler."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid


SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent

DEFAULT_REPO_DIR_REL = 'bin/systemd/packages/x86_64'
DEFAULT_IMAGES_DIR_REL = 'bin/systemd/targets/x86/64-glibc'
DEFAULT_WORK_DIR_REL = 'build_dir/native'
DEFAULT_HOST_DIR_REL = 'build_dir/native-host/staging_dir/host'
DEFAULT_KEYS_DIR_REL = 'build_dir/native-host/keys'
DEFAULT_IMAGE_FILENAME = 'openwrt-x86-64-generic-squashfs-combined-efi.img.gz'
DEFAULT_INSTALLER_FILENAME = 'openwrt-x86-64-generic-installer.iso'
PRODUCERS_LEDGER_NAME = '.repo-producers.json'

REQUIRED_HOST_TOOLS = (
    'apk',
    'bash',
    'fakeroot',
    'mksquashfs4',
    'ptgen',
    'mkfs.fat',
    'mcopy',
    'mmd',
    'pigz',
    'grub-bios-setup',
    'tar',
    'gzip',
)

REQUIRED_GRUB_ASSETS = (
    'boot.img',
    'gpt-core.img',
    'bootx64.efi',
)
INSTALLER_GRUB_ASSETS = ('boot_hybrid.img', 'installer-eltorito.img', 'installer-bootx64.efi')

VALID_TRACKS = ('m2', 'kernel', 'userspace')
sys.path.insert(0, str(SCRIPTS_DIR))
import kbuild_helpers

KBUILD_HELPERS = kbuild_helpers.HELPERS
KBUILD_LOADER = kbuild_helpers.LOADER


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str | Path], *, cwd: Path | None = None, env: dict[str, str] | None = None,
        capture: bool = False) -> str:
    argv = [str(c) for c in cmd]
    if capture:
        res = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if res.returncode != 0:
            raise RuntimeError(
                f'Command failed (exit {res.returncode}): {" ".join(argv)}\n'
                f'stdout:\n{res.stdout[-4000:]}\nstderr:\n{res.stderr[-4000:]}'
            )
        return res.stdout
    res = subprocess.run(argv, cwd=cwd, env=env)
    if res.returncode != 0:
        raise RuntimeError(f'Command failed (exit {res.returncode}): {" ".join(argv)}')
    return ''


def write_text_atomic(path: Path, content: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def commit_image_artifacts(
    image: Path, staged: Path, manifest: Path, content: dict,
    *, installer: tuple[Path, Path] | None = None,
) -> None:
    """Commit the images and their shared manifest, restoring prior files on failure."""
    outputs = [(image, staged, content['image_sha256'])]
    if installer is not None:
        outputs.append((*installer, content['installer_iso']['sha256']))
    paths = [*(path for path, _, _ in outputs), manifest]
    if len(set(paths)) != len(paths):
        raise ValueError('Image artifacts and manifest must have different output paths')
    for path, candidate, digest in outputs:
        if sha256_file(candidate) != digest:
            raise RuntimeError(f'Staged {path.name} SHA-256 does not match its manifest')
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as cleanup:
        manifest_tmp = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            dir=manifest.parent, prefix='.native-image-manifest.'))) / manifest.name
        write_text_atomic(manifest_tmp, json.dumps(content, indent=2, sort_keys=True) + '\n')
        backups = {}
        for path in paths:
            if path.exists():
                backup_dir = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
                    dir=path.parent, prefix='.native-image-backup.')))
                backup = backup_dir / path.name
                os.link(path, backup)
                backups[path] = backup
        committed = []
        try:
            for path, candidate, _ in outputs:
                os.replace(candidate, path)
                committed.append(path)
            os.replace(manifest_tmp, manifest)
        except BaseException:
            for path in reversed(committed):
                if path in backups:
                    os.replace(backups[path], path)
                else:
                    path.unlink()
            raise


def make_public_keys_dir(public_key: Path, parent: Path) -> Path:
    keys_dir = parent / 'apk-public-keys'
    keys_dir.mkdir(parents=True, exist_ok=True)
    dst = keys_dir / public_key.name
    shutil.copyfile(public_key, dst)
    os.chmod(dst, 0o644)
    return keys_dir


def parse_kconfig(config_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in config_path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, val = line.split('=', 1)
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            val = val[1:-1]
        values[key] = val
    return values


def format_abi_suffix(pkg_name: str, abi: str) -> str:
    if not abi or pkg_name.startswith('kmod-'):
        return ''
    if pkg_name and pkg_name[-1].isdigit():
        return f'-{abi}'
    return abi


def resolve_apk_name(pkg_name: str, pkginfo_dir: Path) -> str:
    if pkg_name.startswith('kmod-'):
        return pkg_name
    ver_file = pkginfo_dir / f'{pkg_name}.version'
    if not ver_file.is_file():
        return pkg_name
    abi = ver_file.read_text(encoding='utf-8').strip()
    return f'{pkg_name}{format_abi_suffix(pkg_name, abi)}'


def parse_packageinfo(packageinfo_path: Path) -> tuple[dict[str, list[dict]], list[str]]:
    packages: dict[str, list[dict]] = {}
    package_config: list[str] = []
    cur_makefile: str | None = None
    cur_recipe: str | None = None
    cur_pkg: dict | None = None
    in_config = False

    for line in packageinfo_path.read_text(encoding='utf-8', errors='replace').splitlines():
        if in_config:
            if line == '@@':
                in_config = False
            else:
                package_config.append(line)
            continue
        if line.startswith('Config:'):
            package_config.append(line.removeprefix('Config:'))
            in_config = True
            continue
        if line.startswith('Source-Makefile:'):
            cur_makefile = line.split(':', 1)[1].strip()
            cur_recipe = Path(cur_makefile).parent.name
            cur_pkg = None
        elif line.startswith('Package:'):
            name = line.split(':', 1)[1].strip()
            cur_pkg = {
                'name': name,
                'source_makefile': cur_makefile or '',
                'recipe': cur_recipe or '',
                'variant': 'default',
                'has_variant': False,
                'build_only': False,
                'provides': [],
            }
            packages.setdefault(name, []).append(cur_pkg)
        elif cur_pkg is not None:
            if line.startswith('Build-Variant:'):
                variant = line.split(':', 1)[1].strip()
                if variant:
                    cur_pkg['variant'] = variant
                    cur_pkg['has_variant'] = True
            elif line.startswith('Build-Only:'):
                val = line.split(':', 1)[1].strip()
                cur_pkg['build_only'] = val not in ('', '0', 'n', 'no')
            elif line.startswith('Provides:'):
                cur_pkg['provides'].extend(line.split(':', 1)[1].strip().split())
    return packages, package_config


def package_feature_symbols(repo_root: Path, config_lines: list[str]) -> set[str]:
    symbols: set[str] = set()
    visited: set[Path] = set()
    pending = [config_lines]
    while pending:
        for line in pending.pop():
            declaration = re.match(r'^\s*(?:menu)?config\s+PACKAGE_([\w.+-]+)\s*(?:#.*)?$', line)
            if declaration:
                symbols.add(declaration[1])
                continue
            source = re.match(r'^\s*source\s+"([^"]+)"', line)
            if source:
                path = (repo_root / source[1]).resolve()
                if path not in visited and path.is_file():
                    visited.add(path)
                    pending.append(path.read_text(encoding='utf-8').splitlines())
    return symbols


def adbdump_json(host_apk: Path, path: Path) -> dict:
    out = run([host_apk, 'adbdump', '--format', 'json', path], capture=True)
    return json.loads(out)


def verify_apks(host_apk: Path, pub_keys_dir: Path, paths: list[Path]) -> None:
    if not paths:
        return
    batch_size = 200
    for idx in range(0, len(paths), batch_size):
        batch = paths[idx:idx + batch_size]
        run([host_apk, 'verify', '--keys-dir', pub_keys_dir, *batch], capture=True)


def inspect_elf_header(path: Path) -> tuple[bool, int | None]:
    with path.open('rb') as f:
        hdr = f.read(20)
    if len(hdr) < 18 or hdr[:4] != b'\x7fELF':
        return False, None
    endian = '<' if hdr[5] == 1 else '>'
    e_type = struct.unpack(endian + 'H', hdr[16:18])[0]
    return True, e_type


def is_track1_allowed_package(pkg_name: str, km_packages: dict) -> bool:
    package = km_packages.get(pkg_name, {})
    producer = package.get('source_path', '')
    return (
        producer.startswith('firmware/')
        or pkg_name.startswith('kmod-')
        or (producer == 'boot/grub2' and package.get('variant') in ('pc', 'efi'))
        or (producer == 'custom/kernel-dev-headers' and pkg_name == 'kernel-dev-headers')
        or (producer == 'kernel/mac80211' and pkg_name == 'mac80211-uapi-headers')
        or (producer == 'kernel/linux'
            and (pkg_name == 'kernel' or pkg_name.startswith(('linux-image-', 'linux-headers-', 'linux-base-',
                                                          'linux-binary-', 'linux-modules-'))))
    )


def audit_kbuild_helpers(
    host_apk: Path, pub_keys_dir: Path, headers_apk: Path, libc_apk: Path,
    dest: Path, kernel_release: str, entries=(),
) -> int:
    headers = dest / 'headers'
    libc = dest / 'libc'
    for apk, directory in ((headers_apk, headers), (libc_apk, libc)):
        directory.mkdir()
        run([host_apk, 'extract', '--keys-dir', pub_keys_dir, '--destination', directory, apk], capture=True)
    libraries = {}
    for name in ('libc.so.6', Path(KBUILD_LOADER).name):
        versions = run(['readelf', '-VW', libc / 'usr/lib' / name], capture=True)
        definitions = versions.partition('Version definition section')[2].partition('Version needs section')[0]
        libraries[name] = set(re.findall(r'\bName: (\S+)', definitions)) - {'GLIBC_PRIVATE'}

    extracted = set()
    prefix = f'usr/src/linux-headers-{kernel_release}/'
    helpers = set()
    for path in sorted(headers.rglob('*')):
        if path.is_symlink() or not path.is_file():
            continue
        is_elf, elf_type = inspect_elf_header(path)
        if not is_elf:
            continue
        rel = path.relative_to(headers).as_posix()
        if not rel.startswith(prefix) or rel.removeprefix(prefix) not in KBUILD_HELPERS or elf_type not in (2, 3):
            raise RuntimeError(f'Unexpected ELF in {headers_apk.name}: {rel}')
        metadata = run(['readelf', '-hldVW', path], capture=True)
        interpreter = re.findall(r'Requesting program interpreter: ([^\]]+)', metadata)
        needed = set(re.findall(r'\(NEEDED\).*?\[(.*?)\]', metadata))
        for name in sorted(needed - libraries.keys()):
            if name not in kbuild_helpers.LIBRARIES:
                raise RuntimeError(f'{rel} requires unapproved library {name}')
            try:
                entry = kbuild_helpers.provider(entries, name)
            except ValueError as error:
                raise RuntimeError(f'{rel}: {error}') from error
            directory = dest / entry['name']
            if directory not in extracted:
                directory.mkdir()
                run([host_apk, 'extract', '--keys-dir', pub_keys_dir, '--destination', directory,
                     entry['path']], capture=True)
                extracted.add(directory)
            library_path = (directory / 'usr/lib' / name).resolve(strict=True)
            if not library_path.is_relative_to(directory):
                raise RuntimeError(f'{rel}: {name} resolves outside its signed provider')
            versions = run(['readelf', '-VW', library_path], capture=True)
            definitions = versions.partition('Version definition section')[2].partition('Version needs section')[0]
            libraries[name] = set(re.findall(r'\bName: (\S+)', definitions))
        if (interpreter != [KBUILD_LOADER] or not needed <= libraries.keys()
                or not re.search(r'Machine:\s+Advanced Micro Devices X86-64', metadata)
                or re.search(r'\((?:RPATH|RUNPATH)\)', metadata)):
            raise RuntimeError(f'Incompatible Kbuild ELF in {headers_apk.name}: {rel}')
        library = ''
        for line in metadata.partition('Version needs section')[2].splitlines():
            if match := re.search(r'\bFile: (\S+)', line):
                library = match[1]
            if (match := re.search(r'\bName: (\S+)', line)) and match[1] not in libraries.get(library, ()):
                raise RuntimeError(f'{rel} requires unsupported {library} version {match[1]}')
        if re.search(rb'/(?:home|root|tmp)/[^\x00 ]+|/(?:staging_dir|build_dir)/|'
                     rb'/usr/(?:local/(?:lib|include)|(?:lib|include)/x86_64-linux-gnu)/',
                     path.read_bytes()):
            raise RuntimeError(f'Host path in Kbuild helper: {rel}')
        helpers.add(rel.removeprefix(prefix))
    missing = {'scripts/basic/fixdep', 'scripts/mod/modpost', 'tools/objtool/objtool'} - helpers
    if missing:
        raise RuntimeError(f'Missing Kbuild helpers in {headers_apk.name}: {sorted(missing)}')
    return len(helpers)


def audit_track1_payloads(
    host_apk: Path,
    pub_keys_dir: Path,
    track1_apks: list[Path],
    kernel_release: str,
    headers_apk: Path | None = None,
    libc_apk: Path | None = None, entries=(),
) -> dict[str, int]:
    """Audit kernel, bare-metal GRUB and prepared Kbuild ELF payloads."""
    counts = {'kmod_ko_elf': 0, 'grub_mod_elf': 0}
    with tempfile.TemporaryDirectory(prefix='native-image-t1-audit.') as td:
        ext_dir = Path(td) / 'kernel'
        ext_dir.mkdir()
        run(
            [host_apk, 'extract', '--keys-dir', pub_keys_dir, '--destination', ext_dir, *track1_apks],
            capture=True,
        )
        mod_prefixes = (
            f'usr/lib/modules/{kernel_release}/',
            f'lib/modules/{kernel_release}/',
        )
        grub_prefix = 'usr/share/openwrt-kernel/grub/'
        for p in sorted(ext_dir.rglob('*')):
            if p.is_symlink() or not p.is_file():
                continue
            is_elf, e_type = inspect_elf_header(p)
            if not is_elf:
                continue
            rel = p.relative_to(ext_dir).as_posix()
            if e_type == 1 and rel.startswith(mod_prefixes) and rel.endswith('.ko'):
                counts['kmod_ko_elf'] += 1
                continue
            if e_type == 1 and rel.startswith(grub_prefix) and rel.endswith('.mod'):
                counts['grub_mod_elf'] += 1
                continue
            raise RuntimeError(
                f'Track 1 ELF payload audit violation: {rel} has e_type={e_type} '
                '(only ET_REL .ko kernel modules and GRUB bare-metal .mod assets are allowed in Track 1)'
            )
        if headers_apk is not None:
            if libc_apk is None:
                raise RuntimeError('Kbuild helper audit requires the signed target libc APK')
            counts['kbuild_helper_elf'] = audit_kbuild_helpers(
                host_apk, pub_keys_dir, headers_apk, libc_apk, Path(td), kernel_release, entries,
            )
    return counts


def verify_host_tools(host_dir: Path) -> dict[str, str]:
    """Verify every required image assembly binary exists strictly under native-host."""
    host_bin = (host_dir / 'bin').resolve()
    missing: list[str] = []
    resolved: dict[str, str] = {}
    for tool in REQUIRED_HOST_TOOLS:
        p = host_bin / tool
        if not p.exists() or not os.access(p, os.X_OK):
            missing.append(f'native-host tool {tool}: {p}')
        else:
            resolved[tool] = str(p)
    if missing:
        raise FileNotFoundError(
            'Missing required native-host image tool(s) (run "make native-host"):\n  - '
            + '\n  - '.join(missing)
        )
    return resolved


def collect_missing_assets(
    *,
    config_path: Path,
    repo_dir: Path,
    work_dir: Path,
    kernel_manifest_path: Path,
    host_dir: Path,
    keys_dir: Path,
) -> list[str]:
    """Check all prebuilt assets required by standalone `make images` and report every missing item."""
    missing: list[str] = []
    if not config_path.is_file():
        missing.append(f'Kconfig file (.config): {config_path} (run "make defconfig" or "make menuconfig")')

    pub_key = keys_dir / 'public-key.pem'
    if not pub_key.is_file():
        missing.append(f'native-host signing public key: {pub_key} (run "make native-host")')

    host_bin = host_dir / 'bin'
    for tool in REQUIRED_HOST_TOOLS:
        tp = host_bin / tool
        if not tp.exists() or not os.access(tp, os.X_OK):
            missing.append(f'native-host binary {tool}: {tp} (run "make native-host")')

    if not kernel_manifest_path.is_file():
        missing.append(f'Track 1 kernel manifest: {kernel_manifest_path} (run "make kernel-tree" or "make -j16")')

    if not repo_dir.is_dir():
        missing.append(f'Unified signed APK repo directory: {repo_dir} (run "make -j16")')
    else:
        if not (repo_dir / 'packages.adb').is_file():
            missing.append(f'Unified signed repo index: {repo_dir / "packages.adb"} (run "make -j16")')
        if not (repo_dir / PRODUCERS_LEDGER_NAME).is_file():
            missing.append(f'Unified repo producer ledger: {repo_dir / PRODUCERS_LEDGER_NAME} (run "make -j16")')

    packageinfo_path = work_dir / 'tmp/.packageinfo'
    pkginfo_dir = work_dir / 'staging_dir/pkginfo'
    if not packageinfo_path.is_file():
        missing.append(f'Native package metadata (.packageinfo): {packageinfo_path} (run "make defconfig" or "make -j16")')
    if not pkginfo_dir.is_dir():
        missing.append(f'Native pkginfo directory: {pkginfo_dir} (run "make -j16")')

    return missing


def load_and_verify_kernel_manifest(
    kernel_manifest_path: Path,
    public_key_path: Path,
    *,
    installer_enabled: bool = False,
    host_apk: Path | None = None,
) -> dict:
    """Verify Track 1 kernel manifest, bzImage, and bare-metal GRUB assets (zero reads of kernel host/bin)."""
    if not kernel_manifest_path.is_file():
        raise FileNotFoundError(f'Missing Track 1 kernel manifest: {kernel_manifest_path}')
    km = json.loads(kernel_manifest_path.read_text(encoding='utf-8'))
    if kernel_manifest_path.with_name(kernel_manifest_path.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    if km.get('schema_version') == 2 or 'asset_dir' in km:
        spec = importlib.util.spec_from_file_location('native_kernel_track', SCRIPTS_DIR / 'native-kernel-track.py')
        track = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(track)
    if km.get('schema_version') == 2:
        km = track.verify_assets(REPO_ROOT, kernel_manifest_path, public_key_path,
                                 host_apk or track.native_root.find_host_apk(REPO_ROOT))

    if km.get('schema_version') == 3:
        host_apk = host_apk or REPO_ROOT / DEFAULT_HOST_DIR_REL / 'bin/apk'
        root = kernel_manifest_path.parent.resolve()
        if 'asset_dir' in km:
            if (km['asset_dir'] != 'assets/' + track.asset_id(km) or
                    not all(km.get(key) for key in ('support_packages', 'support_inputs_sha256',
                                                   'kernel_inputs_sha256', 'kbuild_tools'))):
                raise RuntimeError('Invalid amd64 kernel asset identity')
            root = root / km['asset_dir']
            if root.resolve() != root or not root.is_dir():
                raise RuntimeError('Missing or unsafe amd64 kernel assets')
            support = root / 'support'
            apks = []
            for name, entry in km['support_packages'].items():
                path = support / entry['filename']
                if (path.parent != support or path.resolve() != path or name in km['packages'] or
                        path.name != f"{name}-{entry['version']}.apk" or
                        not is_track1_allowed_package(name, km['support_packages']) or
                        not entry['source_path'].startswith(('firmware/', 'boot/grub2')) or
                        sha256_file(path) != entry['sha256']):
                    raise RuntimeError(f'Invalid amd64 support package: {name}')
                apks.append(path)
            verify_apks(host_apk, public_key_path.parent, apks)
        elif 'support_packages' in km:
            raise RuntimeError('Missing amd64 asset directory')
        for key, expected in (('bzimage_path', 'bzImage'), ('grub_image_dir', 'grub'),
                              ('linux_config_path', 'linux.config'), ('packages_dir', '.')):
            path = root / expected
            if km.get(key) != expected or path.is_symlink():
                raise RuntimeError(f'Invalid amd64 asset path: {key}')
            km[key] = str(path.resolve())
        if sha256_file(Path(km['linux_config_path'])) != km['config_sha256']:
            raise RuntimeError('Kernel config digest mismatch')
        validate_amd64_packages(km, km['packages'])
        spec = importlib.util.spec_from_file_location('native_amd64', SCRIPTS_DIR / 'native-amd64.py')
        amd64 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(amd64)
        amd64.verify_group(km, host_apk, public_key_path)

    pub_sha = sha256_file(public_key_path)
    if km.get('public_key_sha256') != pub_sha:
        raise RuntimeError(
            f'Kernel manifest public key SHA-256 mismatch: '
            f"{km.get('public_key_sha256')} != {pub_sha}"
        )

    bzimage = Path(km['bzimage_path'])
    if not bzimage.is_file():
        raise FileNotFoundError(f'Missing Track 1 bzImage: {bzimage}')
    actual_bz_sha = sha256_file(bzimage)
    if actual_bz_sha != km.get('bzimage_sha256'):
        raise RuntimeError(
            f'Track 1 bzImage SHA-256 mismatch: {actual_bz_sha} != {km.get("bzimage_sha256")}'
        )

    grub_dir = Path(km['grub_image_dir'])
    grub_digests = km.get('grub_image_sha256') or {}
    required_grub_assets = REQUIRED_GRUB_ASSETS + (INSTALLER_GRUB_ASSETS if installer_enabled else ())
    for asset in required_grub_assets:
        path = grub_dir / asset
        if not path.is_file():
            raise FileNotFoundError(f'Missing Track 1 GRUB asset: {path}')
        if asset not in grub_digests:
            raise RuntimeError(f'Missing digest for {path} in {kernel_manifest_path} (run "make kernel-tree")')
        if sha256_file(path) != grub_digests[asset]:
            raise RuntimeError(f'Track 1 GRUB asset SHA-256 mismatch: {path} (run "make kernel-tree")')

    km_pkgs = km.get('packages') or {}
    if not km_pkgs:
        raise RuntimeError(f'Kernel manifest {kernel_manifest_path} lists zero Track 1 packages')
    for name in sorted(km_pkgs):
        if not is_track1_allowed_package(name, km_pkgs):
            raise RuntimeError(f'Disallowed Track 1 package in kernel manifest: {name}')

    return km


def load_and_verify_unified_repo(
    *,
    host_apk: Path,
    pub_keys_dir: Path,
    repo_dir: Path,
    kernel_manifest: dict,
) -> dict:
    """Verify unified signed packages.adb, all on-disk APKs, producer ledger, and Track 1 consistency.

    Caller must hold LOCK_SH on repo_dir/.repo-index.flock across this call and apk add.
    """
    index_path = repo_dir / 'packages.adb'
    producers_path = repo_dir / PRODUCERS_LEDGER_NAME
    if not index_path.is_file():
        raise FileNotFoundError(f'Missing unified signed repo index: {index_path}')
    if not producers_path.is_file():
        raise FileNotFoundError(f'Missing unified repo producer ledger: {producers_path}')

    verify_apks(host_apk, pub_keys_dir, [index_path])
    index_sha = sha256_file(index_path)

    indexed = adbdump_json(host_apk, index_path)
    indexed_pkgs = indexed.get('packages') or []
    if not indexed_pkgs:
        raise RuntimeError(f'Unified repo index {index_path} contains zero packages')

    producers_raw = json.loads(producers_path.read_text(encoding='utf-8'))
    producers = producers_raw.get('packages') if isinstance(producers_raw, dict) and 'packages' in producers_raw else producers_raw
    if not isinstance(producers, dict):
        raise RuntimeError(f'Invalid producer ledger format in {producers_path}')

    disk_apks = {p.name: p.resolve() for p in repo_dir.glob('*.apk') if p.is_file()}
    expected_files: set[str] = set()
    seen_pkg_arch: set[tuple[str, str]] = set()
    entries: list[dict] = []
    track1_apks: list[Path] = []
    track1_packages = {**kernel_manifest['packages'], **kernel_manifest.get('support_packages', {})}
    track1_names_in_repo: set[str] = set()
    headers_apk = None
    libc_apk = None

    for pkg in indexed_pkgs:
        name = pkg.get('name')
        version = pkg.get('version')
        arch = pkg.get('arch', 'x86_64')
        if not name or not version:
            raise RuntimeError(f'Malformed package record in {index_path}: {pkg}')
        fname = f'{name}-{version}.apk'
        apk_path = disk_apks.get(fname)
        if apk_path is None:
            raise RuntimeError(f'Unified repo index references missing APK on disk: {repo_dir / fname}')
        key = (name, arch)
        if key in seen_pkg_arch:
            raise RuntimeError(f'Duplicate package entry in unified repo index: {name} ({arch})')
        seen_pkg_arch.add(key)
        expected_files.add(fname)

        pmeta = producers.get(name)
        if not isinstance(pmeta, dict):
            raise RuntimeError(f'Unified repo producer ledger missing entry for {name} ({fname})')
        track = pmeta.get('track')
        if track not in VALID_TRACKS:
            raise RuntimeError(f'Invalid producer track {track!r} for {name} in {producers_path}')
        if pmeta.get('filename') != fname or pmeta.get('version') != version:
            raise RuntimeError(
                f'Producer ledger mismatch for {name}: ledger=({pmeta.get("filename")}, {pmeta.get("version")}) '
                f'!= index=({fname}, {version})'
            )

        actual_sha = sha256_file(apk_path)
        if pmeta.get('sha256') and pmeta['sha256'] != actual_sha:
            raise RuntimeError(
                f'APK SHA-256 mismatch against producer ledger for {fname}: {actual_sha} != {pmeta["sha256"]}'
            )

        tags = pkg.get('tags') or []
        abi_ver = ''
        for t in tags:
            if isinstance(t, str) and t.startswith('openwrt:abiversion='):
                abi_ver = t.split('=', 1)[1]
                break

        provides = [str(pr) for pr in (pkg.get('provides') or [])]
        entry = {
            'name': name,
            'version': version,
            'arch': arch,
            'filename': fname,
            'path': apk_path,
            'sha256': actual_sha,
            'track': track,
            'source': str(pmeta.get('source', '')),
            'abi_version': abi_ver,
            'provides': provides,
        }
        entries.append(entry)
        if name == 'libc':
            libc_apk = apk_path

        if track == 'kernel':
            km_entry = track1_packages.get(name)
            if not km_entry:
                raise RuntimeError(f'Unified repo kernel-track APK {fname} not listed in kernel manifest')
            producer = f"kernel:{km_entry['source_path']}"
            if km_entry.get('variant'):
                producer += f":{km_entry['variant']}"
            if entry['source'] != producer:
                raise RuntimeError(f'Kernel producer ledger mismatch for {fname}: {entry["source"]} != {producer}')
            if (
                km_entry.get('version') != version
                or km_entry.get('arch') != arch
                or km_entry.get('filename') != fname
                or km_entry.get('sha256') != actual_sha
            ):
                raise RuntimeError(
                    f'Unified repo Track 1 APK {fname} does not match kernel manifest '
                    f'(expected {km_entry.get("filename")} sha256={km_entry.get("sha256")})'
                )
            if name == f"linux-headers-{kernel_manifest['kernel_release']}":
                headers_apk = apk_path
            else:
                track1_apks.append(apk_path)
            track1_names_in_repo.add(name)

    extra_on_disk = sorted(set(disk_apks.keys()) - expected_files)
    if extra_on_disk:
        raise RuntimeError(f'Unindexed APK file(s) present in unified repo {repo_dir}: {extra_on_disk}')

    km_expected_names = set(track1_packages)
    missing_kernel_in_repo = sorted(km_expected_names - track1_names_in_repo)
    if missing_kernel_in_repo:
        raise RuntimeError(
            f'Unified repo {repo_dir} missing Track 1 kernel package(s) from kernel manifest: '
            f'{missing_kernel_in_repo} (run "make kernel-tree" or "make -j16")'
        )

    entries.sort(key=lambda e: e['filename'])
    verify_apks(host_apk, pub_keys_dir, [e['path'] for e in entries])
    t1_audit = audit_track1_payloads(
        host_apk, pub_keys_dir, track1_apks, kernel_manifest['kernel_release'],
        headers_apk, libc_apk, entries,
    )

    return {
        'repo_dir': str(repo_dir),
        'index_sha256': index_sha,
        'package_count': len(entries),
        'packages': entries,
        'track1_elf_audit': t1_audit,
    }


def resolve_configured_package_names(
    *,
    config: dict[str, str],
    packageinfo_path: Path,
    pkginfo_dir: Path,
    repo_manifest: dict,
    selection: str,
    repo_root: Path = REPO_ROOT,
) -> list[str]:
    """Resolve package selections to their actual APK names."""
    pkgs_meta, package_config = parse_packageinfo(packageinfo_path)

    pkg_by_name: dict[str, list[dict]] = {}
    abi_base_to_names: dict[str, set[str]] = {}
    for entry in repo_manifest['packages']:
        pkg_by_name.setdefault(entry['name'], []).append(entry)
        abi_ver = entry.get('abi_version', '')
        if abi_ver:
            for pr in entry.get('provides') or []:
                base = pr.split('=', 1)[0]
                if base and base != entry['name']:
                    abi_base_to_names.setdefault(base, set()).add(entry['name'])

    install_manifests: dict[tuple[str, str], list[str]] = {}
    recipes_with_manifests: set[str] = set()
    # The per-recipe .install files list packages selected for the rootfs.
    if selection == 'y' and pkginfo_dir.is_dir():
        for inst in sorted(pkginfo_dir.glob('*.install')):
            stem = inst.name.removesuffix('.install')
            if '.' in stem:
                recipe, variant = stem.rsplit('.', 1)
            else:
                recipe, variant = stem, 'default'
            names = [line.strip() for line in inst.read_text(encoding='utf-8').splitlines() if line.strip()]
            install_manifests[(recipe, variant)] = names
            recipes_with_manifests.add(recipe)

    selected = sorted(
        key[len('CONFIG_PACKAGE_'):]
        for key, val in config.items()
        if key.startswith('CONFIG_PACKAGE_') and val == selection
    )
    package_options = package_feature_symbols(repo_root, package_config)

    requested_names: list[str] = []
    seen_names: set[str] = set()
    missing_pkgs: list[str] = []
    manifest_mismatches: list[str] = []

    for sym in selected:
        metas = pkgs_meta.get(sym)
        if not metas:
            if sym not in package_options:
                raise RuntimeError(
                    f'Selected CONFIG_PACKAGE_{sym}={selection} is missing from {packageinfo_path} '
                    '(refresh the package scan with "make defconfig" or "make -j16")'
                )
            continue
        if all(m['build_only'] for m in metas):
            continue

        apk_name = resolve_apk_name(sym, pkginfo_dir)
        candidates = pkg_by_name.get(apk_name)
        if not candidates and apk_name == sym:
            abi_cands = sorted(abi_base_to_names.get(sym, set()))
            if len(abi_cands) == 1:
                apk_name = abi_cands[0]
                candidates = pkg_by_name.get(apk_name)
        if not candidates:
            missing_pkgs.append(f'{sym} -> {apk_name}')
            continue
        if len(candidates) > 1:
            raise RuntimeError(
                f'Ambiguous package {apk_name} in unified repo: {[c["filename"] for c in candidates]}'
            )

        entry = candidates[0]
        if entry['track'] in ('userspace', 'm4'):
            recipe_names = {m['recipe'] for m in metas if m.get('recipe')}
            has_any_manifest = any(r in recipes_with_manifests for r in recipe_names)
            if has_any_manifest:
                matched_manifest = False
                for m in metas:
                    if m.get('has_variant') and m['variant'] != '*':
                        key = (m['recipe'], m['variant'])
                        if key in install_manifests and sym in install_manifests[key]:
                            matched_manifest = True
                            break
                    else:
                        for (rec, _var), names in install_manifests.items():
                            if rec == m['recipe'] and sym in names:
                                matched_manifest = True
                                break
                        if matched_manifest:
                            break
                if not matched_manifest:
                    manifest_mismatches.append(
                        f'{sym} ({apk_name}): expected in .install manifest for '
                        f'{[(m["recipe"], m["variant"]) for m in metas]}'
                    )

        if apk_name not in seen_names:
            seen_names.add(apk_name)
            requested_names.append(apk_name)

    if missing_pkgs:
        raise RuntimeError(
            f'Selected CONFIG_PACKAGE_*={selection} packages missing from unified repo:\n  '
            + '\n  '.join(missing_pkgs)
        )
    if manifest_mismatches:
        raise RuntimeError(
            'Userspace package .install manifest mismatch against effective config:\n  '
            + '\n  '.join(manifest_mismatches)
        )

    return requested_names


def validate_amd64_packages(manifest, names, installed=None):
    release = manifest['kernel_release']
    if not release.endswith(f"-{manifest['sequence']}-amd64"):
        raise RuntimeError('Inconsistent amd64 kernel release')
    version = manifest['packages']['linux-image-amd64']['version']
    if manifest['packages'].get('linux-headers-amd64', {}).get('version') != version:
        raise RuntimeError('Missing or mismatched amd64 header tracker')
    if installed is not None:
        for kind in ('image', 'headers'):
            tracker = 'linux-' + kind + '-amd64'
            if kind == 'headers' and tracker not in installed:
                continue
            entry = installed.get(tracker, {})
            if entry.get('version') != version or f'linux-{kind}-{release}={version}' not in entry.get('depends', []):
                raise RuntimeError('Incorrect installed tracker: ' + tracker)
    retired = {'kernel', 'kernel-dev-headers', 'linux-image-openwrt', 'mac80211-uapi-headers'}
    for name in names:
        if name in retired or name.startswith('kmod-'):
            raise RuntimeError(f'Retired kernel package in amd64 image: {name}')
        if installed is not None:
            for dep in installed.get(name, {}).get('depends', []):
                target = re.split(r'[<>=~]', dep, maxsplit=1)[0]
                if target in retired or target.startswith('kmod-'):
                    raise RuntimeError(f'Retired kernel dependency in amd64 package: {name} -> {dep}')
    for kind in ('base', 'binary', 'modules', 'image', 'headers'):
        package = f'linux-{kind}-{release}'
        if manifest['packages'].get(package, {}).get('version') != version:
            raise RuntimeError('Missing or mismatched kernel component: ' + package)
        if installed is not None:
            if kind == 'headers' and 'linux-headers-amd64' not in installed and package not in installed:
                continue
            if installed.get(package, {}).get('version') != version:
                raise RuntimeError('Incorrect installed kernel component: ' + package)
            if kind in ('base', 'binary', 'modules'):
                deps = installed.get('linux-image-' + release, {}).get('depends', [])
                if f'{package}={version}' not in deps:
                    raise RuntimeError('Missing exact kernel dependency: ' + package)


def resolve_install_requests(
    *,
    config: dict[str, str],
    packageinfo_path: Path,
    pkginfo_dir: Path,
    repo_manifest: dict | None = None,
    merge_manifest: dict | None = None,
    kernel_manifest: dict,
    repo_root: Path = REPO_ROOT,
) -> tuple[list[str], dict[str, str]]:
    """Resolve normalized CONFIG_PACKAGE_*=y into APK install request specs with version pins."""
    effective_repo = repo_manifest if repo_manifest is not None else merge_manifest
    if effective_repo is None:
        raise ValueError('resolve_install_requests requires repo_manifest')

    requested_names = resolve_configured_package_names(
        config=config, packageinfo_path=packageinfo_path, pkginfo_dir=pkginfo_dir,
        repo_manifest=effective_repo, selection='y', repo_root=repo_root,
    )
    pins: dict[str, str] = {}
    modern = kernel_manifest.get('schema_version') == 3
    tracker = 'linux-image-amd64' if modern else 'linux-image-openwrt'
    if modern or config.get('CONFIG_OPENWRT_KERNEL_UPGRADE') == 'y':
        kmeta = kernel_manifest['packages'].get(tracker)
        if not kmeta:
            raise RuntimeError(f'Kernel manifest missing {tracker}')
        pins[tracker] = kmeta['version']

    if modern:
        validate_amd64_packages(kernel_manifest, requested_names)
        if config.get('CONFIG_NATIVE_AMD64_HEADERS') == 'y':
            pins['linux-headers-amd64'] = kernel_manifest['packages']['linux-headers-amd64']['version']
    else:
        kernel_meta = kernel_manifest['packages'].get('kernel')
        if not kernel_meta:
            raise RuntimeError('Kernel manifest missing kernel package')
        pins['kernel'] = kernel_meta['version']

    for base_pkg in ('base-files', 'libc'):
        cands = [entry for entry in effective_repo['packages'] if entry['name'] == base_pkg]
        if len(cands) != 1:
            raise RuntimeError(f'Unified repo must contain exactly one {base_pkg} APK')
        pins[base_pkg] = cands[0]['version']

    specs: list[str] = []
    emitted: set[str] = set()
    if tracker in pins:
        specs.append(f'{tracker}={pins[tracker]}')
        emitted.add(tracker)

    for name in requested_names:
        if name in emitted:
            continue
        if name in pins:
            specs.append(f'{name}={pins[name]}')
        else:
            specs.append(name)
        emitted.add(name)

    for base_pkg in pins:
        if base_pkg not in emitted:
            specs.append(f'{base_pkg}={pins[base_pkg]}')
            emitted.add(base_pkg)

    return specs, pins


def parse_installed_db(rootfs: Path) -> dict[str, dict]:
    for rel in ('usr/lib/apk/db/installed', 'lib/apk/db/installed'):
        db = rootfs / rel
        if db.is_file():
            pkgs: dict[str, dict] = {}
            cur: dict = {}
            for line in db.read_text(encoding='utf-8', errors='replace').splitlines():
                if not line:
                    if cur.get('name'):
                        pkgs[cur['name']] = cur
                    cur = {}
                    continue
                if line.startswith('P:'):
                    cur['name'] = line[2:]
                elif line.startswith('V:'):
                    cur['version'] = line[2:]
                elif line.startswith('A:'):
                    cur['arch'] = line[2:]
                elif line.startswith('D:'):
                    cur['depends'] = line[2:].split()
            if cur.get('name'):
                pkgs[cur['name']] = cur
            return pkgs
    raise FileNotFoundError(f'APK installed database not found under {rootfs}')


def read_source_date_epoch(repo_root: Path, override: int | None) -> int:
    if override is not None:
        return override
    out = run([repo_root / 'scripts/get_source_date_epoch.sh'], cwd=repo_root, capture=True).strip()
    return int(out)


def kernel_media_identity(manifest: dict) -> str:
    # The versioned amd64 group has no OpenWrt per-kmod ABI hash.
    return manifest['kernel_release'] if manifest.get('schema_version') == 3 else manifest['vermagic']


def compute_part_ids(source_date_epoch: int, kernel_identity: str) -> tuple[str, str, str]:
    """Match include/image.mk:62-63 and target/linux/x86/image/Makefile:34-35."""
    digest = hashlib.md5(f'{source_date_epoch}{kernel_identity}\n'.encode('ascii')).hexdigest()
    signature = digest[:8]
    disk_guid = f'{digest[0:8]}-{digest[8:12]}-{digest[12:16]}-{digest[16:20]}-{digest[20:30]}00'
    root_partuuid = disk_guid[:-2] + '02'
    return signature, disk_guid, root_partuuid


def grub_boot_settings(config: dict[str, str]) -> dict[str, str]:
    terminals: list[str] = []
    cmdline_parts: list[str] = []

    if config.get('CONFIG_GRUB_CONSOLE') == 'y':
        cmdline_parts.append('console=tty1')
        terminals.append('console')

    serial = config.get('CONFIG_TARGET_SERIAL', 'ttyS0')
    baud = config.get('CONFIG_GRUB_BAUDRATE', '115200')
    flow = config.get('CONFIG_GRUB_FLOWCONTROL') == 'y'

    cmdline_parts.append(f"console={serial},{baud}n8{'r' if flow else ''}")
    terminals.append('serial')
    term_str = ' '.join(terminals)
    return {
        'SERIAL_CONFIG': (
            f"serial --unit=0 --speed={baud} --word=8 --parity=no --stop=1 "
            f"--rtscts={'on' if flow else 'off'}"
        ),
        'TERMINAL_CONFIG': f'terminal_input {term_str}; terminal_output {term_str}',
        'CMDLINE': ' '.join(filter(None, [config.get('CONFIG_GRUB_BOOTOPTS', '').strip(), *cmdline_parts])),
        'TIMEOUT': config.get('CONFIG_GRUB_TIMEOUT', '2'),
        'TITLE': config.get('CONFIG_GRUB_TITLE', 'OpenWrt'),
    }


def render_grub_efi_cfg(
    template_path: Path,
    config: dict[str, str],
    gpt_rootpart: str,
) -> str:
    rendered = template_path.read_text(encoding='utf-8')
    replacements = grub_boot_settings(config)
    replacements['GPT_ROOTPART'] = f'root={gpt_rootpart} rootwait'
    for k, v in replacements.items():
        rendered = rendered.replace(f'@{k}@', v)
    return rendered


def copy_installer_overlay(repo_root: Path, rootfs: Path, work: Path, native_host_bin: Path) -> None:
    """Copy only Git-tracked files/ entries, as in the x86 installer recipe."""
    if not (repo_root / '.git').exists():
        return
    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', 'files/'], cwd=repo_root)
    if not tracked:
        return
    tar = native_host_bin / 'tar'
    overlay = work / 'installer-overlay'
    overlay.mkdir()
    with tempfile.TemporaryFile(dir=work) as archive:
        subprocess.run([tar, '--null', '--no-recursion', '-T', '-', '-cf', '-'],
                       cwd=repo_root, input=tracked, stdout=archive, check=True)
        archive.seek(0)
        subprocess.run([tar, '-C', overlay, '-xf', '-'], stdin=archive, check=True)
    files = overlay / 'files'
    run([sys.executable, repo_root / 'scripts/merge-usr.py', files], capture=True)
    run([native_host_bin / 'cp', '-fpR', f'{files}/.', rootfs], capture=True)


def read_gpt_partition_uuids(disk_image: Path) -> list[str]:
    """Read unique partition GUIDs (PARTUUIDs) from a GPT disk image."""
    with disk_image.open('rb') as f:
        f.seek(512)
        hdr = f.read(92)
        if hdr[:8] != b'EFI PART':
            raise RuntimeError(f'Missing GPT header in {disk_image}')
        entries_lba = struct.unpack('<Q', hdr[72:80])[0]
        num_entries = struct.unpack('<I', hdr[80:84])[0]
        entry_size = struct.unpack('<I', hdr[84:88])[0]
        f.seek(entries_lba * 512)
        uuids: list[str] = []
        for _ in range(num_entries):
            entry = f.read(entry_size)
            if len(entry) < 56:
                break
            type_guid = entry[0:16]
            if type_guid == b'\x00' * 16:
                continue
            part_guid = uuid.UUID(bytes_le=entry[16:32])
            uuids.append(str(part_guid))
    return uuids


def prepare_rootfs(
    *,
    repo_root: Path,
    rootfs: Path,
    native_host_bin: Path,
    source_date_epoch: int,
    systemd_enabled: bool,
) -> None:
    """Align 100% with include/rootfs.mk:80-138 using strictly native-host tools."""
    (rootfs / 'etc/rc.d').mkdir(parents=True, exist_ok=True)
    if systemd_enabled:
        run([sys.executable, repo_root / 'scripts/merge-usr.py', rootfs, '--aliases'], capture=True)
    (rootfs / 'var/lock').mkdir(parents=True, exist_ok=True)

    tar_bin = native_host_bin / 'tar'
    gzip_bin = native_host_bin / 'gzip'
    bash_bin = native_host_bin / 'bash'
    for req in (tar_bin, gzip_bin, bash_bin):
        if not req.exists() or not os.access(req, os.X_OK):
            raise FileNotFoundError(f'Missing native-host tool for rootfs prep: {req}')

    scripts_tar_gz = rootfs / 'lib/apk/db/scripts.tar.gz'
    scripts_tar = rootfs / 'lib/apk/db/scripts.tar'
    if scripts_tar_gz.is_file():
        run([gzip_bin, '-d', scripts_tar_gz], cwd=rootfs, capture=True)
        members = run([tar_bin, '-tf', scripts_tar], cwd=rootfs, capture=True).splitlines()
        postinst_members = sorted(m for m in members if m.endswith('.post-install'))
        if postinst_members:
            run(
                [tar_bin, '-C', rootfs / 'lib/apk/db', '-xf', scripts_tar, *postinst_members],
                cwd=rootfs,
                capture=True,
            )
            env = dict(os.environ, IPKG_INSTROOT=str(rootfs), PATH=f'{native_host_bin}:/usr/bin:/bin')
            for member in postinst_members:
                script_path = rootfs / 'lib/apk/db' / member
                res = subprocess.run(
                    [str(bash_bin), str(script_path)],
                    cwd=rootfs,
                    env=env,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                )
                if res.returncode != 0:
                    raise RuntimeError(
                        f'post-install script {member} failed with exit {res.returncode}:\n{res.stdout}'
                    )
            # APK terminates the archive without padding it to a GNU tar record.
            run(
                [tar_bin, '--blocking-factor=1', '--delete', '-f', scripts_tar, *postinst_members],
                cwd=rootfs,
                capture=True,
            )
        run([gzip_bin, '-f', '-9n', '-S', '.gz', scripts_tar], cwd=rootfs, capture=True)

    init_d = rootfs / 'etc/init.d'
    rc_common = rootfs / 'etc/rc.common'
    if init_d.is_dir() and rc_common.is_file():
        env = dict(os.environ, IPKG_INSTROOT=str(rootfs), PATH=f'{native_host_bin}:/usr/bin:/bin')
        for script in sorted(init_d.iterdir()):
            if not script.is_file():
                continue
            try:
                head = script.read_bytes()[:256]
            except OSError:
                continue
            if b'#!/bin/sh /etc/rc.common' not in head:
                continue
            rel_script = './etc/init.d/' + script.name
            res = subprocess.run(
                [str(bash_bin), './etc/rc.common', rel_script, 'enable'],
                cwd=rootfs,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f'rc.common enable failed for {script.name} (exit {res.returncode}):\n{res.stdout}'
                )

    for cur_dir, dirnames, filenames in os.walk(rootfs, topdown=False, followlinks=False):
        cur_p = Path(cur_dir)
        for name in filenames:
            if name.startswith('.#'):
                (cur_p / name).unlink(missing_ok=True)
        for name in dirnames:
            if name in ('.svn', '.git'):
                shutil.rmtree(cur_p / name, ignore_errors=True)

    boot_dir = rootfs / 'boot'
    if boot_dir.is_symlink() or boot_dir.is_file():
        boot_dir.unlink()
    elif boot_dir.is_dir():
        shutil.rmtree(boot_dir)

    tmp_dir = rootfs / 'tmp'
    if tmp_dir.is_dir():
        for child in list(tmp_dir.iterdir()):
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()

    db_dir = rootfs / 'lib/apk/db'
    if db_dir.is_dir():
        for child in list(db_dir.glob('*.post-install*')):
            child.unlink(missing_ok=True)

    lock_dir = rootfs / 'var/lock'
    if lock_dir.is_dir():
        for child in list(lock_dir.glob('*.lock')):
            child.unlink(missing_ok=True)

    epoch_ns = source_date_epoch * 1_000_000_000
    for cur_dir, dirnames, filenames in os.walk(rootfs, topdown=False, followlinks=False):
        cur_p = Path(cur_dir)
        for name in filenames + dirnames:
            p = cur_p / name
            try:
                os.utime(p, ns=(epoch_ns, epoch_ns), follow_symlinks=False)
            except (NotImplementedError, OSError):
                pass
    try:
        os.utime(rootfs, ns=(epoch_ns, epoch_ns), follow_symlinks=False)
    except (NotImplementedError, OSError):
        pass


def build_image(
    *,
    repo_root: Path,
    config_path: Path,
    repo_dir: Path,
    work_dir: Path,
    kernel_manifest_path: Path,
    host_dir: Path,
    keys_dir: Path,
    output_dir: Path,
    output_path: Path | None = None,
    epoch_override: int | None = None,
    manifest_output: Path | None = None,
    m2_manifest: Path | None = None,
    root_manifest: Path | None = None,
) -> dict:
    repo_root = repo_root.resolve()
    config_path = config_path.resolve()
    repo_dir = repo_dir.resolve()
    work_dir = work_dir.resolve()
    kernel_manifest_path = kernel_manifest_path.resolve()
    host_dir = host_dir.resolve()
    keys_dir = keys_dir.resolve()
    output_dir = output_dir.resolve()

    missing = collect_missing_assets(
        config_path=config_path,
        repo_dir=repo_dir,
        work_dir=work_dir,
        kernel_manifest_path=kernel_manifest_path,
        host_dir=host_dir,
        keys_dir=keys_dir,
    )
    if missing:
        raise FileNotFoundError(
            'Missing required image assembly asset(s):\n  - ' + '\n  - '.join(missing)
        )

    host_tools = verify_host_tools(host_dir)
    native_host_bin = (host_dir / 'bin').resolve()
    host_apk = Path(host_tools['apk'])
    fakeroot_bin = Path(host_tools['fakeroot'])
    public_key = (keys_dir / 'public-key.pem').resolve()
    pub_sha = sha256_file(public_key)
    packageinfo_path = work_dir / 'tmp/.packageinfo'
    pkginfo_dir = work_dir / 'staging_dir/pkginfo'

    toolchain = build_root = None
    if m2_manifest is not None and root_manifest is not None:
        toolchain = json.loads(m2_manifest.read_text())
        build_root = json.loads(root_manifest.read_text())
        if (toolchain['generation_id'] != build_root['m2_generation_id']
            or toolchain['root_tree_sha256'] != build_root['m2_root_tree_sha256']):
            raise RuntimeError('Image build root does not match selected M2')
        if toolchain['public_key_sha256'] != pub_sha or build_root['public_key_sha256'] != pub_sha:
            raise RuntimeError('Image build root and M2 must use the image signing identity')

    config = parse_kconfig(config_path)
    config_sha = sha256_file(config_path)
    if config.get('CONFIG_SIGNED_PACKAGES') != 'y':
        raise RuntimeError('CONFIG_SIGNED_PACKAGES=y is required for native image assembly')
    if config.get('CONFIG_USE_APK') != 'y':
        raise RuntimeError('CONFIG_USE_APK=y is required for native image assembly')

    arch = config.get('CONFIG_TARGET_ARCH_PACKAGES', 'x86_64')
    systemd_enabled = config.get('CONFIG_OPENWRT_SYSTEMD') == 'y'
    kernel_upgrade_enabled = config.get('CONFIG_OPENWRT_KERNEL_UPGRADE') == 'y'
    installer_enabled = config.get('CONFIG_INSTALLER_ISO_IMAGES') == 'y'
    tools_path = f'{native_host_bin}:/usr/bin:/bin'
    version = config.get('CONFIG_VERSION_NUMBER') or 'SNAPSHOT'
    if installer_enabled:
        if arch != 'x86_64' or not systemd_enabled or not kernel_upgrade_enabled:
            raise RuntimeError('Installer ISO requires x86_64, systemd and the kernel bundle')
        sign_key = keys_dir / 'private-key.pem'
        if not sign_key.is_file():
            raise FileNotFoundError(f'Missing native-host installer index signing key: {sign_key}')
        xorriso = shutil.which('xorriso', path=tools_path)
        if xorriso is None:
            raise FileNotFoundError('xorriso is required for CONFIG_INSTALLER_ISO_IMAGES=y')
        host_tools['xorriso'] = xorriso
    km = load_and_verify_kernel_manifest(kernel_manifest_path, public_key, installer_enabled=installer_enabled, host_apk=host_apk)
    if kernel_upgrade_enabled and config.get('CONFIG_OPENWRT_KERNEL_SEQUENCE') != str(km['sequence']):
        raise RuntimeError('Image configuration and Track 1 kernel sequence differ (run "make kernel-tree")')
    kernel_release = km['kernel_release']
    modern = km.get('schema_version') == 3
    tracker = 'linux-image-amd64' if modern else 'linux-image-openwrt'
    metadata_dir = 'usr/lib/linux' if modern else 'usr/lib/openwrt-kernel'
    expected_kernel_ver = km['packages'][tracker]['version'] if modern else km['kernel_version']
    grub_image_dir = Path(km['grub_image_dir']).resolve()
    bzimage_path = Path(km['bzimage_path']).resolve()
    source_date_epoch = read_source_date_epoch(repo_root, epoch_override)

    if output_path is None:
        output_path = output_dir / DEFAULT_IMAGE_FILENAME
    else:
        output_path = output_path.resolve()
    installer_path = output_path.parent / DEFAULT_INSTALLER_FILENAME
    if installer_enabled and output_path == installer_path:
        raise ValueError('The disk image output cannot use the installer ISO filename')

    lock_file = repo_dir / '.repo-index.flock'
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    scratch_parent = work_dir if work_dir.is_dir() else output_path.parent
    scratch_parent.mkdir(parents=True, exist_ok=True)

    with ExitStack() as cleanup:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            dir=scratch_parent, prefix='.native-image-work.')))
        pub_keys_dir = make_public_keys_dir(public_key, work)
        rootfs = work / 'rootfs'
        (rootfs / 'tmp').mkdir(parents=True)

        # Capture both the disk image and installer package sets from a single signed index.
        with lock_file.open('a') as lf:
            fcntl.flock(lf, fcntl.LOCK_SH)
            repo_manifest = load_and_verify_unified_repo(
                host_apk=host_apk,
                pub_keys_dir=pub_keys_dir,
                repo_dir=repo_dir,
                kernel_manifest=km,
            )
            if build_root is not None:
                uapi = build_root['installed_apks']['linux-uapi-headers']
                if not any(entry['name'] == 'linux-uapi-headers'
                           and entry['filename'] == uapi['filename']
                           and entry['sha256'] == uapi['sha256']
                           for entry in repo_manifest['packages']):
                    raise RuntimeError('Image repository UAPI does not match the native build root')
            install_specs, pins = resolve_install_requests(
                config=config,
                packageinfo_path=packageinfo_path,
                pkginfo_dir=pkginfo_dir,
                repo_manifest=repo_manifest,
                kernel_manifest=km,
                repo_root=repo_root,
            )

            add_cmd = [
                fakeroot_bin,
                host_apk,
                '--root', rootfs,
                '--keys-dir', pub_keys_dir,
                '--no-logfile',
                '--preserve-env',
                'add',
                '--no-cache',
                '--initdb',
                '--no-scripts',
                '--no-network',
                '--arch', arch,
                '--repositories-file', '/dev/null',
                '--repository', f"file://{(repo_dir / 'packages.adb')}",
                *install_specs,
            ]
            run(
                add_cmd,
                env=dict(os.environ, IPKG_INSTROOT=str(rootfs), STAGING_DIR_HOST=str(host_dir)),
                capture=True,
            )
            if installer_enabled:
                additional_names = set(resolve_configured_package_names(
                    config=config, packageinfo_path=packageinfo_path, pkginfo_dir=pkginfo_dir,
                    repo_manifest=repo_manifest, selection='m', repo_root=repo_root,
                ))
                additional_apks = [
                    f"{entry['name']}={entry['version']}" for entry in repo_manifest['packages']
                    if entry['name'] in additional_names
                ]
                installer_root = work / 'installer-rootfs'
                components_dir = work / 'installer-components'
                install_list = work / 'installer-install-list'
                install_list.write_text('\n'.join(install_specs) + '\n', encoding='utf-8')
                run([
                    sys.executable, repo_root / 'scripts/build-installer-components.py',
                    '--config', repo_root / 'configs/installer-components.json',
                    '--apk', host_apk, '--fakeroot', fakeroot_bin,
                    '--package-dir', repo_dir, '--keys-dir', pub_keys_dir,
                    '--public-key', public_key, '--sign-key', sign_key,
                    '--arch', arch, '--version', version,
                    '--kernel-release', kernel_release, '--kernel-version', expected_kernel_ver,
                    '--base-files-version', pins['base-files'], '--libc-version', pins['libc'],
                    '--package-install-list', install_list, '--image-root', rootfs,
                    '--base-root-out', installer_root,
                    '--components-out', components_dir,
                    '--additional-apks', *additional_apks,
                ], env=dict(os.environ, PATH=tools_path, STAGING_DIR_HOST=str(host_dir)), capture=True)

        # Audit the installed payload before post-install scripts apply
        # alternatives and other intentional changes to package-owned paths.
        audit_output = run([
            fakeroot_bin, host_apk, '--root', rootfs, '--no-network', '--no-logfile',
            '--repositories-file', '/dev/null', 'audit', '--system',
        ], capture=True)
        if audit_output.strip():
            raise RuntimeError(f'Installed root failed apk audit --system:\n{audit_output}')

        repo_lookup = {
            (p['name'], p['version']): p
            for p in repo_manifest['packages']
        }

        installed = parse_installed_db(rootfs)
        expected_kpkg = f'linux-image-{kernel_release}'
        if kernel_upgrade_enabled and expected_kpkg not in installed:
            raise RuntimeError(
                f'Installed rootfs missing expected kernel image package {expected_kpkg}'
            )

        installed_vmlinuz = rootfs / metadata_dir / kernel_release / 'vmlinuz'
        if not modern and not installed_vmlinuz.is_file():
            installed_vmlinuz = rootfs / 'lib/openwrt-kernel' / kernel_release / 'vmlinuz'
        if not installed_vmlinuz.is_file():
            raise RuntimeError(f'Installed rootfs missing vmlinuz for {kernel_release}')
        rootfs_vmlinuz_sha = sha256_file(installed_vmlinuz)
        if rootfs_vmlinuz_sha != km['bzimage_sha256']:
            raise RuntimeError(
                f'Installed {installed_vmlinuz} SHA-256 does not match Track 1 bzImage {km["bzimage_sha256"]}'
            )

        if modern:
            validate_amd64_packages(km, installed, installed)
        elif installed.get('kernel', {}).get('version') != expected_kernel_ver:
            raise RuntimeError(
                f"Installed kernel version {installed.get('kernel', {}).get('version')} != {expected_kernel_ver}"
            )
        if kernel_upgrade_enabled:
            kmeta_deps = installed.get(tracker, {}).get('depends', [])
            if not any(d == expected_kpkg or d.startswith(expected_kpkg + '=') for d in kmeta_deps):
                raise RuntimeError(
                    f'{tracker} does not depend on {expected_kpkg}: {kmeta_deps}'
                )
        for pkg_name, pkg_info in sorted(installed.items()):
            meta = repo_lookup.get((pkg_name, pkg_info['version']))
            if meta is None:
                raise RuntimeError(f'Installed package not found in unified repo: {pkg_name}={pkg_info["version"]}')
            if pkg_name.startswith('kmod-'):
                if meta['track'] != 'kernel' or pkg_name not in km['kmods']:
                    raise RuntimeError(
                        f'Installed kmod {pkg_name} does not belong to Track 1 kernel generation {kernel_release}'
                    )
                kdeps = pkg_info.get('depends', [])
                if (
                    f'kernel={expected_kernel_ver}' not in kdeps
                    and not any(d.startswith('linux-image-openwrt') for d in kdeps)
                ):
                    raise RuntimeError(
                        f'Installed kmod {pkg_name} lacks kernel/linux-image-openwrt dependency: {kdeps}'
                    )

        rootfs_keys = rootfs / 'etc/apk/keys'
        if not rootfs_keys.is_dir() or not any(
            p.is_file() and p.suffix == '.pem' and sha256_file(p) == pub_sha
            for p in rootfs_keys.iterdir()
        ):
            raise RuntimeError(f'Installed rootfs {rootfs_keys} missing build public key {public_key.name}')

        world_path = rootfs / 'etc/apk/world'
        if world_path.is_file() and kernel_upgrade_enabled:
            unpin = {'libc', tracker}
            if modern:
                unpin.add('linux-headers-amd64')
            new_lines = []
            for raw in world_path.read_text(encoding='utf-8').splitlines():
                name = raw.split('=', 1)[0]
                new_lines.append(name if '=' in raw and name in unpin else raw)
            world_path.write_text('\n'.join(new_lines) + ('\n' if new_lines else ''), encoding='utf-8')

        run_dir = rootfs / 'run'
        if run_dir.is_dir():
            for child in list(run_dir.iterdir()):
                if child.name == '.keep':
                    continue
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()

        prepare_rootfs(
            repo_root=repo_root,
            rootfs=rootfs,
            native_host_bin=native_host_bin,
            source_date_epoch=source_date_epoch,
            systemd_enabled=systemd_enabled,
        )

        # Build LZ4 SquashFS strictly via native-host mksquashfs4.
        sqfs_path = work / 'rootfs.squashfs'
        sqfs_block = config.get('CONFIG_TARGET_SQUASHFS_BLOCK_SIZE', '256')
        sqfs_breaders = config.get('CONFIG_TARGET_SQUASHFS_BLOCK_READERS', '4')
        sqfs_sreaders = config.get('CONFIG_TARGET_SQUASHFS_SMALL_READERS', '4')
        sqfs_options = [
            '-nopad',
            '-noappend',
            '-root-owned',
            '-comp', 'lz4',
            '-b', f'{sqfs_block}k',
            '-p', '/dev d 755 0 0',
            '-p', '/dev/console c 600 0 0 5 1',
            '-xattrs' if config.get('CONFIG_SELINUX') == 'y' else '-no-xattrs',
            '-block-readers', sqfs_breaders,
            '-small-readers', sqfs_sreaders,
        ]
        run([host_tools['mksquashfs4'], rootfs, sqfs_path, *sqfs_options], capture=True)

        # Prepare ESP tree and GRUB EFI configuration.
        kernel_identity = kernel_media_identity(km)
        signature, disk_guid, default_root_partuuid = compute_part_ids(source_date_epoch, kernel_identity)
        custom_rootpart = config.get('CONFIG_TARGET_ROOTFS_PARTNAME', '').strip()
        gpt_rootpart = custom_rootpart or f'PARTUUID={default_root_partuuid}'

        esp_dir = work / 'esp'
        (esp_dir / 'boot/grub').mkdir(parents=True)
        (esp_dir / 'efi/boot').mkdir(parents=True)

        grub_cfg = render_grub_efi_cfg(
            repo_root / 'target/linux/x86/image/grub-efi.cfg',
            config,
            gpt_rootpart,
        )
        (esp_dir / 'boot/grub/grub.cfg').write_text(grub_cfg, encoding='utf-8')
        shutil.copyfile(bzimage_path, esp_dir / 'boot/vmlinuz')
        shutil.copyfile(grub_image_dir / 'boot.img', esp_dir / 'boot/grub/boot.img')
        shutil.copyfile(grub_image_dir / 'gpt-core.img', esp_dir / 'boot/grub/core.img')
        shutil.copyfile(grub_image_dir / 'bootx64.efi', esp_dir / 'efi/boot/bootx64.efi')

        output_path.parent.mkdir(parents=True, exist_ok=True)
        staged_dir = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            dir=output_path.parent, prefix='.native-image-staging.')))
        if installer_enabled:
            kernel_dir = installer_root / metadata_dir / kernel_release
            if sha256_file(kernel_dir / 'vmlinuz') != km['bzimage_sha256']:
                raise RuntimeError('Installer rootfs kernel does not match the Track 1 bzImage')
            copy_installer_overlay(repo_root, installer_root, work, native_host_bin)
            prepare_rootfs(
                repo_root=repo_root, rootfs=installer_root, native_host_bin=native_host_bin,
                source_date_epoch=source_date_epoch, systemd_enabled=systemd_enabled,
            )
            installer_sqfs = work / 'installer.squashfs'
            installer_initrd = work / 'installer-initramfs.gz'
            run([host_tools['mksquashfs4'], installer_root, installer_sqfs, *sqfs_options], capture=True)
            run([
                sys.executable, repo_root / 'scripts/build-installer-initramfs.py',
                '--root', installer_root,
                '--init', repo_root / 'package/custom/openwrt-installer/files/live-init',
                '--kernel-config', kernel_dir / 'config', '--output', installer_initrd,
            ], capture=True)
            installer_signature = hashlib.md5(
                f'installer{source_date_epoch}{kernel_identity}\n'.encode('ascii')
            ).hexdigest()[:8]
            boot = grub_boot_settings(config)
            staged_iso = staged_dir / installer_path.name
            run([
                sys.executable, repo_root / 'scripts/build-installer-iso.py',
                '--output', staged_iso, '--squashfs', installer_sqfs, '--esp-tree', esp_dir,
                '--initramfs', installer_initrd, '--components-dir', components_dir,
                '--grub-dir', grub_image_dir, '--kernel', bzimage_path,
                '--template', repo_root / 'target/linux/x86/image/grub-installer.cfg',
                '--epoch', str(source_date_epoch), '--signature', installer_signature,
                '--root-partuuid', gpt_rootpart, '--release', kernel_release, '--version', version,
                '--serial', boot['SERIAL_CONFIG'], '--terminal', boot['TERMINAL_CONFIG'],
                '--cmdline', boot['CMDLINE'], '--title', boot['TITLE'], '--timeout', boot['TIMEOUT'],
            ], env=dict(os.environ, PATH=tools_path), capture=True)
            installer_catalog = json.loads((components_dir / 'components.json').read_text())

        # Assemble GPT disk image via gen_image_generic.sh with PATH strictly bound to native-host.
        raw_img = work / 'combined-efi.img'
        kernel_partsize = config.get('CONFIG_TARGET_KERNEL_PARTSIZE', '128')
        rootfs_partsize = config.get('CONFIG_TARGET_ROOTFS_PARTSIZE', '1024')
        gen_env = dict(os.environ)
        gen_env['PATH'] = tools_path
        gen_env['KERNELPARTTYPE'] = 'ef'
        gen_env['PADDING'] = 'sparse' if systemd_enabled else '1'
        gen_env['SIGNATURE'] = signature
        gen_env['GUID'] = disk_guid
        gen_env['SOURCE_DATE_EPOCH'] = str(source_date_epoch)
        run(
            [
                repo_root / 'scripts/gen_image_generic.sh',
                raw_img,
                kernel_partsize,
                esp_dir,
                rootfs_partsize,
                sqfs_path,
                '256',
            ],
            env=gen_env,
            capture=True,
        )

        gpt_uuids = read_gpt_partition_uuids(raw_img)
        if len(gpt_uuids) < 2:
            raise RuntimeError(f'Expected >=2 GPT partitions in {raw_img}, found {len(gpt_uuids)}')
        if not custom_rootpart:
            if gpt_uuids[1].lower() != default_root_partuuid.lower():
                raise RuntimeError(
                    f'GPT partition 2 PARTUUID mismatch: disk={gpt_uuids[1]} != grub={default_root_partuuid}'
                )
            if f'root=PARTUUID={gpt_uuids[1]}' not in grub_cfg:
                raise RuntimeError('Rendered grub.cfg does not contain verified root PARTUUID')

        # Install BIOS hybrid boot sectors strictly via native-host grub-bios-setup.
        grub2_tmp = work / 'grub2'
        grub2_tmp.mkdir()
        shutil.copyfile(grub_image_dir / 'boot.img', grub2_tmp / 'boot.img')
        shutil.copyfile(grub_image_dir / 'gpt-core.img', grub2_tmp / 'core.img')
        (grub2_tmp / 'device.map').write_text(f'(hd0) {raw_img}\n', encoding='utf-8')
        run(
            [
                host_tools['grub-bios-setup'],
                '-m', grub2_tmp / 'device.map',
                '-d', grub2_tmp,
                '-r', 'hd0,gpt1',
                raw_img,
            ],
            capture=True,
        )

        tmp_out = staged_dir / output_path.name
        if output_path.name.endswith('.gz'):
            with tmp_out.open('wb') as out_f:
                res = subprocess.run([host_tools['pigz'], '-c', str(raw_img)],
                                     stdout=out_f, stderr=subprocess.PIPE)
                if res.returncode != 0:
                    raise RuntimeError(
                        f'pigz failed (exit {res.returncode}): {res.stderr.decode(errors="replace")}'
                    )
        else:
            shutil.copyfile(raw_img, tmp_out)
        os.chmod(tmp_out, 0o644)
        image_sha = sha256_file(tmp_out)
        raw_sha = sha256_file(raw_img)

        installed_records = []
        for pkg_name in sorted(installed):
            ver = installed[pkg_name]['version']
            meta = repo_lookup[(pkg_name, ver)]
            installed_records.append({
                'name': pkg_name,
                'version': ver,
                'arch': meta['arch'],
                'filename': meta['filename'],
                'sha256': meta['sha256'],
                'track': meta['track'],
                'source': meta['source'],
            })

        if manifest_output is None:
            stem = output_path.name
            for suffix in ('.img.gz', '.img'):
                if stem.endswith(suffix):
                    stem = stem[:-len(suffix)]
                    break
            manifest_output = output_path.parent / f'{stem}.manifest.json'
        else:
            manifest_output = manifest_output.resolve()

        manifest = {
            'schema_version': 2,
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'config_path': str(config_path),
            'config_sha256': config_sha,
            'source_date_epoch': source_date_epoch,
            'image_path': str(output_path),
            'image_sha256': image_sha,
            'raw_image_sha256': raw_sha,
            'repo_dir': str(repo_dir),
            'repo_index_sha256': repo_manifest['index_sha256'],
            'host_bin_dir': str(native_host_bin),
            'host_tools': host_tools,
            'public_key_sha256': pub_sha,
            'kernel_manifest_path': str(kernel_manifest_path),
            'kernel_manifest_sha256': sha256_file(kernel_manifest_path),
            'kernel_release': kernel_release,
            'kernel_version': expected_kernel_ver,
            'kernel_sequence': km.get('sequence'),
            'vermagic': km.get('vermagic'),
            'bzimage_sha256': km['bzimage_sha256'],
            'esp_vmlinuz_sha256': sha256_file(esp_dir / 'boot/vmlinuz'),
            'rootfs_vmlinuz_sha256': rootfs_vmlinuz_sha,
            'partition_layout': {
                'kernel_partsize_mib': int(kernel_partsize),
                'rootfs_partsize_mib': int(rootfs_partsize),
                'disk_guid': disk_guid,
                'signature': signature,
                'gpt_partition_uuids': gpt_uuids,
                'grub_rootpart': gpt_rootpart,
                'squashfs_compression': 'lz4',
                'padding': 'sparse' if systemd_enabled else '1',
            },
            'version_pins': pins,
            'requested_packages': install_specs,
            'installed_package_count': len(installed_records),
            'installed_packages': installed_records,
            'apk_system_audit_entries': 0,
            'track_counts': {
                t: sum(1 for r in installed_records if r['track'] == t)
                for t in VALID_TRACKS
            },
            'track1_elf_audit': repo_manifest['track1_elf_audit'],
        }
        if toolchain is not None and build_root is not None:
            manifest['m2_generation_id'] = toolchain['generation_id']
            manifest['m2_bootstrap_uapi'] = toolchain['kernel_uapi_version']
            manifest['native_root_uapi'] = build_root['installed_apks']['linux-uapi-headers']
        installer_output = None
        if installer_enabled:
            manifest['installer_iso'] = {
                'path': str(installer_path),
                'sha256': sha256_file(staged_iso),
                'offline_index_sha256': installer_catalog['repo_index_sha256'],
                'base_package_count': installer_catalog['base_package_count'],
                'components': [entry['id'] for entry in installer_catalog['components']],
                'additional_apks': installer_catalog['additional_apks'],
            }
            installer_output = (installer_path, staged_iso)
        commit_image_artifacts(output_path, tmp_out, manifest_output, manifest, installer=installer_output)
        return manifest


def main() -> int:
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_build = sub.add_parser('build', help='Assemble offline-verified rootfs and x86/64 UEFI/GPT image')
    p_build.add_argument('--repo', type=Path, default=REPO_ROOT)
    p_build.add_argument('--config', type=Path, default=None, help='Normalized root .config path')
    p_build.add_argument('--repo-dir', type=Path, default=None, help='Unified signed APK repo directory')
    p_build.add_argument('--work-dir', type=Path, default=None, help='Native userspace work directory')
    p_build.add_argument('--kernel-manifest', type=Path, default=None, help='Track 1 kernel-manifest.json path')
    p_build.add_argument('--host-dir', type=Path, default=None, help='native-host staging_dir/host directory')
    p_build.add_argument('--keys-dir', type=Path, default=None, help='native-host keys directory')
    p_build.add_argument('--output-dir', type=Path, default=None, help='Output images directory')
    p_build.add_argument('--output', type=Path, default=None, help='Optional explicit output image path')
    p_build.add_argument('--m2-manifest', type=Path)
    p_build.add_argument('--root-manifest', type=Path)
    p_build.add_argument('--manifest', type=Path, default=None, help='Optional manifest JSON output path')
    p_build.add_argument('--epoch', type=int, default=None, help='Optional SOURCE_DATE_EPOCH override')

    args = parser.parse_args()
    repo_root = args.repo.resolve()

    if args.cmd == 'build':
        def path(value, key, default):
            return (repo_root / (value or os.environ.get(key, default))).resolve()

        work_dir = path(args.work_dir, 'NATIVE_WORK_DIR', DEFAULT_WORK_DIR_REL)
        host = path(None, 'NATIVE_HOST_ROOT', 'build_dir/native-host')
        config_path = path(args.config, 'NATIVE_CONFIG', work_dir / 'tmp/.effective.config')
        modern = config_path.is_file() and 'CONFIG_NATIVE_AMD64_KERNEL=y' in config_path.read_text().splitlines()
        kernel = path(None, 'NATIVE_KERNEL_DIR', work_dir / ('kernel-amd64' if modern else 'kernel'))
        repo_dir = path(args.repo_dir, 'NATIVE_REPO_DIR', DEFAULT_REPO_DIR_REL)
        kernel_manifest = path(args.kernel_manifest, 'NATIVE_KERNEL_MANIFEST', kernel / 'kernel-manifest.json')
        host_dir = path(args.host_dir, 'NATIVE_HOST_DIR', host / 'staging_dir/host')
        keys_dir = path(args.keys_dir, 'NATIVE_KEYS_DIR', host / 'keys')
        output_dir = path(args.output_dir, 'NATIVE_IMAGES_DIR', DEFAULT_IMAGES_DIR_REL)

        try:
            manifest = build_image(
                repo_root=repo_root,
                config_path=config_path,
                repo_dir=repo_dir,
                work_dir=work_dir,
                kernel_manifest_path=kernel_manifest,
                host_dir=host_dir,
                keys_dir=keys_dir,
                output_dir=output_dir,
                output_path=args.output,
                epoch_override=args.epoch,
                manifest_output=args.manifest,
                m2_manifest=args.m2_manifest,
                root_manifest=args.root_manifest,
            )
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            print(f'native-image ERROR: {exc}', file=sys.stderr)
            return 1

        print(
            f"Built {manifest['image_path']} (sha256={manifest['image_sha256'][:12]}, "
            f"installed={manifest['installed_package_count']}, kernel={manifest['kernel_release']}, "
            f"index={manifest['repo_index_sha256'][:12]}, tracks={manifest['track_counts']})"
        )
        if installer := manifest.get('installer_iso'):
            print(f"Built {installer['path']} (sha256={installer['sha256'][:12]})")
        return 0

    return 1


if __name__ == '__main__':
    sys.exit(main())
