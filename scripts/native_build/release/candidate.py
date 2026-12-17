"""Freeze signed inputs without altering the development repository."""
from contextlib import contextmanager
import fcntl
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from native_build.apk import index_apk_files
from native_build.image import repository as IMAGE
from native_build.kernel.history import manifest_at, published_history
from native_build.kernel.verification import validate_amd64_packages, validate_release_record, verify_assets
from native_build.release.history import check_generation
from native_build.release.common import GUARD, LAN, TREE, check_tree, read_json, write_json
from native_build.release.retention import published_replacements, validate_pairs
from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger


def copy_checked(source, target, digest):
    shutil.copyfile(source, target)
    if LAN.sha256(target) != digest:
        raise ValueError(f'Artifact changed during capture: {source}')


def workspace_kernel(paths):
    if paths.kernel.with_name(paths.kernel.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    return read_json(paths.kernel) if paths.kernel.is_file() else {}


@contextmanager
def workspace(paths, *, check_assets=True):
    """Share the existing index lock. A reader must never create a missing lock."""
    with (paths.repo / '.repo-index.flock').open('rb') as lock:
        flags = fcntl.LOCK_SH if check_assets else fcntl.LOCK_SH | fcntl.LOCK_NB
        try:
            fcntl.flock(lock, flags)
        except BlockingIOError as error:
            raise RuntimeError('Workspace APK index is being updated') from error
        kernel = workspace_kernel(paths)
        kernel_sha = LAN.sha256(paths.kernel)
        index = paths.repo / 'packages.adb'
        ledger = paths.repo / IMAGE.PRODUCERS_LEDGER_NAME
        producer_sha = LAN.sha256(ledger)
        index_sha = LAN.sha256(index)
        validate_release_record(kernel)
        if check_assets and kernel.get('schema_version') in (2, 3):
            verify_assets(TREE, paths.kernel, paths.keys / 'public-key.pem', paths.apk)
        verified = IMAGE.load_and_verify_unified_repo(
            host_apk=paths.apk, pub_keys_dir=paths.keys, repo_dir=paths.repo, kernel_manifest=kernel)
        if kernel['public_key_sha256'] != LAN.sha256(paths.keys / 'public-key.pem'):
            raise ValueError('Kernel and userspace signing keys disagree')
        verify_producers(paths.repo, verified['packages'])
        yield kernel, kernel_sha, verified
        if (LAN.sha256(ledger) != producer_sha or LAN.sha256(index) != index_sha
                or verified['index_sha256'] != index_sha):
            raise RuntimeError('Signed index or producers changed while reading the workspace')
        if workspace_kernel(paths) != kernel or LAN.sha256(paths.kernel) != kernel_sha:
            raise RuntimeError('Kernel changed while reading the workspace')


def verify_producers(repo, entries):
    producers = read_producers_ledger(repo)
    for entry in entries:
        producer = producers.get(entry['name'], {})
        if not entry['source'] or producer.get('sha256') != entry['sha256']:
            raise RuntimeError(f"Missing producer or signed package digest for {entry['filename']}")


def check_index_contents(paths, repo):
    """Formal gate only. Recompute ADB identities from the actual signed files."""
    files = sorted(repo.glob('*.apk'))
    expected = LAN.dump_index(paths.apk, repo / 'packages.adb')['packages']
    if not files and not expected:
        return
    recomputed = index_apk_files(paths.apk, paths.keys, files)['packages']
    if sorted(expected, key=LAN.package_filename) != sorted(recomputed, key=LAN.package_filename):
        raise ValueError(f'Signed index does not match actual APK identities: {repo}')


def select_packages(packages, active, reviewed):
    """Preserve the original producer digest alongside the exact selected source."""
    replacements = published_replacements(active, reviewed, packages)
    result = []
    for entry in packages:
        filename = entry['filename']
        source, digest = replacements.get(filename, (entry['path'], entry['sha256']))
        result.append(dict(entry, local_sha256=entry['sha256'], path=source,
                           sha256=digest, reviewed=filename in replacements))
    return result


def stage_packages(paths, verified, repo, active, reviewed, *, selections=None):
    """Preserve development outputs and rebuild only the isolated candidate index."""
    selections = selections or select_packages(verified['packages'], active, reviewed)
    selected = {}
    for entry in selections:
        name = entry['filename']
        copy_checked(entry['path'], repo / name, entry['sha256'])
        if entry['reviewed']:
            selected[name] = entry['sha256']
    if not selected:
        copy_checked(paths.repo / 'packages.adb', repo / 'packages.adb', verified['index_sha256'])
        shutil.copyfile(paths.repo / IMAGE.PRODUCERS_LEDGER_NAME, repo / IMAGE.PRODUCERS_LEDGER_NAME)
        return verified['index_sha256']

    producers = read_producers_ledger(paths.repo)
    for entry in verified['packages']:
        if entry['filename'] in selected:
            producers[entry['name']]['sha256'] = selected[entry['filename']]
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
        with workspace(paths) as (kernel, kernel_sha, verified):
            if inventory is not None:
                check_make_inventory(inventory, verified['packages'])
                shutil.copytree(inventory, bundle / 'make-inventory')
            selections = select_packages(verified['packages'], active, reviewed or {})
            index_sha = stage_packages(paths, verified, repo, active, reviewed, selections=selections)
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
                if 'CONFIG_INSTALLER_ISO_IMAGES=y' in config.read_text().splitlines() and not iso:
                    raise ValueError('The native build did not produce an installer ISO')
                image = Path(media['image_path'])
                copy_checked(image, bundle / image.name, media['image_sha256'])
                if iso:
                    source = Path(iso['path'])
                    copy_checked(source, bundle / source.name, iso['sha256'])
                write_json(bundle / 'image-manifest.json', media)
        files = GUARD.snapshot_hashes(bundle)
        manifest = {
            'schema': 1, 'layout': 'native', 'sequence': kernel['sequence'],
            'release': kernel['kernel_release'], 'public_key_sha256': pubkey,
            'index_sha256': index_sha, 'files': files,
        }
        if include_media:
            manifest['git_commit'] = subprocess.check_output(
                ['git', '-C', TREE, 'rev-parse', 'HEAD'], text=True).strip()
        retained = {p['filename']: dict(local=p['local_sha256'], published=p['sha256'])
                    for p in selections if p['reviewed']}
        if retained:
            manifest['reviewed_apks'] = retained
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
    check_tree(bundle)
    manifest = read_json(bundle / 'manifest.json')
    files = GUARD.snapshot_hashes(bundle)
    files.pop('manifest.json')
    missing = manifest['files'].keys() - files.keys()
    if missing:
        raise FileNotFoundError('Missing frozen artifacts: ' + ', '.join(sorted(missing)))
    if manifest.get('schema') != 1 or manifest.get('layout') != 'native' or files != manifest['files']:
        raise ValueError('Frozen native release is incomplete or changed')
    if manifest['public_key_sha256'] != LAN.sha256(paths.keys / 'public-key.pem'):
        raise ValueError('Frozen release signing key differs from native-host')
    kernel = manifest_at(bundle / 'kernel-manifest.json')
    validate_release_record(kernel)
    if kernel['public_key_sha256'] != manifest['public_key_sha256']:
        raise ValueError('Frozen release and kernel signing keys disagree')
    if (manifest['sequence'], manifest['release']) != (kernel['sequence'], kernel['kernel_release']):
        raise ValueError('Frozen release and kernel generation disagree')
    repo = bundle / 'packages'
    verified = IMAGE.load_and_verify_unified_repo(
        host_apk=paths.apk, pub_keys_dir=paths.keys, repo_dir=repo, kernel_manifest=kernel)
    if verified['index_sha256'] != manifest['index_sha256']:
        raise ValueError('Frozen native index disagrees with the artifact manifest')
    verify_producers(repo, verified['packages'])
    by_name = {p['filename']: p for p in verified['packages']}
    for filename, pair in validate_pairs(manifest.get('reviewed_apks', {}), bundle).items():
        pkg = by_name.get(filename)
        if (not pkg or pkg['track'] not in ('userspace', 'm2') or pkg['name'] == 'linux-uapi-headers'
                or pair['published'] != pkg['sha256']):
            raise ValueError(f'Invalid frozen retention evidence: {filename}')
        pkg.update(local_sha256=pair['local'], reviewed=True)
    return manifest, kernel, verified['packages']


KERNEL_SUPPORT = {
    'apk-openssl', 'ubox', 'systemd-openwrt', 'lan-apk-feeds',
    'openwrt-kernel-upgrade', 'grub2', 'grub2-efi', 'grub2-editenv',
}


def kernel_source(info):
    return LAN.kernel_channel_package(info) or info['name'] in KERNEL_SUPPORT


def generation_abi(kernel, info):
    if kernel.get('schema_version') == 3:
        # The online feed also serves hosts retaining an older rescue kernel.
        # Keep checking every other package for dependencies on the legacy loader.
        validate_amd64_packages(kernel, info.keys() - {'kmodloader-compat'}, info)
        return info['linux-image-amd64']['version']
    if 'kernel' not in info:
        raise ValueError('Frozen repository lacks the kernel ABI tracker')
    return info['kernel']['version']


def prepare_generation(data, native, kernel, packages, path, *,
                       validate=validate_release_record, history=published_history):
    validate(kernel)
    check_generation(data['destination'] / 'public', kernel, history=history)
    path.mkdir()
    info = {p['name']: p for p in IMAGE.adbdump_json(native.apk, packages / 'packages.adb')['packages']}
    for entry in info.values():
        if kernel_source(entry):
            filename = LAN.package_filename(entry)
            LAN.link_file(packages / filename, path / filename)
    return generation_abi(kernel, info)
