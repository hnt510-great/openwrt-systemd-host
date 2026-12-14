#!/usr/bin/env python3
"""Freeze and publish signed native OpenWrt release batches."""
import argparse
from contextlib import contextmanager
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if '--explain-m2' in sys.argv:
    sys.dont_write_bytecode = True

TREE = Path(__file__).resolve().parent.parent
if str(TREE / 'scripts') not in sys.path:
    sys.path.insert(0, str(TREE / 'scripts'))

from native_build.release.retention import published_replacements, reviewed_apks
from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger

KERNEL_SUPPORT = {
    'apk-openssl', 'ubox', 'systemd-openwrt', 'lan-apk-feeds',
    'openwrt-kernel-upgrade', 'grub2', 'grub2-efi', 'grub2-editenv',
}


def load(filename):
    spec = importlib.util.spec_from_file_location(filename[:-3], TREE / 'scripts' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


IMAGE = load('native-image.py')
TRACK = load('native-kernel-track.py')
LAN = load('publish-lan-apk-feeds.py')
KERNEL = load('publish-kernel-upgrade-feed.py')
GUARD = load('apk-upgrade-preflight.py')
LOCK = load('checkout-lock.py')


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def layout(tree, make_args=()):
    overrides = {key: value for item in make_args if '=' in item
                 for key, value in [item.split('=', 1)]}

    def path(key, default):
        return (tree / overrides.get(key, os.environ.get(key, default))).resolve()

    host = path('NATIVE_HOST_ROOT', 'build_dir/native-host')
    work = path('NATIVE_WORK_DIR', 'build_dir/native')
    config = path('NATIVE_CONFIG', '.config')
    kernel = path('NATIVE_KERNEL_DIR', TRACK.default_kernel_dir(work, config))
    images = path('NATIVE_IMAGES_DIR', 'bin/systemd/targets/x86/64-glibc')
    return argparse.Namespace(
        repo=path('NATIVE_REPO_DIR', 'bin/systemd/packages/x86_64'),
        apk=path('NATIVE_HOST_DIR', host / 'staging_dir/host') / 'bin/apk',
        keys=host / 'keys',
        work=work,
        m2=path('NATIVE_M2_DIR', 'build_dir/native-m2'),
        kernel=path('NATIVE_KERNEL_MANIFEST', kernel / 'kernel-manifest.json'),
        config=config,
        root_manifest=path('NATIVE_ROOT_MANIFEST', 'build_dir/native-root.manifest.json'),
        images=images,
        image_manifest=path('NATIVE_IMAGE_MANIFEST',
                            images / 'openwrt-x86-64-generic-squashfs-combined-efi.manifest.json'),
    )


def copy_checked(source, target, digest):
    shutil.copyfile(source, target)
    if LAN.sha256(target) != digest:
        raise ValueError(f'Artifact changed during capture: {source}')


def workspace_kernel(paths):
    if paths.kernel.with_name(paths.kernel.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    return read_json(paths.kernel) if paths.kernel.is_file() else {}


def stage_packages(paths, verified, repo, active, reviewed):
    """Preserve development outputs and rebuild only the isolated candidate index."""
    selected = published_replacements(active, reviewed, verified['packages'])
    for entry in verified['packages']:
        name = entry['filename']
        source, digest = selected.get(name, (entry['path'], entry['sha256']))
        copy_checked(source, repo / name, digest)
    if not selected:
        copy_checked(paths.repo / 'packages.adb', repo / 'packages.adb', verified['index_sha256'])
        shutil.copyfile(paths.repo / IMAGE.PRODUCERS_LEDGER_NAME, repo / IMAGE.PRODUCERS_LEDGER_NAME)
        return verified['index_sha256']

    producers = read_producers_ledger(paths.repo)
    for entry in verified['packages']:
        if entry['filename'] in selected:
            producers[entry['name']]['sha256'] = selected[entry['filename']][1]
    write_producers_ledger(repo, producers)
    LAN.index_repository(paths.apk, paths.keys, paths.keys, repo,
                         changed=[repo / name for name in selected])
    print(f'Retained {len(selected)} reviewed signed APKs from the active feed', file=sys.stderr, flush=True)
    return LAN.sha256(repo / 'packages.adb')


def freeze(paths, output, *, include_media=False, inventory=None, active=None, reviewed=None, build_media=None):
    """Read the signed APK index, Track 1 and media under the workspace locks."""
    if output.exists() or output.is_symlink():
        raise ValueError(f'Artifact directory already exists: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.native-freeze-', dir=output.parent) as tmp:
        bundle = Path(tmp) / 'bundle'
        repo = bundle / 'packages'
        repo.mkdir(parents=True)
        with (paths.repo / '.repo-index.flock').open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            kernel_sha = LAN.sha256(paths.kernel)
            kernel = workspace_kernel(paths)
            if kernel.get('schema_version') in (2, 3):
                TRACK.verify_assets(TREE, paths.kernel, paths.keys / 'public-key.pem', paths.apk)
            verified = IMAGE.load_and_verify_unified_repo(
                host_apk=paths.apk, pub_keys_dir=paths.keys, repo_dir=paths.repo, kernel_manifest=kernel)
            if inventory is not None:
                check_make_inventory(inventory, verified['packages'])
                shutil.copytree(inventory, bundle / 'make-inventory')
            index_sha = stage_packages(paths, verified, repo, active, reviewed or {})
            copy_checked(paths.kernel, bundle / 'kernel-manifest.json', kernel_sha)
            pubkey = LAN.sha256(paths.keys / 'public-key.pem')
            if kernel['public_key_sha256'] != pubkey:
                raise ValueError('Kernel and userspace signing keys disagree')
            if build_media:
                build_media(repo)
                (repo / '.repo-index.flock').unlink(missing_ok=True)
            if include_media or build_media:
                media = read_json(paths.image_manifest)
                if (media['repo_index_sha256'], media['kernel_manifest_sha256'], media['public_key_sha256']) != (
                        index_sha, kernel_sha, pubkey):
                    raise ValueError('Media and native APKs are from different builds')
            if include_media:
                config = Path(media['config_path'])
                copy_checked(config, bundle / 'effective.config', media['config_sha256'])
                iso = media.get('installer_iso') or {}
                if not iso:
                    raise ValueError('The native build did not produce an installer ISO')
                for source, digest in (
                    (Path(media['image_path']), media['image_sha256']),
                    (Path(iso['path']), iso['sha256']),
                ):
                    copy_checked(source, bundle / source.name, digest)
                write_json(bundle / 'image-manifest.json', media)
        files = GUARD.snapshot_hashes(bundle)
        manifest = {
            'schema': 1, 'layout': 'native', 'sequence': kernel['sequence'],
            'release': kernel['kernel_release'], 'public_key_sha256': pubkey,
            'index_sha256': index_sha, 'files': files,
        }
        write_json(bundle / 'manifest.json', manifest)
        bundle.rename(output)
    return manifest


def check_make_inventory(directory, packages):
    expected = {entry['path']: (entry['name'], entry['version'], entry['arch'], entry['source'])
                for entry in packages}
    reported = set()
    for fragment in sorted(directory.rglob('*')):
        if not fragment.is_file():
            continue
        filename, name, version, arch = fragment.read_text().rstrip('\n').split('\t')
        path = Path(filename).resolve()
        relative = fragment.relative_to(directory)
        source = str(relative.parent)
        actual = expected.get(path)
        if not actual or actual[:3] != (name, version, arch):
            raise ValueError(f'Make inventory disagrees with the signed APK: {path}')
        actual_source = actual[3].replace(':', '/')
        if source != actual_source or path in reported:
            raise ValueError(f'Make inventory producer conflict for {name}: {source}, {actual_source}')
        reported.add(path)
    if not reported:
        raise ValueError('Native Make reported no APKs for this release')


def verify_bundle(paths, bundle):
    manifest = read_json(bundle / 'manifest.json')
    files = GUARD.snapshot_hashes(bundle)
    files.pop('manifest.json')
    if manifest.get('layout') != 'native' or files != manifest['files']:
        raise ValueError('Frozen native release is incomplete or changed')
    if manifest['public_key_sha256'] != LAN.sha256(paths.keys / 'public-key.pem'):
        raise ValueError('Frozen release signing key differs from native-host')
    kernel = read_json(bundle / 'kernel-manifest.json')
    if (manifest['sequence'], manifest['release']) != (kernel['sequence'], kernel['kernel_release']):
        raise ValueError('Frozen release and kernel generation disagree')
    repo = bundle / 'packages'
    verified = IMAGE.load_and_verify_unified_repo(
        host_apk=paths.apk, pub_keys_dir=paths.keys, repo_dir=repo, kernel_manifest=kernel)
    if verified['index_sha256'] != manifest['index_sha256']:
        raise ValueError('Frozen native index disagrees with the artifact manifest')
    return manifest, kernel, verified['packages']


def atomic_link(path, target):
    with tempfile.TemporaryDirectory(prefix='.link-', dir=path.parent) as tmp:
        link = Path(tmp) / path.name
        link.symlink_to(target)
        link.replace(path)


def release_aliases(public, *, initialize=False):
    for name in ('current', 'kernel-upgrades'):
        path = public / name
        target = f'active/{name}'
        if path.is_symlink():
            if os.readlink(path) != target:
                raise ValueError(f'Legacy publication path at {path}; use an empty native destination')
        elif path.exists():
            raise ValueError(f'Publication alias is not a managed symlink: {path}')
        elif initialize:
            atomic_link(path, target)


def stage_view(result, path):
    source = Path(result['snapshot'])
    if result['status'] == 'prepared':
        source.rename(path)
    else:
        shutil.copytree(source, path, copy_function=os.link)
    return {**result, 'snapshot': str(path)}


def published_hashes(public):
    """Remember every published identity, including after an active rollback."""
    hashes = {}
    for release in sorted((public / 'releases').glob('*')):
        for view, values in (
            ('current', read_json(release / 'current/manifest.json')['apk_files']),
            ('kernel-upgrades', {name: item['sha256'] for name, item in
                                 read_json(release / 'kernel-upgrades/manifest.json')['packages'].items()}),
        ):
            for filename, digest in values.items():
                key = Path(filename).name
                old = hashes.setdefault(key, (digest, release / view / filename))
                if old[0] != digest:
                    raise ValueError(f'Conflicting published APK identity: {key}')
    return hashes


def verify_release_identities(public, paths, views):
    prior = published_hashes(public)
    conflicts = []
    for view in views:
        conflict_paths = {}
        source = Path(view['snapshot'])
        for apk in source.rglob('*.apk'):
            if apk.name in prior and LAN.sha256(apk) != prior[apk.name][0]:
                conflict_paths[str(apk.relative_to(source))] = prior[apk.name][1]
        for relative, previous in conflict_paths.items():
            entry, _ = LAN.ALLOCATE.classify(previous, source / relative, relative, paths.apk,
                                             keys_dir=paths.keys)
            conflicts.append(entry)
    if conflicts:
        raise LAN.SameVersionRebuildError('A previously published APK changed: ' +
                                         ', '.join(entry['name'] for entry in conflicts), conflicts)


def prepare_generation(data, native, kernel, packages, path):
    public = data['destination'] / 'public'
    current = public / 'active/kernel-manifest.json'
    if current.exists():
        old = read_json(current)
        if kernel['sequence'] < old['sequence']:
            raise ValueError('Kernel generation is older than the active release')
        if kernel['sequence'] == old['sequence'] and any(
            kernel[k] != old[k] for k in ('kernel_release', 'kernel_inputs_sha256', 'bzimage_sha256', 'packages')
        ):
            raise ValueError('Selected Track 1 artifacts changed within the published generation')
    path.mkdir()
    info = {p['name']: p for p in IMAGE.adbdump_json(native.apk, packages / 'packages.adb')['packages']}
    for entry in info.values():
        if LAN.kernel_channel_package(entry) or entry['name'] in KERNEL_SUPPORT:
            filename = LAN.package_filename(entry)
            LAN.link_file(packages / filename, path / filename)
    if kernel.get('schema_version') == 3:
        if not kernel.get('kernel_inputs_sha256') or not kernel.get('asset_dir'):
            raise ValueError('A development amd64 group cannot be published')
        IMAGE.validate_amd64_packages(kernel, info, info)
        return info['linux-image-amd64']['version']
    if 'kernel' not in info:
        raise ValueError('Frozen repository lacks the kernel ABI tracker')
    return info['kernel']['version']


def allocate_releases(tree, data, paths, entries, approvals, *, dry_run):
    allocator = LAN.ALLOCATE
    path = tree / 'configs/native-apk-releases.mk'
    text = path.read_text()
    ledger = allocator.ledger_entries(text)
    metadata = allocator.recipe_versions(tree, paths.work / 'tmp/.packageinfo')
    producers = read_json(paths.repo / IMAGE.PRODUCERS_LEDGER_NAME)['packages']
    files = set(published_hashes(data['destination'] / 'public'))
    files.update(p.name for p in paths.repo.glob('*.apk'))
    allocations = {}
    for entry in entries:
        name = entry.get('name')
        if not allocator.eligible(entry, approvals=approvals, require_trust=True):
            raise ValueError(f'{name or entry.get("path")}: release allocation requires trusted diagnostic evidence'
                             ' and any applicable digest-bound approval')
        producer = producers.get(name)
        if (not producer or (producer['version'], producer['sha256']) !=
                (entry['version'], entry['new_sha256'])):
            raise ValueError(f'{name}: diagnosed APK does not match the current native producer')
        if producer['track'] != 'userspace':
            raise ValueError(f'{name}: release allocation must use its {producer["track"]} producer')
        candidates = {base: (raw, source, abi) for base, (raw, source, abi) in metadata.items()
                      if name in (base, allocator.abi_package_name(base, abi))
                      and producer['source'].split(':', 1)[0] == source.removesuffix('/Makefile')}
        if len(candidates) != 1:
            raise ValueError(f'{name}: no unique recipe version for native release allocation')
        base, raw, _ = allocator.resolve_recipe(entry, candidates, ledger)
        key = f'ELF_REBUILD_{base}_{raw}'
        before = entry['version']
        upstream, serial = allocator.split_version(before)
        if allocator.split_version(raw)[0] != upstream:
            raise ValueError(f'{name}: candidate APK was not built from the current recipe version')
        reserved = ledger.get(key, raw)
        if subprocess.check_output([str(paths.apk), 'version', '-t', reserved, before], text=True).strip() == '>':
            after = reserved
        else:
            taken = allocator.taken_releases(name, upstream, files, ledger)
            after = f'{upstream}-r{max(taken | {serial}) + 1}'
        allocations[key] = {'name': name, 'before': before, 'after': after}
    if not allocations:
        raise ValueError('No native release conflicts were allocated')
    if not dry_run:
        for key, choice in sorted(allocations.items()):
            text = re.sub(r'^' + re.escape(key) + r':=.*\n?', '', text, flags=re.MULTILINE)
            text += key + ':=' + choice['after'] + '\n'
        allocator.atomic_write_text(path, text)
    return list(allocations.values())


def managed_elf_apks(paths, public, userspace, kernel):
    """Collect exact APK identities from the candidate and published native releases."""
    indexes = {p for view in (userspace, kernel)
               for p in Path(view['snapshot']).rglob('packages.adb')}
    for release in (public / 'releases').glob('native-*'):
        indexes.update((release / 'current').rglob('packages.adb'))
        indexes.update((release / 'kernel-upgrades').rglob('packages.adb'))
    LAN.verify(paths.apk, paths.keys, sorted(indexes))
    return {(info['name'], info['version'], GUARD.apk_identity(info['hashes']))
            for index in sorted(indexes)
            for info in LAN.dump_index(paths.apk, index)['packages']}


def coordinate(tree, data, paths, bundle, *, dry_run, progress):
    destination = data['destination']
    policy = GUARD.policy(destination) or data.get('upgrade_preflight')
    if not policy or not policy.get('ssh_target'):
        raise ValueError('Native publication requires an SSH upgrade preflight target')
    public = destination / 'public'
    public.mkdir(parents=True, exist_ok=True)
    with (destination / '.upgrade-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        release_aliases(public)
        active = public / 'active'
        if (active.exists() and not active.is_symlink()) or (active.is_symlink() and not active.is_dir()):
            raise ValueError('Active native release is not a valid managed symlink')
        previous = os.readlink(active) if active.is_symlink() else None
        progress(5, 'Verify frozen native artifacts')
        manifest, kernel, _ = verify_bundle(paths, bundle)
        staging = public / 'staging'
        staging.mkdir(exist_ok=True)
        prepared = []
        with tempfile.TemporaryDirectory(prefix='native-', dir=staging) as temporary:
            candidate = Path(temporary)
            candidate.chmod(0o755)
            try:
                source = candidate / 'kernel-source'
                abi = prepare_generation(data, paths, kernel, bundle / 'packages', source)
                progress(20, 'Prepare native userspace index')
                userspace = LAN.publish(argparse.Namespace(
                    source_root=tree, host_apk=paths.apk, signing_dir=paths.keys,
                    native_repo=bundle / 'packages', kernel=abi, destination=destination,
                    base_url=data['base_url'], incremental=True, dry_run=True,
                    kernel_upgrade_view=True, stage_only=True, amd64=kernel.get('schema_version') == 3))
                prepared.append(userspace)
                userspace = stage_view(userspace, candidate / 'current')
                progress(50, 'Prepare native kernel index')
                kernel_view = KERNEL.publish(source, destination, paths.apk, paths.keys / 'private-key.pem',
                                             paths.keys, stage_only=True)
                prepared.append(kernel_view)
                kernel_view = stage_view(kernel_view, candidate / 'kernel-upgrades')
                shutil.rmtree(source)
                verify_release_identities(public, paths, (userspace, kernel_view))
                progress(56, 'Check package installability')
                LAN.validate_snapshot_installability(paths.apk, paths.keys, userspace['snapshot'],
                                                     kernel_view['snapshot'])
                progress(63, 'Capture router baseline for managed APKs')
                managed = managed_elf_apks(paths, public, userspace, kernel_view)
                baseline = GUARD.capture(policy['ssh_target'], managed)
                if baseline.get('model') != 'packages':
                    raise ValueError('Use a native package-managed kernel baseline')
                progress(68, 'Run router upgrade preflight')
                receipt = GUARD.preflight(
                    destination, data['base_url'], userspace, kernel_view, baseline=baseline,
                    recheck=False, native_policy=policy, managed_apks=managed,
                    reused_generation={'sequence': kernel['sequence'], 'release': kernel['kernel_release']})
                for view, kind in ((userspace, 'userspace'), (kernel_view, 'kernel')):
                    GUARD.authorize(destination, view, receipt, kind)
                    GUARD.check_alias(view)
                progress(90, 'Recheck router before promotion')
                if not GUARD.same_baseline(receipt['baseline'], GUARD.capture(policy['ssh_target'], managed)):
                    raise ValueError('Router baseline changed during attempted publication')
                current = os.readlink(active) if active.is_symlink() else None
                if previous != current:
                    raise ValueError('Active native release changed during preparation')
                changed = any(view['status'] == 'prepared' for view in (userspace, kernel_view))
                if not dry_run and changed:
                    release_dir = public / 'releases'
                    release_dir.mkdir(exist_ok=True)
                    final = release_dir / candidate.name
                    write_json(candidate / 'kernel-manifest.json', kernel)
                    write_json(candidate / 'manifest.json', manifest)
                    receipts = destination / 'upgrade-receipts'
                    receipts.mkdir(mode=0o700, exist_ok=True)
                    receipt['previous_release'] = previous
                    with open(receipts / (candidate.name + '.json'), 'x',
                              opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
                        json.dump(receipt, stream, indent=2)
                        stream.flush()
                        os.fsync(stream.fileno())
                    candidate.rename(final)
                    try:
                        release_aliases(public, initialize=True)
                        atomic_link(active, final.relative_to(public))
                    except BaseException:
                        if active.resolve() != final:
                            shutil.rmtree(final)
                        raise
                progress(100, 'Dry run complete' if dry_run else 'Publication complete')
                status = 'dry-run' if dry_run else ('published' if changed else 'unchanged')
                return {'status': status, 'sequence': manifest['sequence'],
                        'release': manifest['release'], 'router': policy['ssh_target'],
                        'active': previous if dry_run else os.readlink(active),
                        'simulation': receipt['simulation'].get('plan', {}).get('status')}
            finally:
                for view in prepared:
                    if view['status'] == 'prepared' and Path(view['snapshot']).exists():
                        shutil.rmtree(view['snapshot'])


def rollback(data, paths, release):
    """Restore a previously authorized batch as a single server-side pointer."""
    if not re.fullmatch(r'native-[a-zA-Z0-9_-]+', release):
        raise ValueError('Invalid native release name')
    destination = data['destination']
    public = destination / 'public'
    with (destination / '.upgrade-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        target = public / 'releases' / release
        receipt = read_json(destination / 'upgrade-receipts' / (release + '.json'))
        if receipt.get('status') != 'passed' or not receipt.get('baseline'):
            raise ValueError('Rollback target lacks an approved publication receipt')
        for directory, kind in (('current', 'userspace'), ('kernel-upgrades', 'kernel')):
            view = target / directory
            if GUARD.snapshot_hashes(view) != receipt['stages'][kind]['files']:
                raise ValueError(f'Published rollback snapshot changed: {view}')
            LAN.verify(paths.apk, paths.keys, sorted(view.rglob('packages.adb')))
        release_aliases(public, initialize=True)
        atomic_link(public / 'active', target.relative_to(public))
        return {'status': 'rolled-back', 'active': 'releases/' + release}


def plan_kernel(tree, data, paths, temporary, *, config_path=None):
    public = data['destination'] / 'public'
    published = public / 'active/kernel-manifest.json'
    existing = workspace_kernel(paths)
    active = read_json(published) if published.is_file() else {}
    config = (config_path or paths.config).read_text()
    match = re.search(r'^CONFIG_OPENWRT_KERNEL_SEQUENCE=(\d+)$', config, re.MULTILINE)
    if not match:
        raise ValueError('Native rolling builds require CONFIG_OPENWRT_KERNEL_SEQUENCE')
    intended = max(int(match[1]), (active or existing).get('sequence', 0))
    result = temporary / 'native-release.config'

    def set_sequence(sequence):
        result.write_text(config[:match.start(1)] + str(sequence) + config[match.end(1):])

    set_sequence(intended)
    wanted = TRACK.select_packages(tree, result, paths.work / 'tmp/.packageinfo')
    tools = read_json(paths.work / "kernel-tools/kbuild-inputs.json")
    if 'host' in tools:
        tools['host'] = TRACK.kernel_host_inputs(paths.keys.parent)
    fingerprint = TRACK.compute_kernel_build_inputs_sha256(tree, result, wanted, tools)
    history = {record['sequence']: record for path in (public / 'releases').glob('*/kernel-manifest.json')
               for record in [read_json(path)]}
    if active:
        history[active['sequence']] = active
    matching = history.get(intended)
    if not matching or matching.get('kernel_inputs_sha256') != fingerprint:
        planned = max(intended, existing.get('sequence', 0), max(history, default=0) + 1)
        if TRACK.amd64_enabled(result):
            # A signed local candidate can already be in a validation bundle.
            # Only reuse its identity for the same Linux inputs.
            if existing.get('schema_version') == 3 and existing.get('kernel_inputs_sha256') != fingerprint:
                planned = max(planned, existing['sequence'] + 1)
            # Development builds have signed identities too. They must not
            # collide with the first coordinated release of a kernel group.
            for path in (paths.work / 'm12').glob('*-amd64/kernel-manifest.json'):
                planned = max(planned, int(read_json(path)['sequence']) + 1)
        if planned > 999999:
            raise ValueError('No kernel generation remains available')
        set_sequence(planned)
    return result


@contextmanager
def checkout(tree):
    with LOCK.acquire_checkout_lock(tree) as (fd, identity, _):
        yield fd, {**os.environ, LOCK.ENV_FD: str(fd), LOCK.ENV_ID: identity}


def rebuild_targets(args):
    ledger_path = args.packages_dir / IMAGE.PRODUCERS_LEDGER_NAME
    ledger = read_json(ledger_path)['packages'] if ledger_path.is_file() else {}
    metadata, _ = IMAGE.parse_packageinfo(args.packageinfo)
    targets = {}
    selected = []
    for name in args.packages.split():
        entry = ledger.get(name)
        if entry and entry['track'] != 'userspace':
            raise ValueError(f'{name} is produced by {entry["track"]}, outside userspace rebuilds')
        source = entry['source'].split(':', 1)[0] if entry else None
        candidates = {record['source_makefile'].removesuffix('/Makefile') for record in metadata.get(name, [])}
        if source is None:
            if len(candidates) != 1:
                raise ValueError(f'No unique native recipe for {name}; resolve it in the signed repository first')
            source = candidates.pop()
        if not re.fullmatch(r'package/[a-zA-Z0-9_./+-]+', source):
            raise ValueError(f'Invalid native producer for {name}: {source}')
        targets[source] = None
        base_names = [base for base, records in metadata.items() if name.startswith(base) and any(
            record['source_makefile'] == source + '/Makefile' for record in records)]
        if not base_names:
            raise ValueError(f'Cannot resolve Kconfig name for native APK {name}')
        selected.append(max(base_names, key=len))
    if not targets:
        raise ValueError('Set NATIVE_REBUILD_PACKAGES to the APK names to rebuild')
    subprocess.run([args.make, '-r', f'NATIVE_CONFIG={args.config}',
                    f'NATIVE_EXTRA_PACKAGES={" ".join(selected)}', *(p + '/compile' for p in targets)],
                   check=True, cwd=args.repo, pass_fds=tuple(
                       int(os.environ[name]) for name in (LOCK.ENV_FD,) if name in os.environ))


def explain_m2(tree, paths):
    from native_build.compat import load_script
    from native_build.m2 import toolchain
    from native_build.hashing import sha256_file

    scan = paths.work / 'tmp'
    conf = tree / 'scripts/config/conf'
    required = [paths.config, conf, tree / 'Config.in',
                *(scan / name for name in ('.packageinfo', '.config-package.in',
                                            '.config-target.in', '.config-feeds.in'))]
    missing = [str(path) for path in required if not path.is_file()]
    result = dict(decision='unknown', missing_inputs=missing, verification=[], changes=[],
                  unchecked=['host', 'signatures', 'M2 root', 'native root'])
    if missing:
        return result
    try:
        with tempfile.TemporaryDirectory(prefix='native-m2-plan-') as tmp:
            effective = Path(tmp) / 'effective.config'
            subprocess.run([conf, '-s', '--fatalrecursive', '--defconfig=' + str(paths.config),
                            tree / 'Config.in'], cwd=tree, check=True, stdout=subprocess.DEVNULL,
                           env={**os.environ, 'KCONFIG_CONFIG': str(effective),
                                'OPENWRT_KCONFIG_TMP_DIR': str(scan)})
            kernel = read_json(paths.kernel) if paths.kernel.is_file() else {}
            effective.write_text(load_script('native-kernel-profile').project(effective.read_text(), kernel))
            result['config_sha256'] = sha256_file(effective)
            current = toolchain.effective_build_inputs(tree, effective)
            def verify():
                if not paths.apk.is_file():
                    raise FileNotFoundError(str(paths.apk))
                result['unchecked'] = ['host identity', 'native root']
                return toolchain.verify_m2_root(paths.m2, repo=tree, host_apk=paths.apk)

            result.update(toolchain.decide(paths.m2 / toolchain.M2_MANIFEST_NAME, current, verify))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        missing.append(str(exc))
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'rebuild-targets':
        parser = argparse.ArgumentParser(description='Rebuild native APK producers')
        for key in ('repo', 'packageinfo', 'packages-dir', 'config'):
            parser.add_argument('--' + key, type=Path, required=True)
        parser.add_argument('--make', required=True)
        parser.add_argument('--packages', required=True)
        rebuild_targets(parser.parse_args(argv[1:]))
        return
    mode = argv.pop(0) if argv and argv[0] in ('build', 'build-only') else 'publish'
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--config', type=Path, default=TREE / 'configs/lan-apk-feeds.json')
    parser.add_argument('--source-root', type=Path, default=TREE)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--base-url')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--incremental', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--no-progress', action='store_true')
    parser.add_argument('--artifacts', type=Path)
    parser.add_argument('--explain-m2', action='store_true')
    parser.add_argument('--explain-kernel', action='store_true')
    parser.add_argument('--allocate-rebuilds', action='store_true')
    parser.add_argument('--approval', type=Path, help='Digest-bound approval for an allocation under review')
    parser.add_argument('--rollback', metavar='RELEASE', help='Restore an authorized native batch')
    if mode == 'publish':
        args, make_args = parser.parse_args(argv), []
    else:
        parser.add_argument('--rolling', action='store_true')
        parser.add_argument('--vm-artifacts', type=Path)
        args, make_args = parser.parse_known_args(argv)
    tree = args.source_root.resolve()
    if args.allocate_rebuilds and (args.artifacts or mode == 'build-only'):
        parser.error('Release allocation requires a publication from rebuildable local inputs')
    if args.explain_m2:
        if mode != 'build-only' or args.explain_kernel or args.rollback:
            parser.error('--explain-m2 requires build-only and runs independently')
        print(json.dumps(explain_m2(tree, layout(tree, make_args)), indent=2))
        return
    data = read_json(args.config)
    data['destination'] = (args.destination or Path(data['destination'])).resolve()
    data['base_url'] = args.base_url or data['base_url']
    paths = layout(tree, make_args)
    if args.rollback:
        if mode != 'publish' or args.dry_run or args.artifacts or args.allocate_rebuilds:
            parser.error('Rollback is a standalone publication operation')
        print(json.dumps(rollback(data, paths, args.rollback), indent=2))
        return
    if args.explain_kernel:
        published = data['destination'] / 'public/active/kernel-manifest.json'
        fields = ('sequence', 'kernel_release', 'kernel_inputs_sha256', 'bzimage_sha256')
        result = {}
        for label, path in (('local', paths.kernel), ('published', published)):
            manifest = read_json(path) if path.is_file() else None
            result[label] = {key: manifest.get(key) for key in fields} if manifest else None
        tool_dir = paths.work / 'kernel-tools'
        tmpinfo = paths.work / 'tmp'
        evidence = tool_dir / 'kbuild-inputs.json'
        sources = tool_dir / 'overlay/tool-sources.json'
        compiler_inputs = tool_dir / 'tmp/.compiler-inputs'
        compiler_generation = compiler_inputs.with_suffix('.generation')
        m2_manifest = paths.m2 / 'm2-manifest.json'
        required = [m2_manifest, compiler_inputs, compiler_generation, paths.config, tmpinfo / '.packageinfo', tmpinfo / '.config-package.in',
                    tmpinfo / '.config-target.in', tmpinfo / '.config-feeds.in', tree / 'scripts/config/conf',
                    evidence, sources, paths.root_manifest, paths.repo / IMAGE.PRODUCERS_LEDGER_NAME]
        missing = [str(path) for path in required if not path.is_file()]
        if not missing:
            overlay = read_json(sources)['overlay_packages']
            providers = read_json(paths.repo / IMAGE.PRODUCERS_LEDGER_NAME)['packages']
            root = read_json(paths.root_manifest)
            m2 = read_json(m2_manifest)
            tools = read_json(evidence)
            if (root['m2_generation_id'] != m2['generation_id'] or
                    compiler_generation.read_text() != m2['root_tree_sha256'] or
                    LAN.sha256(compiler_inputs) != tools['compiler_inputs_sha256']):
                missing.append('Current M2 compiler inputs for the selected native root')
            base = root['installed_apks']
            recorded = tools['packages']
            for name, entry in recorded.items():
                current = (providers if name in overlay else base).get(name, {})
                if current.get('sha256') != entry['sha256']:
                    missing.append(f'Current Kbuild tool evidence for {name}')
        if not missing:
            with tempfile.TemporaryDirectory(prefix='native-kernel-plan-') as temporary:
                effective = Path(temporary) / 'effective.config'
                subprocess.run([tree / 'scripts/config/conf', '-s', '--fatalrecursive',
                                '--defconfig=' + str(paths.config), tree / 'Config.in'], cwd=tree,
                               env={**os.environ, 'KCONFIG_CONFIG': str(effective),
                                    'OPENWRT_KCONFIG_TMP_DIR': str(tmpinfo)}, check=True)
                modern = TRACK.amd64_enabled(effective)
                if modern and 'libopenssl-dev' not in recorded:
                    missing.append('Native amd64 kernel tools (run make kernel-tools)')
                if (modern or 'CONFIG_KERNEL_DEBUG_INFO_BTF=y' in effective.read_text().splitlines()) != ('pahole' in recorded):
                    missing.append('Tool selection for the requested BTF configuration')
                if not missing:
                    config = plan_kernel(tree, data, paths, Path(temporary), config_path=effective)
                    result['planned_sequence'] = int(re.search(
                        r'^CONFIG_OPENWRT_KERNEL_SEQUENCE=(\d+)$', config.read_text(), re.MULTILINE)[1])
        result['missing_inputs'] = missing
        print(json.dumps(result, indent=2))
        return
    legacy = load('build-and-publish.py')
    scratch = paths.work.parent
    scratch.mkdir(parents=True, exist_ok=True)
    with checkout(tree) as (fd, env), tempfile.TemporaryDirectory(prefix='.native-release-', dir=scratch) as tmp, \
            legacy.Progress(enabled=not args.no_progress) as progress:
        temporary = Path(tmp)
        inventory = None
        reviewed = {}
        build_media = None
        if not args.artifacts and (mode != 'build-only' or args.vm_artifacts):
            reviewed = reviewed_apks(paths.work)

        def make(arguments):
            subprocess.run(['make', *arguments], cwd=tree, check=True, env=env,
                           pass_fds=(fd,), umask=0o022)

        if mode != 'publish':
            targets = [arg for arg in make_args if not arg.startswith('-') and '=' not in arg and not arg.isdecimal()]
            if (args.rolling or args.vm_artifacts) and targets:
                parser.error('Rolling and VM artifact builds require the default package selection')
            if not targets or targets == ['world']:
                make([*(arg for arg in make_args if arg != 'world'), 'kernel-tools'])
                config = plan_kernel(tree, data, paths, temporary, config_path=paths.work / 'tmp/.effective.config')
                make_args = [*make_args, f'NATIVE_CONFIG={config}']
            if args.rolling or args.vm_artifacts:
                inventory = temporary / 'make-inventory'
                make_args = [*make_args, f'ROLLING_APK_DIR={inventory}']
            if reviewed and not args.rolling and (not targets or targets == ['world']):
                # The same package graph as world. Assemble both media from the
                # reviewed repository instead of the development repository.
                make_args = [arg for arg in make_args if arg != 'world']

                def build_media(repo):
                    make([*make_args, f'NATIVE_REPO_DIR={repo}', 'images'])

            make([*make_args, *(['rolling-packages'] if args.rolling or build_media else [])])
            if mode == 'build-only' and not (args.vm_artifacts or args.rolling):
                return
        bundle = args.artifacts.resolve() if args.artifacts else temporary / 'artifacts'
        if mode != 'publish' and args.vm_artifacts:
            bundle = args.vm_artifacts.resolve()
        approvals = LAN.ALLOCATE.load_approvals(args.approval) if args.approval else None
        for attempt in range(4):
            if not args.artifacts:
                manifest = freeze(paths, bundle, include_media=mode != 'publish' and bool(args.vm_artifacts),
                                  inventory=inventory, active=data['destination'] / 'public/active',
                                  reviewed=reviewed, build_media=build_media)
            if mode == 'build-only':
                result = {'status': 'built', 'release': manifest['release'],
                          **({'artifacts': str(bundle)} if args.vm_artifacts else {})}
                break
            try:
                result = coordinate(tree, data, paths, bundle, dry_run=args.dry_run, progress=progress)
                break
            except LAN.SameVersionRebuildError as error:
                if not args.allocate_rebuilds or attempt == 3:
                    raise
                allocation = allocate_releases(tree, data, paths, error.entries, approvals, dry_run=args.dry_run)
                if args.dry_run:
                    result = {'status': 'allocation-preview', 'releases': allocation}
                    break
                shutil.rmtree(bundle)
                rebuild_options = [arg for arg in make_args if arg.startswith('-') or '=' in arg]
                make([*rebuild_options, 'rebuild-targets', 'NATIVE_REBUILD_PACKAGES=' +
                      ' '.join(entry['name'] for entry in allocation)])
                producers = read_json(paths.repo / IMAGE.PRODUCERS_LEDGER_NAME)['packages']
                for entry in allocation:
                    if producers[entry['name']]['version'] != entry['after']:
                        raise ValueError(f"Native rebuild did not produce {entry['name']}-{entry['after']}")
                make([*rebuild_options, 'kernel-tools'])
                config = plan_kernel(tree, data, paths, temporary, config_path=paths.work / 'tmp/.effective.config')
                make_args = [*rebuild_options, f'NATIVE_CONFIG={config}']
                make([*make_args, 'rolling-packages'])
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f'Native release failed: {error}')
