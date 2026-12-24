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

    return _entries_sha256((p.relative_to(root).as_posix(), p) for p in entries)


def _entries_sha256(entries) -> str:
    h = hashlib.sha256()
    for rel, entry in sorted(entries):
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


def recipe_sha256(paths, repo: Path, work: Path) -> str:
    """Keep names relative to their input root. Never resolve a leaf symlink."""
    roots = (('recipe', Path.cwd()), ('work', work), ('repo', repo))

    def label(path):
        for name, root in roots:
            if path.is_relative_to(root):
                return f'{name}/{path.relative_to(root)}'
        return str(path)

    return _entries_sha256((label(path), path) for path in paths)


if __name__ == '__main__':
    import sys

    paths = {Path(os.path.abspath(os.fsdecode(p))) for p in sys.stdin.buffer.read().split(b'\0') if p}
    print(recipe_sha256(paths, Path(sys.argv[1]), Path(sys.argv[2])))
