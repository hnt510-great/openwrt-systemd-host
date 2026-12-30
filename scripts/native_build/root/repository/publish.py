"""Publish or withdraw userspace APKs under the repository lock."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from native_build import hashing
from native_build.apk import adbdump_json, verify_apk_files_signed
from native_build.filesystem import write_text_atomic
from native_build.paths import find_host_apk
from native_build.root.metadata import (
    compute_idir_dev_hash, package_abi, private_abi, strip_abi_suffix, write_abi_stamps,
)
from native_build.root.repository.index import read_repo_index_manifest, retained_entries, stage_index
from native_build.root.repository.producers import (
    VALID_TRACKS, ProducerSourceConflict, read_producers_ledger, selected_variant_outputs,
    validate_producer_ownership,
)
from native_build.root.repository.transaction import commit_apk_repo


def _apk_base_name(host_apk: Path, apk_path: Path) -> str | None:
    try:
        info = adbdump_json(host_apk, apk_path).get('info') or {}
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None
    pkg_full = info.get('name')
    if not pkg_full:
        return None
    return strip_abi_suffix(pkg_full, package_abi(info))


def find_stale_apks(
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
        info = adbdump_json(host_apk, package_dir / name)['info']
        package = info['name']
        base = strip_abi_suffix(package, package_abi(info))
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
                   for p in adbdump_json(host_apk, index)['packages']}
    remaining = list(staged_info.values())
    for name in existing_stats.keys() - stale - new_dest_names:
        st = existing_stats[name]
        cached = cached_entries.get(name)
        info = indexed.get(name)
        if info is None or cached is None or cached[:2] != (st.st_size, st.st_mtime_ns):
            info = adbdump_json(host_apk, package_dir / name)['info']
        remaining.append(info)

    def dep_name(spec: str) -> str:
        return re.split(r'[<>=~]', spec, maxsplit=1)[0]

    def provided(info: dict) -> set[str]:
        return {info['name'], *(dep_name(p) for p in info.get('provides', ())
                                if p.startswith(('so:', 'so32:')))}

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


def _variant_output_matches(repo: Path, work: Path, source: str, base: str, info: dict,
                            staged: Path, payload: Path, outputs: dict[str, str]) -> bool:
    """Bind the graph's variant to the signed APK and its actual Make staging paths."""
    recipe, _, variant = source.partition(':')
    abi = outputs.get(base)
    if abi is None or info['name'] != base + abi or package_abi(info) != abi:
        return False
    # SOURCE names the real directory behind package/feeds/<feed>/<recipe>.
    origin = Path(info.get('origin') or '')
    if (origin.is_absolute() or '..' in origin.parts or not (repo / recipe / 'Makefile').is_file()
            or (repo / origin).resolve() != (repo / recipe).resolve()):
        return False
    # Match STAGE_PACK_<base> and IDIR_<base> in include/package-pack.mk.
    payload = payload.resolve()
    build = payload.parent.parent
    arch = 'all' if info['arch'] == 'noarch' else info['arch']
    return (build.parent == work / 'build_dir' / f'{Path(recipe).name}-{variant}'
            and staged == build / f'apk-{arch}' / base / f"{info['name']}-{info['version']}.apk"
            and payload.is_dir() and payload == build / f'ipkg-{arch}' / base)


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
        pub_key_sha = hashing.sha256_file(pub_key)
        sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}'

    if verify_signatures and pub_key is not None:
        verify_apk_files_signed(host_apk, pub_key, [s for _, s, _ in norm_specs])

    staged_info: dict[str, dict] = {}
    for _, staged_res, dest_res in norm_specs:
        info = (adbdump_json(host_apk, staged_res).get('info') or {})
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
        dest_res.name: hashing.sha256_file(staged_res)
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
            producers = read_producers_ledger(package_dir)
            outputs = None
            for base, staged, dest_res in norm_specs:
                info = staged_info[dest_res.name]
                pkg_name = info['name']
                try:
                    validate_producer_ownership(producers, pkg_name, track, source)
                except ProducerSourceConflict:
                    # A recipe can acquire a new variant when its outputs split.
                    # Keep the old APK and owner until the complete batch commits.
                    old = producers[pkg_name]
                    if (track != 'userspace' or old.get('track') != track or not verify_signatures
                            or not auto_index or abi_pkg_info_dir is None or not abi_payloads
                            or not isinstance(old.get('source'), str)
                            or old['source'].partition(':')[0] != source.partition(':')[0]):
                        raise
                    pkginfo = abi_pkg_info_dir.resolve()
                    if pkginfo.parts[-2:] != ('staging_dir', 'pkginfo'):
                        raise
                    work = pkginfo.parent.parent
                    if outputs is None:
                        outputs = selected_variant_outputs(work, source)
                    if not _variant_output_matches(repo, work, source, base, info, staged,
                                                   abi_payloads[base], outputs):
                        raise
                    previous = package_dir / old['filename']
                    if (previous.parent != package_dir or previous.name != f"{pkg_name}-{old['version']}.apk"
                            or previous.is_symlink() or not previous.is_file()
                            or hashing.sha256_file(previous) != old['sha256']):
                        raise

            adb = package_dir / 'packages.adb'
            manifest_file = package_dir / '.repo-index.manifest'
            cached_entries, cached_sign_line = read_repo_index_manifest(manifest_file)

            existing_stats: dict[str, os.stat_result] = {}
            with os.scandir(package_dir) as it:
                for entry in it:
                    if entry.name.endswith('.apk') and entry.is_file():
                        existing_stats[entry.name] = entry.stat()

            stale_names = find_stale_apks(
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

            new_entries, untracked_changed = retained_entries(
                package_dir, existing_stats, cached_entries, changed_names | stale_names,
            )
            removed_from_manifest = cached_entries.keys() - new_entries.keys() - changed_names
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
                tmp_adb = stage_index(
                    host_apk, package_dir, td_path, keys_dir, sign_key,
                    retained=new_entries, rehashed=untracked_changed, staged=changed_names,
                    reuse=cached_sign_line in (None, sign_line),
                )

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
            commit_apk_repo(
                package_dir, td_path, tmp_adb, new_entries, sign_line, producers,
                {dest.name: (staged_copies[dest.name], staged_sha[dest.name]) for _, _, dest in changed_specs},
                stale_names,
            )

            for base, info, private in abi_updates:
                write_abi_stamps(abi_pkg_info_dir, base, info, private)

            for out_path, content in dev_hash_contents:
                write_text_atomic(out_path, content, mode=0o644)

    return True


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
    pub_key_sha = hashing.sha256_file(pub_key) if pub_key is not None else ''
    sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}' if sign_key is not None else ''
    source_recipe = source.split(':', 1)[0] if source else ''

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)

        existing_apks = sorted(p for p in package_dir.glob('*.apk') if p.is_file())
        if not existing_apks:
            return False

        producers = read_producers_ledger(package_dir)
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

        manifest_path = package_dir / '.repo-index.manifest'
        cached_entries, cached_sign_line = read_repo_index_manifest(manifest_path)

        existing_stats: dict[str, os.stat_result] = {
            p.name: p.stat() for p in existing_apks if p.name not in stale_names
        }
        new_entries, untracked_changed = retained_entries(package_dir, existing_stats, cached_entries)

        with tempfile.TemporaryDirectory(dir=package_dir, prefix='.native-remove.') as td:
            td_path = Path(td)
            tmp_adb: Path | None = None
            if auto_index and new_entries:
                assert sign_key is not None and pub_key is not None
                apks_dir = td_path / 'apks'
                keys_dir = td_path / 'keys'
                apks_dir.mkdir()
                keys_dir.mkdir()
                shutil.copyfile(pub_key, keys_dir / pub_key.name)
                tmp_adb = stage_index(
                    host_apk, package_dir, td_path, keys_dir, sign_key,
                    retained=new_entries, rehashed=untracked_changed, staged=set(),
                    reuse=cached_sign_line in (None, sign_line),
                )
                verify_apk_files_signed(host_apk, pub_key, [tmp_adb])

            commit_apk_repo(
                package_dir, td_path, tmp_adb, new_entries, sign_line, producers,
                {}, stale_names, drop_index=auto_index and not new_entries,
            )

    return True
