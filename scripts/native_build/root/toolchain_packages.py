"""Produce signed userspace packages from a completed toolchain installation."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from native_build import hashing
from native_build.apk import verify_apk_files_signed, verify_signed_apk_repo
from native_build.bootstrap import gcc16
from native_build.compat import clean_make_env, run_m2_logged
from native_build.filesystem import write_text_atomic
from native_build.inputs import digest
from native_build.m2 import recipes, toolchain as m2
from native_build.paths import find_host_apk, native_host_root
from native_build.root.metadata import seed_m2_baseline
from native_build.root.policy import BUILDER_SUPPORT
from native_build.root.repository.imports import import_track_apks
from native_build.root.repository.producers import read_producers_ledger


GCC, GLIBC, ZLIB, ZSTD = recipes.REPACK_SOURCES
RECEIPTS = Path('toolchain-packages/receipts.json')
SUPPORT = (*BUILDER_SUPPORT, 'zlib-dev', 'libzstd-dev')
OUTPUTS = {
    GCC: tuple(recipes.GCC_OPTIONAL_PACKAGES.values()),
    GLIBC: tuple(p for p in recipes.GLIBC_ALL_PACKAGES if p not in recipes.GLIBC_CORE_PACKAGES),
    ZLIB: ('zlib-dev',),
    ZSTD: ('libzstd-dev',),
}
RULES = {GCC: ('split.py', 'full.py', 'full.mk'), GLIBC: ('optional.mk',)}
# Version overrides use recipe names, dependency rewrites use APK names
# after ABI suffix expansion (e.g. libgomp -> libgomp1).
PROVIDERS = {GCC: ('gcc', 'libgomp', 'libgomp1'), GLIBC: ('libc',), ZLIB: ('zlib',), ZSTD: ('libzstd',)}


def selected(graph: Path) -> set[str]:
    """Use the exact Make graph, including native tool and development dependencies."""
    names = re.findall(r'^NATIVE_TOOLCHAIN_PACKAGES := (.*)$', graph.read_text(), re.M)
    return set(' '.join(names).split()) - set(SUPPORT)


def verify_bootstrap_repo(repo, m2_dir, source):
    """Check a caller-supplied M3 input repository before using its metadata."""
    manifest = json.loads((m2_dir / m2.M2_MANIFEST_NAME).read_text())
    if m2.manifest_repo_apks(manifest) != m2.M2_ROOT_APKS:
        raise ValueError('M3 builder support requires a root-only M2 generation')
    m2.select_stage_apks(source, (*m2.M2_ROOT_APKS, *SUPPORT), exact=True)
    frozen = m2.select_stage_apks(source, m2.M2_ROOT_APKS)
    if {path.name: hashing.sha256_file(path) for path in frozen} != manifest['apks']:
        raise RuntimeError('Bootstrap repository does not match the frozen M2 APKs')
    verify_signed_apk_repo(find_host_apk(repo), source, m2_dir / m2.M2_ROOT_NAME / 'etc/apk/keys')


def _rules(repo, source):
    paths = [repo / source / name for name in ('Makefile', *RULES.get(source, ()))]
    paths += [repo / name for name in ('include/package-pack.mk', 'scripts/elf-abi.py',
                                       'scripts/merge-usr.py', 'scripts/rstrip.sh')]
    prefixes = tuple(f'{kind}_{name}_' for name in (*OUTPUTS[source], *PROVIDERS[source])
                     for kind in ('ELF_REBUILD', 'ELF_DEP'))
    versions = (repo / 'configs/native-apk-releases.mk').read_text().splitlines()
    return digest([*(hashing.sha256_file(p) for p in paths), *(s for s in versions if s.startswith(prefixes))])


def _matches_receipt(entry, record, generation_id, source, rules):
    return (entry.get('track') == 'userspace' and entry.get('source') == source
            and record.get('generation_id') == generation_id and record.get('rules') == rules
            and bool(entry.get('sha256')) and record.get('sha256') == entry['sha256'])


def verified_install_sources(repo, work_dir, manifest, packages) -> dict[str, str]:
    """Match selected, signature-checked APKs to the toolchain packaging run."""
    if not manifest or manifest.get('schema_version') != m2.M2_SCHEMA:
        return {}
    entries = {entry['name']: entry for entry in packages}
    saved = work_dir / RECEIPTS
    records = json.loads(saved.read_text()) if saved.is_file() else {}
    sources = {}
    for source, outputs in OUTPUTS.items():
        names = entries.keys() & set(outputs)
        if not names:
            continue
        rules = _rules(repo, source)
        for name in sorted(names):
            if not _matches_receipt(entries[name], records.get(name, {}), manifest['generation_id'], source, rules):
                raise RuntimeError(f'Missing or stale toolchain packaging receipt for {name} in {saved}')
            sources[name] = source
    return sources


def _copy_trees(m2_dir, stage, manifest, sources):
    cache = m2_dir / 'stages' / m2.M2_FINAL_STAGE
    record = cache / 'install-trees.json'
    if not record.is_file():
        raise RuntimeError(f'Missing toolchain installation cache {record}. Restore the matching build directory.')
    receipt = json.loads(record.read_text())
    if receipt['generation_id'] != manifest['generation_id']:
        raise RuntimeError(f'Toolchain installation cache belongs to a different M2 generation: {cache}')
    trees = {}
    for source in sorted(sources):
        version = manifest['build_inputs']['packages'][source]['version']
        src = recipes.install_tree(cache, source, version)
        dst = recipes.install_tree(stage, source, version)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not src.is_dir() or src.is_symlink():
            raise RuntimeError(f'Missing toolchain installation: {src}')
        subprocess.run(['cp', '-a', '--reflink=auto', src, dst], check=True)
        if hashing.compute_tree_sha256(dst) != receipt['sha256'][source]:
            raise RuntimeError(f'Toolchain installation digest mismatch: {src}')
        trees[source] = dst
    (stage / 'install-verified').write_text(json.dumps(receipt))
    return trees


def _stage_i686(stage, trees):
    # Satisfy the libc32/libgcc_s circular ABI check using the target libraries
    # themselves. The M2 root contains only x86-64 providers.
    lib = stage / 'staging_root/usr/lib32'
    lib.mkdir(parents=True)
    for source in (trees[GCC], trees[GLIBC] / 'i686'):
        for path in (source / 'usr/lib32').glob('*.so.*'):
            shutil.copy2(path, lib / path.name, follow_symlinks=False)
    shutil.copy2(trees[GLIBC] / 'i686/lib/ld-linux.so.2', lib / 'ld-linux.so.2')
    (lib.parent / 'lib').mkdir()
    (lib.parent / 'lib/ld-linux.so.2').symlink_to('../lib32/ld-linux.so.2')


def _stage_gcc_runtimes(stage, split, requests):
    # A single frontend can be missing while its runtime is already cached.
    # Use the matching split files for ABI checks without publishing siblings.
    lib = stage / 'staging_root/usr/lib'
    lib.mkdir(parents=True, exist_ok=True)
    for name in (*recipes.GCC_EXTRA_SONAMES, *recipes.GCC_MULTILIB_PACKAGES):
        if name in requests or name == 'gcc-multilib':
            continue
        directory = 'lib32' if name.startswith('lib32-') else 'lib'
        files = sorted((split / name / 'usr' / directory).glob('lib*.so*'))
        if files:
            # Make checks declared dependencies via .provides before elf-abi.py
            # resolves the actual files. The i686 paths are staged separately.
            stamp = stage / 'staging_dir/pkginfo' / (name + '.provides')
            stamp.write_text(''.join(path.name + '\n' for path in files))
            if directory == 'lib':
                for path in files:
                    shutil.copy2(path, lib / path.name, follow_symlinks=False)


def _package(repo, m2_dir, config, work, temp, manifest, requests):
    stage = temp / 'stages' / m2.M2_FINAL_STAGE
    (stage / 'tmp').mkdir(parents=True)
    multilib = any(name in recipes.GCC_MULTILIB_PACKAGES or name in recipes.GLIBC_MULTILIB
                   for name in requests)
    sources = set(requests.values())
    trees = _copy_trees(m2_dir, stage, manifest, sources | ({GLIBC, GCC} if multilib else set()))
    if multilib:
        _stage_i686(stage, trees)
    env = clean_make_env()
    env.update(NATIVE_M2_DIR=str(m2_dir), NATIVE_HOST_ROOT=str(native_host_root(repo)))
    if GCC in sources:
        # Resolve libgcc -> libgcc1 and the exact libgomp plugin dependency
        # from the verified core APKs, even when building a single frontend.
        seed_m2_baseline(repo, m2_dir, stage)
        version = manifest['build_inputs']['packages'][GCC]['version']
        split = trees[GCC].parent / 'gcc-packages'
        cmd = [sys.executable, '-B', str(repo / GCC / 'split.py'), str(trees[GCC]),
               str(split), m2.M2_GCC_TARGET_TRIPLE,
               gcc16.install_version(version), '--full']
        run_m2_logged(cmd, repo, work / 'split.log', repo=repo, env=env)
        _stage_gcc_runtimes(stage, split, requests)
    for source in sorted(sources):
        names = tuple(name for name in OUTPUTS[source] if name in requests)
        spec = recipes.PackageBuildSpec(source, names, {'NATIVE_REPACK_ONLY': '1'},
                                        stage='m2-base' if source in (ZLIB, ZSTD) else 'm1')
        cmd = recipes.build_make_cmd(repo, temp, temp, m2.M2_FINAL_STAGE, spec, 1,
                                     elf_abi_bootstrap_root=m2_dir / m2.M2_ROOT_NAME, config=config)
        run_m2_logged(cmd, repo, work / (Path(source).name + '.log'), repo=repo, env=env)
    paths = m2.select_stage_apks(stage / 'packages', tuple(requests), exact=True)
    return [(name, path, requests[name]) for name, path in zip(requests, paths, strict=True)]


def ensure_packages(repo, m2_dir, repo_dir, config, work_dir, names, *, reuse_from=None):
    """Import only requested APKs, never rebuilding GCC or writing to frozen M2."""
    if not names:
        return False
    requests = {pkg: source for source, choices in OUTPUTS.items() for pkg in choices if pkg in names}
    if set(names) != set(requests) or set(names).intersection(m2.M2_ROOT_APKS):
        raise ValueError(f'Invalid userspace toolchain packages: {sorted(set(names) - requests.keys())}')
    manifest = json.loads((m2_dir / m2.M2_MANIFEST_NAME).read_text())
    if manifest.get('schema_version') != m2.M2_SCHEMA:
        raise RuntimeError('Separate toolchain packages require a root-only M2 generation')
    saved = work_dir / RECEIPTS
    work = saved.parent
    work.mkdir(parents=True, exist_ok=True)
    records = json.loads(saved.read_text()) if saved.is_file() else {}
    keys = native_host_root(repo) / 'keys'
    public_key = keys / 'public-key.pem'
    existing = reuse_from or repo_dir
    ledger = read_producers_ledger(existing)
    rules = {source: _rules(repo, source) for source in set(requests.values())}
    reusable = []
    missing = {}
    for name, source in requests.items():
        entry = ledger.get(name, {})
        path = existing / entry.get('filename', '')
        record = records.get(name, {})
        if (_matches_receipt(entry, record, manifest['generation_id'], source, rules[source])
                and path.is_file() and hashing.sha256_file(path) == entry['sha256']):
            reusable.append((name, path, source))
        else:
            missing[name] = source
    if existing == repo_dir and reusable:
        verify_apk_files_signed(find_host_apk(repo), public_key, [path for _, path, _ in reusable])
        reusable = []
    if not missing and not reusable:
        return False
    with tempfile.TemporaryDirectory(dir=work, prefix='package.') as scratch:
        entries = reusable
        if missing:
            print(f'Packaging signed userspace APKs from installed files: {" ".join(sorted(missing))}', flush=True)
            entries += _package(repo, m2_dir, config, work, Path(scratch), manifest, missing)
        changed = import_track_apks(repo, repo_dir, repo_dir / '.repo-index.flock', 'userspace',
                                    entries, keys / 'private-key.pem', public_key)
        for name, path, source in entries:
            records[name] = {'generation_id': manifest['generation_id'], 'rules': rules[source],
                             'sha256': hashing.sha256_file(path)}
        write_text_atomic(saved, json.dumps(records, sort_keys=True, indent=2) + '\n')
        return changed
