"""Native output locations and host tools."""

from __future__ import annotations

import os
from pathlib import Path


SCRIPTS_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SEED_OUTPUT_REL = 'build_dir/native-seed'
SEED_TOPDIR_NAME = 'topdir'
DEFAULT_M3_REL = 'build_dir/native-m3'
DEFAULT_NATIVE_ROOT_REL = 'build_dir/native-root'
DEFAULT_NATIVE_ROOT_MANIFEST_REL = 'build_dir/native-root.manifest.json'
DEFAULT_UNIFIED_REPO_REL = 'bin/systemd/packages/x86_64'
DEFAULT_NATIVE_WORK_REL = 'build_dir/native'


BOOTSTRAP_ROOT_NAME = 'm3-wave1-bootstrap-root'
BOOTSTRAP_MANIFEST_NAME = 'm3-wave1-bootstrap-manifest.json'
WAVE1_ROOT_NAME = 'm3-wave1-root'
WAVE1_MANIFEST_NAME = 'm3-wave1-manifest.json'
WAVE1_REPO_NAME = 'm3-wave1-repo'
M3_ROOT_NAME = 'seed-root-m3'
M3_MANIFEST_NAME = 'm3-manifest.json'
M3_REPO_NAME = 'repo'


def native_host_root(repo: Path) -> Path:
    return Path(os.environ.get('NATIVE_HOST_ROOT') or repo / 'build_dir/native-host').resolve()


def find_host_apk(repo: Path, seed_dir: Path | None = None) -> Path:
    host_root = native_host_root(repo)
    candidates = [host_root / 'staging_dir/host/bin/apk']
    if os.environ.get('NATIVE_HOST_ROOT'):
        if candidates[0].is_file():
            return candidates[0].resolve()
        raise FileNotFoundError(f'Missing host apk binary: {candidates[0]}')
    candidates.append(host_root / 'bin/apk')
    if seed_dir is not None:
        candidates.append(seed_dir / SEED_TOPDIR_NAME / 'staging_dir/host/bin/apk')
    candidates.append(
        repo / DEFAULT_SEED_OUTPUT_REL / SEED_TOPDIR_NAME / 'staging_dir/host/bin/apk'
    )
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    raise FileNotFoundError(f'Missing host apk binary (checked: {[str(c) for c in candidates]})')
