"""Import signed kernel, toolchain and bootstrap APKs."""

from __future__ import annotations

from contextlib import nullcontext
import fcntl
import json
import os
from pathlib import Path
import shutil
import tempfile

from native_build import hashing
from native_build.apk import adbdump_json, verify_apk_files_signed
from native_build.m2 import toolchain as m2
from native_build.paths import DEFAULT_NATIVE_WORK_REL, M3_MANIFEST_NAME, M3_REPO_NAME, find_host_apk
from native_build.root.policy import is_m3_forbidden
from native_build.root.repository.index import read_repo_index_manifest, retained_entries, stage_index
from native_build.root.repository.producers import (
    VALID_TRACKS, read_producers_ledger, validate_producer_ownership,
)
from native_build.root.repository.transaction import commit_apk_repo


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
    pub_key_sha = hashing.sha256_file(pub_key)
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
    verify_apk_files_signed(host_apk, pub_key, src_paths)

    for req_name, src_path, source_id in entries:
        sp = src_path.resolve()
        info = (adbdump_json(host_apk, sp).get('info') or {})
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
        resolved_entries.append((pkg_name, sp, source_id, pkg_ver, hashing.sha256_file(sp)))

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
            producers = read_producers_ledger(repo_dir)
            for pkg_name, _, source_id, _, _ in resolved_entries:
                previous = producers.get(pkg_name, {})
                if (pkg_name == 'linux-uapi-headers' and track == 'userspace'
                    and source_id == 'package/devel/linux-uapi-headers'
                    and previous.get('track') == 'm2' and previous_uapi_sha256
                    and previous.get('sha256') == previous_uapi_sha256
                    and hashing.sha256_file(repo_dir / previous['filename']) == previous_uapi_sha256):
                    continue
                validate_producer_ownership(producers, pkg_name, track, source_id)
            if keep_existing:
                # Experimental M2 outputs retain ownership in their isolated repo.
                # Fill missing baselines without reverting the previous experiment.
                resolved_entries = [
                    entry for entry in resolved_entries
                    if not (repo_dir / producers.get(entry[0], {}).get('filename', '')).is_file()
                ]

            adb = repo_dir / 'packages.adb'
            manifest_file = repo_dir / '.repo-index.manifest'
            cached_entries, cached_sign_line = read_repo_index_manifest(manifest_file)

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
            new_entries, untracked_changed = retained_entries(
                repo_dir, existing_stats, cached_entries, changed_names | stale_names,
            )
            removed_from_manifest = cached_entries.keys() - new_entries.keys() - changed_names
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
                tmp_adb = stage_index(
                    host_apk, repo_dir, td_path, keys_dir, sign_key,
                    retained=new_entries, rehashed=untracked_changed, staged=changed_names,
                    reuse=cached_sign_line in (None, sign_line),
                )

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
            commit_apk_repo(
                repo_dir, td_path, tmp_adb, new_entries, sign_line, producers,
                {sp.name: (staged_copies[sp.name], sha) for _, sp, _, _, sha in changed_entries},
                stale_names,
            )
    return True


def lookup_packageinfo_sources(packageinfo_path: Path) -> dict[str, str]:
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
    if hashing.sha256_file(pub_key) != m2_manifest.get('public_key_sha256'):
        raise RuntimeError(f'Public key {pub_key} does not match frozen M2 public_key_sha256')
    apks_map = m2_manifest.get('apks')
    if not isinstance(apks_map, dict):
        raise RuntimeError('Invalid frozen M2 APK manifest')
    expected = m2.manifest_repo_apks(m2_manifest)
    if expected != m2.M2_ROOT_APKS:
        raise RuntimeError('Archived M2 repositories with non-root packages are verification-only')
    selected = m2.select_stage_apks(m2_repo_dir, expected, exact=True)
    if set(apks_map) != {p.name for p in selected}:
        raise RuntimeError('Frozen M2 APK set does not match manifest')

    entries: list[tuple[str, Path, str]] = []
    for fname, expected_sha in sorted(apks_map.items()):
        ap = m2_repo_dir / fname
        if not ap.is_file():
            raise FileNotFoundError(f'Missing frozen M2 APK: {ap}')
        actual_sha = hashing.sha256_file(ap)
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
    forbidden = [p for p in tool_pkgs if is_m3_forbidden(p)]
    if forbidden:
        raise RuntimeError(f'Forbidden package(s) in M3 tool closure: {forbidden}')

    pkginfo = packageinfo_path or (repo / DEFAULT_NATIVE_WORK_REL / 'tmp/.packageinfo')
    source_map = lookup_packageinfo_sources(pkginfo)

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
