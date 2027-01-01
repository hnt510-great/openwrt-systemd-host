"""Host-side lifetime of a native recipe's Ninja state.

Only the signed package transaction commits a receipt. The old binary
directory lives outside the source bind for the lifetime of one Make ticket.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import time

from native_build.filesystem import write_text_atomic
from native_build.hashing import sha256_file
from native_build.root.development import development_delta


BINARY_DIRS = ('openwrt-native-build', 'openwrt-build')
CMAKE_DIRS = ('build', 'out/cmake', 'build-openwrt-stock')
FORMAT = 2
INVALID = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _json(data) -> str:
    return json.dumps(data, sort_keys=True, separators=(',', ':'))


def _key(data) -> str:
    return hashlib.sha256(_json(data).encode()).hexdigest()


def _read(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'missing or unsafe record: {path.name}')
    return json.loads(path.read_text())


def _stamp(path: Path) -> list:
    st = path.stat()
    return [path.name, st.st_ino, st.st_mtime_ns, st.st_ctime_ns]


def _tree(root: Path, source=False, binary: str = '') -> str:
    # Hash the actual object tree, including both Ninja logs, before trusting
    # any of it. Source rechecks exclude Make stamps and packaging outputs.
    digest = hashlib.sha256()

    def visit(directory, prefix):
        with os.scandir(directory) as it:
            entries = sorted(it, key=lambda entry: entry.name)
        for entry in entries:
            name = entry.name
            path = prefix + os.fsencode(name)
            if source and path == excluded:
                continue
            if source and not prefix and (name in (*BINARY_DIRS, '.pkgdir')
                    or name.startswith(('ipkg-', 'apk-', '.configured', '.prepared', '.built', '.dep_'))):
                continue
            st = entry.stat(follow_symlinks=False)
            digest.update(path + b'\0')
            digest.update(str(st.st_mode).encode() + b'\0')
            if stat.S_ISLNK(st.st_mode):
                digest.update(os.fsencode(os.readlink(entry.path)) + b'\0')
            elif stat.S_ISREG(st.st_mode):
                digest.update(sha256_file(Path(entry.path)).encode())
            elif stat.S_ISDIR(st.st_mode):
                visit(entry.path, path + b'/')
            else:
                raise ValueError(f'special file: {name}')

    excluded = os.fsencode(binary)
    visit(root, b'')
    return digest.hexdigest()


def _cmake_output(path: Path, subdir: str) -> bool:
    """An upstream directory named build may instead contain source files."""
    if path.resolve() != path:
        return False
    if not path.exists():
        return True
    if not path.is_dir():
        return False
    if not any(path.iterdir()) or (path / '.openwrt-ninja').is_file():
        return True
    cache = path / 'CMakeCache.txt'
    return (cache.is_file() and not cache.is_symlink() and (path / 'build.ninja').is_file()
            and f'CMAKE_CACHEFILE_DIR:INTERNAL=/work/src/{subdir}' in cache.read_text(errors='replace').splitlines())


def _move(binary: Path, ticket: Path, name: str) -> None:
    # A SIGKILL can bypass TemporaryDirectory cleanup. Give native-prune
    # enough evidence to distinguish a moved tree from unrelated files.
    st = binary.stat()
    record = dict(name=name, inode=[st.st_dev, st.st_ino])
    write_text_atomic(ticket / 'ninja-directory.json', _json(record))
    os.rename(binary, ticket / name)


def _reuse(ticket: Path, state: Path, source: Path, binary: Path, current: dict) -> tuple[str, list]:
    if not (source / '.built').is_file():
        return 'new-or-incomplete-build', []
    if not (state / 'ninja.json').is_file():
        return 'no-receipt', []
    receipt = _read(state / 'ninja.json')
    if receipt.pop('checksum') != _key(receipt) or receipt['format'] != FORMAT:
        return 'invalid-receipt', []
    if set(receipt['layouts']) != {'configured', 'produced'}:
        return 'invalid-layout', []
    if (_stamp(source / '.built') != receipt['built'] or not (state / 'published.stamp').is_file()
            or not _read(state / 'objects.json')['current']['complete']):
        return 'incomplete-build', []
    old = receipt['inputs']
    for key in ('source', 'binary', 'prepared', 'configured', 'flags', 'compiler', 'epoch',
                'root', 'requests', 'cache', 'launcher'):
        if old[key] != current[key]:
            return key, []
    if not current['packages'] or not old['packages']:
        return 'missing-overlay-record', []
    reason, paths = development_delta(state.parent.parent / 'ninja-manifests',
                                      old['packages'], current['packages'])
    if reason:
        return reason, paths
    # A signed development package may itself supply a GCC PCH or a
    # directory of variants. There is no local producer edge to verify.
    if any(part.endswith('.gch') for path in paths for part in Path(path).parts):
        return 'development-pch', paths
    if binary.is_symlink() or not binary.is_dir() or any(
            not path.is_file() or path.is_symlink() for path in
            (binary / '.ninja_deps', binary / '.ninja_log', binary / 'build.ninja')):
        return 'missing-ninja-state', paths
    if (_tree(source, source=True, binary=current['binary']) != receipt['sources']
            or _tree(binary) != receipt['artifacts']):
        return 'modified-tree', paths
    # No previous CMake/Meson files are visible during configuration.
    _move(binary, ticket, 'previous')
    return ('development-files' if paths else 'unchanged-development-files'), paths


def begin(args: argparse.Namespace) -> None:
    start = time.monotonic()
    ticket = Path(os.environ['NATIVE_OVERLAY_TICKET'])
    state, source = args.state, args.source
    work = state.parent.parent
    if (state.resolve() != state or state.parent.name != 'pkg-state' or ticket.resolve() != ticket
            or ticket.parent != work / 'tmp' or not ticket.name.startswith('.overlay-')
            or source.resolve() != source or not source.is_relative_to(work / 'build_dir')):
        raise ValueError('unmanaged Ninja workspace')
    binary = source / args.binary
    if args.binary in CMAKE_DIRS:
        if not (args.cache or args.incremental) and not (binary / '.openwrt-sccache').exists():
            return
        if not _cmake_output(binary, args.binary):
            if args.explain:
                print(f'native-ninja: {state.name} unowned-cmake-directory')
            return
    overlay = state / 'overlay'
    manifest = _read(args.root_manifest)
    inputs = dict(source=str(source), binary=args.binary, prepared=_stamp(args.prepared),
                  configured=args.configured.name, flags=sha256_file(state / 'flags.stamp'),
                  compiler=sha256_file(args.compiler) if args.compiler else '',
                  epoch=args.epoch, root=manifest['generation_id'], cache=args.cache,
                  requests=[], packages={}, launcher='')
    if (ticket / 'state').exists():
        inputs['requests'] = [line for line in (overlay / '.digest').read_text().splitlines()
                              if line.startswith(('TOOLS:', 'DEV_REQ:'))]
        if args.cache:
            tools = _read(overlay / 'tool-sources.json')
            if 'sccache' in tools['overlay_packages']:
                inputs['launcher'] = tools['overlay_packages']['sccache']['sha256']
            elif 'sccache' in tools['root_tools']:
                inputs['launcher'] = inputs['root']
            else:
                raise ValueError('sccache missing from verified tool selection')
        if (ticket / 'ninja-inputs.json').exists():
            inputs['packages'] = _read(ticket / 'ninja-inputs.json')
    reason, changes = 'disabled', []
    if args.resume:
        reason = 'build-tree-input'
    elif args.incremental:
        # A development stamp can return to its prior contents after an
        # interrupted upgrade. FORCE alone is not evidence of such a change.
        if (not args.dev_only or not args.compiler
                or not any(name.endswith('.dev-hash') for name in args.triggers.split())):
            reason = 'other-input'
        else:
            try:
                reason, changes = _reuse(ticket, state, source, binary, inputs)
            except INVALID as exc:
                reason = f'invalid-state:{exc}'
    if args.binary in CMAKE_DIRS and not args.resume:
        # The Make adapter already clears the two reserved openwrt-* paths.
        # Quarantine other verified CMake output directories until Make exits.
        if binary.exists():
            _move(binary, ticket, 'discard')
        binary.mkdir(parents=True)
        (binary / '.openwrt-ninja').touch()
    session = dict(inputs=inputs, state=str(state), changes=changes, reason=reason,
                   triggers=args.triggers.split(), check_ms=round(1000 * (time.monotonic() - start)),
                   incremental=args.incremental, explain=args.explain)
    write_text_atomic(ticket / 'ninja.json', _json(session))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('state', 'source', 'prepared', 'configured', 'root-manifest'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--compiler', type=Path)
    parser.add_argument('--binary', choices=BINARY_DIRS + CMAKE_DIRS, required=True)
    parser.add_argument('--epoch', default='')
    parser.add_argument('--triggers', default='')
    for flag in ('incremental', 'cache', 'dev-only', 'explain', 'resume'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args()
    begin(args)
    return 0


def complete(ticket: Path, state: Path, source: Path, success: bool) -> None:
    """Called under the recipe state lock after the whole Make command."""
    start = time.monotonic()
    session = _read(ticket / 'ninja.json')
    inputs = session['inputs']
    if state != Path(session['state']) or str(source) != inputs['source']:
        raise ValueError('mismatched Ninja session')
    path = state / 'ninja.json'
    path.unlink(missing_ok=True)
    report = _read(ticket / 'ninja-report.json') if (ticket / 'ninja-report.json').is_file() else {}
    report['reason'] = report.get('reason', session['reason']) if success else 'failed-build'
    report['changes'] = session['changes']
    report['triggers'] = session.get('triggers', [])
    report['check_ms'] = session.get('check_ms', 0)
    report['cache'] = inputs['cache']
    if report.get('built'):
        hits = report.get('cache_hits', 0)
        lookups = hits + report.get('cache_misses', 0)
        report['cache_hit_rate'] = round(hits / lookups, 5) if lookups else None
        report['recompiled'] = max(0, report['compiled'] - hits)
    binary = source / inputs['binary']
    layouts = report.pop('layouts', None)
    if (success and session['incremental'] and inputs['packages'] and report.get('built') and layouts
            and not binary.is_symlink() and (binary / '.ninja_deps').is_file()
            and (binary / '.ninja_log').is_file()):
        receipt = dict(format=FORMAT, built=_stamp(source / '.built'), inputs=inputs, layouts=layouts,
                       sources=_tree(source, source=True, binary=inputs['binary']), artifacts=_tree(binary))
        receipt['checksum'] = _key(receipt)
        write_text_atomic(path, _json(receipt))
        report['snapshot_ms'] = round(1000 * (time.monotonic() - start))
    write_text_atomic(state / 'ninja-last.json', _json(report) + '\n')
    if session['explain']:
        print(f'native-ninja: {state.name} {_json(report)}', flush=True)


def prepare_command(ticket, source, work, command, env, ro_binds, rw_binds):
    """Mount only this recipe's old binary tree (read-only) and compiler cache."""
    session = _read(ticket / 'ninja.json')
    inputs = session['inputs']
    binary = '/work/src/' + inputs['binary']
    state = Path(session['state'])
    if (source != Path(inputs['source']) or state.resolve() != state
            or state.parent != ticket.parent.parent / 'pkg-state'):
        raise ValueError('unexpected Ninja ticket owner')
    build = command[:3] == ['/usr/bin/ninja', '-C', binary]
    meson = command[:2] == ['/usr/bin/meson', 'setup'] and command[-2:] == [binary, '/work/src']
    # Only the public adapter's configure form. In particular, --build and
    # --install also name the binary directory but must not inject a launcher.
    cmake = command[:2] == ['/usr/bin/cmake', '-S'] and command[3:5] == ['-B', binary]
    if not (build or meson or cmake):
        return command, False
    if any(path.startswith('/work/ninja-') for _, path in ro_binds):
        raise ValueError('reserved Ninja bind path')

    report = ticket / 'ninja-report.json'
    first = build and not (report.exists() and _read(report).get('built'))
    previous = first and (ticket / 'previous').is_dir()
    prior = _read(state / 'ninja.json') if previous else {}
    if previous and _tree(source, source=True, binary=inputs['binary']) != prior['sources']:
        previous = False
        session['reason'] = 'configured-source'
        write_text_atomic(ticket / 'ninja.json', _json(session))
    if previous:
        (work / 'ninja-previous').mkdir()
        ro_binds.append((ticket / 'previous', '/work/ninja-previous'))

    if inputs['cache']:
        cache = state / 'cpp-cache'
        if cache.is_symlink():
            raise ValueError('unsafe sccache directory')
        cache.mkdir(mode=0o700, exist_ok=True)
        (work / 'ninja-cache').mkdir()
        rw_binds.append((cache, '/work/ninja-cache'))
        env.update(SCCACHE_DIR='/work/ninja-cache', SCCACHE_CACHE_SIZE='1G',
                   SCCACHE_SERVER_UDS='/tmp/native-sccache.sock', SCCACHE_DIRECT='false',
                   SCCACHE_IGNORE_SERVER_IO_ERROR='1',
                   SCCACHE_C_CUSTOM_CACHE_BUSTER=_key([inputs['root'], inputs['compiler'],
                                                       inputs['flags'], inputs['epoch'],
                                                       inputs['launcher']]))
        # Keep the runner's audited CC/CXX and PATH unchanged. Both projects
        # have first-class compiler launchers, including Meson native files.
        if cmake:
            env.update(CMAKE_C_COMPILER_LAUNCHER='/usr/bin/sccache',
                       CMAKE_CXX_COMPILER_LAUNCHER='/usr/bin/sccache')
        if meson or (build and (source / inputs['binary'] / 'meson-private').is_dir()):
            machine = work / 'ninja-native.ini'
            machine.write_text("[binaries]\nc = ['sccache', 'gcc']\ncpp = ['sccache', 'g++']\n")
            # Each sandbox has a distinct /work. Meson tracks machine files
            # as regeneration inputs, even when their contents are identical.
            os.utime(machine, (0, 0))
            if meson:
                command = [*command[:2], '--native-file=/work/ninja-native.ini', *command[2:]]

    layouts = (prior['layouts'] if previous else {}) if first and session['incremental'] else None
    (work / 'ninja-session.json').write_text(_json(dict(
        previous=previous, changes=session['changes'], cache=inputs['cache'], layouts=layouts,
        launcher_dir=binary if inputs['cache'] and (cmake or meson) else None)))
    (work / 'ninja-run.py').touch()
    ro_binds.append((Path(__file__).with_name('ninja_sandbox.py'), '/work/ninja-run.py'))
    return ['/usr/bin/python3', '-I', '-S', '/work/ninja-run.py', *command], inputs['cache']


def collect_report(ticket, work):
    path = work / 'ninja-report.json'
    if not path.is_file():
        return
    new = _read(path)
    output = ticket / 'ninja-report.json'
    total = _read(output) if output.exists() else {}
    for key, value in new.items():
        if type(value) is int:
            total[key] = total.get(key, 0) + value
        else:
            total[key] = value
    write_text_atomic(output, _json(total))
