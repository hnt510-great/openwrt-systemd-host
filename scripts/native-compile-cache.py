#!/usr/bin/env python3
"""Record the inputs and signed outputs of a completed native build."""

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile


def load_native_root():
    path = Path(__file__).with_name('native-root.py')
    spec = importlib.util.spec_from_file_location('native_root', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


native_root = load_native_root()
sha256_file = native_root.native_seed.sha256_file


def inspect_make(command: list[str]) -> tuple[bytes, dict[str, str]]:
    with tempfile.TemporaryDirectory(prefix='native-compile-inputs.') as work:
        output = Path(work) / 'inputs'
        query = [*command]
        goal = query.index('compile')
        query[goal:goal + 1] = [f'NATIVE_INPUT_OUTPUT={output}',
                               'NATIVE_APK_REUSE_INPUTS=1', 'native-build-inputs']
        subprocess.run(query, check=True, stdout=subprocess.DEVNULL, close_fds=False)
        data = output.read_bytes()
    fields = dict(line.split('=', 1) for line in data.decode().splitlines()
                  if line.startswith('REUSE_') and '=' in line)
    return data, fields


def source_digest(recipe: Path, data: bytes, fields: dict[str, str]) -> str:
    # The preparation stamp is diagnostic output and may use the old mtime key.
    values = b'\n'.join(line for line in data.splitlines()
                        if not line.startswith(b'REUSE_PREPARED_STAMP='))
    inputs = {
        'make_values': hashlib.sha256(values).hexdigest(),
        'recipe': native_root.native_seed.compute_tree_sha256(recipe),
        'makefiles': {name: sha256_file(recipe / name)
                      for name in fields['REUSE_MAKEFILES'].split()},
        'native_root': sha256_file(Path(fields['REUSE_ROOT_MANIFEST'])),
        'native_host': sha256_file(Path(fields['REUSE_HOST_MANIFEST'])),
    }
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def snapshot(source: str, inputs: str, fields: dict[str, str]) -> tuple[dict, list[Path]]:
    repo_dir = Path(fields['REUSE_REPO_DIR'])
    overlay = json.loads(Path(fields['REUSE_OVERLAY_SOURCES']).read_text())
    root = json.loads(Path(fields['REUSE_ROOT_MANIFEST']).read_text())
    if overlay['root_generation_id'] != root['generation_id']:
        raise ValueError('build overlay belongs to a different native root')

    producers = native_root._read_producers_ledger(repo_dir)
    for name, package in overlay['overlay_packages'].items():
        entry = producers[name]
        if (entry['filename'] != package['filename'] or entry['sha256'] != package['sha256']
                or sha256_file(repo_dir / entry['filename']) != entry['sha256']):
            raise ValueError(f'build overlay dependency changed: {name}')

    install_stamp = Path(fields['REUSE_INSTALL_STAMP'])
    if set(install_stamp.read_text().split()) != set(fields['REUSE_IMAGE_PACKAGES'].split()):
        raise ValueError('image package selection changed')

    outputs = {}
    paths = []
    by_filename = {entry['filename']: entry for entry in producers.values()}
    for output in fields['REUSE_APKS'].split():
        name, filename = output.split(':', 1)
        path = Path(filename)
        if path.parent.resolve() != repo_dir.resolve():
            raise ValueError(f'APK is outside the unified repository: {path}')
        stamp = Path(fields['REUSE_STAGING_ROOT']) / 'stamp' / f'.{name}_installed'
        if not stamp.is_file():
            raise ValueError(f'missing package staging stamp: {name}')
        entry = by_filename[path.name]
        digest = sha256_file(path)
        if (entry['filename'] != path.name or entry['sha256'] != digest
                or entry['track'] != 'userspace' or entry['source'] != source):
            raise ValueError(f'APK is not the recorded output of {source}: {path.name}')
        outputs[path.name] = digest
        paths.append(path)
    if not paths:
        raise ValueError('no selected APK outputs')
    return {'version': 1, 'inputs': inputs, 'overlay': overlay, 'apks': outputs}, paths


def verify_apks(repo: Path, fields: dict[str, str], apks: list[Path]) -> None:
    native_root._verify_apk_files_signed(native_root.find_host_apk(repo),
                                        Path(fields['REUSE_PUBLIC_KEY']), apks)


def build_stamp(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except FileNotFoundError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', required=True)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if len(args.command) < 2 or args.command[0] != '--':
        parser.error('expected -- followed by the package make command')
    command = args.command[1:]
    flags = os.environ.get('MAKEFLAGS', '').partition(' ')[0]
    if not flags.startswith('--') and any(flag in flags for flag in 'Bnqt'):
        os.execvp(command[0], command)

    repo = Path(__file__).resolve().parents[1]
    recipe = repo / args.recipe
    errors = (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.CalledProcessError)
    try:
        data, fields = inspect_make(command)
        inputs = source_digest(recipe, data, fields)
        receipt = Path(fields['REUSE_RECEIPT'])
        stamp = Path(fields['REUSE_BUILT_STAMP'])
    except errors:
        os.execvp(command[0], command)

    before = build_stamp(stamp)
    result = subprocess.run(command, close_fds=False)
    after = build_stamp(stamp)
    if result.returncode or after is None or after == before:
        return result.returncode

    try:
        if source_digest(recipe, data, fields) == inputs:
            with Path(fields['REUSE_REPO_LOCK']).open('rb') as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
                current, apks = snapshot(args.recipe, inputs, fields)
                verify_apks(repo, fields, apks)
                native_root._write_text_atomic(receipt, json.dumps(current, sort_keys=True) + '\n')
    except errors as exc:
        print(f'Native signed build receipt unavailable for {args.recipe}: {exc}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
