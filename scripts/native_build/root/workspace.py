"""Prepare a verified workspace and recover Make metadata from signed APKs."""

from __future__ import annotations

import fcntl
import json
from pathlib import Path
import shutil
import tempfile

from native_build.apk import compare_apk_versions, verify_signed_apk_repo
from native_build.filesystem import write_text_atomic
from native_build.paths import (
    DEFAULT_NATIVE_WORK_REL, DEFAULT_UNIFIED_REPO_REL, find_host_apk, native_host_root,
)
from native_build.root.metadata import (
    declared_dev_packages, is_dev_package, package_abi, seed_apk_repo_metadata, strip_abi_suffix,
    write_abi_stamps,
)
from native_build.root.repository.imports import import_m2_to_repo
from native_build.root.repository.producers import read_producers_ledger
from native_build.root.verification import verify_native_root


def toolchain_sonames(index_info: dict, producers: dict) -> str:
    """Collect implicit linker inputs from the current signed M2 packages."""
    names = set()
    for filename, info in index_info.items():
        owner = producers.get(info['name'], {})
        if owner.get('track') == 'm2' and owner.get('filename') == filename:
            names.update(p for p in info.get('provides') or () if p.startswith('so:'))
    return ''.join(name + '\n' for name in sorted(names))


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
    declared_dev = declared_dev_packages(work_dir / 'tmp/.packageinfo')
    write_text_atomic(work_dir / 'tmp/.native-dev-packages', ' '.join(sorted(declared_dev)) + '\n')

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
            base = strip_abi_suffix(package, package_abi(info))
            preferred = preferred_abis.get(base)
            if preferred is None:
                preferred_abis[base] = info
                continue
            if compare_apk_versions(host_apk, info['version'], preferred['version']) != '<':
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
                    not is_dev_package(cached['base_name'], declared_dev)
                    or f"{cached['base_name']}.dev-hash" in cached.get('expected_files', ())
                )
                and all((pkg_info_dir / rel).is_file() for rel in cached.get('expected_files', []))
            ):
                new_cache[ap.name] = cached
            else:
                to_extract.append(ap.name)

        if to_extract or prev_schema != 2 or set(prev_cache.keys()) != {ap.name for ap in apks}:
            if to_extract:
                extracted = seed_apk_repo_metadata(
                    host_apk, repo_dir, to_extract, pkg_info_dir, staging_root,
                    write_provides=False, keys_dir=keys_dir, legacy_apks=frozenset(legacy_apks),
                    declared_dev=declared_dev,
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
                    write_text_atomic(pkg_info_dir / f'{pname}.provides', provides_content)

        for filename, meta in new_cache.items():
            if not meta['legacy_abi']:
                write_abi_stamps(pkg_info_dir, meta['base_name'], index_info[filename], meta['private_abi'])
        removed_bases = {meta['base_name'] for meta in prev_cache.values()} - {
            meta['base_name'] for meta in new_cache.values()
        }
        for base in sorted(removed_bases):
            write_abi_stamps(pkg_info_dir, base, {'name': base}, '')

        write_text_atomic(pkg_info_dir / '.m2.sonames',
                          toolchain_sonames(index_info, read_producers_ledger(repo_dir)))
        write_text_atomic(
            meta_cache_path,
            json.dumps({'schema_version': 2, 'apks': dict(sorted(new_cache.items()))}, indent=2, sort_keys=True) + '\n',
        )
        return len(to_extract)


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
        from native_build.kernel.assets import sync_track1_to_unified_repo
        from native_build.kernel.verification import collect_and_verify_track1
        host_apk = find_host_apk(repo)
        manifest = collect_and_verify_track1(
            repo, kernel_manifest.parent, sign_key, pub_key, host_apk, build_index=False, manifest_path=kernel_manifest,
        )
        sync_track1_to_unified_repo(repo, manifest, repo_dir, sign_key, pub_key)

    # Recover ABI, .provides, .elf.json, and .dev-hash from actual unified repo APKs.
    sync_repo_metadata_to_workspace(repo, repo_dir, repo_dir / '.repo-index.flock', work_dir)
