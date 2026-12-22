#!/usr/bin/env python3
"""Publish a signed, immutable multi-generation kernel channel, never a router."""
import argparse
import fcntl
from functools import cmp_to_key
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from native_build.compat import load_script
from native_build.kernel.decision import image_order

# Like Fedora's installonly_limit: the newest kernels stay installable.
KEEP_GENERATIONS = 3
CURRENT_IMAGE = re.compile(r'linux-image-(.+)-([0-9]+)-(?:openwrt|amd64)')
TRACKERS = {'linux-image-openwrt', 'linux-image-amd64'}
COMPONENTS = ('linux-base-', 'linux-binary-', 'linux-modules-', 'linux-headers-')
LEGACY_IMAGE = re.compile(r'linux-image-(.+)-owrt-([0-9a-f]{32})-r([0-9]+)-g([0-9]+)')
GUARD = load_script('apk-upgrade-preflight')


class SameVersionRebuildError(ValueError):
    """Published support packages whose rebuilt bytes changed; entries feed the allocator."""

    def __init__(self, message, entries, snapshot=None):
        super().__init__(message)
        self.entries = entries
        self.snapshot = snapshot


def _raise_changed_support_error(apk, active, keys, destination, changed_support):
    filenames = [filename for filename, *_ in changed_support]
    header = ('Published kernel channel package changed: ' + ', '.join(filenames) +
              '; bump this support package PKG_RELEASE and rebuild. '
              'The published file will not be overwritten')
    lines = [header]
    entries = []
    snapshot = str(active.resolve()) if active.exists() else None
    try:
        allocate = load_script('allocate-rebuild-releases')
        diagnose = allocate.DIAGNOSE
        context = {'baseline_snapshot': snapshot, 'destination': str(destination)}
        raw_entries = []
        for idx, (filename, old_path, new_path) in enumerate(changed_support):
            label = f'kernel-upgrades/{filename}'
            try:
                entry, report = allocate.classify(
                    old_path, new_path, label, apk,
                    keys_dir=keys, context=context)
                if idx < 8:
                    lines.append(diagnose.format_report(report, label=label))
            except Exception as error:
                entry = {'path': label, 'name': None, 'version': None, 'verdict': 'unknown',
                         'so_changed': False, 'so_removed': [], 'so_added': []}
                lines.append(f'{label}: diagnosis failed: {error}')
            raw_entries.append(entry)
        try:
            entries = allocate.deduplicate_entries(raw_entries)
        except ValueError:
            entries = raw_entries
    except Exception:
        entries = [{'path': f'kernel-upgrades/{filename}', 'name': None, 'version': None,
                    'verdict': 'unknown', 'so_changed': False, 'so_removed': [], 'so_added': []}
                   for filename in filenames]
    raise SameVersionRebuildError('\n'.join(lines), entries, snapshot=snapshot)


def image_sequence(name, version):
    """The build number of a versioned kernel image, in either naming scheme."""
    current = CURRENT_IMAGE.fullmatch(name)
    if current:
        if version != current[1].replace('-rc', '_rc') + '-r' + current[2]:
            raise ValueError('Image version and release disagree: ' + name)
        return int(current[2])
    legacy = LEGACY_IMAGE.fullmatch(name)
    identity = re.fullmatch(r'(.+)~([0-9a-f]{32})-r([0-9]+)', version)
    if not legacy or not identity or (legacy[1], legacy[2], legacy[3]) != (
            identity[1].replace('_rc', '-rc'), identity[2], identity[3]):
        raise ValueError('Image generation and ABI disagree: ' + name)
    return int(legacy[4])


def validate_amd64_groups(packages, images):
    entries = [p['info'] for p in packages.values()]
    by_identity = {(p['name'], p['version']): p for p in entries}
    for image, version in images.items():
        if not image.endswith('-amd64'):
            continue
        release = image.removeprefix('linux-image-')
        for prefix in COMPONENTS:
            component = prefix + release
            if (component, version) not in by_identity:
                raise ValueError('Missing kernel component: ' + component)
            owner = image if prefix != 'linux-headers-' else 'linux-headers-amd64'
            if component + '=' + version not in by_identity.get((owner, version), {}).get('depends', []):
                raise ValueError('Missing exact component dependency: ' + component)
        if image + '=' + version not in by_identity.get(('linux-image-amd64', version), {}).get('depends', []):
            raise ValueError('Missing amd64 image tracker: ' + image)
        if 'linux-base-' + release + '=' + version not in by_identity['linux-headers-' + release, version]['depends']:
            raise ValueError('Unpinned headers: ' + release)
    for entry in entries:
        name = entry['name']
        if name.startswith(COMPONENTS) and name.endswith('-amd64') and name != 'linux-headers-amd64':
            if images.get('linux-image-' + name.split('-', 2)[2]) != entry['version']:
                raise ValueError('Orphaned kernel component: ' + name)


def retained_packages(packages, images, image_sequences, apk):
    """Keep the newest kernel builds and the packages bound to them."""
    keep_images = set(sorted(images, key=lambda name: image_order(name, image_sequences[name]),
                             reverse=True)[:KEEP_GENERATIONS])
    retired_images = set(images) - keep_images
    kept_releases = [image[len('linux-image-'):] for image in keep_images]
    retired = set(retired_images)
    retired |= {prefix + image[len('linux-image-'):] for prefix in COMPONENTS for image in retired_images}
    retired |= {entry['info']['name'] for entry in packages.values()
        if '-owrt-' in entry['info']['name'] and
        entry['info']['name'].startswith(('linux-image-', 'kmod-', 'kernel-dev-headers-')) and
        not any(entry['info']['name'].endswith(release) for release in kept_releases)}
    retired_abis = ({images[name] for name in retired_images if LEGACY_IMAGE.fullmatch(name)} -
                    {images[name] for name in keep_images if LEGACY_IMAGE.fullmatch(name)})
    candidates = {}
    for filename, entry in packages.items():
        info = entry['info']
        if info['name'] in retired:
            continue
        if info['name'] == 'kernel' and info['version'] in retired_abis:
            continue
        if any(dep.split('=', 1)[0] in retired or
               (dep.startswith('kernel=') and dep.split('=', 1)[1] in retired_abis)
               for dep in info.get('depends', [])):
            continue
        candidates[filename] = entry
    # Support packages also need a bound; use APK ordering, not lexical order.
    by_name = {}
    for filename, entry in candidates.items():
        by_name.setdefault(entry['info']['name'], []).append(filename)
    def compare(left, right):
        order = subprocess.check_output([str(apk), 'version', '--test',
            candidates[left]['info']['version'], candidates[right]['info']['version']], text=True).strip()
        return {'<': -1, '=': 0, '>': 1}[order]
    retained = {filename for versions in by_name.values()
                for filename in sorted(versions, key=cmp_to_key(compare), reverse=True)[:KEEP_GENERATIONS]}
    return ({name: entry for name, entry in candidates.items() if name in retained},
            {name: abi for name, abi in images.items() if name in keep_images})


def select_channel(packages, incoming, previous, apk):
    """Validate the merged group and return exactly the retained channel, without staging."""
    images = {entry['info']['name']: entry['info']['version'] for entry in packages.values()
              if entry['info']['name'].startswith('linux-image-') and
              entry['info']['name'] not in TRACKERS}
    trackers = {filename: entry['info'] for filename, entry in packages.items()
                if entry['info']['name'] in TRACKERS}
    if not images or not trackers:
        raise ValueError('No versioned image and rolling tracker found')
    image_sequences = {name: image_sequence(name, version) for name, version in images.items()}
    validate_amd64_groups(packages, images)
    tracker_orders = {}
    for filename, tracker in trackers.items():
        version = re.fullmatch(r'(?:1|[0-9][0-9a-z._]*)-r([0-9]+)', tracker['version'])
        pins = [d.split('=', 1) for d in tracker.get('depends', [])
                if d.startswith('linux-image-') and '=' in d]
        if (not version or len(pins) != 1 or images.get(pins[0][0]) != pins[0][1]
                or image_sequences[pins[0][0]] != int(version[1])):
            raise ValueError('Rolling tracker and image generation disagree')
        if LEGACY_IMAGE.fullmatch(pins[0][0]) and 'kernel=' + pins[0][1] not in tracker.get('depends', []):
            raise ValueError('Rolling tracker and image generation disagree')
        image = pins[0][0]
        tracker_orders[filename] = image_order(image, image_sequences[image])
    for entry in packages.values():
        info = entry['info']
        if '-owrt-' in info['name'] and info['name'].startswith(('kmod-', 'kernel-dev-headers-')):
            dependencies = [d for d in info.get('depends', []) if d.startswith('linux-image-')]
            if len(dependencies) != 1 or '=' not in dependencies[0]:
                raise ValueError('Unpinned generation payload: ' + info['name'])
            image, version = dependencies[0].split('=', 1)
            if images.get(image) != version or not info['name'].endswith(image[len('linux-image-'):]):
                raise ValueError('Module/image ABI mismatch: ' + info['name'])
        if info['name'].startswith('linux-headers-') and info['name'] != 'linux-headers-amd64':
            image = 'linux-image-' + info['name'][len('linux-headers-'):]
            if images.get(image) != info['version']:
                raise ValueError('Kernel headers without their image: ' + info['name'])
    _, sequence = max(tracker_orders.values())
    incoming_orders = [order for name, order in tracker_orders.items() if name in incoming]
    packages, images = retained_packages(packages, images, image_sequences, apk)
    if previous:
        prior = max(image_order(name, image_sequence(name, version))
                    for name, version in previous['images'].items())
        if prior[1] != previous['sequence']:
            raise ValueError('Kernel channel sequence disagrees with retained images')
        if incoming_orders and max(incoming_orders) < prior:
            raise ValueError('Refusing to publish a stale kernel generation')
        new_images = set(images) - set(previous['images'])
        if any(image_order(name, image_sequences[name]) <= prior for name in new_images):
            raise ValueError('New kernel generations require an increasing publication sequence')
    return packages, images, sequence, image_sequences


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage_apk(source, target):
    # Keep the feed directory's SELinux label. copy2 imports security.selinux
    # from a frozen bundle under /var/tmp and nginx cannot serve those files.
    shutil.copyfile(source, target)
    target.chmod(0o644)


def publish(source, destination, apk, key, keys, dry_run=False, stage_only=False, generation_record=None):
    GUARD.require_coordinator(destination, stage_only or dry_run)
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / '.kernel-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        active = destination / 'public/kernel-upgrades'
        previous = json.loads((active / 'manifest.json').read_text()) if active.exists() else None
        public_key = subprocess.check_output(['openssl', 'pkey', '-in', str(key), '-pubout'])
        fingerprint = hashlib.sha256(public_key).hexdigest()
        if previous and previous['signing_key_sha256'] != fingerprint:
            raise ValueError('Signing key changed; existing client trust must be preserved')
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            stage = Path(tmp) / 'channel'
            stage.mkdir()
            packages = dict(previous['packages']) if previous else {}
            if previous:
                for filename in packages:
                    stage_apk(active / filename, stage / filename)
                    if digest(stage / filename) != packages[filename]['sha256']:
                        raise ValueError('Retained kernel channel package changed: ' + filename)
            allowed = {'kernel', 'kernel-dev-headers', 'openwrt-kernel-upgrade',
                       'linux-image-openwrt', 'apk-mbedtls', 'apk-openssl', 'ubox',
                       'systemd-openwrt', 'lan-apk-feeds', 'grub2', 'grub2-efi', 'grub2-editenv'}
            incoming = {}
            changed_support = []
            retained_payloads = {entry['info']['name']: entry['info']['version']
                for entry in packages.values() if '-owrt-' in entry['info']['name']}
            for path in sorted(source.rglob('*.apk')):
                metadata = json.loads(subprocess.check_output(
                    [str(apk), 'adbdump', '--format', 'json', str(path)], text=True))
                info = metadata['info']
                name = info['name']
                if name not in allowed and not name.startswith(
                        ('kmod-', 'linux-image-', 'kernel-dev-headers-', *COMPONENTS)):
                    continue
                if info['arch'] != 'x86_64':
                    raise ValueError('Wrong architecture: ' + name)
                if info.get('origin') in ('kernel-generations', 'kernel-packages'):
                    for directory in metadata.get('paths', []):
                        for entry in [directory, *directory.get('files', [])]:
                            acl = entry.get('acl', {})
                            # APK encodes symlink targets with a little-endian
                            # file type. Their conventional 0777 mode is inert.
                            target = bytes.fromhex(entry.get('target', ''))
                            symlink = int.from_bytes(target[:2], 'little') == stat.S_IFLNK
                            if (acl.get('user', 'root') != 'root' or
                                    acl.get('group', 'root') != 'root' or
                                    (not symlink and acl.get('mode', 0) & 0o022)):
                                raise ValueError('Unsafe kernel payload ownership/mode: ' + name)
                subprocess.run([str(apk), 'verify', '--keys-dir', str(keys), str(path)],
                               check=True, capture_output=True)
                filename = name + '-' + info['version'] + '.apk'
                if filename != path.name:
                    raise ValueError('Invalid package filename')
                checksum = digest(path)
                if name in retained_payloads and retained_payloads[name] != info['version']:
                    raise ValueError('Generation payload version changed: ' + name)
                if '-owrt-' in name or name.startswith(('linux-image-', *COMPONENTS)) and \
                        name not in TRACKERS | {'linux-headers-amd64'}:
                    retained_payloads[name] = info['version']
                if filename in incoming and incoming[filename] != checksum:
                    raise ValueError('Conflicting package copies: ' + filename)
                incoming[filename] = checksum
                if filename in packages and packages[filename]['sha256'] != checksum:
                    if name in allowed and name not in ('kernel', 'kernel-dev-headers', 'linux-image-openwrt'):
                        changed_support.append((filename, active / filename, path))
                        continue
                    raise ValueError('Published kernel channel package changed: ' + filename)
                packages[filename] = {'sha256': checksum, 'info': info}
                stage_apk(path, stage / filename)
                if digest(stage / filename) != checksum:
                    raise ValueError('Kernel channel package changed during copy: ' + filename)
            if changed_support:
                _raise_changed_support_error(apk, active, keys, destination, changed_support)
            packages, images, sequence, image_sequences = select_channel(packages, incoming, previous, apk)
            for path in stage.glob('*.apk'):
                if path.name not in packages:
                    path.unlink()
            # Only the legacy publisher stores generation records keyed by bare numbers.
            kept_sequences = {str(image_sequences[name]) for name in images if not name.endswith('-amd64')}
            generations = {
                seq_key: rec for seq_key, rec in (previous.get('generations') or {}).items()
                if seq_key in kept_sequences
            } if previous else {}
            if generation_record is not None:
                rec_seq = str(int(generation_record['sequence']))
                if generation_record.get('signing_key_sha256') != fingerprint:
                    raise ValueError('Generation record signing key disagrees with channel signing key')
                for fname, meta in (generation_record.get('kernel_packages') or {}).items():
                    if fname not in packages or packages[fname]['sha256'] != meta.get('sha256'):
                        raise ValueError('Generation record package disagrees with staged kernel channel: ' + fname)
                if rec_seq in kept_sequences:
                    generations[rec_seq] = generation_record
            previous_generations = previous.get('generations') or {} if previous else {}
            if previous and packages.keys() == previous['packages'].keys() and all(
                    entry['sha256'] == previous['packages'][name]['sha256']
                    for name, entry in packages.items()) and generations == previous_generations:
                if digest(active / 'packages.adb') != previous['index_sha256']:
                    raise ValueError('Retained kernel channel index changed')
                subprocess.run([str(apk), 'verify', '--keys-dir', str(keys), str(active / 'packages.adb')],
                               check=True, capture_output=True)
                return {'status': 'unchanged', 'packages': len(packages),
                        'images': len(images), 'channel': str(active), 'snapshot': str(active.resolve()),
                        'alias': str(active), 'previous': str(active.resolve())}
            subprocess.run([str(apk), 'mkndx', '--keys-dir', str(keys), '--sign-key', str(key), '--output', str(stage / 'packages.adb'),
                            *map(str, sorted(stage.glob('*.apk')))], check=True, capture_output=True)
            subprocess.run([str(apk), 'verify', '--keys-dir', str(keys), str(stage / 'packages.adb')],
                           check=True, capture_output=True)
            manifest = {'schema': 1, 'packages': packages, 'images': images, 'sequence': sequence,
                        'keep_generations': KEEP_GENERATIONS,
                        'signing_key_sha256': fingerprint,
                        'index_sha256': digest(stage / 'packages.adb')}
            if generations:
                manifest['generations'] = generations
            (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
            if stage_only:
                snapshots = destination / 'public/kernel-snapshots'
                snapshots.mkdir(parents=True, exist_ok=True)
                final = snapshots / str(time.time_ns())
                stage.rename(final)
                return {'status': 'prepared', 'packages': len(packages), 'images': len(images),
                        'channel': str(active), 'snapshot': str(final), 'alias': str(active),
                        'previous': str(active.resolve()) if active.exists() else None}
            if not dry_run:
                snapshots = destination / 'public/kernel-snapshots'
                snapshots.mkdir(parents=True, exist_ok=True)
                final = snapshots / str(time.time_ns())
                stage.rename(final)
                pending = active.with_name('.kernel-upgrades.new')
                pending.unlink(missing_ok=True)
                pending.symlink_to(Path('kernel-snapshots') / final.name)
                os.replace(pending, active)
                # Only this channel owns these snapshots. Collect after the
                # signed replacement is live, never during validation/dry-run.
                for snapshot in snapshots.iterdir():
                    if snapshot != final and snapshot.name.isdigit() and not snapshot.is_symlink():
                        shutil.rmtree(snapshot)
            return {'status': 'dry-run' if dry_run else 'published', 'packages': len(packages),
                    'images': len(images), 'channel': str(active)}


def promote(result, destination, receipt):
    GUARD.authorize(destination, result, receipt, 'kernel')
    GUARD.check_alias(result)
    if result['status'] == 'unchanged':
        return result
    active = Path(result['alias'])
    final = Path(result['snapshot'])
    pending = active.with_name('.kernel-upgrades.new')
    pending.unlink(missing_ok=True)
    pending.symlink_to(Path('kernel-snapshots') / final.name)
    os.replace(pending, active)
    warnings = []
    try:
        for snapshot in final.parent.iterdir():
            if snapshot != final and snapshot.name.isdigit() and not snapshot.is_symlink():
                try:
                    shutil.rmtree(snapshot)
                except OSError as error:
                    warnings.append(str(error))
    except OSError as error:
        warnings.append(str(error))
    return {**result, 'status': 'published', 'cleanup_warnings': warnings}


if __name__ == '__main__':
    tree = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--apk', type=Path, default=tree / 'staging_dir/host/bin/apk')
    parser.add_argument('--key', type=Path, default=tree / 'private-key.pem')
    parser.add_argument('--keys', type=Path, default=tree)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    print(json.dumps(publish(args.source, args.destination, args.apk, args.key, args.keys, args.dry_run), indent=2))
