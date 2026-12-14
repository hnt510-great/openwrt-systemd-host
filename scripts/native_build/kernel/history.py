"""Read kernel identities without preparing a build or changing the release store."""

import json
from pathlib import Path

from native_build.kernel.decision import same_originals
from native_build.kernel.inputs import validate_input_record


class GenerationConflict(ValueError):
    """No decision is safe until the conflicting manifests are reconciled."""


def manifest_at(path):
    if path.with_name(path.name + '.pending').exists():
        raise GenerationConflict(f'Incomplete kernel transaction: {path}')
    if not path.exists() and not path.is_symlink():
        return {}
    try:
        result = json.loads(path.read_text())
        if (not isinstance(result, dict) or type(result.get('sequence')) is not int
                or not 1 <= result['sequence'] <= 999999):
            raise ValueError('Invalid kernel sequence')
        validate_input_record(result)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise GenerationConflict(f'Invalid kernel manifest {path}: {error}') from error
    return result


def published_history(public, active):
    history = {}
    for path in sorted((public / 'releases').glob('*/kernel-manifest.json')):
        item = manifest_at(path)
        previous = history.setdefault(item['sequence'], item)
        if not same_originals(item, previous):
            raise GenerationConflict(f'Conflicting published kernel history at {path}')
    if active:
        if not same_originals(active, history.setdefault(active['sequence'], active)):
            raise GenerationConflict('Active kernel differs from published history')
    elif (public / 'active').is_symlink():
        raise GenerationConflict('Missing active kernel manifest')
    return history


def reserved_sequences(work, current, *, committing=False):
    """M12 development groups and other layout candidates also own their numbers."""
    others = [work / name / 'kernel-manifest.json' for name in ('kernel', 'kernel-amd64')]
    others.extend((work / 'm12').glob('*-amd64/kernel-manifest.json'))
    reserved = set()
    for path in {current, *others}:
        if path.resolve() != current.resolve() and (other := manifest_at(path)):
            reserved.add(other['sequence'])
        if committing and path.resolve() == current.resolve():
            continue
        if candidate := manifest_at(path.with_name(path.name + '.candidate')):
            reserved.add(candidate['sequence'])
    return reserved


def default_public(tree):
    destination = json.loads((tree / 'configs/lan-apk-feeds.json').read_text())['destination']
    return (tree / Path(destination)).resolve() / 'public'


def check_allocation(public, work, path, sequence, original, *, committing=False):
    """Guard direct Make builds too, including builds without a local manifest."""
    published = published_history(public, manifest_at(public / 'active/kernel-manifest.json'))
    if sequence in reserved_sequences(work, path, committing=committing):
        raise GenerationConflict(f'Kernel generation {sequence} is reserved by another signed group')
    if sequence in published and not same_originals(original, published[sequence]):
        raise GenerationConflict(f'Restore the published kernel originals for sequence {sequence} or use a new sequence')
