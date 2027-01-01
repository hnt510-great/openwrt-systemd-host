#!/usr/bin/env python3
"""Inspect or discard verified, inactive userspace overlays under the checkout lock."""
import argparse
from collections import defaultdict
import hashlib
import os
import re
from pathlib import Path
import subprocess
import sys

import native_overlay as layer
from native_build.hashing import sha256_file
from native_build.kernel import verification
from native_build.paths import native_host_root


def verify_producer(repo, entries):
    if not entries:
        raise ValueError('no userspace producer')
    for package in entries:
        apk = repo / package['filename']
        if apk.parent != repo or apk.is_symlink() or not apk.is_file():
            raise ValueError('missing APK')
        with apk.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != package['sha256']:
                raise ValueError(f'producer digest mismatch: {apk.name}')


def sources(repo):
    result = defaultdict(list)
    for entry in layer.read(repo / '.repo-producers.json')['packages'].values():
        if entry['track'] == 'userspace':
            result[entry['source']].append(entry)
    return result


def legacy_sources(records):
    result = defaultdict(list)
    for source in records:
        recipe, _, variant = source.partition(':')
        if not recipe.startswith('package/') or '..' in Path(recipe).parts:
            continue
        name = Path(recipe).name
        result[name + ('-' + variant if variant else '')].append(source)
    return result


def candidates(work, repo, overlay, records, legacy):
    paths = layer.checked_paths(work, overlay)
    state = overlay.parent
    stamp = state / 'published.stamp'
    meta = overlay / 'tool-sources.json'
    marker = overlay / 'owner.json'
    for path in (stamp, meta, state / 'flags.stamp'):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'missing or unsafe {path.name}')
    info = layer.read(meta)
    if info['mode'] != 'ro-overlay' or not info['root_generation_id']:
        raise ValueError('not a daily overlay')
    if marker.is_symlink():
        raise ValueError('unsafe marker')
    if marker.exists():
        owner = layer.read(marker)
        if (owner['status'] != 'complete' or owner['work'] != str(work)
                or owner['repo'] != str(repo) or owner['state'] != state.name
                or owner['generation'] != info['root_generation_id']):
            raise ValueError('incomplete, retained or mismatched owner')
        source = owner['source']
    else:
        if (len(legacy[state.name]) != 1 or stamp.stat().st_mtime_ns < meta.stat().st_mtime_ns
                or any((overlay / p).exists() for p in ('.installed', '.synced', 'dev-closure.d'))):
            raise ValueError('ambiguous legacy state or newer attempt')
        source = legacy[state.name][0]
        recipe = Path(source.partition(':')[0]) / 'Makefile'
        if (not recipe.is_file() or not (state / 'configured.seen').is_file()
                or not (state / 'flags.stamp').read_text().startswith('profile=')):
            raise ValueError('no configured recipe')
    verify_producer(repo, records.get(source))
    return paths


def size(path):
    return int(subprocess.check_output(['du', '-sx', '-B1', '--', path]).split()[0])


def mounts():
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        yield Path(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]))


def protected(path, guards):
    return any(path.is_relative_to(p) or p.is_relative_to(path) for p in guards)


def validate(path, inode, guards, work):
    if (not path.is_absolute() or path != path.resolve() or not path.is_dir()
            or protected(path, guards) or any(p.is_relative_to(path) or
            (p.is_relative_to(work / 'build_dir') and path.is_relative_to(p)) for p in mounts())):
        raise ValueError(f'unsafe object directory: {path}')
    st = path.stat()
    if [st.st_dev, st.st_ino] != inode:
        raise ValueError(f'object directory replaced: {path}')
    for marker in ('.source_dir', '.quilt_used', '.pc', '.git'):
        if os.path.lexists(path / marker):
            raise ValueError(f'external or editable sources: {path}')


def known_ticket(ticket, work, repo, guards):
    """Only reclaim work recorded by the owner, including interrupted Ninja moves."""
    files = {'state', 'objects', 'ninja-inputs.json', 'ninja.json', 'ninja-directory.json', 'ninja-report.json'}
    contents = list(ticket.iterdir())
    if any(p.is_symlink() or (p.name in files and not p.is_file()) for p in contents):
        return False
    if not (ticket / 'state').is_file() or any(p.is_relative_to(ticket) for p in mounts()):
        return False
    owner = layer.read(ticket / 'state')
    if owner.get('id') != ticket.name:
        return False
    extra = [p for p in contents if p.name not in files]
    if not extra:
        return True
    if (len(extra) != 1 or extra[0].name not in ('previous', 'discard')
            or owner.get('work') != str(work) or owner.get('repo') != str(repo)
            or not (ticket / 'ninja-directory.json').is_file()):
        return False
    record = layer.read(ticket / 'ninja-directory.json')
    if record.get('name') != extra[0].name:
        return False
    validate(extra[0], record.get('inode'), guards, work)
    return True


def package_objects(work, repo, records, deep):
    owners = defaultdict(list)
    registry = []
    for path in sorted(work.glob('pkg-state/*/objects.json')):
        if path.resolve() != path:
            raise ValueError(f'unsafe registry: {path}')
        data = layer.read(path)
        if data['work'] != str(work):
            raise ValueError(f'wrong workspace: {path}')
        registry.append((path, data))
        for entry in [data['current'], *data['old']]:
            for name in entry['paths']:
                owners[Path(name)].append(entry)
    for path, data in registry:
        current = data['current']
        state = path.parent
        if (not current['complete'] or current['external'] or not records.get(data['source'])
                or not (state / 'published.stamp').is_file()):
            print('skip', state, 'no verified successful replacement')
            continue
        if not deep and not data['old']:
            continue
        if (state / 'overlay/owner.json').exists() and layer.read(state / 'overlay/owner.json')['status'] != 'complete':
            print('skip', state, 'retained overlay or incomplete attempt')
            continue
        verify_producer(repo, records.get(data['source']))
        for entry in [*data['old'], *([current] if deep else [])]:
            if entry['external'] or not entry['complete']:
                continue
            pkg = Path(entry['pkg'])
            native = Path(entry['native'])
            if (pkg not in owners or not pkg.is_relative_to(work / 'build_dir')
                    or pkg == work / 'build_dir' or protected(
                        pkg, [work / 'build_dir/linux-x86_64/kernel-phase'])
                    or not native.is_relative_to(pkg) or set(entry['paths']) - {str(pkg), str(native)}):
                print('skip', pkg, 'unmanaged build layout')
                continue
            if not pkg.exists() or not entry['version'] or entry['name'] != current['name']:
                continue
            if (entry is not current and (entry['version'] == current['version']
                                          or not (Path(current['pkg']) / '.built').is_file())):
                continue
            if any(protected(pkg, [other]) and any(o is not entry for o in uses)
                   for other, uses in owners.items()):
                print('skip', pkg, 'shared objects')
                continue
            stamps = []
            if entry is current:
                install = Path(entry['install'])
                if (install.parent != work / 'staging_dir/pkginfo' or not install.name.endswith('.install')
                        or install.resolve() != install):
                    raise ValueError(f'unsafe install stamp: {install}')
                stamps = [install, Path(str(install) + '.flags'), state / 'published.stamp', state / 'configured.seen']
            yield pkg, entry['paths'][str(pkg)], stamps


def kernel_objects(work, kernel, manifest):
    record = layer.read(kernel / 'objects.json')
    if (record.get('work') != str(work) or record.get('manifest') != sha256_file(manifest)
            or manifest.with_name(manifest.name + '.pending').exists()):
        raise ValueError('kernel build incomplete or manifest changed')
    host = native_host_root(Path.cwd())
    verified = verification.verify_assets(Path.cwd(), manifest, host / 'keys/public-key.pem', host / 'staging_dir/host/bin/apk')
    linux = work / 'build_dir/linux-x86_64' / ('amd64-phase' if verified['schema_version'] == 3 else 'kernel-phase')
    cache = kernel / 'cache'
    if record.get('linux') != str(linux) or record.get('cache') != str(cache):
        raise ValueError('unrecognized kernel object layout')
    for path in (linux, cache):
        if path.exists():
            yield path, record['inodes'][str(path)], []


def clean(paths, guards, apply):
    # Split at protected descendants even for a manifest outside KERNEL_DIR.
    def visit(path):
        if any(path.is_relative_to(p) for p in guards):
            return
        if path.is_symlink() or path.resolve() != path or path == Path('/') or Path.cwd().is_relative_to(path):
            raise ValueError(f'unsafe clean target: {path}')
        if any(p.is_relative_to(path) for p in guards):
            if path.is_dir():
                for child in sorted(path.iterdir()):
                    yield from visit(child)
        elif path.exists():
            if any(p.is_relative_to(path) for p in mounts()):
                raise ValueError(f'mounted clean target: {path}')
            yield path
    plan = [item for path in paths for item in visit(path)]
    for item in plan:
        print('clean', item)
        if apply and item.exists():
            if item.is_dir():
                layer.remove([item])
            else:
                item.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', required=True)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--mode', default='native-prune')
    parser.add_argument('--kernel', required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--protect', action='append', default=[])
    parser.add_argument('--clean', action='append', default=[])
    args = parser.parse_args()
    work = Path(args.work).absolute()
    repo = Path(args.repo).absolute()
    if (not args.work or not args.repo or work == Path('/') or work.resolve() != work
            or work.name == 'kernel-tools' or (work / 'pkg-state').is_symlink()):
        parser.error('unsafe or reserved workspace')
    kernel, manifest = Path(args.kernel).absolute(), Path(args.manifest).absolute()
    guards = [Path(p).resolve() for p in ('dl', 'feeds', 'files', '.config', '.git', 'package',
              'scripts', 'include', 'target', 'build_dir/native-seed', 'build_dir/kernel-tree',
              'build_dir/native-host', 'build_dir/native-m2', *args.protect)]
    if not args.kernel or not args.manifest or kernel.resolve() != kernel or manifest.resolve() != manifest:
        parser.error('invalid kernel path')
    guards += [manifest, manifest.parent / 'assets', kernel / 'assets', work / 'kernel/assets',
               work / 'kernel/kernel-manifest.json']
    if args.clean:
        if not all(args.clean):
            parser.error('empty clean path')
        outputs = [Path(p).absolute() for p in args.clean]
        if any(p in (Path('/'), Path.home(), Path('/tmp'), Path.cwd(), Path.cwd() / 'build_dir')
               or Path.cwd().is_relative_to(p) for p in (work, *outputs)):
            parser.error('refusing to clean a shared root')
        # An alternate manifest may be adjacent to unrelated workspace data.
        guards += [manifest.with_name(manifest.name + suffix) for suffix in ('.pending', '.candidate')]
        if kernel != work:
            guards.append(kernel)
        if work.exists() and work != Path.cwd() / 'build_dir/native' and not any(
                (work / name).exists() for name in ('tmp/.effective.config', 'pkg-state', 'kernel', 'build_dir', 'staging_dir')):
            if any(work.iterdir()):
                parser.error('not a recognized native workspace')
        clean([work, *outputs], guards, args.apply)
        return
    guards += [repo, work / 'kernel-tools', work / 'staging_root']
    if (work / 'tmp').resolve() != work / 'tmp':
        parser.error('unsafe temporary directory')
    if args.mode == 'native-disk-usage':
        for path in sorted(work.iterdir()) if work.exists() else []:
            if path.is_dir() and not path.is_symlink():
                print('usage', size(path), path)
    records = sources(repo) if (repo / '.repo-producers.json').exists() else {}
    legacy = legacy_sources(records)
    total = 0
    errors = 0
    objects = []
    if args.mode in ('native-prune-deep', 'native-prune-kernel'):
        if (kernel / 'objects.json').is_file():
            objects.extend(kernel_objects(work, kernel, manifest))
        else:
            print('skip', kernel, 'no registered kernel batch')
    if args.mode != 'native-prune-kernel':
        objects.extend(package_objects(work, repo, records, args.mode == 'native-prune-deep'))
    for path, inode, stamps in objects:
        validate(path, inode, guards, work)
    for path, inode, stamps in objects:
        amount = size(path)
        total += amount
        print('candidate', amount, path)
        if args.apply:
            validate(path, inode, guards, work)
            for stamp in stamps:
                stamp.unlink(missing_ok=True)
            layer.remove([path])
    # Only our own abandoned tickets are disposable. Keep failed workers'
    # overlays, recipes, diagnostics and unrecognized temporary files.
    tickets = sorted(work.glob('tmp/.overlay-*')) if args.mode != 'native-prune-kernel' else []
    for ticket in tickets:
        if ticket.is_symlink() or not ticket.is_dir() or protected(ticket, guards):
            continue
        try:
            with layer.locked(ticket):
                if not known_ticket(ticket, work, repo, guards):
                    print('skip', ticket, 'unknown temporary state')
                    continue
                amount = size(ticket)
                total += amount
                print('candidate', amount, ticket)
                if args.apply:
                    layer.remove([ticket])
        except BlockingIOError:
            print('skip', ticket, 'active task')
        except (ValueError, AttributeError, TypeError) as exc:
            print('skip', ticket, exc)
    for state in sorted(work.glob('pkg-state/*')) if args.mode != 'native-prune-kernel' else []:
        overlay = state / 'overlay'
        try:
            if state.is_symlink() or overlay.is_symlink():
                raise ValueError('symlink')
            if not any((overlay / name).exists() for name in ('upper', 'work')):
                continue
            if os.environ.get('NATIVE_KEEP_OVERLAYS') == '1':
                raise ValueError('NATIVE_KEEP_OVERLAYS')
            with layer.locked(overlay):
                paths = candidates(work, repo, overlay, records, legacy)
                if any(protected(p, guards) for p in paths):
                    raise ValueError('protected output')
                for path in paths:
                    amount = size(path)
                    print('candidate', amount, path, flush=True)
                    total += amount
                if args.apply:
                    if layer.checked_paths(work, overlay) != paths:
                        raise ValueError('layer changed during inspection')
                    layer.remove(paths)
        except (KeyError, TypeError, ValueError, BlockingIOError) as exc:
            print('skip', state, exc)
        except (OSError, subprocess.CalledProcessError) as exc:
            errors += 1
            print('error', state, exc, file=sys.stderr)
    print('candidate bytes', total)
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
