"""Read-only publication diagnostics for existing signed inputs."""
from collections import Counter
from contextlib import contextmanager, ExitStack
import subprocess
import tempfile

from native_build.inputs import digest
from native_build.kernel.history import GenerationConflict
from native_build.release import allocation, candidate, history, views
from native_build.release.common import GUARD, LAN, check_tree, policy
from native_build.release.retention import reviewed_apks
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME

EXIT_CODES = {'clear': 0, 'blocked': 1, 'unknown': 2}
UNCHECKED = ['repository_elf_abi', 'repository_ucode_abi', 'snapshot_installability',
             'index_reconstruction', 'signed_view_assembly', 'commit_recheck']
INPUT_ERRORS = (OSError, KeyError, TypeError, AttributeError, RuntimeError, subprocess.CalledProcessError)


def empty_report(bundle=None):
    return dict(schema_version=1, local_status='unknown', preflight='not_run',
                source='artifacts' if bundle else 'workspace', inputs={}, active=None,
                views={view: {'coverage': 'unknown'} for view in history.VIEWS},
                actions={}, blockers=[], missing_inputs=[], unchecked=list(UNCHECKED), packages=[])


def input_hashes(tree, data, paths, bundle, approval):
    repo = bundle / 'packages' if bundle else paths.repo
    result = dict(policy_sha256=digest(policy(data)), public_key_sha256=LAN.sha256(paths.keys / 'public-key.pem'),
                  ledger_sha256=LAN.sha256(tree / allocation.LEDGER),
                  index_sha256=LAN.sha256(repo / 'packages.adb'),
                  producers_sha256=LAN.sha256(repo / PRODUCERS_LEDGER_NAME),
                  kernel_manifest_sha256=LAN.sha256(bundle / 'kernel-manifest.json' if bundle else paths.kernel))
    if bundle:
        result['manifest_sha256'] = LAN.sha256(bundle / 'manifest.json')
    else:
        for label, path in (('retention', paths.work / 'retain-published.json'),
                            ('metadata', paths.work / 'tmp/.packageinfo')):
            result[label + '_sha256'] = LAN.sha256(path) if path.exists() else None
        if approval:
            result['approval_sha256'] = LAN.sha256(approval)
        pending = paths.work / 'release-allocations'
        result['pending_allocations_sha256'] = digest({
            p.name: LAN.sha256(p) for p in sorted(pending.glob('*.apk.json'))})
    return result


@contextmanager
def pinned_history(public):
    state = history.publication_state(public)
    try:
        yield state
    finally:
        if history.publication_state(public) != state:
            raise RuntimeError('Publication aliases or release history changed during diagnosis')


def analyze(tree, data, paths, result, *, bundle, package, approval):
    public = data['destination'] / 'public'
    with pinned_history(public) as state, ExitStack() as stack:
        result['active'] = state['active']
        result['history_sha256'] = digest(state['manifests'])
        result['active_indexes'] = state['indexes']
        if bundle:
            repo = bundle / 'packages'
            initial = input_hashes(tree, data, paths, bundle, approval)
            manifest, kernel, packages = candidate.verify_bundle(paths, bundle)
        else:
            result['unchecked'].append('loose_kernel_assets')
            repo = paths.repo
            kernel, _, verified = stack.enter_context(candidate.workspace(paths, check_assets=False))
            initial = input_hashes(tree, data, paths, bundle, approval)
            allocation.check_rebuilt(tree, paths, repo)
            packages = candidate.select_packages(verified['packages'], public / 'active', reviewed_apks(paths.work))
        result.update(inputs=initial, sequence=kernel['sequence'], release=kernel['kernel_release'])
        history.check_generation(public, kernel)
        prior = history.published_hashes(public)
        rows, entries = views.project(paths, public, repo, kernel, packages, prior, frozen=bool(bundle))
        result['actions'] = dict(Counter(row['action'] for row in rows))
        result['packages'] = [row for row in rows if not package or row['name'] == package]
        for view in history.VIEWS:
            files = views.selected_files(rows, view)
            result['views'][view] = dict(coverage='complete', packages=len(files),
                                         selection_sha256=digest(files))
        for entry in entries:
            result['blockers'].append(dict(name=entry['name'], version=entry['version'],
                                           reason='published_identity_conflict', paths=entry['sources']))
        if entries and not bundle:
            approvals = LAN.ALLOCATE.load_approvals(approval) if approval else None
            options = allocation.plan(tree, data, paths, entries, approvals, prior=prior)
            by_name = {item['name']: item for item in allocation.releases(options)}
            for row in rows:
                if row['action'] == 'conflict':
                    row['allocation'] = by_name[row['name']]
                    if row['track'] != 'userspace':
                        row['next_step'] = 'resolve_with_' + row['track'] + '_producer'
                    elif 'blocked' not in row['allocation']:
                        row['next_step'] = 'preview_allocation'
        if bundle:
            check_tree(bundle)
            files = GUARD.snapshot_hashes(bundle)
            files.pop('manifest.json')
            if files != manifest['files']:
                raise RuntimeError('Frozen files changed during publication diagnosis')
        elif any(LAN.sha256(p['path']) != p['sha256'] for p in verified['packages']):
            raise RuntimeError('Workspace APK changed during publication diagnosis')
        if input_hashes(tree, data, paths, bundle, approval) != initial:
            raise RuntimeError('Publication inputs changed during diagnosis')


def explain_publish(tree, data, paths, *, bundle=None, package=None, approval=None):
    result = empty_report(bundle)
    # Do not honor a build TMPDIR that points inside the development tree.
    previous_tempdir = tempfile.tempdir
    try:
        tempfile.tempdir = '/tmp'
        analyze(tree, data, paths, result, bundle=bundle, package=package, approval=approval)
    except GenerationConflict as error:
        if 'Incomplete' in str(error) or 'Missing' in str(error):
            result['missing_inputs'].append(str(error))
        else:
            result['blockers'].append(dict(reason=str(error)))
    except INPUT_ERRORS as error:
        result['missing_inputs'].append(str(error))
    except ValueError as error:
        result['blockers'].append(dict(reason=str(error)))
    finally:
        tempfile.tempdir = previous_tempdir
    if result['missing_inputs']:
        for view in result['views'].values():
            view['coverage'] = 'unknown'
    else:
        result['local_status'] = 'blocked' if result['blockers'] else 'clear'
    return result
