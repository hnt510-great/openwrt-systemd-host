"""Seed Make metadata and compute ABI and development stamps."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

from native_build import hashing
from native_build.apk import adbdump_json
from native_build.filesystem import write_text_atomic
from native_build.paths import M3_REPO_NAME, WAVE1_REPO_NAME, find_host_apk, native_host_root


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
    stamp_val = f"{m3_repo_dir}\t{hashing.sha256_file(m3_index)}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    if stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir():
        return

    host_apk = find_host_apk(repo)
    apks = sorted(p.name for p in m3_repo_dir.glob('*.apk'))
    seed_apk_repo_metadata(host_apk, m3_repo_dir, apks, pkg_info_dir, staging_root)
    write_text_atomic(stamp_path, stamp_val)


def seed_kernel_baseline(repo: Path, kernel_manifest_path: Path, stage_dir: Path) -> None:
    """Verify Track 1 kernel-manifest APKs and pre-seed their metadata into stage PKG_INFO_DIR."""
    repo = repo.resolve()
    kernel_manifest_path = kernel_manifest_path.resolve()
    stage_dir = stage_dir.resolve()
    if not kernel_manifest_path.is_file():
        raise RuntimeError(f'Missing Track 1 kernel manifest: {kernel_manifest_path}')

    if kernel_manifest_path.with_name(kernel_manifest_path.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    manifest_sha = hashing.sha256_file(kernel_manifest_path)
    stamp_path = stage_dir / '.kernel-baseline.stamp'
    stamp_val = f"{kernel_manifest_path}\t{manifest_sha}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    data = json.loads(kernel_manifest_path.read_text())
    if data.get('schema_version') in (2, 3):
        from native_build.kernel.verification import verify_assets
        data = verify_assets(repo, kernel_manifest_path, native_host_root(repo) / 'keys/public-key.pem',
                                find_host_apk(repo))
    pkg_dir = Path(data['packages_dir'])
    if not pkg_dir.is_absolute():
        pkg_dir = (kernel_manifest_path.parent / pkg_dir).resolve()
    pkgs = data.get('packages') or {}
    if not isinstance(pkgs, dict) or not pkgs:
        raise RuntimeError(f'Kernel manifest has no packages: {kernel_manifest_path}')

    host_apk = find_host_apk(repo)
    pub_key = native_host_root(repo) / 'keys/public-key.pem'
    if hashing.sha256_file(pub_key) != data.get('public_key_sha256'):
        raise RuntimeError(f'Track 1 public key mismatch: {pub_key}')
    index = pkg_dir / 'packages.adb'
    if hashing.sha256_file(index) != data.get('index_sha256'):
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
        actual_sha = hashing.sha256_file(apath)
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

    indexed = adbdump_json(host_apk, index)
    index_packages = {
        pkg['name']: (pkg['version'], pkg['arch']) for pkg in indexed['packages']
    }
    for name, entry in pkgs.items():
        expected_version_arch = (entry.get('version'), entry.get('arch'))
        if index_packages.get(name) != expected_version_arch:
            raise RuntimeError(f'Track 1 signed index disagrees with the manifest for {name}')
    if index_packages.keys() != pkgs.keys():
        raise RuntimeError(f'Track 1 manifest package set differs from signed index: {index}')

    write_text_atomic(stage_dir / '.kernel-packages-dir', f'{pkg_dir}\n')

    # Older baselines did not store development digests for generation-specific
    # headers. Refresh that metadata even if the signed manifest is unchanged.
    if (stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir()
            and all((pkg_info_dir / f'{name}.dev-hash').is_file()
                    for name in pkgs if is_dev_package(name))):
        return

    seed_apk_repo_metadata(host_apk, pkg_dir, apk_names, pkg_info_dir, staging_root)
    write_text_atomic(stamp_path, stamp_val)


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
                digest = hashing.sha256_file(p)
                lines.append(f'F {rel} {mode:04o} {digest}')
            else:
                lines.append(f'O {rel} {st.st_mode:o}')

    payload = ('\n'.join(lines) + '\n') if lines else ''
    digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()
    return f'{digest}\n'


def declared_dev_packages(packageinfo: Path) -> frozenset[str]:
    """Collect potential providers. Make decides which requests are active."""
    if not packageinfo.is_file():
        return frozenset()
    from native_build.image.selection import format_abi_suffix, parse_packageinfo

    names = set()
    with packageinfo.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            if line.startswith(('Source-Native-Dev-Depends:', 'Native-Dev-Depends:')):
                for token in line.partition(':')[2].split():
                    names.add(token.rsplit(':', 1)[-1])
    # A request can name a virtual package or an ABI-qualified APK. Publish
    # and restore the digest under the actual producer's base name, even for
    # outputs without a conventional development suffix.
    providers = set()
    packages, _ = parse_packageinfo(packageinfo)
    for base, records in packages.items():
        for record in records:
            apk = base + format_abi_suffix(base, record.get('abi_version', ''))
            if apk in names or any(p.removeprefix('@').partition('=')[0] in names
                                   for p in record['provides']):
                providers.add(base)
    return frozenset(names | providers)


def is_dev_package(name: str, declared: frozenset[str] = frozenset()) -> bool:
    return (name.startswith('linux-headers-') or name.endswith(('-dev', '-static', '-headers'))
            or name in declared)


def write_dev_selection(packageinfo: Path, pkg_info_dir: Path) -> frozenset[str]:
    declared = declared_dev_packages(packageinfo)
    write_text_atomic(pkg_info_dir / '.native-dev-packages', ' '.join(sorted(declared)) + '\n')
    return declared


def development_closure(pkg_info_dir: Path, requested, added) -> list[str]:
    """A leftover digest alone cannot turn a tool into a development input."""
    path = pkg_info_dir / '.native-dev-packages'
    declared = frozenset(path.read_text().split()) if path.is_file() else frozenset()
    return sorted(set(requested) | {name for name in added if is_dev_package(name, declared)})


def write_dev_hash(idir: Path, output: Path) -> bool:
    """Write deterministic .dev-hash atomically; preserve mtime if unchanged."""
    content = compute_idir_dev_hash(idir)
    return write_text_atomic(output, content, mode=0o644)


def strip_abi_suffix(pkg_name: str, abi_version: str) -> str:
    if not abi_version:
        return pkg_name
    if pkg_name.endswith('-' + abi_version):
        cand = pkg_name[: -(len(abi_version) + 1)]
        if cand and cand[-1].isdigit():
            return cand
    if pkg_name.endswith(abi_version):
        return pkg_name[: -len(abi_version)]
    return pkg_name


def seed_apk_repo_metadata(
    host_apk: Path,
    repo_dir: Path,
    apk_names: list[str],
    pkg_info_dir: Path,
    staging_root: Path,
    *,
    write_provides: bool = True,
    keys_dir: Path | None = None,
    legacy_apks: frozenset[str] = frozenset(),
    declared_dev: frozenset[str] = frozenset(),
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
            dump = adbdump_json(host_apk, apk_path)
            info = dump.get('info') or {}
            pkg_full = info['name']
            pkg_ver = info['version']
            abi_version = package_abi(info)
            base_name = strip_abi_suffix(pkg_full, abi_version)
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
                if isinstance(prov, str) and not prov.startswith(('so:', 'so32:')):
                    names_for_provides.add(prov.split('=', 1)[0])
            if legacy_abi:
                names_for_provides = {pkg_full}

            pkg_deps: list[str] = []
            for dep in (info.get('depends') or []):
                if not isinstance(dep, str) or dep.startswith(('so:', 'so32:', '!', '/')):
                    continue
                dep_base = re.split(r'[<>=~]', dep, maxsplit=1)[0].strip()
                if dep_base:
                    pkg_deps.append(dep_base)

            if write_provides:
                provides_content = ('\n'.join(sorted(so_files)) + '\n') if so_files else ''
                for pname in sorted(names_for_provides):
                    write_text_atomic(pkg_info_dir / f'{pname}.provides', provides_content)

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
                if is_dev_package(base_name, declared_dev):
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


def seed_m2_baseline(repo: Path, m2_dir: Path, stage_dir: Path, *, bootstrap_repo: Path | None = None) -> None:
    """Pre-seed M2 APK metadata into stage PKG_INFO_DIR and STAGING_DIR_ROOT."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    stage_dir = stage_dir.resolve()
    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_repo_dir = bootstrap_repo or m2_dir / 'repo'
    if not m2_manifest_path.is_file():
        raise RuntimeError(f'Missing M2 manifest: {m2_manifest_path}')

    m2_manifest = json.loads(m2_manifest_path.read_text())
    stamp_path = stage_dir / '.m2-baseline.stamp'
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    seeded = pkg_info_dir.is_dir()
    declared_dev = write_dev_selection(stage_dir / 'tmp/.packageinfo', pkg_info_dir)
    selection = hashing.sha256_file(pkg_info_dir / '.native-dev-packages')
    index_hash = hashing.sha256_file(m2_repo_dir / 'packages.adb')
    stamp_val = f"{m2_manifest['generation_id']}\t{index_hash}\t{selection}\n"
    if seeded and stamp_path.is_file() and stamp_path.read_text() == stamp_val:
        return

    host_apk = find_host_apk(repo)
    apks = sorted(p.name for p in m2_repo_dir.glob('*.apk')) if bootstrap_repo else sorted(m2_manifest['apks'])
    seed_apk_repo_metadata(host_apk, m2_repo_dir, apks, pkg_info_dir, staging_root,
                           declared_dev=declared_dev)
    write_text_atomic(stamp_path, stamp_val)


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
    stamp_val = f"{hashing.sha256_file(w1_index)}\n"
    pkg_info_dir = stage_dir / 'staging_dir/pkginfo'
    staging_root = stage_dir / 'staging_root'
    if stamp_path.is_file() and stamp_path.read_text() == stamp_val and pkg_info_dir.is_dir():
        return

    host_apk = find_host_apk(repo)
    apks = sorted(p.name for p in w1_repo_dir.glob('*.apk'))
    seed_apk_repo_metadata(host_apk, w1_repo_dir, apks, pkg_info_dir, staging_root)
    write_text_atomic(stamp_path, stamp_val)


def package_abi(info: dict) -> str:
    for tag in info.get('tags') or ():
        if isinstance(tag, str) and tag.startswith('openwrt:abiversion='):
            return tag.split('=', 1)[1]
    return ''


def write_abi_stamps(pkg_info: Path, base: str, info: dict, private: str) -> None:
    version = package_abi(info).lstrip('-')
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
            write_text_atomic(path, value + '\n')
    if current or alias_file.exists():
        write_text_atomic(alias_file, ' '.join(sorted(current)) + '\n')
    write_text_atomic(pkg_info / f'{base}.sonames',
                       '\n'.join(sorted(entry for entry in provides if entry.startswith(('so:', 'so32:')))) + '\n')
    write_text_atomic(pkg_info / f'{base}.private', private)


def private_abi(info: dict, inventory: Path) -> str:
    if inventory.is_file():
        files = json.loads(inventory.read_text())['files']
        if any(os.path.dirname(path) not in ('/usr/lib', '/usr/lib64', '/usr/lib32')
               and '.so' in (item.get('soname') or os.path.basename(path))
               for path, item in files.items()):
            return f"{info['name']}={info['version']}\n"
    return ''
