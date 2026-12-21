"""Preserve verified kernel and support objects across batch changes."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from native_build.hashing import sha256_file
from native_build.inputs import digest
from native_build.kernel.inputs import linux_object_inputs
from native_build.kernel.support import copy_grub


def prepared_timestamp(linux: Path) -> str | None:
    """Preserve the original Kbuild time across a packaging-only retry."""
    headers = list(linux.glob('linux-*/include/generated/utsversion.h'))
    if len(headers) != 1:
        return None
    # Only accept the fixed gmtime format used by include/kernel.mk.
    match = re.search(r' ([A-Z][a-z]{2} [A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4})"$',
                      headers[0].read_text())
    return match[1] if match else None


def record_objects(record, *paths):
    """Keep the device/inode pairs for prune and a persistent filesystem ID for rebuilds."""
    record['inodes'] = {}
    record['fsids'] = {}
    for path in paths:
        if not path.exists():
            continue
        st = path.stat()
        record['inodes'][str(path)] = [st.st_dev, st.st_ino]
        fsid = getattr(os.statvfs(path), 'f_fsid', 0)
        if fsid:
            record['fsids'][str(path)] = fsid


def check_ownership(prior, ownership):
    """Refuse to rotate or rebuild in a directory claimed by another workspace."""
    for name in ('linux', 'cache'):
        item = Path(ownership[name])
        if item.resolve() != item:
            raise RuntimeError(f'Unsafe kernel objects: {item}')
        if not item.exists():
            continue
        if not item.is_dir() or any(prior.get(k) != ownership[k] for k in ('work', 'linux', 'cache')):
            raise RuntimeError(f'Unmanaged kernel objects: {item}')
        inode = prior.get('inodes', {}).get(str(item))
        fsid = prior.get('fsids', {}).get(str(item))
        if inode is None and fsid is None:
            continue
        st = item.stat()
        # Btrfs assigns a new anonymous device number on mount. Its fsid
        # identifies the filesystem and subvolume across reboots. Old
        # receipts without this evidence still require the exact device.
        if fsid:
            matches = (isinstance(inode, list) and len(inode) == 2 and inode[1] == st.st_ino
                       and fsid == getattr(os.statvfs(item), 'f_fsid', 0))
        else:
            matches = inode == [st.st_dev, st.st_ino]
        if not matches:
            raise RuntimeError(f'Replaced kernel objects: {item}')


def reusable_tree(phase, linux, prior, sequence, inputs):
    key = prior.get('linux_batch', prior.get('batch', ''))
    if not isinstance(key, str) or not re.fullmatch(r'KBUILD_INPUT_KEY=[0-9a-f]{64}-' + sequence, key):
        return None
    record = phase / 'inputs.json'
    if record.is_symlink():
        return None
    try:
        old = json.loads(record.read_text())
        if (prior.get('batch') != f'KBUILD_INPUT_KEY={digest(old)}-{sequence}'
                or linux_object_inputs(old) != linux_object_inputs(inputs)):
            return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    # Ignore the _check and _check.1 companions from include/depends.mk.
    prefix = '.prepared_' + key.split('=')[1] + '_'
    stamps = [p for p in linux.glob('linux-*/' + prefix + '*')
              if re.fullmatch(r'[0-9a-f]{32}', p.name[len(prefix):])]
    if len(stamps) != 1 or not stamps[0].is_file() or stamps[0].resolve() != stamps[0]:
        return None
    return stamps[0].parent, key


def rotate_support(phase, prior, support, manifest):
    """An interrupted Make can leave fresh but truncated objects behind."""
    if not phase.exists():
        return
    # The phase clears the completion receipt before Make and the CLI writes
    # it only after the signed group and its manifest have been committed.
    if manifest and prior.get('manifest') == manifest and prior.get('support') == support:
        return
    phase.rename(phase.with_name('.previous-' + os.urandom(8).hex()))


def stage_verified_grub(manifest, image, packages):
    """Restore immutable boot media and signed APKs, never an old Make tree."""
    copy_grub(manifest, image)
    (image / 'grub').rename(image / 'grub2')
    for name in ('grub2', 'grub2-efi'):
        entry = manifest['support_packages'][name]
        filename = entry['filename']
        if Path(filename).name != filename or entry['source_path'] != 'boot/grub2':
            raise ValueError(f'Invalid GRUB support package: {name}')
        dest = packages / filename
        with (Path(manifest['packages_dir']) / 'support' / filename).open('rb') as src, dest.open('xb') as out:
            shutil.copyfileobj(src, out)
        if sha256_file(dest) != entry['sha256']:
            raise RuntimeError(f'GRUB package changed during assembly: {name}')


def rotate_batch(directory, phase, linux, prior, ownership, inputs):
    """Keep only a matching Linux tree. External modules and staging are batch-local."""
    key = ownership['batch']
    sequence = key.rsplit('-', 1)[1]
    if not sequence.isdecimal() or key != f'KBUILD_INPUT_KEY={digest(inputs)}-{sequence}':
        raise ValueError('Invalid current kernel object key')
    ownership['linux_batch'] = key
    reuse = reusable_tree(phase, linux, prior, sequence, inputs)
    if reuse:
        tree, ownership['linux_batch'] = reuse
        if prior['batch'] == key:
            return
    previous = directory / ('.previous-' + os.urandom(8).hex())
    if phase.exists():
        os.rename(phase, previous)
    if not reuse:
        # Even a same-batch stamp cannot stand in for a missing or corrupt record.
        if linux.exists():
            previous.mkdir(exist_ok=True)
            os.rename(linux, previous / 'linux-objects')
        return
    retired = previous / 'package-objects'
    retired.mkdir()
    for item in linux.iterdir():
        if item != tree:
            shutil.move(item, retired / item.name)
    print(f'Reusing prepared Linux tree: {tree.name}', flush=True)
