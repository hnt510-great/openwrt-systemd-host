"""Plan native release numbers without writes. Revalidate the evidence under lock."""
import fcntl
import json
from pathlib import Path
import re

from native_build.apk import compare_apk_versions
from native_build.release import candidate, diagnosis
from native_build.release.common import LAN, policy, read_json
from native_build.release.history import publication_state, published_hashes
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME

allocator = LAN.ALLOCATE
LEDGER = 'configs/native-apk-releases.mk'


def choice(entry, approvals, producers, metadata, ledger, files, apk, reservations):
    name = entry.get('name')
    producer = producers.get(name)
    if (not producer or producer.get('filename') != f"{name}-{entry['version']}.apk"
            or (producer.get('version'), producer.get('sha256')) != (entry['version'], entry['new_sha256'])):
        raise ValueError(f'{name}: diagnosed APK does not match the current native producer')
    if producer['track'] != 'userspace':
        raise ValueError(f'{name}: release allocation must use its {producer["track"]} producer')
    if not allocator.eligible(entry, approvals=approvals, require_trust=True):
        if not entry.get('trust', {}).get('verified'):
            raise ValueError(f'{name}: release allocation requires verified signatures')
        action = entry.get('decision', {}).get('action')
        if action == allocator.DIAGNOSE.ACTION_REVIEW:
            raise ValueError(f'{name}: review requires an approval bound to this report and both APK digests')
        raise ValueError(f'{name}: diagnostic decision {action or "unknown"} does not allow release allocation')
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
    if allocator.split_version(reserved)[0] != upstream:
        raise ValueError(f'{name}: reservation does not match the current recipe')
    if (compare_apk_versions(apk, reserved, before) == '>'
            and f'{name}-{reserved}.apk' not in files):
        after = reserved
    else:
        taken = allocator.taken_releases(name, upstream, files, ledger, reservations)
        taken |= allocator.taken_releases(base, upstream, files, ledger, reservations)
        after = f'{upstream}-r{max(taken | {serial}) + 1}'
    return dict(name=name, key=key, recipe=raw, before=before, after=after)


def plan(tree, data, paths, entries, approvals=None, *, prior=None):
    """Describe every rejection, including ineligible items in a mixed batch."""
    if not entries:
        raise ValueError('No native release conflicts were allocated')
    text = (tree / LEDGER).read_text()
    ledger = allocator.ledger_entries(text)
    reservations = allocator.ledger_reservations(text)
    metadata = allocator.recipe_versions(tree, paths.work / 'tmp/.packageinfo')
    producers = read_json(paths.repo / PRODUCERS_LEDGER_NAME)['packages']
    files = set(prior if prior is not None else published_hashes(data['destination'] / 'public'))
    files.update(p.name for p in paths.repo.glob('*.apk'))
    rows = []
    for entry in allocator.deduplicate_entries(entries):
        try:
            rows.append(choice(entry, approvals, producers, metadata, ledger, files, paths.apk, reservations))
        except ValueError as error:
            rows.append(dict(name=entry.get('name'), before=entry.get('version'), blocked=str(error)))
    return rows


def releases(rows):
    return [{key: value for key, value in row.items() if key not in ('key', 'recipe')} for row in rows]


def require_all(rows):
    blockers = [row['blocked'] for row in rows if row.get('blocked')]
    if blockers:
        raise ValueError('\n'.join(blockers))
    if len({row['key'] for row in rows}) != len(rows):
        raise ValueError('Conflicting native reservations for one recipe')


def update(text, rows, *, packages=()):
    require_all(rows)
    dependencies = {dep for package in packages for dep in package.get('depends', [])}
    previous = allocator.ledger_entries(text)
    changes = {row['key']: row['after'] for row in rows}
    for row in rows:
        # FormatDepends resolves ABI suffixes before the ELF_DEP lookup. Keep the
        # recipe version as the key even when renewing an existing reservation.
        name, raw = row['name'], row['recipe']
        key = f'ELF_DEP_{name}_{raw}'
        if f'{name}={raw}' in dependencies or key in previous:
            changes[key] = f"{name}={row['after']}"
    for key, value in sorted(changes.items()):
        text = re.sub(r'^' + re.escape(key) + r':=.*\n?', '', text, flags=re.MULTILINE)
        if text and not text.endswith('\n'):
            text += '\n'
        text += key + ':=' + value + '\n'
    return text


def recheck(paths, public, entries, prior):
    """Classify real bytes again, never apply the contents of a saved plan."""
    checked = []
    for entry in entries:
        name = entry['name']
        filename = f"{name}-{entry['version']}.apk"
        if filename not in prior:
            raise ValueError(f'{name}: published identity no longer available')
        expected, old = prior[filename]
        snapshot = entry.get('snapshot')
        if snapshot:
            userspace = entry['path'] == 'native/' + filename
            root = (public / ('current' if userspace else 'kernel-upgrades')).resolve()
            old = root / ('native' if userspace else '') / filename
            if root != Path(snapshot) or old != Path(entry['old_path']):
                raise ValueError(f'{name}: publication baseline changed')
        current = diagnosis.classify(paths, old, paths.repo / filename, entry['path'], expected,
                                     snapshot=snapshot, destination=public.parent)
        if diagnosis.evidence(current) != diagnosis.evidence(entry):
            raise ValueError(f'{name}: diagnostic evidence changed before allocation')
        checked.append(current)
    return checked


def check_approval(path, approvals, expected_sha):
    if path and (LAN.sha256(path) != expected_sha or allocator.load_approvals(path) != approvals):
        raise ValueError('Approval changed during publication')


def apply(tree, data, paths, entries, approvals=None, *, approval_path=None, approval_sha256=None,
          expected_state=None):
    """The caller holds the checkout lock. Release both other locks before running make."""
    destination = data['destination']
    public = destination / 'public'
    path = tree / LEDGER
    with (destination / '.upgrade-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with candidate.workspace(paths, check_assets=False):
            state = publication_state(public)
            if expected_state is not None and state != expected_state:
                raise ValueError('Publication history changed before allocation')
            original = path.read_text()
            watched = [paths.repo / PRODUCERS_LEDGER_NAME, paths.repo / 'packages.adb',
                       paths.work / 'tmp/.packageinfo', paths.keys / 'public-key.pem']
            digests = {p: LAN.sha256(p) for p in watched}
            if approval_path and approval_sha256 is None:
                approval_sha256 = LAN.sha256(approval_path)
            check_approval(approval_path, approvals, approval_sha256)
            prior = published_hashes(public)
            checked = recheck(paths, public, entries, prior)
            rows = plan(tree, data, paths, checked, approvals, prior=prior)
            packages = LAN.dump_index(paths.apk, paths.repo / 'packages.adb')['packages']
            updated = update(original, rows, packages=packages)

            def validate_inputs():
                policy(data)
                check_approval(approval_path, approvals, approval_sha256)
                if (publication_state(public) != state or path.read_text() != original
                        or any(LAN.sha256(p) != sha for p, sha in digests.items())
                        or any(LAN.sha256(Path(e[side + '_path'])) != e[side + '_sha256']
                               for e in checked for side in ('old', 'new'))):
                    raise ValueError('Publication history, producers or ledger changed during allocation')

            validate_inputs()
            remember(paths, rows, checked)
            validate_inputs()
            if updated != original:
                allocator.atomic_write_text(path, updated)
            return releases(rows)


def allocate_releases(tree, data, paths, entries, approvals, *, dry_run, **kwargs):
    if dry_run:
        return releases(plan(tree, data, paths, entries, approvals))
    return apply(tree, data, paths, entries, approvals, **kwargs)


def remember(paths, rows, entries):
    """Keep the pre-bump signed bytes until a retry has passed the same review."""
    pending = paths.work / 'release-allocations'
    pending.mkdir(mode=0o700, parents=True, exist_ok=True)
    by_name = {e['name']: e for e in entries}
    versions = {r['name']: (r['before'], r['after']) for r in rows}
    for row in rows:
        entry = by_name[row['name']]
        filename = f"{row['name']}-{row['after']}.apk"
        original = Path(entry['new_path'])
        saved = pending / (entry['new_sha256'] + '.apk')
        if not saved.exists() or LAN.sha256(saved) != entry['new_sha256']:
            candidate.copy_checked(original, saved, entry['new_sha256'])
        record = dict(versions=versions, evidence=diagnosis.evidence(entry), key=row['key'])
        allocator.atomic_write_text(pending / (filename + '.json'), json.dumps(record, sort_keys=True))


def check_rebuilt(tree, paths, repo, *, required=()):
    """Verify the final signed selection, including after a process interruption."""
    pending = paths.work / 'release-allocations'
    checked = []
    ledger = None
    for row in required:
        filename = f"{row['name']}-{row['after']}.apk"
        if not (repo / filename).is_file() or not (pending / (filename + '.json')).is_file():
            raise ValueError(f"Native rebuild did not produce {row['name']}-{row['after']}")
    for record in sorted(pending.glob('*.apk.json')):
        rebuilt = repo / record.stem
        if not rebuilt.is_file():
            continue
        saved = read_json(record)
        entry = saved['evidence']
        if ledger is None:
            ledger = allocator.ledger_entries((tree / LEDGER).read_text())
        name = entry['name']
        version = saved['versions'][name][1]
        reserved = ledger.get(saved['key'])
        if reserved != version:
            # A second reservation can precede an interrupted rebuild. Only
            # accept a successor that reviewed precisely these signed bytes.
            successor = pending / f'{name}-{reserved}.apk.json'
            later = read_json(successor) if successor.parent == pending and successor.is_file() else {}
            if (later.get('key') != saved['key'] or later['versions'].get(name) != [version, reserved]
                    or later['evidence']['new_sha256'] != LAN.sha256(rebuilt)):
                raise ValueError(f'Release reservation changed after allocation: {record.stem}')
        original = pending / (entry['new_sha256'] + '.apk')
        if LAN.sha256(original) != entry['new_sha256']:
            raise ValueError(f'Changed pre-allocation APK: {record.stem}')
        sha = diagnosis.verify_rebuild(paths, original, rebuilt, name, saved['versions'])
        if LAN.sha256(rebuilt) != sha:
            raise ValueError(f'Changed post-allocation APK: {record.stem}')
        checked.append(record)
    return checked
