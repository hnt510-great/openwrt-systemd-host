"""Decisions about same-version APKs using temporary local diagnostics."""
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


@contextmanager
def diagnostic_keys(paths):
    """The analyzer hashes the whole trust directory. Give it only the release public key."""
    with tempfile.TemporaryDirectory(prefix='native-diagnosis-') as tmp:
        shutil.copyfile(paths.keys / 'public-key.pem', Path(tmp) / 'public-key.pem')
        yield Path(tmp)


def reusable_apk(apk, keys, previous, candidate, expected, digest, *, frozen,
                 verify, sha256, diagnose):
    """Only the incremental userspace view may reuse an active signed ADB stream."""
    if frozen or not expected or digest == expected or previous is None or not previous.is_file():
        return None
    try:
        verify(apk, keys, [previous, candidate])
        if (sha256(previous) != expected or sha256(candidate) != digest
                or not diagnose.adb_streams_identical(previous, candidate)):
            return None
    except (OSError, subprocess.CalledProcessError):
        return None
    return dict(candidate_sha256=digest, selected_sha256=expected,
                reason='identical_adb_stream_outer_framing_only')


def classify(paths, previous, candidate, label, expected, *, snapshot=None, destination=None):
    """Keep the classifier's exact report identity, including active snapshot context."""
    from native_build.release.common import LAN

    context = None
    if snapshot:
        context = dict(baseline_snapshot=str(snapshot), destination=str(destination))
    with diagnostic_keys(paths) as keys:
        entry, _ = LAN.ALLOCATE.classify(previous, candidate, label, paths.apk,
                                          keys_dir=keys, context=context)
    if entry['old_sha256'] != expected:
        raise ValueError(f'Historical APK differs from its manifest: {previous.name}')
    if Path(label).name != f"{entry['name']}-{entry['version']}.apk":
        raise ValueError(f'APK identity differs from filename: {label}')
    return entry


def evidence(entry):
    """The public diagnostic intentionally omits temporary paths and key material."""
    fields = ('name', 'version', 'old_sha256', 'new_sha256', 'report_sha256', 'snapshot', 'verdict', 'decision')
    result = {key: entry[key] for key in fields if key in entry}
    result['signatures_verified'] = bool(entry.get('trust', {}).get('verified'))
    return result


def verify_rebuild(paths, candidate, rebuilt, name, versions):
    """Bind a rebuilt file to the reviewed payload, package aliases and batch pins."""
    from native_build.release.common import LAN

    diagnose = LAN.ALLOCATE.DIAGNOSE
    with diagnostic_keys(paths) as keys:
        report = diagnose.diagnose(candidate, rebuilt, apk=paths.apk, keys_dir=keys)
    if not report.trust.get('verified'):
        raise ValueError(f'{name}: post-allocation signature verification failed')
    old, new = (diagnose.adbdump(paths.apk, path) for path in (candidate, rebuilt))
    before, after = versions[name]
    if any(meta['info']['name'] != name or meta['info']['version'] != version
           for meta, version in ((old, before), (new, after))):
        raise ValueError(f'{name}: unexpected post-allocation APK identity')

    def pin(dep):
        package, _, version = dep.partition('=')
        if package in versions and versions[package][0] == version:
            return package + '=' + versions[package][1]
        return dep

    old_deps = old['info'].get('depends', [])
    new_deps = new['info'].get('depends', [])
    # A dependency may stay pinned or move to exactly its co-allocated version.
    remaining = list(new_deps)
    for dep in old_deps:
        expected = dep if dep in remaining else pin(dep)
        if expected not in remaining:
            raise ValueError(f'{name}: unexpected post-allocation dependency change: {dep}')
        remaining.remove(expected)
    if remaining:
        raise ValueError(f'{name}: unexpected post-allocation dependencies: {remaining}')

    # FormatProvides gives ordinary package aliases the producer's exact
    # version. Virtual names, ELF capabilities and unrelated pins stay fixed.
    def alias(value):
        package, _, version = value.partition('=')
        if version == before and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9+._-]*', package):
            return f'{package}={after}'
        return value

    provides = old['info'].get('provides', [])
    actual = new['info'].get('provides', [])
    if provides != actual and sorted(map(alias, provides)) != sorted(actual):
        raise ValueError(f'{name}: unexpected post-allocation provides: {provides} -> {actual}')
    for meta in (old, new):
        meta['info'].pop('depends', None)
        meta['info'].pop('provides', None)
        meta['info'].pop('version')
    findings, changed = diagnose.compare_metadata(old, new)
    unexpected = [f'{f.path}: {f.detail}' for f in findings if f.code != 'mtime_changed']
    # File hashes are stricter than the diagnostic verdict: even a timestamp
    # embedded in the payload needs a fresh review, unlike a file's mtime.
    inventory = f'usr/lib/apk/packages/{name}.elf.json'
    for path in changed:
        if path == inventory and inventory_version_only(paths, candidate, rebuilt, path, before, after):
            continue
        unexpected.append(path)
    if unexpected:
        raise ValueError(f'{name}: post-allocation drift beyond the reviewed change: '
                         + ', '.join(unexpected) + f' (diagnosis {report.report_sha256()})')
    return report.new_sha256


def inventory_version_only(paths, candidate, rebuilt, path, before, after):
    from native_build.release.common import LAN, read_json

    with tempfile.TemporaryDirectory(prefix='native-inventory-') as tmp:
        records = []
        for i, (apk, version) in enumerate(((candidate, before), (rebuilt, after))):
            directory = Path(tmp) / str(i)
            directory.mkdir()
            LAN.DIAGNOSE.extract(paths.apk, apk, directory, keys_dir=paths.keys)
            inventory = directory / path
            if inventory.resolve() != inventory or not inventory.is_file():
                return False
            record = read_json(inventory)
            if record.pop('version', None) != version:
                return False
            records.append(record)
        return records[0] == records[1]
