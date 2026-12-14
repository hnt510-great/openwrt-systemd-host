"""Deterministic file and tree digests for native build inputs."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def compute_tree_sha256(root: Path) -> str:
    """Compute a deterministic digest over all entries (paths, types, modes, symlinks, contents)."""
    h = hashlib.sha256()
    root = root.resolve()
    entries: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        dpath = Path(dirpath)
        for name in dirnames:
            entries.append(dpath / name)
        for name in filenames:
            entries.append(dpath / name)

    entries.sort(key=lambda p: p.relative_to(root).as_posix())
    for entry in entries:
        rel = entry.relative_to(root).as_posix()
        st = os.lstat(entry)
        mode = stat.S_IMODE(st.st_mode)
        if stat.S_ISLNK(st.st_mode):
            target = os.readlink(entry)
            h.update(f'L {rel} -> {target}\n'.encode('utf-8'))
        elif stat.S_ISDIR(st.st_mode):
            h.update(f'D {rel} {mode:04o}\n'.encode('utf-8'))
        elif stat.S_ISREG(st.st_mode):
            digest = sha256_file(entry)
            h.update(f'F {rel} {mode:04o} {digest}\n'.encode('utf-8'))
        else:
            h.update(f'O {rel} {st.st_mode:o}\n'.encode('utf-8'))
    return h.hexdigest()
