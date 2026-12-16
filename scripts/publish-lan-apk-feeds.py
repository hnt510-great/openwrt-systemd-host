#!/usr/bin/env python3
"""Publish signed native-systemd/glibc APK feeds, optionally incrementally."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime
import errno
import fcntl
import hashlib
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import pickle
import re
import shutil
import subprocess
import sys
import tempfile

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from native_build.apk import compare_apk_versions
from native_build.release.abi import DIAGNOSE, ELF, inspect_symbols, validate_symbols
from native_build.release.diagnosis import reusable_apk

SCHEMA_VERSION = 4

_ucode_spec = importlib.util.spec_from_file_location(
    'publish_ucode_abi', Path(__file__).with_name('ucode-abi.py'))
UCODE = importlib.util.module_from_spec(_ucode_spec)
_ucode_spec.loader.exec_module(UCODE)
_guard_spec = importlib.util.spec_from_file_location(
    'lan_upgrade_preflight', Path(__file__).with_name('apk-upgrade-preflight.py'))
GUARD = importlib.util.module_from_spec(_guard_spec)
_guard_spec.loader.exec_module(GUARD)
_allocate_spec = importlib.util.spec_from_file_location(
    'publish_allocate_rebuilds', Path(__file__).with_name('allocate-rebuild-releases.py'))
ALLOCATE = importlib.util.module_from_spec(_allocate_spec)
_allocate_spec.loader.exec_module(ALLOCATE)
DIAGNOSE_LIMIT = 8


class SameVersionRebuildError(ValueError):
    """Published identities whose rebuilt bytes changed; entries feed the allocator."""

    def __init__(self, message, entries, snapshot=None):
        super().__init__(message)
        self.entries = entries
        self.snapshot = snapshot


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def is_custom_origin(origin):
    return origin.startswith(('feeds/base/custom/', 'package/custom/', 'feeds/custom/'))


def dump_index(apk, index):
    result = json.loads(subprocess.check_output(
        [str(apk), 'adbdump', '--format', 'json', str(index)]))
    if 'info' not in result:
        result.setdefault('packages', [])
    return result


def dump_indexes(apk, paths):
    """Read metadata in bounded batches, preserving APK's input/output order."""
    paths = list(paths)

    def read(batch):
        output = subprocess.check_output(
            [str(apk), 'adbdump', '--format', 'json', *map(str, batch)], encoding='utf-8')
        decoder = json.JSONDecoder()
        offset = 0
        results = []
        for path in batch:
            while offset < len(output) and output[offset].isspace():
                offset += 1
            result, offset = decoder.raw_decode(output, offset)
            if 'info' not in result:
                result.setdefault('packages', [])
            results.append((path, result))
        if output[offset:].strip():
            raise ValueError('Unexpected extra APK metadata in adbdump output')
        return results

    with ThreadPoolExecutor(max_workers=4) as workers:
        # Limit both outstanding commands and buffered metadata. Consume results
        # in source order so duplicate selection and diagnostics stay stable.
        for start in range(0, len(paths), 128):
            batches = [paths[i:i + 32] for i in range(start, min(start + 128, len(paths)), 32)]
            for results in workers.map(read, batches):
                yield from results


def same_version_rebuild_error(apk, previous, payload, paths, keys_dir=None,
                               snapshot=None, destination=None):
    """Name every same-version rebuild, classify it and explain the first few."""
    lines = ['Published APK changed without a new version; bump PKG_RELEASE: ' + ', '.join(paths)]
    raw_entries = []
    context = {'baseline_snapshot': snapshot, 'destination': destination}
    for number, path in enumerate(paths):
        try:
            entry, report = ALLOCATE.classify(
                previous / path, payload / path, path, apk,
                keys_dir=keys_dir, context=context)
            if number < DIAGNOSE_LIMIT:
                lines.append(DIAGNOSE.format_report(report, label=path))
        except Exception as error:  # Diagnosis must never hide the publication error.
            entry = {'path': path, 'name': None, 'version': None, 'verdict': 'unknown',
                     'so_changed': False, 'so_removed': [], 'so_added': []}
            lines.append(f'{path}: diagnosis failed: {error}')
        raw_entries.append(entry)
    try:
        entries = ALLOCATE.deduplicate_entries(raw_entries)
    except ValueError as error:
        lines.append(f'Conflicting candidate digests: {error}')
        entries = raw_entries
    if len(paths) > DIAGNOSE_LIMIT:
        lines.append(f'{len(paths) - DIAGNOSE_LIMIT} more not shown in detail; run '
                     'scripts/diagnose-apk-rebuild.py REPOSITORY/FILE.apk')
    lines.append('Allocate releases with scripts/allocate-rebuild-releases.py, or rerun '
                 'build-and-publish.py with --allocate-rebuilds')
    return SameVersionRebuildError('\n'.join(lines), entries, snapshot=snapshot)


def verify(apk, keys, files):
    if files:
        subprocess.run([str(apk), 'verify', '--keys-dir', str(keys), *map(str, files)],
                       check=True, capture_output=True)


def index_repository(apk, tree, keys, repo, changed=None, allow_empty=False):
    packages = sorted(repo.glob('*.apk'))
    if not packages and not allow_empty:
        raise ValueError(f'No APKs in {repo}')
    verify(apk, keys, packages if changed is None else changed)
    # Unlink an index reused from an older snapshot before mkndx writes it.
    index = repo / 'packages.adb'
    index.unlink(missing_ok=True)
    subprocess.run([str(apk), 'mkndx', '--keys-dir', str(keys),
                    '--sign-key', str(tree / 'private-key.pem'),
                    # apk 3 cannot read a completely empty ADB root object.
                    *(['--description', 'OpenWrt empty ABI userspace view'] if not packages else []),
                    '--output', str(index), *map(str, packages)],
                   check=True, capture_output=True)
    verify(apk, keys, [index])
    return dump_index(apk, index)


def package_filename(info):
    filename = f'{info["name"]}-{info["version"]}.apk'
    if Path(filename).name != filename:
        raise ValueError(f'Invalid package filename: {filename}')
    return filename


def ucode_related(info):
    return (info['name'] == 'ucode' or info['name'].startswith('ucode-mod-')
            or re.fullmatch(r'libucode[0-9]+', info['name']) is not None
            or any(re.match(r'^(?:libucode[0-9]*|ucode|ucode-abi)(?:[<>=~]|$)', dep)
                   for dep in info.get('depends', []))
            or any((path.startswith('/usr/lib/ucode/') and path.endswith('.so'))
                   or any(lib.startswith('libucode.so.') for lib in item['needed'])
                   for path, item in info.get('elf', {}).get('files', {}).items()))


def newest_packages(apk, entries):
    selected = {}
    for repo, info in entries:
        name = info['name']
        previous = selected.get(name)
        if not previous or compare_apk_versions(apk, previous[1]['version'], info['version']) == '<':
            selected[name] = (repo, info)
    return selected


def inspect_package(apk, keys, package, root, info):
    root.mkdir(parents=True)
    DIAGNOSE.extract(apk, package, root, keys_dir=keys)
    inventory = ELF.inspect(root)
    inventory.update(package=info['name'], version=info['version'])
    return {**info, 'elf': inventory}


def inspect_newest(apk, keys, payload, indexes, work):
    """Choose by full package name before checking for any kind of ABI usage."""
    selected = newest_packages(apk, ((repo, info) for repo, index in indexes.items()
                                     for info in index['packages'] if userspace_package(info)))

    def inspect(name):
        repo, info = selected[name]
        return inspect_package(apk, keys, payload / repo / package_filename(info),
                               work / 'elf-abi-check' / name, info)

    names = sorted(selected)
    return dict(zip(names, forked_map(inspect, names)))


def ucode_provider(interpreter):
    if not interpreter:
        raise ValueError('ucode ABI preflight: missing interpreter provider')
    providers = [value.split('=', 1)[1] for value in interpreter.get('provides', [])
                 if re.fullmatch(r'ucode-abi=[0-9]+', value)]
    if len(providers) != 1:
        raise ValueError('ucode ABI preflight: rebuild ucode with its ucode-abi provider '
                         'and bump PKG_RELEASE')
    return providers[0]


def check_ucode_record(root, info, abi=None):
    name = info['name']
    dependencies = info.get('depends', [])
    locks = [dep for dep in dependencies if dep.startswith('ucode-abi=')]
    if abi is None:
        # A newly offered older package must carry its own valid lock. Its
        # interpreter is selected separately by APK, not forced to today's ABI.
        abi = locks[0].split('=', 1)[1] if locks else ''
        if name == 'ucode':
            abi = ucode_provider(info)
    required = UCODE.requirements(root, name, abi)
    if locks and locks != [f'ucode-abi={abi}']:
        raise ValueError(f'ucode ABI preflight: {name} has incompatible lock {locks}; '
                         'rebuild and bump PKG_RELEASE')
    if any(dep not in dependencies for dep in required):
        raise ValueError(f'ucode ABI preflight: {name} lacks {required}; '
                         'rebuild and bump PKG_RELEASE')
    return bool(required) or name == 'ucode'


def validate_ucode_abi(apk, keys, payload, indexes, work, *, records=None):
    """Check declarations and actual module/NEEDED usage in the same newest payloads."""
    if records is not None:
        return check_ucode_records(records, work)
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        return check_ucode_records(inspect_newest(apk, keys, payload, indexes, Path(tmp)), Path(tmp))


def check_ucode_records(records, work):
    selected = {name: record for name, record in records.items() if ucode_related(record)}
    if not selected:
        return None
    abi = ucode_provider(selected.get('ucode'))
    checked = [name for name, info in sorted(selected.items())
               if check_ucode_record(work / 'elf-abi-check' / name, info, abi)]
    return {'abi': abi, 'packages': checked}


LINUX_PREFIXES = ('linux-image-', 'linux-base-', 'linux-binary-', 'linux-modules-', 'linux-headers-')


def kernel_channel_package(info):
    """Packages that belong to the kernel channel rather than userspace feeds.

    Kernel images, headers and their metapackages are installed side by side
    from the kernel channel. Since kernel packages carry their own modules,
    kmod-* are kernel-independent configuration packages and stay in the
    userspace feeds; only legacy per-generation payloads and the trackers that
    pinned them (to a payload or an exact kernel ABI) are excluded.
    """
    name = info['name']
    if name in ('kernel', 'kernel-dev-headers') or name.startswith((*LINUX_PREFIXES, 'kernel-dev-headers-')):
        return True
    return name.startswith('kmod-') and ('-owrt-' in name or any(
        '-owrt-' in dep or re.match(r'^kernel(?:[<>=~]|$)', dep) for dep in info.get('depends', [])))


def userspace_package(info):
    """Use the same exclusion for historical generation payloads as the publisher."""
    return not kernel_channel_package(info) and not historical_payload(package_filename(info))


def historical_payload(filename):
    return '-owrt-' in filename and filename.startswith(('linux-image-', 'kmod-', 'kernel-dev-headers-'))


def retired_amd64_apks(previous, candidate):
    """Exclude obsolete driver configurations and their old consumers at cutover."""
    def retired(name):
        return name.startswith('kmod-') or name in {
            'kernel', 'kernel-dev-headers', 'linux-image-openwrt', 'mac80211-uapi-headers'}

    def legacy_deps(info):
        return any(retired(re.split('[<>=~]', dep, maxsplit=1)[0]) for dep in info.get('depends', []))

    available = {p['name'] for p in candidate if not retired(p['name']) and not legacy_deps(p)}
    removed = set()
    for info in previous:
        name = info['name']
        if retired(name):
            removed.add(package_filename(info))
        elif legacy_deps(info):
            if name not in available:
                raise ValueError(f'Missing amd64 replacement for {name}')
            removed.add(package_filename(info))
    return removed


WORKERS = min(8, os.cpu_count() or 1)


def forked_map(function, items, workers=WORKERS):
    """Ordered map over forked worker processes for CPU-bound Python checks.

    Children inherit ``function`` and ``items`` through fork, so neither is
    pickled (this importlib-loaded module cannot be pickled by reference);
    only results and exceptions travel back. Results keep input order and the
    first failure in input order is raised, exactly as a serial loop would.
    """
    items = list(items)
    count = min(workers, len(items))
    if count < 2:
        return [function(item) for item in items]
    context = multiprocessing.get_context('fork')

    def worker(indices, connection):
        outcomes = []
        for index in indices:
            try:
                outcomes.append((index, True, function(items[index])))
            except BaseException as error:
                try:
                    pickle.dumps(error)
                except Exception:
                    error = RuntimeError(f'{type(error).__name__}: {error}')
                outcomes.append((index, False, error))
                break
        connection.send(outcomes)
        connection.close()

    processes = []
    try:
        for offset in range(count):
            receiver, sender = context.Pipe(duplex=False)
            process = context.Process(target=worker, args=(range(offset, len(items), count), sender))
            process.start()
            sender.close()
            processes.append((process, receiver))
        results = [None] * len(items)
        failures = []
        for process, receiver in processes:
            try:
                outcomes = receiver.recv()
            except EOFError:
                outcomes = []
                failures.append((-1, RuntimeError('Parallel check worker exited unexpectedly')))
            process.join()
            if process.exitcode:
                failures.append((-1, RuntimeError(f'Parallel check worker failed: {process.exitcode}')))
            for index, success, value in outcomes:
                if success:
                    results[index] = value
                else:
                    failures.append((index, value))
        if failures:
            raise min(failures, key=lambda failure: failure[0])[1]
        return results
    finally:
        for process, receiver in processes:
            receiver.close()
            if process.is_alive():
                process.terminate()
            process.join()


def validate_alternatives(pool, alternatives, capabilities):
    """Each migration alternative rebuilds a full ELF context; check in parallel."""
    def check(key):
        name, version = key
        record = alternatives[name][version]
        inventories = {key: item['elf'] for key, item in pool.items()}
        for dependency in record.get('depends', []):
            match = re.fullmatch(r'([^=<>~]+)=(.+)', dependency)
            if match:
                provider = alternatives.get(match[1], {}).get(match[2])
                if provider:
                    inventories['selected#' + match[1]] = provider['elf']
        inventories['selected#' + name] = record['elf']
        ELF.validate_record(name, record, ELF.Context(inventories), capabilities)

    forked_map(check, [(name, version) for name, versions in alternatives.items()
                       for version in versions])


def simulated_selection(output, request, identities):
    """Bind the complete empty-root add simulation to the signed package identities."""
    rows = re.findall(r'^\(\s*\d+/\d+\)\s+Installing\s+(\S+)\s+\(([^)]+)\)$', output, re.M)
    summary = re.search(r'^OK: .* in (\d+) packages?$', output, re.M)
    if (not summary or int(summary[1]) != len(rows) or len(dict(rows)) != len(rows)
            or request[:2] not in rows or identities.get(request[:2]) != request[:3]
            or any(row not in identities for row in rows)):
        raise ValueError(f'Incomplete APK simulation for {request[0]}={request[1]}')
    return tuple(identities[row] for row in rows)


def validate_installability(apk, keys, indexes, requests, *, identities=None):
    """Check each offered APK against the signed view without installed fallbacks."""
    with tempfile.TemporaryDirectory(prefix='apk-feed-solve-') as work:
        root = Path(work)
        (root / 'lib/apk/db').mkdir(parents=True)
        (root / 'etc/apk').mkdir(parents=True)
        (root / 'lib/apk/db/installed').touch()
        (root / 'etc/apk/world').touch()
        command = [str(apk), '--root', work, '--arch', 'x86_64',
                   '--keys-dir', str(keys.resolve()), '--no-cache', '--no-network',
                   '--no-logfile', '--repositories-file', '/dev/null']
        for index in sorted(set(indexes)):
            command += ['--repository', index.resolve().as_uri()]
        command += ['add', '--simulate', '--no-scripts']

        def check(item):
            name, version, identity, origin = item
            pin = '><' + GUARD.apk_identity(identity)
            result = subprocess.run([*command, name + pin], capture_output=True, text=True)
            if result.returncode:
                return f'{name}={version} ({origin}): {result.stderr.strip() or result.stdout.strip()}'
            if identities is not None:
                return simulated_selection(result.stdout, item, identities)

        requests = sorted(set(requests))
        results = forked_map(check, requests)
        failures = [result for result in results if isinstance(result, str)]
        if failures:
            raise ValueError('APK repository has unsatisfiable packages:\n' + '\n'.join(failures))
        if identities is not None:
            return {request[:3]: result for request, result in zip(requests, results)}


def validate_snapshot_installability(apk, keys, userspace, kernel=None, *, selections=False):
    """Request each identity separately, including retained kernel generations."""
    root = Path(userspace)
    unified = root / 'packages.adb'
    indexes = [unified] if unified.is_file() else sorted(root.glob('*/packages.adb'))
    if not indexes:
        raise ValueError(f'No signed indices found in {userspace}')
    if kernel:
        kernel_indexes = sorted(Path(kernel).rglob('packages.adb'))
        if not kernel_indexes:
            raise ValueError(f'No signed kernel indices found in {kernel}')
        indexes.extend(kernel_indexes)
    verify(apk, keys, indexes)
    requests = [(info['name'], info['version'], info['hashes'], info.get('origin') or index.parent.name)
                for index in indexes for info in dump_index(apk, index)['packages']]
    identities = None
    if selections:
        identities = {}
        for item in requests:
            if identities.setdefault(item[:2], item[:3]) != item[:3]:
                raise ValueError(f'Ambiguous signed APK identity: {item[0]}={item[1]}')
    return validate_installability(apk, keys, indexes, requests, identities=identities)


def validate_repository_abi(apk, keys, payload, indexes, work, *, native=False, kernel=None, previous=None):
    records = inspect_newest(apk, keys, payload, indexes, work)
    ucode = validate_ucode_abi(apk, keys, payload, indexes, work, records=records)
    elf = validate_elf_abi(apk, keys, payload, indexes, work, native=native,
                           records=records, kernel=kernel, previous=previous)
    return {'ucode_abi': ucode, 'elf_abi': elf}


def validate_native_selection(apk, keys, payload, kernel, previous, work, records, older):
    """Use the same signed solutions for installability, ELF contracts and symbols."""
    solutions = validate_snapshot_installability(apk, keys, payload, kernel, selections=True)
    packages = {}
    roots = {}
    for record in [*records.values(), *older.values()]:
        name, version = record['name'], record['version']
        key = name, version, record['hashes']
        if key not in solutions:
            raise ValueError(f'No signed APK solution for {name}={version}')
        packages[key] = record
        roots[key] = (work / 'elf-alternative-check' / name / version if (name, version) in older
                      else work / 'elf-abi-check' / name)

    baseline = {}
    if previous:
        baseline = validate_snapshot_installability(apk, keys, previous / 'current',
                                                     previous / 'kernel-upgrades', selections=True)
        # Retired providers still belong to the old lookup scope. All other
        # signed identities reuse the candidate extraction.
        repo = previous / 'current/native'
        for info in dump_index(apk, repo / 'packages.adb')['packages']:
            key = info['name'], info['version'], info['hashes']
            if key not in packages:
                roots[key] = work / 'elf-previous' / package_filename(info)
                packages[key] = inspect_package(apk, keys, repo / package_filename(info), roots[key], info)

    def inspect(key):
        return inspect_symbols(roots[key], packages[key]['elf'])

    objects = [key for key, record in packages.items() if record['elf']['files']]
    symbols = dict(zip(objects, forked_map(inspect, objects)))
    latest = {name: record['version'] for name, record in records.items()}
    return validate_symbols(packages, symbols, solutions, baseline, latest)


def validate_elf_abi(apk, keys, payload, indexes, work, *, native=False, records=None, kernel=None, previous=None):
    """Inspect native identities or the historical publisher's migration set."""
    if records is None:
        records = inspect_newest(apk, keys, payload, indexes, work)
    inventory_errors = []
    ledger = {} if native else ELF.migration_releases()

    def check_inventory(root, inventory, name, version):
        if not inventory['files']:
            return
        stamp = root / 'usr/lib/apk/packages' / (name + '.elf.json')
        try:
            valid = stamp.exists() and json.loads(stamp.read_text()) == inventory
        except (ValueError, UnicodeError):
            valid = False
        if not valid:
            migration = next((e['after'] for e in ledger.get(name, []) if e['before'] == version), None)
            action = ('rebuild using allocated migration release ' + migration if migration else
                      'bump release and rebuild')
            inventory_errors.append(f'{name}-{version}: missing/stale ELF inventory; {action}')

    for name, info in records.items():
        check_inventory(work / 'elf-abi-check' / name, info['elf'], name, info['version'])
    alternatives = {}
    wanted = {}
    for repo, index in indexes.items():
        for info in index['packages']:
            name, version = info['name'], info['version']
            if name not in records or version == records[name]['version']:
                continue
            if native or any(e['after'] == version for e in ledger.get(name, [])):
                wanted.setdefault((name, version), (repo, info))

    def inspect_older(entry):
        repo, info = entry
        return inspect_package(apk, keys, payload / repo / package_filename(info),
                               work / 'elf-alternative-check' / info['name'] / info['version'], info)

    checked = dict(zip(wanted, forked_map(inspect_older, wanted.values())))
    for (name, version), record in checked.items():
        check_inventory(work / 'elf-alternative-check' / name / version, record['elf'], name, version)
        if not native:
            alternatives.setdefault(name, {})[version] = record
        elif ucode_related(record):
            check_ucode_record(work / 'elf-alternative-check' / name / version, record)
    if inventory_errors:
        raise ValueError('ELF ABI preflight: ' + str(len(inventory_errors)) +
                         ' packages need rebuilding:\n  ' + '\n  '.join(inventory_errors) +
                         '\nIncremental feeds retain packages even when excluded from .config. '
                         'Rebuild them with CONFIG_PACKAGE_<name>=m; do not reuse a published identity.')
    if native:
        retained = validate_native_selection(apk, keys, payload, kernel, previous, work, records, checked)
        # Preserve the latest-by-name manifest used by device preflight.
        report = dict(schema=ELF.SCHEMA, packages=len(records),
                      elf_files=sum(len(r['elf']['files']) for r in records.values()))
        if retained:
            report['retained_incompatibilities'] = retained
    else:
        report = ELF.validate(records)
    report['package_info'] = {name: {k: record.get(k, [] if k in ('depends', 'provides') else '')
                                    for k in ('name', 'version', 'hashes', 'depends', 'provides')}
                              for name, record in records.items()}
    report['alternatives'] = alternatives
    # Legacy migration pairs may use an older SONAME together. This pool
    # checks their contracts, not a simultaneous installation of all versions.
    pool = dict(records)
    for name, versions in report['alternatives'].items():
        for version, record in versions.items():
            pool[name + '#' + version] = record
    capabilities = {value.split('=', 1)[0] for record in pool.values()
                    for value in record.get('provides', [])}
    validate_alternatives(pool, report['alternatives'], capabilities)
    report['migration'] = {n: entries for n, entries in ledger.items() if n in records}
    report['inventories'] = {name: record['elf'] for name, record in records.items()
                             if record['elf']['files']}
    return report


def link_file(source, destination):
    destination.unlink(missing_ok=True)
    try:
        os.link(source, destination)
    except OSError as error:
        # Retained snapshots may belong to a different publishing user;
        # protected_hardlinks then forbids linking otherwise readable files.
        if error.errno not in (errno.EPERM, errno.EXDEV, errno.EOPNOTSUPP, errno.EMLINK):
            raise
        shutil.copyfile(source, destination)
        destination.chmod(0o644)


def copy_retained(source, destination):
    """A write to a native candidate must never change an active or archived inode."""
    # copyfile can use copy_file_range with copy-on-write on supporting filesystems.
    # Leave the target's SELinux label intact.
    shutil.copyfile(source, destination)
    Path(destination).chmod(0o644)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='JSON defaults for this LAN server')
    parser.add_argument('--kernel', help='Override automatic build kernel APK version detection')
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--base-url', help='LAN HTTP origin, including port')
    parser.add_argument('--source-root', type=Path, help='Build output checkout; defaults to this tree')
    parser.add_argument('--incremental', action='store_true',
                        help='Publish new/changed APKs; retain previously published packages')
    parser.add_argument('--dry-run', action='store_true',
                        help='Stage and verify changes without switching the active feed')
    parser.add_argument('--kernel-upgrade-view', action='store_true',
                        help='Keep new kernel packages in the independent kernel channel')
    args = parser.parse_args()
    defaults = json.loads(args.config.read_text()) if args.config else {}
    args.kernel = args.kernel or defaults.get('kernel')
    args.base_url = args.base_url or defaults.get('base_url')
    args.destination = args.destination or Path(defaults.get('destination', '/srv/openwrt-feeds'))
    args.configured_destination = bool(defaults.get('destination') and
                                       Path(defaults['destination']).resolve() == args.destination.resolve())
    if args.kernel and not re.fullmatch(r'[A-Za-z0-9._~+-]+', args.kernel):
        parser.error('--kernel or config.kernel must specify an exact kernel version')
    if not args.base_url or '\n' in args.base_url:
        parser.error('--base-url or config.base_url is required')
    return args


def detect_kernel(source_root, apk):
    """Use build metadata, cross-checking any available kernel APK metadata."""
    version_file = source_root / 'staging_dir/target-x86_64_glibc/kernel.version'
    version = version_file.read_text().strip() if version_file.exists() else None
    packages = sorted((source_root / 'bin/systemd/targets/x86/64-glibc/packages').glob('kernel-*.apk'))
    if len(packages) > 1:
        raise ValueError('Multiple kernel APKs in build output; finish/resolve the build first')
    if packages:
        info = dump_index(apk, packages[0])['info']
        if info['name'] != 'kernel':
            raise ValueError('Expected kernel APK metadata')
        if version and version != info['version']:
            raise ValueError('Build kernel.version does not match kernel APK; finish the build first')
        version = info['version']
    if not version or not re.fullmatch(r'[A-Za-z0-9._~+-]+', version):
        raise ValueError('Cannot detect build kernel ABI; build the kernel or specify --kernel')
    return version


def point_current(public, snapshot):
    """Kernel-independent routers follow public/current (Debian/Fedora style)."""
    current = public / 'current'
    previous = os.readlink(current) if current.is_symlink() else None
    temporary = public / '.current.new'
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(Path('snapshots') / Path(snapshot).name)
    os.replace(temporary, current)
    return previous


def validate_expected_apks(apk, expected, indexes, hashes):
    """Prove the signed indexes contain each current APK and no newer rival."""
    candidates = {}
    for repo, index in indexes.items():
        for info in index['packages']:
            candidates.setdefault(info['name'], []).append((repo, info))
    compared = {}
    for path, (name, version, arch) in expected.items():
        digest = hashes.get(path)
        entries = candidates.get(name, ())
        if not digest or not any(
                f'{repo}/{package_filename(info)}' == path
                and (info['version'], info['arch']) == (version, arch)
                for repo, info in entries):
            raise ValueError(f'Expected rolling APK is missing from the signed index: {path}')
        for repo, info in entries:
            other_version = info['version']
            if version == other_version:
                order = '='
            else:
                key = (version, other_version)
                if key not in compared:
                    compared[key] = subprocess.check_output(
                        [str(apk), 'version', '--test', version, other_version], text=True).strip()
                order = compared[key]
            other = f'{repo}/{package_filename(info)}'
            if order == '<':
                raise ValueError(f'Newer retained or staged APK supersedes {path}: {other}')
            if order == '=' and hashes.get(other) != digest:
                raise ValueError(f'Conflicting APK with the same version as {path}: {other}')


def publish(args):
    tree = Path(__file__).resolve().parent.parent
    source_root = (args.source_root or tree).resolve()
    apk = getattr(args, 'host_apk', tree / 'staging_dir/host/bin/apk')
    signing_dir = getattr(args, 'signing_dir', tree)
    native = getattr(args, 'native_repo', None)
    destination = args.destination.resolve()
    stage_only = getattr(args, 'stage_only', False)
    GUARD.require_coordinator(destination, stage_only or args.dry_run,
                              configured=native is not None or getattr(args, 'configured_destination', False))
    kernel_upgrade_view = getattr(args, 'kernel_upgrade_view', False)
    args.kernel = args.kernel or detect_kernel(source_root, apk)
    if native is None:
        sources = [('target', source_root / 'bin/systemd/targets/x86/64-glibc/packages')]
        package_root = source_root / 'bin/systemd/packages/x86_64'
        sources += [(p.name, p) for p in sorted(package_root.iterdir())
                    if p.is_dir() and any(p.glob('*.apk'))]
    else:
        sources = [('native', native)]
    destination.mkdir(parents=True, exist_ok=True)
    public = destination / 'public'
    snapshots = public / 'snapshots'
    aliases = public / 'abi'
    snapshots.mkdir(parents=True, exist_ok=True)
    aliases.mkdir(exist_ok=True)
    with (destination / '.publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = aliases / args.kernel if native is None else public / 'current'
        old = json.loads((previous / 'manifest.json').read_text()) if previous.exists() else None
        key_hash = sha256(signing_dir / 'public-key.pem')
        if native is not None and old and set(old['repositories']) != {'native'}:
            raise ValueError('Native publication requires a separate first-release destination')
        if old and old['signing_key_sha256'] != key_hash:
            raise ValueError('Signing key changed; configure trust before publishing')
        previous_hashes = old.get('apk_files', {}) if old else {}
        retired = set()
        if native and old and args.incremental and getattr(args, 'amd64', False):
            prior = previous / 'native/packages.adb'
            incoming = native / 'packages.adb'
            verify(apk, signing_dir, [prior, incoming])
            retired = retired_amd64_apks(dump_index(apk, prior)['packages'],
                                         dump_index(apk, incoming)['packages'])
        if old and not previous_hashes:
            previous_hashes = {f'{name}/{p.name}': sha256(p)
                               for name in old['repositories']
                               for p in (previous / name).glob('*.apk')}
        immutability_root = previous if old else None
        immutability_hashes = previous_hashes
        current_alias = public / 'current'
        if (args.incremental and kernel_upgrade_view and old is None
                and current_alias.exists() and (current_alias / 'manifest.json').is_file()):
            current_old = json.loads((current_alias / 'manifest.json').read_text())
            if current_old.get('signing_key_sha256') == key_hash:
                immutability_root = current_alias.resolve()
                kernel_paths = set(current_old.get('kernel_packages', {}))
                raw_current = current_old.get('apk_files', {})
                if not raw_current:
                    raw_current = {f'{name}/{p.name}': sha256(p)
                                   for name in current_old.get('repositories', {})
                                   for p in (immutability_root / name).glob('*.apk')}
                immutability_hashes = {path: digest for path, digest in raw_current.items()
                                       if path not in kernel_paths}
        source_files = {}
        repo_packages = []
        kernel_candidates = []
        for name, source in sources:
            packages = sorted(source.glob('*.apk'))
            if not packages and not kernel_upgrade_view:
                if args.incremental and old and name in old['repositories']:
                    continue
                raise ValueError(f'No APKs in {source}')
            repo_packages.append((name, packages))
            if kernel_upgrade_view:
                for package in packages:
                    if historical_payload(package.name):
                        continue
                    if package.name.startswith(('kernel-', 'kmod-', *LINUX_PREFIXES)):
                        kernel_candidates.append(package)
        kernel_channel_paths = set()
        if kernel_candidates:
            # A userspace package literally named "kmod" also has
            # a kmod-<version>.apk filename. Classify package names in
            # bounded batches rather than spawning apk per file.
            for package, metadata in dump_indexes(apk, kernel_candidates):
                if kernel_channel_package(metadata['info']):
                    kernel_channel_paths.add(package)
        for name, packages in repo_packages:
            for package in packages:
                if package in kernel_channel_paths:
                    continue
                # Immutable payloads belong to the multi-generation channel.
                # ABI-specific views retain only their logical trackers, whose
                # exact global kernel dependency this publisher checks below.
                if historical_payload(package.name):
                    continue
                source_files[f'{name}/{package.name}'] = (package, sha256(package))
        changes = sorted(path for path, (_, digest) in source_files.items()
                         if not args.incremental or previous_hashes.get(path) != digest)
        expected = getattr(args, 'expected', None)
        if expected:
            missing = sorted(expected.keys() - source_files.keys())
            if missing:
                raise ValueError('Missing expected staged APKs: ' + ', '.join(missing))
        expected_digests = {path: source_files[path][1] for path in expected or ()}
        origin = args.base_url.rstrip('/')
        baseline_needed = bool(old and old.get('schema_version') != SCHEMA_VERSION)
        if (args.incremental and old and not changes and not retired and not baseline_needed
                and old.get('base_url') == origin
                and (kernel_upgrade_view or old.get('installability_checked'))):
            if expected:
                validate_expected_apks(apk, expected, {
                    name: dump_index(apk, previous / name / 'packages.adb')
                    for name in old['repositories']}, previous_hashes)
            result = {'status': 'unchanged', 'kernel': args.kernel,
                    'snapshot': str(previous.resolve()), 'changed_packages': [],
                    'affected_repositories': [], 'source_files_examined': len(source_files),
                    'alias': str(previous), 'previous': str(previous.resolve())}
            if expected:
                result['expected_digests'] = expected_digests
            return result
        snapshot_name = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        work = Path(tempfile.mkdtemp(prefix='.publish-', dir=destination))
        try:
            payload = work / 'payload'
            payload.mkdir()
            keys = work / 'keys'
            keys.mkdir()
            shutil.copyfile(signing_dir / 'public-key.pem', keys / 'public-key.pem')
            changed_files = {}
            reused_published_apks = {}
            frozen_artifacts = getattr(args, 'frozen_artifacts', False)
            if args.incremental and old:
                retain = copy_retained if native is not None else link_file
                for name in old['repositories']:
                    repo = payload / name
                    repo.mkdir()
                    for package in (previous / name).glob('*.apk'):
                        if package.name in retired:
                            continue
                        retain(package, repo / package.name)
                    old_index = previous / name / 'packages.adb'
                    verify(apk, keys, [old_index])
                    if not retired:
                        retain(old_index, repo / 'packages.adb')
            for name, _ in sources:
                (payload / name).mkdir(exist_ok=True)
            effective_changes = []
            for path in changes:
                source, digest = source_files[path]
                prev_file = (immutability_root / path
                             if (args.incremental and immutability_root is not None) else None)
                reuse = reusable_apk(apk, keys, prev_file, source, immutability_hashes.get(path), digest,
                                     frozen=frozen_artifacts, verify=verify, sha256=sha256, diagnose=DIAGNOSE)
                if reuse:
                    reused_published_apks[path] = reuse
                    source_files[path] = (prev_file, immutability_hashes[path])
                    if expected and path in expected_digests:
                        expected_digests[path] = immutability_hashes[path]
                    continue
                effective_changes.append(path)
                target = payload / path
                # Copy through a new inode so retained snapshots never change.
                temporary = target.with_name('.' + target.name + '.new')
                shutil.copyfile(source, temporary)
                temporary.chmod(0o644)
                if sha256(temporary) != digest:
                    raise ValueError(f'APK changed during publication; finish the build first: {path}')
                os.replace(temporary, target)
                changed_files.setdefault(target.parent.name, []).append(target)
            changes = effective_changes
            indexes = {}
            affected = set()
            for repo in sorted(payload.iterdir()):
                if repo.name in changed_files or not (repo / 'packages.adb').exists():
                    indexes[repo.name] = index_repository(apk, signing_dir, keys, repo,
                                                         changed_files.get(repo.name),
                                                         allow_empty=kernel_upgrade_view)
                    affected.add(repo.name)
                else:
                    indexes[repo.name] = dump_index(apk, repo / 'packages.adb')
            custom_packages = {}
            # Canonical source repositories take precedence over an older
            # projected custom copy, which may have the same version/name.
            for name in (() if native is not None else sorted(indexes, key=lambda name: (name == 'custom', name))):
                for info in indexes[name]['packages']:
                    if is_custom_origin(info.get('origin', '')):
                        filename = package_filename(info)
                        path = f'{name}/{filename}'
                        if name == 'custom' and path not in source_files and filename in custom_packages:
                            continue
                        package = payload / path
                        digest = source_files.get(path, (None, None))[1]
                        digest = digest or previous_hashes.get(path) or sha256(package)
                        earlier = custom_packages.get(filename)
                        if earlier and earlier[1] != digest:
                            raise ValueError(f'Conflicting custom APKs: {filename}')
                        custom_packages[filename] = (package, digest)
            if custom_packages:
                custom_repo = payload / 'custom'
                custom_repo.mkdir(exist_ok=True)
                custom_changes = []
                for filename, (package, digest) in custom_packages.items():
                    target = custom_repo / filename
                    if package == target:
                        continue
                    if target.exists():
                        existing = previous_hashes.get(f'custom/{filename}') or sha256(target)
                        if existing == digest:
                            continue
                        if f'custom/{filename}' in source_files:
                            raise ValueError(f'Conflicting custom APKs: {filename}')
                    link_file(package, target)
                    custom_changes.append(target)
                if custom_changes or 'custom' not in indexes:
                    indexes['custom'] = index_repository(apk, tree, keys, custom_repo, custom_changes)
                    affected.add('custom')
            manifest = {'schema_version': SCHEMA_VERSION, 'kernel': args.kernel,
                        'variant': 'native-systemd-glibc', 'snapshot': snapshot_name,
                        'base_url': origin, 'signing_key_sha256': key_hash,
                        'repositories': {}, 'kernel_packages': {}, 'apk_files': {}}
            kernel_versions = []
            changed_packages = []
            same_version_rebuilds = []
            for name, index in indexes.items():
                repo = payload / name
                for info in index['packages']:
                    filename = package_filename(info)
                    path = f'{name}/{filename}'
                    digest = source_files.get(path, (None, None))[1]
                    if name == 'custom' and filename in custom_packages:
                        digest = custom_packages[filename][1]
                    digest = digest or previous_hashes.get(path) or sha256(repo / filename)
                    manifest['apk_files'][path] = digest
                    if path in changes:
                        changed_packages.append({'repository': name, 'name': info['name'],
                                                 'version': info['version'], 'filename': filename})
                        if path in immutability_hashes and digest != immutability_hashes[path]:
                            same_version_rebuilds.append(path)
                    if info['arch'] not in ('x86_64', 'all', 'noarch'):
                        raise ValueError(f'Wrong architecture: {info["name"]}')
                    dependencies = [d for d in info.get('depends', [])
                                    if re.match(r'^kernel(?:[<>=~]|$)', d)]
                    if any(d != 'kernel=' + args.kernel for d in dependencies):
                        raise ValueError(f'Kernel ABI mismatch: {info["name"]}: {dependencies}')
                    configuration = (kernel_upgrade_view and info['name'].startswith('kmod-') and
                                     any(re.match(r'linux-image-openwrt(?:[<>=~]|$)', dep)
                                         for dep in info.get('depends', [])))
                    if info['name'].startswith('kmod-') and not dependencies and not configuration:
                        raise ValueError(f'Unpinned kmod: {info["name"]}')
                    if info['name'] == 'kernel':
                        kernel_versions.append(info['version'])
                    if info['name'] == 'kernel' or dependencies or (
                            info['name'].startswith('kmod-') and not configuration):
                        manifest['kernel_packages'][path] = digest
                manifest['repositories'][name] = {'packages': len(index['packages']),
                                                  'index_sha256': sha256(repo / 'packages.adb')}
            if kernel_versions != [args.kernel] and not (kernel_upgrade_view and not kernel_versions):
                raise ValueError(f'Expected exactly kernel {args.kernel}, found {kernel_versions}')
            if old:
                for path, digest in old['kernel_packages'].items():
                    if manifest['kernel_packages'].get(path) != digest:
                        raise ValueError(f'Existing ABI package changed or disappeared: {path}')
            if same_version_rebuilds:
                raise same_version_rebuild_error(
                    apk, immutability_root, payload, same_version_rebuilds,
                    keys_dir=keys, snapshot=str(immutability_root.resolve()),
                    destination=str(destination))
            # The native coordinator audits both staged views together, including unchanged runs.
            if native is None or not stage_only:
                manifest.update(validate_repository_abi(apk, keys, payload, indexes, work, native=native is not None))
            if not kernel_upgrade_view:
                validate_snapshot_installability(apk, keys, payload)
                manifest['installability_checked'] = True
            if reused_published_apks:
                manifest['reused_published_apks'] = reused_published_apks
            if expected:
                for path, digest in expected_digests.items():
                    if manifest['apk_files'].get(path) != digest:
                        raise ValueError(f'Expected staged APK digest differs from candidate: {path}')
                validate_expected_apks(apk, expected, indexes, manifest['apk_files'])
            prefix = 'current' if native is not None else f'abi/{args.kernel}'
            urls = [f'{origin}/{prefix}/{name}/packages.adb' for name in indexes]
            (payload / 'repositories.list').write_text(
                '# Local native-systemd/glibc feeds; kernel packages are in kernel-upgrades.\n' +
                ''.join(f'{origin}/current/{name}/packages.adb\n' for name in indexes))
            (payload / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
            for directory in [payload, *payload.iterdir()]:
                if directory.is_dir():
                    directory.chmod(0o755)
            result = {'status': 'dry-run' if args.dry_run else 'published', 'kernel': args.kernel,
                      'snapshot': str(previous.resolve()) if args.dry_run and old else None,
                      'changed_packages': changed_packages, 'affected_repositories': sorted(affected),
                      'same_version_rebuilds': same_version_rebuilds,
                      'baseline_created': baseline_needed, 'source_files_examined': len(source_files),
                      'repositories': urls, 'packages': sum(r['packages'] for r in manifest['repositories'].values()),
                      'kernel_packages': len(manifest['kernel_packages'])}
            if 'ucode_abi' in manifest:
                result['ucode_abi'] = manifest['ucode_abi']
            if reused_published_apks:
                result['reused_published_apks'] = reused_published_apks
            if expected:
                result['expected_digests'] = expected_digests
            if stage_only:
                final = snapshots / snapshot_name
                payload.rename(final)
                result.update(status='prepared', snapshot=str(final), alias=str(previous),
                              previous=str(previous.resolve()) if previous.exists() else None,
                              current=str(public / 'current'),
                              current_previous=(os.readlink(public / 'current')
                                                if (public / 'current').is_symlink() else None))
            elif not args.dry_run:
                final = snapshots / snapshot_name
                payload.rename(final)
                temporary_link = aliases / ('.' + args.kernel + '.new')
                temporary_link.unlink(missing_ok=True)
                temporary_link.symlink_to(Path('../snapshots') / snapshot_name)
                os.replace(temporary_link, previous)
                point_current(public, final)
                result['snapshot'] = str(final)
            return result
        finally:
            shutil.rmtree(work)


def promote(result, destination, receipt):
    GUARD.authorize(destination, result, receipt, 'userspace')
    GUARD.check_alias(result)
    if result['status'] == 'unchanged':
        return result
    alias = Path(result['alias'])
    temporary = alias.with_name('.' + alias.name + '.new')
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(Path('../snapshots') / Path(result['snapshot']).name)
    os.replace(temporary, alias)
    if result.get('current'):
        point_current(Path(result['current']).parent, result['snapshot'])
    return {**result, 'status': 'published'}


def restore_alias(result):
    """Undo only our first pointer if the kernel pointer could not commit."""
    if result['status'] != 'prepared':
        return
    alias = Path(result['alias'])
    current = Path(result['current']) if result.get('current') else None
    if (current and current.is_symlink() and
            current.resolve() == Path(result['snapshot']).resolve()):
        if result.get('current_previous'):
            temporary = current.with_name('.current.rollback')
            temporary.unlink(missing_ok=True)
            temporary.symlink_to(result['current_previous'])
            os.replace(temporary, current)
        else:
            current.unlink()
    if not alias.exists() or alias.resolve() != Path(result['snapshot']).resolve():
        return
    if result['previous'] is None:
        alias.unlink()
        return
    temporary = alias.with_name('.' + alias.name + '.rollback')
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(result['previous'])
    os.replace(temporary, alias)


if __name__ == '__main__':
    try:
        print(json.dumps(publish(parse_args()), indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            output = (error.stdout or b'') + (error.stderr or b'')
            print(output.decode(errors='replace') if output else str(error))
        else:
            print(error)
        raise SystemExit(1)
