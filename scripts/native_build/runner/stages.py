"""Resolve bootstrap stages and call the corresponding root verifiers."""

from __future__ import annotations

import os
from pathlib import Path

from native_build.compat import native_seed
from native_build.m2.toolchain import DEFAULT_OUTPUT_REL as M2_DEFAULT_OUTPUT_REL, M2_ROOT_NAME
from native_build.paths import (
    BOOTSTRAP_ROOT_NAME, DEFAULT_M3_REL, DEFAULT_NATIVE_ROOT_MANIFEST_REL, DEFAULT_NATIVE_ROOT_REL,
    M3_ROOT_NAME, SCRIPTS_DIR, WAVE1_ROOT_NAME,
)
from native_build.root.bootstrap import m3
from native_build.root.bootstrap.initial import verify_bootstrap_root
from native_build.root.bootstrap.wave1 import verify_wave1_root
from native_build.root.verification import verify_native_root


M1_STAGES = ('m1', 'm2-base')
SUPPORTED_STAGES = ('native', 'm1-host-tools', *M1_STAGES,
                    'm2', 'm3-wave1-bootstrap', 'm3-wave1', 'm3')


def verify_m3_bootstrap_root(
    m3_dir: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return verify_bootstrap_root(
        m3_dir,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        check_tree_hash=check_tree_hash,
    )


def verify_m3_wave1_root(
    m3_dir: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return verify_wave1_root(
        m3_dir,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        repo=base_repo,
        check_tree_hash=check_tree_hash,
        check_apk_audit=False,
    )


def verify_m3_root(
    m3_dir: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return m3.verify_m3_root(
        m3_dir,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        repo=base_repo,
        check_tree_hash=check_tree_hash,
        check_apk_audit=False,
    )


def verify_unified_native_root(
    root_dir: Path,
    manifest_path: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return verify_native_root(
        root_dir,
        manifest_path,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        repo=base_repo,
        check_tree_hash=check_tree_hash,
        check_apk_audit=False,
    )


def resolve_stage_root(
    repo: Path,
    stage: str,
    seed_dir: Path | None,
    root_dir: Path | None = None,
    root_manifest: Path | None = None,
) -> tuple[str, Path, Path]:
    if stage == 'native':
        rdir = (root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)).resolve()
        rman = (root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)).resolve()
        return stage, rman, rdir
    if stage == 'm1-host-tools':
        if seed_dir is None:
            raise ValueError('M1 host tools require an explicit --seed-dir')
        base = seed_dir.resolve()
        return stage, base, base / 'sysroot'
    if stage in M1_STAGES:
        base = (seed_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
        root_name = 'm2-tools-root' if stage == 'm2-base' else native_seed.SEED_ROOT_NAME
        return stage, base, base / root_name
    if stage == 'm2':
        base = (seed_dir or (repo / M2_DEFAULT_OUTPUT_REL)).resolve()
        return stage, base, base / M2_ROOT_NAME
    if stage == 'm3-wave1-bootstrap':
        base = (seed_dir or (repo / DEFAULT_M3_REL)).resolve()
        return stage, base, base / BOOTSTRAP_ROOT_NAME
    if stage == 'm3-wave1':
        base = (seed_dir or (repo / DEFAULT_M3_REL)).resolve()
        return stage, base, base / WAVE1_ROOT_NAME
    if stage == 'm3':
        base = (seed_dir or (repo / DEFAULT_M3_REL)).resolve()
        return stage, base, base / M3_ROOT_NAME
    raise ValueError(f'Unsupported stage {stage!r}; expected one of {SUPPORTED_STAGES}')
