"""Read installed packages, inspect APK metadata and verify signatures."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def _normalize_merged_usr_link(link_path: str) -> str:
    if link_path.startswith('/bin/'):
        return '/usr' + link_path
    if link_path.startswith('/sbin/'):
        return '/usr' + link_path
    if link_path.startswith('/lib/'):
        return '/usr' + link_path
    return link_path


def select_alternatives(staging: Path, packages: set[str] | None = None) -> dict[str, tuple[int, str, str]]:
    """Select the highest-priority merged-usr alternatives declared by installed APKs."""
    alts_dir = staging / 'usr/lib/apk/packages'
    best: dict[str, tuple[int, str, str]] = {}
    if alts_dir.is_dir():
        for alt_file in sorted(alts_dir.glob('*.alternatives')):
            if packages is not None and alt_file.stem not in packages:
                continue
            if alt_file.resolve() != alt_file.absolute() or not alt_file.is_file():
                raise ValueError(f'Invalid APK alternatives file: {alt_file}')
            tokens = alt_file.read_text(errors='replace').split()
            for tok in tokens:
                parts = tok.split(':')
                if len(parts) != 3:
                    continue
                try:
                    prio = int(parts[0])
                except ValueError:
                    continue
                link_path = _normalize_merged_usr_link(parts[1])
                target = _normalize_merged_usr_link(parts[2])
                prev = best.get(link_path)
                if prev is None or prio > prev[0]:
                    best[link_path] = (prio, target, alt_file.stem)
    return best


def parse_apk_installed_db(installed_path: Path) -> dict[str, str]:
    """Parse /usr/lib/apk/db/installed -> {pkg_name: version}."""
    pkgs: dict[str, str] = {}
    cur_pkg: str | None = None
    cur_ver: str | None = None
    for raw in installed_path.read_text(errors='replace').splitlines():
        if not raw:
            if cur_pkg and cur_ver:
                pkgs[cur_pkg] = cur_ver
            cur_pkg = None
            cur_ver = None
            continue
        if raw.startswith('P:'):
            cur_pkg = raw[2:]
        elif raw.startswith('V:'):
            cur_ver = raw[2:]
    if cur_pkg and cur_ver:
        pkgs[cur_pkg] = cur_ver
    return pkgs


def adbdump_json(host_apk: Path, path: Path) -> dict:
    out = subprocess.check_output(
        [str(host_apk), 'adbdump', '--format', 'json', str(path)],
        text=True,
    )
    return json.loads(out)


def repo_pkg_versions(host_apk: Path, repo_dir: Path) -> dict[str, str]:
    data = adbdump_json(host_apk, repo_dir / 'packages.adb')
    return {p['name']: p['version'] for p in data.get('packages', [])}


def compare_apk_versions(host_apk: Path, candidate: str, published: str) -> str:
    return subprocess.check_output(
        [str(host_apk), 'version', '-t', candidate, published], text=True,
    ).strip()


def index_apk_files(host_apk: Path, keys_dir: Path, apks: list[Path]) -> dict:
    with tempfile.TemporaryDirectory(prefix='apk-index-check.') as td:
        rebuilt = Path(td) / 'packages.adb'
        subprocess.run(
            [str(host_apk), 'mkndx', '--keys-dir', str(keys_dir), '--output', str(rebuilt), *map(str, apks)],
            stdout=subprocess.DEVNULL, check=True,
        )
        return adbdump_json(host_apk, rebuilt)


def verify_signed_apk_repo(host_apk: Path, repo_dir: Path, keys_dir: Path) -> dict:
    index = repo_dir / 'packages.adb'
    apks = sorted(repo_dir.glob('*.apk'))
    if not index.is_file() or not apks:
        raise RuntimeError(f'{repo_dir}: missing signed index or APKs')
    verify_signed_apk_files(host_apk, keys_dir, [index])
    indexed = adbdump_json(host_apk, index)
    indexed_names = {f"{p['name']}-{p['version']}.apk" for p in indexed['packages']}
    if indexed_names != {apk.name for apk in apks}:
        raise RuntimeError(f'{repo_dir}: signed index does not match APK filenames')
    verify_signed_apk_files(host_apk, keys_dir, apks)
    # Compare both metadata and payload hashes against the authenticated index.
    if indexed != index_apk_files(host_apk, keys_dir, apks):
        raise RuntimeError(f'{repo_dir}: signed index does not match APK contents')
    return indexed


def verify_apk_batches(paths, verify):
    """Bound argv and distribute large repositories across independent apk verify calls."""
    files = list(paths)
    if not files:
        return
    size = 200
    if len(files) <= size:
        verify(files)
        return

    # Decompression dominates large desktop feeds. Spread the biggest archives
    # over different workers. Every view still verifies every file each time.
    workers = min(6, os.cpu_count() or 1)
    files.sort(key=lambda p: Path(p).stat().st_size, reverse=True)

    def check(group):
        for i in range(0, len(group), size):
            verify(group[i:i + size])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Consume all futures so a failed signature always reaches the caller.
        list(pool.map(check, (files[i::workers] for i in range(workers))))


def verify_signed_apk_files(host_apk: Path, keys_dir: Path, apks: list[Path]) -> None:
    res = subprocess.run(
        [str(host_apk), 'verify', '--keys-dir', str(keys_dir), *map(str, apks)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f'APK signature verification failed:\n{res.stdout}')


def verify_apk_files_signed(host_apk: Path, pub_key: Path, apk_paths: list[Path]) -> None:
    if not apk_paths:
        return
    with tempfile.TemporaryDirectory(prefix='apk-sig-verify.') as td:
        keys_dir = Path(td)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        verify_signed_apk_files(host_apk, keys_dir, apk_paths)


def apk_header_paths(host_apk: Path, apk: Path) -> list[str]:
    paths = adbdump_json(host_apk, apk)['paths']
    return sorted(f'{entry["name"]}/{item["name"]}' for entry in paths
                  if entry.get('name', '').startswith('usr/include')
                  for item in entry.get('files', []))


def apk_db_identity(info: dict) -> str:
    return 'Q1' + base64.b64encode(bytes.fromhex(info['hashes'])[:20]).decode()


def installed_apk_identities(path: Path) -> dict[str, str]:
    identities = {}
    for record in path.read_text().split('\n\n'):
        fields = dict(line.split(':', 1) for line in record.splitlines()
                      if line.startswith(('P:', 'C:')))
        if 'P' in fields:
            identities[fields['P']] = fields['C']
    return identities
