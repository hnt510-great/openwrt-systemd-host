"""Run inside the native sandbox with its own Ninja, Python and path namespace.

The pre-build pass only imports ordinary C/C++ objects. Ninja runs all the
generators and linkers in a freshly configured tree. No host module imports.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from functools import cache
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time


def query(ninja, directory, *args):
    return subprocess.check_output([ninja, '-t', *args], cwd=directory)


def commands(ninja, directory):
    # Only C/C++ commands with system header tracking. GCC precompiled
    # headers need their own verified edge, not just the consuming depfile.
    result = {}
    for entry in json.loads(query(ninja, directory, 'compdb', '-x')):
        target = entry['output']
        command = entry['command']
        pch = target.endswith('.gch')
        if ((pch or target.endswith('.o')) and not target.startswith(('/', '-'))
                and '..' not in Path(target).parts and '.gch/' not in target
                and (entry['file'].endswith(('.c', '.C', '.cc', '.cpp', '.cxx', '.c++'))
                     or (pch and entry['file'].endswith(('.h', '.hh', '.hpp', '.hxx'))))
                and re.match(r'^(?:(?:/usr/bin/)?sccache )?(?:/usr/bin/)?(?:gcc|g\+\+|cc|c\+\+|clang|clang\+\+) ', command)
                and all(flag in command for flag in (' -c ', ' -MD ', ' -MF ', ' -o '))
                and not any(flag in command for flag in (
                    ' -MMD', ' -include-pch', ' -emit-pch', ' -specs', ' -B',
                    ' -fplugin', ' -save-temps', ' -gsplit-dwarf',
                    ' -fmodules', ' -fprofile', ' --coverage', ' -ftest-coverage', ' && ', ' @'))):
            result[target] = (entry['file'], command)
    return result


def dependency_records(ninja, previous):
    """Stream the official tool output. A Qt build can have >1M input lines."""
    with subprocess.Popen([ninja, '-t', 'deps'], cwd=previous, stdout=subprocess.PIPE) as proc:
        target = None
        inputs = []
        expected = 0
        for line in proc.stdout:
            if line.startswith(b'    '):
                if target:
                    inputs.append(line[4:-1])
                continue
            if target and len(inputs) == expected:
                yield target, inputs
            target = None
            if line.endswith(b' (VALID)' + b'\n'):
                path, _, count = line.partition(b': #deps ')
                if path.endswith((b'.o', b'.gch')):
                    target = os.fsdecode(path)
                    expected = int(count.split(b',')[0])
                    inputs = []
        if target and len(inputs) == expected:
            yield target, inputs
        if proc.wait():
            raise ValueError('unreadable dependency database')


def relative_pch(args, include, header, build, previous):
    """Recognize plain working-directory and Meson first-include lookups."""
    flags = iter(args)
    for arg in flags:
        if arg.startswith('-isystem'):
            # GCC drops a duplicate -I in favour of -isystem, even when
            # -I came first. Only accept separate, system-tree directories.
            path = arg.removeprefix('-isystem') or next(flags, '')
            if not os.path.isabs(path) or not os.path.realpath(path).startswith('/usr/'):
                return False
        elif arg.startswith(('-i', '--', '-I-')):
            # Other search modes (e.g. -iquote, -iwithprefixbefore) and
            # long option aliases are outside this lookup contract.
            return False
    pch = include + '.gch'
    if build / pch == build / header:
        return True
    # Meson places -I<private dir> first. An arbitrary later -I token
    # can be an operand of another option, e.g. -MT or -Xassembler.
    if not args or not args[0].startswith('-I'):
        return False
    first = args[0][2:] or (args[1] if len(args) > 1 else '')
    if not first or first.startswith(('-', '=', '$')):
        return False
    # A generated shadow in the old tree may not exist yet in the new one.
    return (build / first / pch == build / header
            and not any(os.path.lexists(directory / name) for directory in (previous, build)
                        for name in (include, pch)))


def verified_pch(inputs, command, same, build, previous, has_pch):
    """Require a verifiable producer even if GCC omitted the entire include."""
    # GCC selects a variant inside a .gch directory itself. Even an
    # order-only variant alongside a normal producer makes this ambiguous.
    if any('.gch/' in path for path, _ in inputs):
        return False
    headers = [(path, order) for path, order in inputs if path.endswith('.gch')]
    if not headers:
        # A plain #include can load a .gch without mentioning even the
        # top-level header in -MD. Neither argv nor the depfile rules it out.
        return '-fpch' not in command and not has_pch()
    if len(headers) != 1:
        return False
    header, order_only = headers[0]
    if order_only or header not in same:
        return False
    # An unrelated .gch edge cannot vouch for an implicit include. Accept
    # only one direct forced include, never a forwarded preprocessor option.
    args = shlex.split(command)
    args = args[2:] if args and args[0] in ('sccache', '/usr/bin/sccache') else args[1:]
    options = [i for i, arg in enumerate(args) if arg.startswith(('-include', '--include'))]
    if len(options) != 1 or any(arg.startswith(('-Wp,', '-X', '-imacros', '--imacros')) for arg in args):
        return False
    i = options[0]
    # The token may itself be an operand, e.g. "-L --include=foo.h".
    # After a switch only accept the adapters' standalone PCH flags or
    # an include path attached to its switch.
    if i and args[i - 1].startswith('-'):
        before = args[i - 1]
        if (before not in ('-fpch-preprocess', '-Winvalid-pch')
                and not (before.startswith('-I') and len(before) > 2)
                and not before.startswith('-isystem/')):
            return False
    if args[i] in ('-include', '--include') and i + 1 < len(args):
        include = args[i + 1]
        del args[i:i + 2]
    elif args[i].startswith('--include='):
        include = args.pop(i).split('=', 1)[1]
    else:
        return False
    if os.path.isabs(include):
        return Path(include + '.gch') == build / header
    return bool(include) and relative_pch(args, include, header, build, previous)


def candidates(ninja, previous, build, changed, report):
    old = commands(ninja, previous)
    new = commands(ninja, build)
    same = {name for name in old if old[name] == new.get(name)}
    old_edges, _ = object_graph(query(ninja, previous, 'graph'), same)
    edges, steps = object_graph(query(ninja, build, 'graph'), same, schedule=True)
    modified = {os.path.realpath(p) for p in changed}
    source = '/work/src/' if str(build).startswith('/work/src/') else str(build.parent) + '/'

    @cache
    def has_pch():
        # compdb omits inputless generators. Check both trees as well:
        # configured files and byproducts need not be Ninja targets at all.
        for directory in (previous, build):
            targets = query(ninja, directory, 'targets', 'all')
            if b'.gch: ' in targets or b'.gch/' in targets or any(directory.rglob('*.gch')):
                return True
        return False

    @cache
    def classify(raw):
        original = os.path.join(build, os.fsdecode(raw))
        path = os.path.abspath(original)
        if path.startswith(str(build) + '/'):
            return path[len(str(build)) + 1:]
        real = os.path.realpath(original)
        if real in modified:
            return False
        if real.startswith(str(build) + '/'):
            return real[len(str(build)) + 1:]
        # The host has checked the source tree, compiler, root and complete
        # overlay. Never infer stability for other work binds or /tmp.
        return None if real.startswith(('/usr/', '/etc/', source)) else False

    eligible = {}
    report.update(valid=0, pch_valid=0, changed_rule=0, changed_input=0)
    for target, inputs in dependency_records(ninja, previous):
        pch = target.endswith('.gch')
        report['pch_valid' if pch else 'valid'] += 1
        if not inputs or target not in edges or old_edges.get(target) != edges[target]:
            report['changed_rule'] += int(not pch)
            continue
        # GCC can omit all headers absorbed into a PCH from the .o record.
        # Check *all* edges before dropping order-only dependencies.
        prerequisites = edges[target][1]
        if not pch and not verified_pch(prerequisites, new[target][1], same, build, previous, has_pch):
            report['changed_rule'] += 1
            continue
        # Explicit OBJECT_DEPENDS can describe a file the preprocessor never opened.
        inputs.extend(os.fsencode(path) for path, order_only in prerequisites if not order_only)
        generated = {classify(raw) for raw in inputs}
        if False not in generated:
            generated.discard(None)
            eligible[target] = generated
        else:
            report['changed_input'] += int(not pch)
    return eligible, steps


def object_graph(graph, objects, schedule=False):
    """Identify compile edges and group their prerequisites by object depth.

    Graphviz emits either a single labelled arc or a rule node with paths
    on either side. Include order-only edges (e.g. Qt's autogen targets).
    Ninja itself schedules every requested target, including host tools
    built and linked earlier in the same project.
    """
    paths, rules, labels = {}, {}, {}
    order_only = set()
    parents = defaultdict(list)
    children = defaultdict(int)
    for line in graph.splitlines():
        if not line.startswith(b'"'):
            continue
        fields = line.split(b'"')
        if len(fields) < 5:
            raise ValueError('unsupported Ninja graph')
        if fields[2] == b' -> ':
            parents[fields[3]].append(fields[1])
            children[fields[1]] += 1
            if b'style=dotted' in fields[4]:
                order_only.add((fields[1], fields[3]))
            if fields[4] == b' [label=' and len(fields) == 7:
                labels[fields[3]] = fields[5].strip()
        elif fields[2] == b' [label=' and len(fields) == 5:
            if fields[4] == b', shape=ellipse]':
                rules[fields[1]] = fields[3]
            else:
                paths[fields[1]] = os.fsdecode(fields[3])
        else:
            raise ValueError('unknown Ninja node')

    @cache
    def rank(node):
        depth = max((rank(p) for p in parents[node]), default=0)
        return depth + int(paths.get(node, '').endswith(('.o', '.gch')))

    steps = defaultdict(lambda: (set(), []))
    edges = {}
    for node, name in paths.items():
        if name not in objects or len(parents[node]) != 1:
            continue
        edge = parents[node][0]
        if edge in rules:
            if children[edge] != 1:
                continue
            rule, inputs = rules[edge], parents[edge]
        else:
            rule, inputs = labels[node], (edge,)
        edges[name] = rule, tuple((paths[path], (path, edge) in order_only) for path in inputs)
        if not schedule:
            continue
        generators, outputs = steps[rank(node)]
        outputs.append(name)
        for path in inputs:
            if parents[path]:
                target = paths[path]
                if target.startswith('-'):
                    raise ValueError('invalid Ninja target')
                generators.add(target)
    return edges, [steps[k] for k in sorted(steps)]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').digest()


def match_generated(old: Path, new: Path) -> bool:
    """Restore the timestamp only after checking the freshly produced input."""
    try:
        a, b = old.lstat(), new.lstat()
        if (not stat.S_ISREG(a.st_mode) or a.st_mode != b.st_mode or b.st_nlink != 1
                or old.resolve() != old or new.resolve() != new
                or a.st_size != b.st_size or digest(old) != digest(new)):
            return False
        os.utime(new, ns=(b.st_atime_ns, a.st_mtime_ns), follow_symlinks=False)
        return True
    except OSError:
        return False


def new_paths(build, previous):
    # New generated headers can shadow an earlier include or change
    # __has_include even when no previous depfile mentions the new path.
    for directory, folders, files in os.walk(build):
        old = previous / Path(directory).relative_to(build)
        if not old.is_dir() or not set(files + folders).issubset(os.listdir(old)):
            return True
    return False


def import_log(previous, build, eligible):
    """Keep original compile records only. Never mark a generator up to date.

    A directory can itself be a custom command's output. Meson creates it
    during setup even if its generated contents (e.g. Blueprint UI files)
    don't exist yet. The old command hash would let Ninja skip that edge.
    """
    with (previous / '.ninja_log').open('rb') as source, (build / '.ninja_log').open('xb') as target:
        target.write(source.readline())
        for line in source:
            fields = line.split(b'\t')
            if len(fields) == 5 and os.fsdecode(fields[3]) in eligible:
                target.write(line)


def migrate(ninja, options, build, previous, changed, report):
    # Auxiliary queries may fail on unfamiliar Ninja formats. Decide on
    # fallback before writing anything. Once generators run, a failed build
    # must propagate to Make and invalidate the receipt for the next attempt.
    try:
        # Ninja can try to remove an unsupported log even during -t deps.
        with (previous / '.ninja_log').open('rb') as stream:
            if not re.fullmatch(rb'# ninja log v[567]\n', stream.readline()):
                report['reason'] = 'unsupported-log'
                return set()
        eligible, steps = candidates(ninja, previous, build, changed, report)
        report['eligible'] = sum(path.endswith('.o') for path in eligible)
        if not eligible:
            report['reason'] = 'no-matching-objects'
            return set()
    except (ValueError, KeyError, IndexError, OSError, RecursionError, subprocess.CalledProcessError) as exc:
        report['reason'] = 'ninja-query:' + str(exc)[:180]
        return set()
    if new_paths(build, previous):
        report['reason'] = 'new-configured-path'
        return set()
    for name in ('.ninja_deps', '.ninja_log'):
        if os.path.lexists(build / name):
            report['reason'] = 'preconfigured-ninja-output'
            return set()
    import_log(previous, build, eligible)
    shutil.copy2(previous / '.ninja_deps', build / '.ninja_deps')

    restored = set()
    matched = set()

    @cache
    def unchanged(path):
        if match_generated(previous / path, build / path):
            matched.add(path)
            return True
        return False

    for generators, outputs in steps:
        if generators:
            # Use the caller's jobserver. Bound argv even for huge projects.
            targets = sorted(generators)
            for start in range(0, len(targets), 512):
                subprocess.run([ninja, *options, *targets[start:start + 512]], cwd=build, check=True)
            if new_paths(build, previous):
                report['reason'] = 'new-generated-path'
                if restored:
                    # Earlier waves may already have linked a generator
                    # using an imported object. Discard its outputs too.
                    subprocess.run([ninja, '-t', 'clean'], cwd=build, check=True)
                return set()
            unchanged.cache_clear()
        for name in outputs:
            if name not in eligible:
                continue
            if any(p.endswith('.gch') and p not in restored for p in eligible[name]):
                continue
            src, dst = previous / name, build / name
            if (os.path.lexists(dst) or not src.is_file() or src.resolve() != src or dst.resolve() != dst
                    or not all(unchanged(path) for path in eligible[name])):
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            restored.add(name)
    report['generated_matched'] = len(matched)
    return restored


def log_entries(directory):
    path = directory / '.ninja_log'
    entries = {}
    if path.is_file():
        for line in path.read_bytes().splitlines():
            parts = line.split(b'\t')
            if len(parts) == 5:
                entries[os.fsdecode(parts[3])] = (parts[2], parts[4])
    return entries


def layout(directory):
    """Catch negative probes such as __has_include without an actual include."""
    result = hashlib.sha256()

    def visit(root, prefix):
        with os.scandir(root) as it:
            entries = sorted(it, key=lambda item: item.name)
        for entry in entries:
            path = prefix + os.fsencode(entry.name)
            mode = entry.stat(follow_symlinks=False).st_mode
            result.update(path + b'\0' + str(mode).encode() + b'\0')
            if stat.S_ISLNK(mode):
                result.update(os.fsencode(os.readlink(entry.path)) + b'\0')
            elif stat.S_ISDIR(mode):
                visit(entry.path, path + b'/')

    visit(directory, b'')
    return result.hexdigest()


def build_ninja(command, build, previous, changed, report, layouts=None):
    ninja = command[0]
    options = command[3:]
    restored = set()
    before = log_entries(build)
    if layouts is not None:
        configured = layout(build)
        if previous and configured != layouts['configured']:
            previous = None
            report['reason'] = 'configured-layout'
    if previous and all(re.fullmatch(r'-v|-j\d+', arg) for arg in options):
        before = log_entries(previous)
        start = time.monotonic()
        try:
            restored = migrate(ninja, options, build, previous, changed, report)
        except subprocess.CalledProcessError as exc:
            return exc.returncode
        report['migration_ms'] = round(1000 * (time.monotonic() - start))
    elif previous:
        report['reason'] = 'custom-ninja-target'
    result = subprocess.run(command)
    if result.returncode:
        return result.returncode
    if layouts is not None:
        produced = layout(build)
        if restored and produced != layouts['produced']:
            # A generator can remove a formerly visible include or create
            # an unlisted byproduct after an earlier wave. Rerun the fresh
            # graph with no imported objects before allowing installation.
            report['reason'] = 'generated-layout'
            clean = subprocess.run([ninja, '-t', 'clean'], cwd=build)
            if clean.returncode:
                return clean.returncode
            restored.clear()
            result = subprocess.run(command)
            if result.returncode:
                return result.returncode
            produced = layout(build)
        report['layouts'] = dict(configured=configured, produced=produced)
    after = log_entries(build)
    executed = {path for path, value in after.items() if before.get(path) != value}
    report['built'] = True
    report['restored'] = sum(path.endswith('.o') for path in restored)
    report['reused'] = sum(path.endswith('.o') for path in restored - executed)
    report['pch_reused'] = sum(path.endswith('.gch') for path in restored - executed)
    report['pch_compiled'] = sum(path.endswith('.gch') for path in executed)
    report['compiled'] = sum(path.endswith('.o') for path in executed)
    targets = query(ninja, build, 'targets', 'all').decode(errors='surrogateescape')
    report['linked'] = sum(1 for line in targets.splitlines()
                           if 'LINKER' in line.rpartition(': ')[2] and line.rpartition(': ')[0] in executed)
    return 0


def cache_stats(report, prefix):
    if not Path(os.environ['SCCACHE_SERVER_UDS']).exists():
        return
    try:
        output = subprocess.check_output(['sccache', '--show-stats', '--stats-format', 'json'], timeout=15)
        stats = json.loads(output)['stats']
        for key in ('cache_hits', 'cache_misses', 'cache_errors'):
            report[prefix + key] = sum(stats[key]['counts'].values())
        report[prefix + 'cache_read_errors'] = stats['cache_read_errors']
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f'native-ninja: could not read sccache counters: {exc}', file=sys.stderr)


@contextmanager
def cache_server(enabled):
    """One child per private sandbox. Wait for its compilers and cache writes.

    A detached service can outlive the client and its compiler CPU time
    disappears from Make's wait4 accounting. Use the signed tool's server
    mode directly and never give concurrent first clients a startup race.
    """
    if not enabled:
        yield
        return
    socket = Path(os.environ['SCCACHE_SERVER_UDS'])
    env = dict(os.environ, SCCACHE_NO_DAEMON='1', SCCACHE_START_SERVER='1')
    server = subprocess.Popen(['/usr/bin/sccache'], env=env, cwd='/usr/bin')
    try:
        deadline = time.monotonic() + 20
        while not socket.is_socket():
            if server.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError('sccache server failed to start')
            time.sleep(.01)
        yield
        if server.poll() is None and socket.is_socket():
            subprocess.run(['sccache', '--stop-server'], stdout=subprocess.DEVNULL, timeout=15)
            server.wait(timeout=15)
    finally:
        # Cancellation can interrupt startup, migration or orderly shutdown.
        # Reap the foreground service without waiting for its idle timeout.
        if server.poll() is None:
            server.kill()
        server.wait()


def cancel(signum, frame):
    # PID 1 ignores SIGTERM with the default disposition. Unwind subprocess.run
    # and cache_server so Make gets a failed command even between Ninja passes.
    raise SystemExit(128 + signum)


def main():
    start = time.monotonic()
    config = json.loads(Path('/work/ninja-session.json').read_text())
    command = sys.argv[1:]
    report = {}
    try:
        with cache_server(config['cache']):
            if command[0] == '/usr/bin/ninja':
                previous = Path('/work/ninja-previous') if config['previous'] else None
                result = build_ninja(command, Path(command[2]), previous, config['changes'], report,
                                     config.get('layouts'))
            else:
                result = subprocess.run(command).returncode
                # Only an actual, successful launcher configuration may
                # require the private environment on a later compile ticket.
                if not result and config.get('launcher_dir'):
                    binary = Path(config['launcher_dir'])
                    if (binary / 'build.ninja').is_file():
                        (binary / '.openwrt-sccache').touch()
            if config['cache']:
                cache_stats(report, '' if command[0] == '/usr/bin/ninja' else 'configure_')
    finally:
        phase = 'configure' if command[0] != '/usr/bin/ninja' else 'install' if 'install' in command else 'build'
        report[phase + '_ms'] = round(1000 * (time.monotonic() - start))
        Path('/work/ninja-report.json').write_text(json.dumps(report))
    return result


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, cancel)
    sys.exit(main())
