"""Verify the unified signed package set against the producer ledger."""

from __future__ import annotations

import json
from pathlib import Path

from native_build.apk import adbdump_json
from native_build.hashing import sha256_file
from native_build.image.audit import audit_track1_payloads
from native_build.image.common import run
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME


VALID_TRACKS = ('m2', 'kernel', 'userspace')


def verify_apks(host_apk: Path, pub_keys_dir: Path, paths: list[Path]) -> None:
    if not paths:
        return
    batch_size = 200
    for idx in range(0, len(paths), batch_size):
        batch = paths[idx:idx + batch_size]
        run([host_apk, 'verify', '--keys-dir', pub_keys_dir, *batch], capture=True)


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
