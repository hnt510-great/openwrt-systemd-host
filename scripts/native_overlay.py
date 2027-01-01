"""Lifetime of a daily userspace overlay, including all split APKs."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', delete=False) as tmp:
        json.dump(data, tmp, sort_keys=True)
    os.replace(tmp.name, path)


@contextmanager
def locked(directory):
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def begin(state, repo, generation):
    ticket = Path(os.environ['NATIVE_OVERLAY_TICKET'])
    work = ticket.parent.parent
    if state.parent != work / 'pkg-state' or state.resolve() != state:
        raise ValueError(f'unmanaged package state: {state}')
    overlay = state / 'overlay'
    marker = overlay / 'owner.json'
    if marker.exists():
        active = read(marker)['id']
        if not re.fullmatch(r'\.overlay-[a-zA-Z0-9_-]+', active):
            raise ValueError(f'invalid overlay id in {marker}')
        if active != ticket.name and (ticket.parent / active).exists():
            with locked(ticket.parent / active):
                pass  # abandoned by a killed worker
    owner = dict(work=str(work), repo=str(repo), id=ticket.name,
                 source=os.environ['NATIVE_OVERLAY_SOURCE'], generation=generation,
                 state=state.name, status='building')
    write(marker, owner)
    write(ticket / 'state', owner)


def checked_paths(work, overlay):
    if (work == Path('/') or work.name == 'kernel-tools' or work.resolve() != work or overlay.resolve() != overlay
            or overlay.parent.parent != work / 'pkg-state' or overlay.name != 'overlay'):
        raise ValueError(f'unsafe overlay path: {overlay}')
    paths = [overlay / name for name in ('upper', 'work')]
    for path in paths:
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f'unsafe layer: {path}')
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        mount = Path(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]))
        if mount.is_relative_to(overlay) or (overlay.is_relative_to(mount) and mount.is_relative_to(work / 'pkg-state')):
            raise ValueError(f'nested mount: {mount}')
    return [p for p in paths if p.exists()]


def remove(paths):
    for path in paths:
        try:
            shutil.rmtree(path)
        except PermissionError:
            subprocess.run(['unshare', '--user', '--map-root-user', '--', 'rm', '-rf', '--', str(path)], check=True)


def register(ticket, source, success):
    """Record the exact directories seen by the child Make, never infer versions from filenames."""
    spec = ticket / 'objects'
    if not spec.is_file():
        return
    work = ticket.parent.parent
    name, version, state_name, pkg, native, install, external, packages = spec.read_text().splitlines()
    state = Path(state_name)
    if state.parent != work / 'pkg-state' or state.resolve() != state:
        raise ValueError(f'unmanaged state: {state}')
    with locked(state):
        path = state / 'objects.json'
        data = read(path) if path.is_file() else {'work': str(work), 'source': source, 'old': []}
        if data['work'] != str(work) or data['source'] != source:
            raise ValueError(f'conflicting owner: {state}')
        paths = {}
        for item in (Path(pkg), Path(native)):
            if item.exists():
                st = item.stat()
                paths[str(item)] = [st.st_dev, st.st_ino]
        complete = bool(success and packages and (state / 'published.stamp').is_file()
                        and (Path(pkg) / '.built').is_file())
        entry = dict(name=name, version=version, pkg=pkg, native=native, install=install,
                     external=bool(external), paths=paths, complete=complete, packages=packages.split())
        current = data.get('current')
        if complete and current and current['complete'] and current['version'] != version:
            data['old'].append(current)
        data['current'] = entry
        if not path.is_file() or read(path) != data:
            write(path, data)
        if (ticket / 'ninja.json').is_file():
            from native_build.runner import ninja_state
            try:
                ninja_state.complete(ticket, state, Path(pkg), complete)
            except ninja_state.INVALID as exc:
                # A disposable receipt must never prevent overlay cleanup.
                print(f'{source}: cannot save Ninja state: {exc}', file=sys.stderr)


def finish(ticket, keep):
    if not (ticket / 'state').is_file():
        return
    owner = read(ticket / 'state')
    work = ticket.parent.parent
    if Path(owner['state']).name != owner['state'] or owner['state'] in ('', '.', '..'):
        raise ValueError('invalid overlay state name')
    state = work / 'pkg-state' / owner['state']
    overlay = state / 'overlay'
    marker = overlay / 'owner.json'
    with locked(overlay):
        paths = checked_paths(work, overlay)
        if owner != read(marker) or owner['id'] != ticket.name or owner['work'] != str(work):
            raise ValueError(f'owner changed: {overlay}')
        meta = read(overlay / 'tool-sources.json')
        if meta['root_generation_id'] != owner['generation']:
            raise ValueError(f'root changed: {overlay}')
        if not (state / 'published.stamp').is_file():
            return
        owner['status'] = 'kept' if keep else 'complete'
        write(marker, owner)
        if not keep and meta['mode'] == 'ro-overlay':
            remove(paths)


def main():
    if sys.argv[1:2] == ['--changed-tools']:
        from native_build.root.build_inputs import changed_tools
        try:
            print(*changed_tools(*map(Path, sys.argv[2:5]), sys.argv[5:]))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
            # Reconstruct missing or damaged evidence in a real build.
            print(*sys.argv[5:])
        return 0
    parser = argparse.ArgumentParser()
    parser.add_argument('work', type=Path)
    parser.add_argument('source')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    flags = os.environ.get('MAKEFLAGS', '').partition(' ')[0]
    if not flags.startswith('-') and any(x in flags for x in 'nqt'):
        os.execvp(args.command[0], args.command)
    tmp = args.work.resolve() / 'tmp'
    with tempfile.TemporaryDirectory(dir=tmp, prefix='.overlay-') as name, locked(name):
        env = dict(os.environ, NATIVE_OVERLAY_TICKET=name, NATIVE_OVERLAY_SOURCE=args.source)
        result = subprocess.run(args.command, env=env, close_fds=False)
        try:
            register(Path(name), args.source, result.returncode == 0)
            if result.returncode == 0:
                finish(Path(name), env.get('NATIVE_KEEP_OVERLAYS') == '1')
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
            print(f'{args.source}: overlay cleanup failed, retry make native-prune in {args.work}: {exc}', file=sys.stderr)
        return result.returncode


if __name__ == '__main__':
    sys.exit(main())
