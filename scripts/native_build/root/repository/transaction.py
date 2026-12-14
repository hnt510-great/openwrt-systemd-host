"""Commit staged APKs, producers and index as a recoverable batch."""

from __future__ import annotations

import os
from pathlib import Path

from native_build.filesystem import link_or_copy, write_text_atomic
from native_build.root.repository.index import format_repo_index_manifest
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME, write_producers_ledger


def commit_apk_repo(
    repo_dir: Path,
    staging_dir: Path,
    new_index: Path | None,
    entries: dict[str, tuple[int, int, str]],
    sign_line: str,
    producers: dict[str, dict],
    replacements: dict[str, tuple[Path, str]],
    stale_names: set[str],
    *,
    drop_index: bool = False,
) -> None:
    """Commit a staged APK batch under the write lock and restore it on error."""
    # An empty indexed repo withdraws the index. With indexing disabled leave it alone.
    if drop_index and (new_index is not None or entries or replacements):
        raise ValueError('Cannot drop the index of a non-empty repository')
    update_index = drop_index or new_index is not None
    index = repo_dir / 'packages.adb'
    manifest = repo_dir / '.repo-index.manifest'
    paths = [repo_dir / name for name in sorted(replacements.keys() | stale_names)]
    paths.append(repo_dir / PRODUCERS_LEDGER_NAME)
    if update_index:
        paths.extend((manifest, index))

    backup_dir = staging_dir / 'rollback'
    backup_dir.mkdir()
    backups: dict[Path, Path | None] = {}
    for path in paths:
        backup = None
        if path.exists():
            backup = backup_dir / path.name
            link_or_copy(path, backup)
        backups[path] = backup

    # Publish the index last so an interrupted writer leaves no active index.
    if update_index:
        index.unlink(missing_ok=True)
    try:
        for name, (staged, sha256) in replacements.items():
            dest = repo_dir / name
            os.replace(staged, dest)
            st = dest.stat()
            entries[name] = (st.st_size, st.st_mtime_ns, sha256)
        for name in sorted(stale_names):
            (repo_dir / name).unlink(missing_ok=True)
        write_producers_ledger(repo_dir, producers)
        if drop_index:
            write_text_atomic(manifest, format_repo_index_manifest({}, sign_line))
        elif new_index is not None:
            max_mtime_ns = max((entry[1] for entry in entries.values()), default=0)
            if new_index.stat().st_mtime_ns < max_mtime_ns:
                os.utime(new_index, ns=(max_mtime_ns, max_mtime_ns))
            write_text_atomic(manifest, format_repo_index_manifest(entries, sign_line))
            os.replace(new_index, index)
    except BaseException:
        # The old index is restored after all of its APKs and metadata.
        for path, backup in backups.items():
            if backup is None:
                path.unlink(missing_ok=True)
            else:
                os.rename(backup, path)
        raise
