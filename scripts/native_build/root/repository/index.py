"""Read, validate and refresh signed repository indexes."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from native_build import hashing
from native_build.filesystem import link_or_copy, write_text_atomic
from native_build.paths import find_host_apk


def read_repo_index_manifest(
    manifest_file: Path,
) -> tuple[dict[str, tuple[int, int, str]], str | None]:
    """Read cached (size, mtime_ns, sha256) entries and @sign line from .repo-index.manifest."""
    entries: dict[str, tuple[int, int, str]] = {}
    sign_line: str | None = None
    if not manifest_file.is_file():
        return entries, sign_line
    try:
        for raw in manifest_file.read_text().splitlines():
            if not raw:
                continue
            if raw.startswith('@sign\t'):
                sign_line = raw
                continue
            parts = raw.split('\t')
            if len(parts) != 4:
                continue
            name, size_s, mtime_s, sha = parts
            entries[name] = (int(size_s), int(mtime_s), sha)
    except (OSError, ValueError):
        return {}, None
    return entries, sign_line


def format_repo_index_manifest(
    entries: dict[str, tuple[int, int, str]],
    sign_line: str,
) -> str:
    lines = [
        f'{name}\t{size}\t{mtime_ns}\t{sha}'
        for name, (size, mtime_ns, sha) in sorted(entries.items())
    ]
    lines.append(sign_line)
    return '\n'.join(lines) + '\n'


IndexEntries = dict[str, tuple[int, int, str]]


def retained_entries(
    repo_dir: Path,
    stats: dict[str, os.stat_result],
    cached: IndexEntries,
    exclude: set[str] | None = None,
) -> tuple[IndexEntries, set[str]]:
    """Reuse digests only for retained files whose size and mtime still match."""
    entries = {}
    changed = set()
    for name in sorted(stats.keys() - (exclude or set())):
        st = stats[name]
        prior = cached.get(name)
        if prior is not None and prior[:2] == (st.st_size, st.st_mtime_ns):
            entries[name] = prior
        else:
            entries[name] = (st.st_size, st.st_mtime_ns, hashing.sha256_file(repo_dir / name))
            changed.add(name)
    return entries, changed


def stage_index(
    host_apk: Path,
    repo_dir: Path,
    staging: Path,
    keys_dir: Path,
    sign_key: Path,
    *,
    retained: IndexEntries,
    rehashed: set[str],
    staged: set[str],
    reuse: bool,
) -> Path:
    """Build a candidate index in the transaction directory, leaving the live one intact."""
    previous = repo_dir / 'packages.adb'
    reuse = reuse and previous.is_file() and previous.stat().st_size > 0
    output = staging / 'packages.adb'
    apks = staging / 'apks'
    cmd = [
        str(host_apk), 'mkndx', '--root', str(staging), '--keys-dir', str(keys_dir),
        '--allow-untrusted', '--sign', str(sign_key.resolve()), '--output', str(output),
    ]
    if reuse:
        cmd.extend(['-x', str(previous)])
    for name in sorted(retained.keys() | staged):
        # mkndx -x must not reuse stale metadata for a same-version replacement.
        if name in staged:
            cmd.append(f'{name}.staged')
        else:
            filename = f'{name}.staged' if reuse and name in rehashed else name
            link_or_copy(repo_dir / name, apks / filename)
            cmd.append(filename)
    subprocess.run(cmd, cwd=apks, stdout=subprocess.DEVNULL, check=True)
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f'apk mkndx produced empty index in {repo_dir}')
    return output


def refresh_repo_index(
    repo: Path,
    package_dir: Path,
    lock_file: Path,
    sign_key: Path,
    pub_key: Path,
    force: bool = False,
) -> bool:
    """Atomically rebuild signed packages.adb under LOCK_EX using incremental SHA-256 and apk mkndx -x."""
    repo = repo.resolve()
    package_dir = package_dir.resolve()
    lock_file = lock_file.resolve()
    package_dir.mkdir(parents=True, exist_ok=True)
    lock_file.parent.mkdir(parents=True, exist_ok=True)

    host_apk = find_host_apk(repo)
    pub_key_sha = hashing.sha256_file(pub_key)
    sign_line = f'@sign\t{sign_key.resolve()}\t{pub_key_sha}'

    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        existing_stats: dict[str, os.stat_result] = {}
        with os.scandir(package_dir) as it:
            for entry in it:
                if entry.name.endswith('.apk') and entry.is_file():
                    existing_stats[entry.name] = entry.stat()
        apks = sorted(existing_stats.keys())
        adb = package_dir / 'packages.adb'
        manifest_file = package_dir / '.repo-index.manifest'

        if not apks:
            adb.unlink(missing_ok=True)
            manifest_file.unlink(missing_ok=True)
            return False

        cached_entries, cached_sign_line = read_repo_index_manifest(manifest_file)
        new_entries, changed_names = retained_entries(package_dir, existing_stats, cached_entries)
        removed_names = set(cached_entries.keys()) - set(apks)
        if (
            not force
            and not changed_names
            and not removed_names
            and cached_sign_line == sign_line
            and adb.is_file()
            and adb.stat().st_size > 0
        ):
            return False

        manifest_text = format_repo_index_manifest(new_entries, sign_line)
        with tempfile.TemporaryDirectory(dir=package_dir, prefix='.idx-tmp.') as td:
            td_path = Path(td)
            apks_dir = td_path / 'apks'
            apks_dir.mkdir(parents=True, exist_ok=True)
            keys_dir = td_path / 'etc/apk/keys'
            keys_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
            tmp_adb = stage_index(
                host_apk, package_dir, td_path, keys_dir, sign_key,
                retained=new_entries, rehashed=changed_names, staged=set(),
                reuse=not force and cached_sign_line in (None, sign_line),
            )
            os.replace(tmp_adb, adb)
            max_mtime_ns = max(st.st_mtime_ns for st in existing_stats.values())
            if adb.stat().st_mtime_ns < max_mtime_ns:
                os.utime(adb, ns=(max_mtime_ns, max_mtime_ns))
            write_text_atomic(manifest_file, manifest_text)
        return True
