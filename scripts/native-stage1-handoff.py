#!/usr/bin/env python3
"""Verify Stage 1 inputs before GCC revisits stage1-bubble after removing the host driver."""
import hashlib
import json
import posixpath
from pathlib import Path
import sys

TARGET = 'x86_64-openwrt-linux-gnu'
COMPONENTS = ('gcc', 'gmp', 'mpfr', 'mpc', 'isl', 'libbacktrace', 'libcody', 'libcpp', 'libdecnumber',
              'libiberty', 'lto-plugin', 'fixincludes', TARGET)
REQUIRED = ('gcc/xgcc', 'gcc/xg++', 'gcc/cc1', 'gcc/cc1plus', 'gcc/lto1',
            f'{TARGET}/libgcc/crtbegin.o', f'{TARGET}/libgcc/crtend.o',
            f'{TARGET}/libgcc/libgcc.a', f'{TARGET}/libstdc++-v3/src/.libs/libstdc++.a')


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory(build):
    result = {}
    source = build.parent / ('src' if build == Path('/work/build') else build.name.removesuffix('-build'))
    current = (build / 'stage_current').read_text().strip()
    for name in COMPONENTS:
        dirs = [build / ('stage1-' + name)]
        if current == 'stage1':
            dirs.append(build / name)
        elif current == 'stage2':
            dirs.append(build / ('prev-' + name))
        directory = next((path for path in dirs if path.is_dir()), None)
        if directory is None:
            continue
        for path in directory.rglob('*'):
            key = Path(name) / path.relative_to(directory)
            if path.is_symlink():
                # GCC installs source links in its build tree, some using absolute sandbox paths.
                # Interpret the same logical name before and after rotating stage1-* directories.
                target = str(path.readlink())
                virtual = Path(posixpath.normpath(posixpath.join('/work/build', str(key.parent), target)))
                entry = {'link': target}
                if virtual.is_relative_to('/work/src'):
                    original = source / virtual.relative_to('/work/src')
                    if original.is_file():
                        entry['source_sha256'] = checksum(original)
                result[str(key)] = entry
            elif (path.is_file() and (path.stat().st_mode & 0o111 or path.suffix in ('.o', '.a', '.h')
                                      or '.so' in path.suffixes or ('libphobos' in key.parts and path.suffix in ('.d', '.spec')))):
                result[str(key)] = checksum(path)
    for path in (build / 'ada-generators').glob('*'):
        if path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o111:
            result[str(path.relative_to(build))] = checksum(path)
    missing = set(REQUIRED) - result.keys()
    if missing:
        raise ValueError(f'Stage 1 missing required outputs: {sorted(missing)}')
    return result


def verify(build, receipt):
    expected = json.loads(receipt.read_text())['stage1_files']
    actual = inventory(build)
    added = sorted(actual.keys() - expected.keys())
    if added:
        raise ValueError(f"Stage 1 has unrecorded files: {added}")
    for name, digest in expected.items():
        if actual.get(name) != digest:
            raise ValueError(f'Stage 1 identity mismatch: {name}')


if __name__ == '__main__':
    verify(Path.cwd(), Path(sys.argv[1]))
