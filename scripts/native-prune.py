#!/usr/bin/env python3
"""Inspect or discard verified, inactive userspace overlays under the checkout lock."""
import argparse
from collections import defaultdict
import hashlib
import os
from pathlib import Path
import subprocess
import sys

import native_overlay as layer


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
        if not recipe.is_file() or not (state / 'configured.seen').is_file():
            raise ValueError('no configured recipe')
    if not records.get(source):
        raise ValueError('no userspace producer')
    for package in records[source]:
        apk = repo / package['filename']
        if apk.parent != repo or apk.is_symlink() or not apk.is_file():
            raise ValueError('missing APK')
        with apk.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != package['sha256']:
                raise ValueError(f'producer digest mismatch: {apk.name}')
    return paths


def size(path):
    return int(subprocess.check_output(['du', '-sx', '-B1', '--', path]).split()[0])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', required=True)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    work = Path(args.work).absolute()
    repo = Path(args.repo).absolute()
    if (not args.work or not args.repo or work == Path('/') or work.resolve() != work
            or work.name == 'kernel-tools' or (work / 'pkg-state').is_symlink()):
        parser.error('unsafe or reserved workspace')
    if not (work / 'pkg-state').is_dir():
        print('No package state')
        return
    records = sources(repo)
    legacy = legacy_sources(records)
    total = 0
    errors = 0
    for state in sorted((work / 'pkg-state').iterdir()):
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
