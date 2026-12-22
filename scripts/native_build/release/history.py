"""Pin both repository views and protect every identity across active rollbacks."""
import os
from pathlib import Path
import re

from native_build.kernel.decision import manifest_series, same_originals
from native_build.kernel.history import manifest_at, published_history
from native_build.release import diagnosis
from native_build.release.common import LAN, read_json

VIEWS = ('current', 'kernel-upgrades')
BATCH = re.compile(r'native-[a-zA-Z0-9_-]+')


def active_target(public):
    active = public / 'active'
    if not active.is_symlink():
        if active.exists():
            raise ValueError('Active native release is not a managed symlink')
        return None
    target = os.readlink(active)
    if (not re.fullmatch('releases/' + BATCH.pattern, target) or not active.is_dir()
            or (public / target).resolve() != public.resolve() / target):
        raise RuntimeError('Active native release is not a valid managed symlink')
    return target


def publication_state(public, *, staging=None):
    """Pin the pointers and all four manifests of every batch, including inactive ones."""
    active = active_target(public)
    aliases = {}
    for name in VIEWS:
        alias = public / name
        if alias.is_symlink():
            aliases[name] = os.readlink(alias)
            if aliases[name] != 'active/' + name:
                raise ValueError(f'Unmanaged publication alias: {alias}')
        elif alias.exists() or active:
            raise RuntimeError(f'Missing or invalid native publication alias: {alias}')
    if any(path != staging for path in (public / 'staging').glob('native-*')):
        raise RuntimeError('Unfinished native publication in staging')
    manifests = {}
    for batch in sorted((public / 'releases').glob('*')):
        if not BATCH.fullmatch(batch.name) or batch.is_symlink() or not batch.is_dir():
            raise ValueError(f'Invalid native release directory: {batch}')
        if not active or any((batch / view).is_symlink() for view in VIEWS):
            raise RuntimeError(f'Incomplete or linked native publication: {batch}')
        if (batch / 'kernel-manifest.json.pending').exists():
            raise RuntimeError(f'Incomplete kernel transaction: {batch}')
        for name in ('kernel-manifest.json', 'manifest.json', 'current/manifest.json',
                     'kernel-upgrades/manifest.json'):
            path = batch / name
            if path.is_symlink():
                raise ValueError(f'Invalid linked release manifest: {path}')
            manifests[f'{batch.name}/{name}'] = LAN.sha256(path)
    if aliases and not active:
        raise RuntimeError('Native publication aliases have no active batch')
    indexes = {}
    if active:
        for name in ('current/native/packages.adb', 'kernel-upgrades/packages.adb'):
            indexes[name] = LAN.sha256(public / active / name)
    return dict(active=active, aliases=aliases, manifests=manifests, indexes=indexes)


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
                if filename != ('native/' if view == 'current' else '') + key or not key.endswith('.apk'):
                    raise ValueError(f'Invalid published APK path: {filename}')
                if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                    raise ValueError(f'Invalid published APK digest: {filename}')
                old = hashes.setdefault(key, (digest, release / view / filename))
                if old[0] != digest:
                    raise ValueError(f'Conflicting published APK identity: {key}')
    return hashes


def check_generation(public, kernel, *, history=published_history):
    active = manifest_at(public / 'active/kernel-manifest.json')
    series = manifest_series(kernel)
    generations = history(public, active, series=series)
    if active and (series, kernel['sequence']) < (manifest_series(active), active['sequence']):
        raise ValueError('Kernel generation is older than the active release')
    if previous := generations.get(kernel['sequence']):
        if not same_originals(kernel, previous):
            raise ValueError('Selected Track 1 artifacts changed within the published generation')


def verify_release_identities(public, paths, views):
    prior = published_hashes(public)
    conflicts = []
    for view in views:
        source = Path(view['snapshot'])
        for apk in sorted(source.rglob('*.apk')):
            if apk.name in prior and LAN.sha256(apk) != prior[apk.name][0]:
                digest, previous = prior[apk.name]
                conflicts.append(diagnosis.classify(paths, previous, apk, str(apk.relative_to(source)), digest))
    if conflicts:
        raise LAN.SameVersionRebuildError('A previously published APK changed: ' +
                                         ', '.join(entry['name'] for entry in conflicts), conflicts)
