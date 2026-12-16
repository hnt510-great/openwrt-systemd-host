"""Project signed bytes into the two incremental views without building an index."""
from pathlib import Path

from native_build.release import candidate, diagnosis, history
from native_build.release.common import KERNEL, LAN, check_tree, read_json


def view_files(view, manifest):
    if view == 'current':
        if set(manifest['repositories']) != {'native'}:
            raise ValueError('Native publication requires a separate first-release destination')
        files = {Path(name).name: sha for name, sha in manifest['apk_files'].items()}
        if {'native/' + name: sha for name, sha in files.items()} != manifest['apk_files']:
            raise ValueError('Invalid native APK path in published inventory')
        return files, manifest['repositories']['native']['index_sha256']
    return {name: entry['sha256'] for name, entry in manifest['packages'].items()}, manifest['index_sha256']


def verify_view(paths, directory, view, *, hashes=None):
    """Check retained files too, including the fast path for a wholly unchanged view."""
    check_tree(directory)
    manifest = read_json(directory / 'manifest.json')
    repo = directory / 'native' if view == 'current' else directory
    if manifest['signing_key_sha256'] != LAN.sha256(paths.keys / 'public-key.pem'):
        raise ValueError('Signing key changed; configure trust before publishing')
    files, index_digest = view_files(view, manifest)
    index = repo / 'packages.adb'
    if LAN.sha256(index) != index_digest:
        raise ValueError(f'{view}: signed index changed')
    LAN.verify(paths.apk, paths.keys, [index])
    packages = LAN.dump_index(paths.apk, index)['packages']
    info = {LAN.package_filename(pkg): pkg for pkg in packages}
    if (len(info) != len(packages) or info.keys() != files.keys()
            or {p.name for p in repo.glob('*.apk')} != files.keys()):
        raise ValueError(f'{view}: signed index and package inventory disagree')
    for name, expected in files.items():
        path = repo / name
        actual = hashes[str(path.relative_to(directory))] if hashes is not None else LAN.sha256(path)
        if actual != expected:
            raise ValueError(f'{view}: retained APK changed: {name}')
        if view == 'kernel-upgrades':
            record = manifest['packages'][name]['info']
            if any(record.get(k) != info[name].get(k) for k in ('name', 'version', 'arch', 'depends')):
                raise ValueError(f'Kernel channel metadata disagrees with signed index: {name}')
    LAN.verify(paths.apk, paths.keys, [repo / name for name in files])
    return manifest, info, files


def active_views(paths, public):
    if not (public / 'active').exists():
        return {name: (None, {}, {}) for name in history.VIEWS}
    return {name: verify_view(paths, public / 'active' / name, name) for name in history.VIEWS}


def incoming_info(paths, repo, packages):
    """Read replacement metadata from the signed original, never from its local sibling."""
    info = {LAN.package_filename(p): p for p in LAN.dump_index(paths.apk, repo / 'packages.adb')['packages']}
    replacements = [p for p in packages if p.get('reviewed')]
    LAN.verify(paths.apk, paths.keys, [p['path'] for p in replacements])
    for entry in replacements:
        if LAN.sha256(entry['path']) != entry['sha256']:
            raise ValueError(f"Reviewed published bytes changed: {entry['filename']}")
        actual = LAN.dump_index(paths.apk, entry['path'])['info']
        if LAN.package_filename(actual) != entry['filename']:
            raise ValueError(f"Unexpected reviewed APK identity: {entry['filename']}")
        info[entry['filename']] = actual
    return info


def project(paths, public, repo, kernel, packages, prior, *, frozen):
    """Resolve per-view actions. Publication independently checks both actual staged trees."""
    incoming = {p['filename']: p for p in packages}
    metadata = incoming_info(paths, repo, packages)
    candidate.generation_abi(kernel, {p['name']: p for p in metadata.values()})
    active = active_views(paths, public)
    _, old_user, _ = active['current']
    previous, _, _ = active['kernel-upgrades']
    retired = LAN.retired_amd64_apks(old_user.values(), metadata.values()) if kernel['schema_version'] == 3 else set()
    user_files = {name for name, p in metadata.items() if LAN.userspace_package(p)}
    channel = {name: dict(sha256=incoming[name]['sha256'], info=p)
               for name, p in metadata.items() if candidate.kernel_source(p)}
    merged = dict(previous['packages']) if previous else {}
    merged.update(channel)
    selected, _, _, _ = KERNEL.select_channel(merged, channel, previous, paths.apk)
    rows, conflicts = [], []
    for view, offered, keep in (
            ('current', user_files, (old_user.keys() - retired) | user_files),
            ('kernel-upgrades', channel.keys(), selected.keys())):
        _, old_info, old_files = active[view]
        for filename in sorted(old_files.keys() | offered):
            package = incoming[filename] if filename in offered else None
            info = metadata[filename] if package else old_info[filename]
            old_sha = old_files.get(filename)
            historical, original = prior.get(filename, (None, None))
            chosen = None
            if filename not in keep:
                action, reason = 'retire', 'amd64_cutover' if view == 'current' else 'retention_limit'
            elif not package:
                chosen = old_sha
                action, reason = 'retain_incremental', 'previous_view'
            else:
                chosen = package['sha256']
                if package.get('reviewed'):
                    action, reason = 'retain_published', 'reviewed_digest_pair'
                elif chosen == old_sha:
                    action, reason = 'unchanged', 'active_bytes_match'
                else:
                    action, reason = 'publish', 'historical_bytes_match' if historical == chosen else 'new_identity'
                if view == 'current' and old_sha and old_sha != chosen:
                    reused = diagnosis.reusable_apk(
                        paths.apk, paths.keys, public / 'current/native' / filename, package['path'],
                        old_sha, chosen, frozen=frozen, verify=LAN.verify, sha256=LAN.sha256, diagnose=LAN.DIAGNOSE)
                    if reused:
                        chosen = old_sha
                        action, reason = 'reuse_published', reused['reason']
            row = dict(view=view, filename=filename, name=info['name'], version=info['version'],
                       producer=package['source'] if package else None, track=package['track'] if package else None,
                       local_sha256=package.get('local_sha256', package['sha256']) if package else None,
                       history_sha256=historical, active_sha256=old_sha, selected_sha256=chosen,
                       action=action, reason=reason, next_step='repository_checks')
            # The kernel publisher rejects an active collision even before pruning.
            kernel_collision = (view == 'kernel-upgrades' and old_sha and package
                                and old_sha != package['sha256'])
            if historical and (kernel_collision or (chosen and chosen != historical)):
                if not package:
                    raise ValueError(f'Inconsistent retained identity: {filename}')
                label = ('native/' if view == 'current' else 'kernel-upgrades/') + filename
                snapshot = (public / view).resolve() if old_sha else None
                if snapshot:
                    original = snapshot / ('native' if view == 'current' else '') / filename
                entry = diagnosis.classify(paths, original, package['path'], label, historical,
                                           snapshot=snapshot, destination=public.parent)
                if entry['new_sha256'] != package['sha256']:
                    raise RuntimeError(f'Candidate changed during diagnosis: {filename}')
                conflicts.append(entry)
                row.update(action='conflict', reason='active_identity' if old_sha else 'historical_identity')
            rows.append(row)
    # A support package can appear in both views. The snapshot is part of
    # the signed-file diagnostic, so expose the allocator's single report in both rows.
    entries = LAN.ALLOCATE.deduplicate_entries(conflicts)
    by_identity = {(e['name'], e['version']): e for e in entries}
    for row in rows:
        if row['action'] != 'conflict':
            continue
        entry = by_identity[row['name'], row['version']]
        next_step = entry['decision']['action']
        if next_step == LAN.DIAGNOSE.ACTION_REUSE_PUBLISHED:
            # Equivalence alone does not authorize reuse outside active userspace.
            next_step = 'restore_published_bytes'
        elif next_step == LAN.DIAGNOSE.ACTION_BENIGN:
            next_step = 'review_retention_or_restore_original'
        elif next_step == LAN.DIAGNOSE.ACTION_REJECT:
            next_step = 'resolve_diagnostic_blockers'
        row.update(next_step='replace_frozen_bundle' if frozen else next_step,
                   diagnosis=diagnosis.evidence(entry))
    return rows, entries


def selected_files(rows, view):
    return {row['filename']: row['selected_sha256'] for row in rows
            if row['view'] == view and row['selected_sha256'] is not None}
