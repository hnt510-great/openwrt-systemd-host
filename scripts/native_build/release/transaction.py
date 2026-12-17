"""Local verification and atomic promotion of a frozen native release."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from native_build.inputs import digest
from native_build.kernel.history import manifest_at
from native_build.kernel.verification import validate_release_record
from native_build.release import candidate, history, views
from native_build.release.retention import published_replacements, reviewed_apks
from native_build.release.common import GUARD, KERNEL, LAN, TREE, check_tree, policy, read_json, write_json


RECEIPT_SCHEMA = 2
STAGES = (('current', 'userspace'), ('kernel-upgrades', 'kernel'))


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
        shutil.copytree(source, path, copy_function=LAN.copy_retained)
    path.chmod(0o755)
    return {**result, 'snapshot': str(path)}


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


def validation_inputs(tree, data, paths, *, frozen, approval):
    """Digest only effective repository settings. Device policy is deliberately absent."""
    settings = policy(data)
    tools = [TREE / 'scripts' / name for name in (
        'publish-lan-apk-feeds.py', 'publish-kernel-upgrade-feed.py', 'elf-abi.py', 'ucode-abi.py',
        'diagnose-apk-rebuild.py', 'allocate-rebuild-releases.py', 'elf-type-abi.py',
        'apk-upgrade-preflight.py', 'native-release.py', 'native_build/apk.py',
        'native_build/hashing.py', 'native_build/inputs.py', 'native_build/image/audit.py',
        'native_build/image/common.py', 'native_build/image/repository.py',
        'native_build/kernel/decision.py', 'native_build/kernel/history.py',
        'native_build/kernel/inputs.py', 'native_build/kernel/verification.py',
        'native_build/root/repository/producers.py')]
    tools.extend(sorted(Path(__file__).parent.glob('*.py')))
    inputs = dict(policy_sha256=digest(settings),
                  native_releases_sha256=LAN.sha256(tree / 'configs/native-apk-releases.mk'),
                  public_key_sha256=LAN.sha256(paths.keys / 'public-key.pem'), apk_sha256=LAN.sha256(paths.apk),
                  elf_policy_sha256=LAN.sha256(LAN.ELF.POLICY_FILE),
                  tools={str(p.relative_to(TREE)): LAN.sha256(p) for p in tools})
    if not frozen:
        review = paths.work / 'retain-published.json'
        inputs['review_sha256'] = LAN.sha256(review) if review.exists() else None
    if approval:
        inputs['approval_sha256'] = LAN.sha256(approval)
    return inputs


def sync_directory(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_receipt(path, receipt):
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if path.parent.is_symlink():
        raise ValueError('Invalid receipt directory')
    with open(path, 'x', opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def commit(public, staged, receipt, recheck, link):
    """A failed link can also mean interruption immediately *after* rename."""
    final = public / 'releases' / staged.name
    final.parent.mkdir(exist_ok=True)
    active = public / 'active'
    path = public.parent / 'upgrade-receipts' / (staged.name + '.json')
    if final.exists() or final.is_symlink() or path.exists() or path.is_symlink():
        raise ValueError('Native release ID already exists')
    missing = [name for name in history.VIEWS if not (public / name).is_symlink()]
    try:
        write_receipt(path, receipt)
        recheck()
        if read_json(path) != receipt:
            raise ValueError('Publication receipt changed before promotion')
        staged.rename(final)
        sync_directory(final.parent)
        release_aliases(public, initialize=True)
        if history.active_target(public) != receipt['previous_release']:
            raise ValueError('Active native release changed before promotion')
        link(active, final.relative_to(public))
        sync_directory(public)
    except BaseException:
        if not active.is_symlink() or active.readlink() != final.relative_to(public):
            if final.exists():
                shutil.rmtree(final)
            path.unlink(missing_ok=True)
            for name in missing:
                alias = public / name
                if alias.is_symlink() and os.readlink(alias) == 'active/' + name:
                    alias.unlink()
        raise


def validate_views(paths, staged, projected, userspace, previous):
    stages = {}
    for view, kind in STAGES:
        root = staged / view
        hashes = GUARD.snapshot_hashes(root)
        manifest, info, files = views.verify_view(paths, root, view, hashes=hashes)
        if view == 'current':
            user_manifest = manifest
            indexes = {'native': {'packages': list(info.values())}}
        candidate.check_index_contents(paths, root / 'native' if view == 'current' else root)
        if files != views.selected_files(projected, view):
            raise ValueError(f'Staged {view} differs from the signed package selection')
        stages[kind] = dict(files=hashes)
    root = staged / 'current'
    with tempfile.TemporaryDirectory(prefix='native-abi-', dir=staged) as tmp:
        audit = LAN.validate_repository_abi(paths.apk, paths.keys, root, indexes, Path(tmp), native=True,
                                            kernel=staged / 'kernel-upgrades', previous=previous)
    retained = audit['elf_abi'].pop('retained_incompatibilities', [])
    if retained:
        stages['userspace']['retained_incompatibilities'] = retained
    if userspace['status'] == 'prepared':
        path = root / 'manifest.json'
        write_json(path, {**user_manifest, **audit})
        stages['userspace']['files']['manifest.json'] = LAN.sha256(path)
    return stages


def coordinate(tree, data, paths, bundle, *, dry_run, progress, frozen=False, approval=None,
               approval_sha256=None, expected_active=None, verify=None, prepare=None, check_identities=None, link=None):
    """One attempt. The build and allocation coordinator never runs under this lock."""
    verify = verify or candidate.verify_bundle
    prepare = prepare or candidate.prepare_generation
    check_identities = check_identities or history.verify_release_identities
    destination = data['destination']
    public = destination / 'public'
    public.mkdir(parents=True, exist_ok=True)
    with (destination / '.upgrade-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = history.publication_state(public)
        previous = state['active']
        if expected_active is not None and previous != expected_active:
            raise ValueError('Active release changed after VM selection. Run the VM gate again.')
        inputs = validation_inputs(tree, data, paths, frozen=frozen, approval=approval)
        if approval_sha256 is not None and inputs.get('approval_sha256') != approval_sha256:
            raise ValueError('Approval changed during publication')
        progress(5, 'Verify frozen native artifacts')
        manifest_sha = LAN.sha256(bundle / 'manifest.json')
        manifest, kernel, packages = verify(paths, bundle)
        candidate.check_index_contents(paths, bundle / 'packages')
        if not frozen:
            retained = manifest.get('reviewed_apks', {})
            reviews = reviewed_apks(paths.work)
            if any(reviews.get(name) != pair for name, pair in retained.items()):
                raise ValueError('Reviewed APK selections changed after freezing')
            originals = [dict(p, sha256=retained[p['filename']]['local']) for p in packages
                         if p['filename'] in retained]
            published_replacements(public / 'active', retained, originals)
        history.check_generation(public, kernel)
        prior = history.published_hashes(public)
        projected, conflicts = views.project(paths, public, bundle / 'packages', kernel, packages, prior,
                                             frozen=frozen)
        if conflicts:
            error = LAN.SameVersionRebuildError(
                'A previously published APK changed: ' + ', '.join(e['name'] for e in conflicts)
                + '. Inspect --explain-publish for the decisions and digest pairs.', conflicts)
            error.publication_state = state
            raise error
        staging = public / 'staging'
        staging.mkdir(exist_ok=True)
        prepared = []
        with tempfile.TemporaryDirectory(prefix='native-', dir=staging) as temporary:
            staged = Path(temporary)
            staged.chmod(0o755)
            try:
                source = staged / 'kernel-source'
                abi = prepare(data, paths, kernel, bundle / 'packages', source)
                progress(20, 'Prepare native userspace index')
                user = LAN.publish(argparse.Namespace(
                    source_root=tree, host_apk=paths.apk, signing_dir=paths.keys,
                    native_repo=bundle / 'packages', kernel=abi, destination=destination,
                    base_url=data['base_url'], incremental=True, dry_run=True, frozen_artifacts=frozen,
                    kernel_upgrade_view=True, stage_only=True, amd64=kernel.get('schema_version') == 3))
                prepared.append(user)
                user = stage_view(user, staged / 'current')
                progress(50, 'Prepare native kernel index')
                channel = KERNEL.publish(source, destination, paths.apk, paths.keys / 'private-key.pem',
                                         paths.keys, stage_only=True)
                prepared.append(channel)
                channel = stage_view(channel, staged / 'kernel-upgrades')
                shutil.rmtree(source)
                check_identities(public, paths, (user, channel))
                progress(65, 'Check local installability and ABI for the selected packages')
                stages = validate_views(paths, staged, projected, user, public / previous if previous else None)
                changed = any(view['status'] == 'prepared' for view in (user, channel))
                for name, sha in (('kernel-manifest.json', manifest['files']['kernel-manifest.json']),
                                  ('manifest.json', manifest_sha)):
                    candidate.copy_checked(bundle / name, staged / name, sha)
                receipt = dict(schema=RECEIPT_SCHEMA, kind='native-publication', status='passed',
                               batch=staged.name, previous_release=previous, stages=stages,
                               frozen_manifest_sha256=manifest_sha, validation=inputs,
                               reviewed_apks=manifest.get('reviewed_apks', {}),
                               reused_published_apks=read_json(staged / 'current/manifest.json').get(
                                   'reused_published_apks', {}))

                def recheck():
                    check_tree(staged)
                    check_tree(bundle)
                    if {p.name for p in staged.iterdir()} != {*history.VIEWS, 'kernel-manifest.json', 'manifest.json'}:
                        raise ValueError('Unexpected files in staged native batch')
                    for view, kind in STAGES:
                        if GUARD.snapshot_hashes(staged / view) != stages[kind]['files']:
                            raise ValueError(f'Prepared snapshot changed after validation: {view}')
                    if (LAN.sha256(staged / 'manifest.json') != manifest_sha
                            or LAN.sha256(staged / 'kernel-manifest.json') != manifest['files']['kernel-manifest.json']
                            or GUARD.snapshot_hashes(bundle) != {**manifest['files'], 'manifest.json': manifest_sha}):
                        raise ValueError('Frozen native artifacts changed during publication')
                    if inputs != validation_inputs(tree, data, paths, frozen=frozen, approval=approval):
                        raise ValueError('Publication policy, tools or ledger changed after validation')
                    GUARD.check_alias(user)
                    GUARD.check_alias(channel)
                    if history.publication_state(public, staging=staged) != state:
                        raise ValueError('Active native release or history changed during preparation')

                progress(90, 'Recheck signed snapshots and publication inputs')
                if not dry_run and changed:
                    commit(public, staged, receipt, recheck, link or atomic_link)
                else:
                    recheck()
                progress(100, 'Dry run complete' if dry_run else 'Publication complete')
                status = 'dry-run' if dry_run else ('published' if changed else 'unchanged')
                result = dict(status=status, sequence=manifest['sequence'], release=manifest['release'],
                              active=history.active_target(public), repository_checks='passed', preflight='not_run')
                retained = stages['userspace'].get('retained_incompatibilities')
                if retained:
                    result['retained_abi_incompatibilities'] = len(retained)
                return result
            finally:
                for view in prepared:
                    if view['status'] == 'prepared' and Path(view['snapshot']).exists():
                        shutil.rmtree(view['snapshot'])


def verify_receipt(receipt, target):
    if not isinstance(receipt, dict) or receipt.get('status') != 'passed':
        raise ValueError('Rollback target lacks an approved publication receipt')
    schema = receipt.get('schema')
    if type(schema) is not int or schema not in (1, RECEIPT_SCHEMA):
        raise ValueError('Unknown native publication receipt format')
    stages = receipt.get('stages')
    if not isinstance(stages, dict) or any(
            not isinstance(stages.get(kind), dict) or not isinstance(stages[kind].get('files'), dict)
            for _, kind in STAGES):
        raise ValueError('Missing publication stage evidence')
    if schema == 1:
        if not isinstance(receipt.get('baseline'), dict) or not receipt['baseline']:
            raise ValueError('Historical receipt lacks the required baseline')
        for view, kind in STAGES:
            snapshot = Path(stages[kind].get('snapshot') or '')
            if snapshot.name != view or snapshot.parent.name != target.name:
                raise ValueError('Historical receipt belongs to a different batch')
    else:
        if (receipt.get('kind') != 'native-publication' or receipt.get('batch') != target.name
                or receipt.get('frozen_manifest_sha256') != LAN.sha256(target / 'manifest.json')):
            raise ValueError('Publication receipt does not match the frozen batch')
        required = {'policy_sha256', 'native_releases_sha256', 'public_key_sha256', 'apk_sha256',
                    'elf_policy_sha256'}
        validation = receipt.get('validation') or {}
        if (not isinstance(validation, dict) or not isinstance(validation.get('tools'), dict)
                or not validation['tools'] or not required <= validation.keys()
                or not all(isinstance(receipt.get(key), dict) for key in ('reviewed_apks', 'reused_published_apks'))):
            raise ValueError('Incomplete local publication receipt')
        hashes = [validation[key] for key in required] + list(validation['tools'].values())
        if any(not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value) for value in hashes):
            raise ValueError('Invalid local publication validation digest')


def rollback(data, paths, release, *, link=None):
    """Verify historical evidence locally; today's policies do not rewrite old receipts."""
    if not history.BATCH.fullmatch(release):
        raise ValueError('Invalid native release name')
    destination = data['destination']
    public = destination / 'public'
    with (destination / '.upgrade-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = history.active_target(public)
        target = public / 'releases' / release
        if target.resolve() != target or not target.is_dir():
            raise ValueError('Invalid rollback batch path')
        check_tree(target)
        receipt_path = destination / 'upgrade-receipts' / (release + '.json')
        if receipt_path.is_symlink() or receipt_path.parent.is_symlink():
            raise ValueError('Invalid publication receipt path')
        receipt_sha = LAN.sha256(receipt_path)
        expected = {name: LAN.sha256(target / name) for name in ('manifest.json', 'kernel-manifest.json')}
        receipt = read_json(receipt_path)
        verify_receipt(receipt, target)
        kernel_path = target / 'kernel-manifest.json'
        kernel = manifest_at(kernel_path)
        validate_release_record(kernel)
        if {p.name for p in target.iterdir()} != {*history.VIEWS, 'kernel-manifest.json', 'manifest.json'}:
            raise ValueError('Unexpected files or missing files in rollback batch')
        frozen = read_json(target / 'manifest.json')
        if (frozen.get('layout') != 'native' or frozen.get('schema') != 1
                or frozen['files']['kernel-manifest.json'] != LAN.sha256(kernel_path)
                or (frozen['sequence'], frozen['release']) != (kernel['sequence'], kernel['kernel_release'])
                or frozen['public_key_sha256'] != LAN.sha256(paths.keys / 'public-key.pem')
                or kernel['public_key_sha256'] != frozen['public_key_sha256']):
            raise ValueError('Published rollback kernel manifest changed')
        if receipt['schema'] == RECEIPT_SCHEMA and (
                receipt['validation']['public_key_sha256'] != frozen['public_key_sha256']
                or receipt['reviewed_apks'] != frozen.get('reviewed_apks', {})):
            raise ValueError('Local receipt disagrees with the published release')
        for view, kind in STAGES:
            root = target / view
            files = GUARD.snapshot_hashes(root)
            if files != receipt['stages'][kind]['files']:
                raise ValueError(f'Published rollback snapshot changed: {view}')
            views.verify_view(paths, root, view, hashes=files)
            expected.update({view + '/' + p: sha for p, sha in files.items()})
        if receipt['schema'] == RECEIPT_SCHEMA:
            userspace = read_json(target / 'current/manifest.json')
            if receipt['reused_published_apks'] != userspace.get('reused_published_apks', {}):
                raise ValueError('Local receipt disagrees with the published reuse records')
        check_tree(target)
        if GUARD.snapshot_hashes(target) != expected:
            raise ValueError('Published rollback batch changed during verification')
        if previous != history.active_target(public) or LAN.sha256(receipt_path) != receipt_sha:
            raise ValueError('Active release or receipt changed during rollback')
        release_aliases(public, initialize=True)
        (link or atomic_link)(public / 'active', target.relative_to(public))
        sync_directory(public)
        return dict(status='rolled-back', active='releases/' + release,
                    repository_checks='passed', preflight='not_run')
