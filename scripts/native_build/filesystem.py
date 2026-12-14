"""Filesystem operations for native root and repository transactions."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

from native_build.compat import native_seed


def rm_tree(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or path.is_file():
        path.unlink()
        return
    native_seed.make_tree_writable(path)
    try:
        shutil.rmtree(path)
    except PermissionError:
        subprocess.run(
            ['unshare', '--user', '--map-root-user', '--', 'rm', '-rf', str(path)],
            check=True,
        )


def write_text_atomic(path: Path, content: str, mode: int = 0o644) -> bool:
    """Write content atomically only when changed; returns True if updated."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        try:
            if path.read_text() == content:
                return False
        except OSError:
            pass
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_text(content)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    return True


def link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)
