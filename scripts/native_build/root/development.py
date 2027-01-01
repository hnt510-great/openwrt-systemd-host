"""File inventories for the development APKs selected by the signed solver."""

from __future__ import annotations

import fcntl
import hashlib
import json
from pathlib import Path
import re
import stat

from native_build.apk import adbdump_json
from native_build.filesystem import write_text_atomic
from native_build.root.metadata import package_abi, strip_abi_suffix


def _digest(data: str) -> str:
    return hashlib.sha256(data.encode()).hexdigest()


def _payload(apk: dict) -> dict:
    # APK v3 records file digests and the type/target of links in its
    # authenticated metadata. Package scripts and timestamps are not headers.
    result = {}
    for folder in apk['paths']:
        directory = folder.get('name', '')
        if (directory + '/').startswith(('usr/lib/apk/packages/', 'lib/apk/packages/')):
            continue
        for file in folder.get('files', []):
            path = Path(directory) / file['name']
            if path.is_absolute() or '..' in path.parts or str(path) in result:
                raise ValueError(f'invalid APK development path: {path}')
            mode = file['acl']['mode']
            if 'target' in file:
                raw = bytes.fromhex(file['target'])
                kind = 'link' if int.from_bytes(raw[:2], 'little') == stat.S_IFLNK else 'special'
                value = raw[2:].decode(errors='surrogateescape')
            else:
                kind, value = 'file', file['hash']
                if not re.fullmatch('[0-9a-f]{64}', value):
                    raise ValueError(f'invalid development digest: {path}')
            result[str(path)] = [kind, mode, value]
    return result


def _development_hash(files: dict) -> str:
    """Match compute_idir_dev_hash using the signed APK's actual file digests."""
    lines = []
    for path, (kind, mode, value) in sorted(files.items()):
        if kind == 'file':
            lines.append(f'F {path} {mode:04o} {value}\n')
        elif kind == 'link':
            lines.append(f'L {path} -> {value}\n')
        else:
            raise ValueError(f'unsupported development file: {path}')
    return _digest(''.join(lines))


def _paths(directory: Path, sha: str) -> tuple[Path, Path]:
    if not re.fullmatch('[0-9a-f]{64}', sha):
        raise ValueError('invalid development APK key')
    return directory / (sha + '.json'), directory / (sha + '.sha256')


def _inventory(directory: Path, host_apk: Path, apk: Path, sha: str, expected: str = '') -> str:
    """Serialize first use. Share one checksummed inventory per signed APK."""
    manifest, checksum = _paths(directory, sha)
    with (directory / (sha + '.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if manifest.is_file() and checksum.is_file():
            key, _, dev = checksum.read_text().strip().partition(' ')
            if (re.fullmatch('[0-9a-f]{64}', key) and (not expected or dev == expected)
                    and _digest(manifest.read_text()) == key):
                return key
        files = _payload(adbdump_json(host_apk, apk))
        dev = _development_hash(files)
        if expected and dev != expected:
            raise ValueError(f'signed development files differ from Make input: {apk.name}')
        data = json.dumps(files, sort_keys=True, separators=(',', ':'))
        key = _digest(data)
        write_text_atomic(manifest, data)
        write_text_atomic(checksum, f'{key} {dev}\n')
        return key


def development_inputs(directory: Path, host_apk: Path, repo_dir: Path, packages: dict,
                       indexed: dict, digest: str, tools: list[str]) -> dict:
    """Called under the repository read lock, after verify_overlay_packages."""
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError('unsafe inventory directory')
    dev = dict(line[4:].split('=', 1) for line in digest.splitlines() if line.startswith('DEV:'))
    selected = {}
    for name, record in packages.items():
        info = indexed[name, record['version']]
        abi = package_abi(info)
        base = strip_abi_suffix(name, abi)
        sha = record['sha256']
        item = {'apk': sha, 'abi': abi}
        # Tools may themselves be development packages. Changes to their
        # executables or command alternatives must always invalidate generators.
        if base in dev and name not in tools and base not in tools:
            item['manifest'] = _inventory(directory, host_apk, repo_dir / record['filename'], sha, dev[base])
        selected[name] = item
    return selected


def _load(directory: Path, item: dict) -> dict:
    path, _ = _paths(directory, item['apk'])
    data = path.read_text()
    if _digest(data) != item['manifest']:
        raise ValueError('development manifest checksum mismatch')
    return json.loads(data)


def development_delta(directory: Path, before: dict, after: dict) -> tuple[str, list[str]]:
    """Only edits to existing regular files can use positive include records."""
    if before.keys() != after.keys():
        return 'provider-set', []
    changes = set()
    reason = ''
    for name, old in before.items():
        new = after[name]
        if old == new:
            continue
        if old.get('abi') != new.get('abi'):
            return 'abi:' + name, []
        if 'manifest' not in old or 'manifest' not in new:
            return 'tool-or-runtime:' + name, []
        left, right = _load(directory, old), _load(directory, new)
        for path in left.keys() | right.keys():
            if left.get(path) == right.get(path):
                continue
            changes.add('/' + path)
            if path not in left or path not in right:
                reason = 'path-set'
            elif left[path][0] != 'file' or right[path][0] != 'file':
                reason = reason or 'link-or-type'
            elif left[path][1] != right[path][1]:
                reason = reason or 'mode'
    return reason, sorted(changes)
