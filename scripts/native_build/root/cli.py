"""Command handlers and argument definitions for native-root.py."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

from native_build.compat import checkout_lock, native_seed
from native_build.paths import (
    BOOTSTRAP_ROOT_NAME, DEFAULT_M3_REL, DEFAULT_NATIVE_ROOT_MANIFEST_REL, DEFAULT_NATIVE_ROOT_REL,
    DEFAULT_NATIVE_WORK_REL, DEFAULT_UNIFIED_REPO_REL, M3_REPO_NAME, M3_ROOT_NAME, SCRIPTS_DIR,
    WAVE1_REPO_NAME, WAVE1_ROOT_NAME, native_host_root,
)
from native_build.root import toolchain_packages
from native_build.root.assembly import assemble_native_root
from native_build.root.bootstrap.initial import assemble_bootstrap_root, verify_bootstrap_root
from native_build.root.bootstrap.m3 import assemble_m3_root, verify_m3_root
from native_build.root.bootstrap.overlay import overlay_install
from native_build.root.bootstrap.wave1 import assemble_wave1_root, verify_wave1_root
from native_build.root.metadata import (
    seed_kernel_baseline, seed_m2_baseline, seed_m3_baseline, seed_wave1_baseline, write_dev_hash,
)
from native_build.root.overlay import overlay_install_unified, write_overlay_tool_inputs
from native_build.root.repository.imports import import_m2_to_repo, import_m3_root_closure_to_repo
from native_build.root.repository.index import refresh_repo_index
from native_build.root.repository.producers import VALID_TRACKS
from native_build.root.repository.publish import publish_apks, remove_apks
from native_build.root.verification import verify_native_root
from native_build.root.workspace import prepare_workspace, sync_repo_metadata_to_workspace


def _parse_apk_spec(spec: str) -> tuple[str, Path, Path]:
    """Parse 'BASE_NAME:STAGED_APK:DEST_APK' spec."""
    parts = spec.split(':', 2)
    if len(parts) != 3 or not all(parts):
        raise ValueError(f'Invalid --apk spec (expected BASE:STAGED:DEST): {spec!r}')
    return parts[0], Path(parts[1]), Path(parts[2])


def _parse_dev_hash_spec(spec: str) -> tuple[Path, Path]:
    """Parse 'IDIR:OUTPUT' spec."""
    parts = spec.split(':', 1)
    if len(parts) != 2 or not all(parts):
        raise ValueError(f'Invalid --dev-hash spec (expected IDIR:OUTPUT): {spec!r}')
    return Path(parts[0]), Path(parts[1])


def _assemble_bootstrap(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    m1_dir = (args.m1_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    manifest = assemble_bootstrap_root(repo, m2_dir, m1_dir, out_dir, force=args.force,
                                       bootstrap_repo=args.bootstrap_repo)
    print(
        f"bootstrap root OK: {out_dir / BOOTSTRAP_ROOT_NAME} "
        f"({len(manifest['installed_packages'])} pkgs, tree={manifest['root_tree_sha256'][:16]}...)"
    )
    return 0


def _verify_bootstrap(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    errs = verify_bootstrap_root(out_dir, m2_dir=m2_dir, check_tree_hash=not args.fast)
    if errs:
        for e in errs:
            print(f'native-root ERROR: {e}', file=sys.stderr)
        return 1
    print(f'bootstrap root verify OK: {out_dir / BOOTSTRAP_ROOT_NAME}')
    return 0


def _assemble_wave1(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    stage_pkgs = (args.stage_packages_dir or (out_dir / 'stages/m3/packages')).resolve()
    with checkout_lock.acquire_checkout_lock(repo):
        manifest = assemble_wave1_root(repo, m2_dir, stage_pkgs, out_dir, force=args.force,
                                       bootstrap_repo=args.bootstrap_repo)
    print(
        f"m3-wave1-root OK: {out_dir / WAVE1_ROOT_NAME} "
        f"({len(manifest['installed_packages'])} pkgs, 0 M1, "
        f"apk_audit={manifest['apk_audit']}, tree={manifest['root_tree_sha256'][:16]}...)"
    )
    return 0


def _verify_wave1(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    errs = verify_wave1_root(
        out_dir,
        m2_dir=m2_dir,
        repo=repo,
        check_tree_hash=not args.fast,
        check_apk_audit=not args.fast,
    )
    if errs:
        for e in errs:
            print(f'native-root ERROR: {e}', file=sys.stderr)
        return 1
    print(f'm3-wave1-root verify OK: {out_dir / WAVE1_ROOT_NAME}')
    return 0


def _assemble_m3(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    src_repos = [p.resolve() for p in args.source_repo] if args.source_repo else [
        out_dir / WAVE1_REPO_NAME,
        out_dir / 'stages/m3-wave2/packages',
    ]
    with checkout_lock.acquire_checkout_lock(repo):
        manifest = assemble_m3_root(
            repo, m2_dir, src_repos, out_dir,
            extra_root_packages=args.add_pkg, force=args.force,
        )
    print(
        f"seed-root-m3 OK: {out_dir / M3_ROOT_NAME} "
        f"(gen={manifest['generation_id']}, {len(manifest['installed_packages'])} pkgs, 0 M1, "
        f"apk_audit={manifest['apk_audit']})"
    )
    return 0


def _verify_m3(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    with checkout_lock.acquire_checkout_lock(repo):
        errs = verify_m3_root(
            out_dir,
            m2_dir=m2_dir,
            repo=repo,
            check_tree_hash=not args.fast,
            check_apk_audit=not args.fast,
        )
    if errs:
        for e in errs:
            print(f'native-root ERROR: {e}', file=sys.stderr)
        return 1
    print(f'seed-root-m3 verify OK: {out_dir / M3_ROOT_NAME}')
    return 0


def _refresh_m3(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    out_dir = (args.output_dir or (repo / DEFAULT_M3_REL)).resolve()
    src_repos: list[Path] = []
    if (out_dir / M3_REPO_NAME).is_dir():
        src_repos.append(out_dir / M3_REPO_NAME)
    elif (out_dir / WAVE1_REPO_NAME).is_dir():
        src_repos.append(out_dir / WAVE1_REPO_NAME)
    if args.stage_packages_dir:
        src_repos.extend(p.resolve() for p in args.stage_packages_dir)
    else:
        for default_stage in ('m3', 'm3-wave2'):
            cand = out_dir / 'stages' / default_stage / 'packages'
            if cand.is_dir():
                src_repos.append(cand)
    with checkout_lock.acquire_checkout_lock(repo):
        manifest = assemble_m3_root(
            repo, m2_dir, src_repos, out_dir,
            extra_root_packages=args.add_pkg, force=True,
        )
    print(
        f"seed-root-m3 refresh OK: {out_dir / M3_ROOT_NAME} "
        f"(gen={manifest['generation_id']}, {len(manifest['installed_packages'])} pkgs)"
    )
    return 0


def _seed_m2_baseline(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    seed_m2_baseline(repo, m2_dir, args.stage_dir.resolve(), bootstrap_repo=args.bootstrap_repo)
    return 0


def _prepare_stage(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    m1_dir = (args.m1_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
    base_dir = (args.base_dir or (repo / DEFAULT_M3_REL)).resolve()
    seed_dir = (args.seed_dir or base_dir).resolve()
    if args.root_stage == 'm3-wave1-bootstrap':
        assemble_bootstrap_root(repo, m2_dir, m1_dir, base_dir, force=False)
    seed_m2_baseline(repo, m2_dir, args.stage_dir.resolve())
    if args.root_stage == 'm3-wave1':
        seed_wave1_baseline(repo, seed_dir, args.stage_dir.resolve())
    elif args.root_stage == 'm3':
        seed_m3_baseline(repo, seed_dir, args.stage_dir.resolve())
    if args.kernel_manifest is not None:
        seed_kernel_baseline(repo, args.kernel_manifest, args.stage_dir.resolve())
    return 0


def _write_dev_hash(args: argparse.Namespace) -> int:
    write_dev_hash(args.idir, args.output)
    return 0


def _refresh_repo_index(args: argparse.Namespace) -> int:
    refresh_repo_index(
        repo=args.repo,
        package_dir=args.package_dir,
        lock_file=args.lock_file,
        sign_key=args.sign_key,
        pub_key=args.pub_key,
        force=args.force,
    )
    return 0


def _publish_apks(args: argparse.Namespace) -> int:
    publish_apks(
        repo=args.repo,
        package_dir=args.package_dir,
        lock_file=args.lock_file,
        apk_specs=[_parse_apk_spec(s) for s in args.apk],
        dev_hash_specs=[_parse_dev_hash_spec(s) for s in args.dev_hash],
        auto_index=args.auto_index,
        sign_key=args.sign_key,
        pub_key=args.pub_key,
        track=args.track,
        source=args.source,
        verify_signatures=not args.no_verify_signatures,
        abi_pkg_info_dir=args.abi_pkg_info_dir,
        abi_payloads={name: Path(path) for name, path in
                      (entry.split(':', 1) for entry in args.abi_payload)},
    )
    return 0


def _remove_apks(args: argparse.Namespace) -> int:
    pkgs = list(args.pkg) + args.pkgs.split()
    remove_apks(
        repo=args.repo,
        package_dir=args.package_dir,
        lock_file=args.lock_file,
        pkg_names=pkgs,
        track=args.track,
        source=args.source,
        auto_index=args.auto_index,
        sign_key=args.sign_key,
        pub_key=args.pub_key,
    )
    return 0


def _sync_repo_metadata(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
    work_dir = (args.work_dir or (repo / DEFAULT_NATIVE_WORK_REL)).resolve()
    sync_repo_metadata_to_workspace(
        repo, repo_dir, repo_dir / '.repo-index.flock', work_dir,
    )
    return 0


def _overlay_tool_inputs(args: argparse.Namespace) -> int:
    write_overlay_tool_inputs(args.repo, args.root_dir, args.repo_dir, args.lock_file, args.output, args.tools)
    return 0


def _overlay_install(args: argparse.Namespace) -> int:
    if args.root_dir is not None or args.root_stage is None:
        repo = args.repo.resolve()
        overlay_install_unified(
            repo=repo,
            root_dir=(args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)),
            root_manifest=(args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)),
            state_dir=args.state_dir,
            repo_dir=(args.repo_dir or args.package_dir or (repo / DEFAULT_UNIFIED_REPO_REL)),
            pkg_info_dir=args.pkg_info_dir,
            lock_file=args.lock_file,
            dev_depends=args.dev_depends.split(),
            tool_depends=args.tool_depends.split(),
            build_only=args.build_only,
            tool_inputs=args.tool_inputs,
            ninja_inputs=args.ninja_inputs,
            cpp_cache=args.cpp_cache,
        )
        return 0
    overlay_install(
        repo=args.repo,
        root_stage=args.root_stage,
        seed_dir=args.seed_dir,
        state_dir=args.state_dir,
        package_dir=args.package_dir,
        m2_repo_dir=args.m2_repo_dir,
        pkg_info_dir=args.pkg_info_dir,
        lock_file=args.lock_file,
        dev_depends=args.dev_depends.split(),
        tool_depends=args.tool_depends.split(),
        extra_repo_dirs=args.extra_repo_dir,
    )
    return 0


def _import_m2(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
    host_root = native_host_root(repo)
    sign_key = host_root / 'keys/private-key.pem'
    pub_key = host_root / 'keys/public-key.pem'
    updated = import_m2_to_repo(repo, m2_dir, repo_dir, sign_key, pub_key)
    print(f'import-m2 OK: repo={repo_dir} updated={updated}')
    return 0


def _migrate_m3_closure(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m3_dir = (args.m3_dir or (repo / DEFAULT_M3_REL)).resolve()
    repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
    host_root = native_host_root(repo)
    sign_key = host_root / 'keys/private-key.pem'
    pub_key = host_root / 'keys/public-key.pem'
    res = import_m3_root_closure_to_repo(
        repo, m3_dir, repo_dir, sign_key, pub_key, packageinfo_path=args.packageinfo,
    )
    print(f"migrate-m3-closure OK: repo={repo_dir} count={res['imported_count']} updated={res['updated']}")
    return 0


def _assemble_root(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    repo_dir = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
    root_dir = (args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)).resolve()
    root_manifest = (args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)).resolve()
    with checkout_lock.acquire_checkout_lock(repo, nonblocking=args.nonblocking):
        manifest = assemble_native_root(
            repo=repo,
            m2_dir=m2_dir,
            repo_dir=repo_dir,
            root_dir=root_dir,
            manifest_path=root_manifest,
            extra_root_packages=args.add_pkg,
            force=args.force,
        )
    print(
        f"native-root OK: {root_dir} (gen={manifest['generation_id']}, "
        f"pkgs={len(manifest['installed_packages'])}, tree={manifest['root_tree_sha256'][:16]}...)"
    )
    return 0


def _verify_root(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    m2_dir = (args.m2_dir or (repo / 'build_dir/native-m2')).resolve()
    root_dir = (args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)).resolve()
    root_manifest = (args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)).resolve()
    errs = verify_native_root(
        root_dir, root_manifest, m2_dir=m2_dir, repo=repo,
        check_tree_hash=not args.fast,
        check_apk_audit=not (args.fast or args.no_apk_audit),
    )
    if errs:
        for e in errs:
            print(f'native-root ERROR: {e}', file=sys.stderr)
        return 1
    print(f'native-root verify OK: {root_dir}')
    return 0


def _prepare_toolchain_packages(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    work = args.work_dir.resolve()
    repo_dir = args.repo_dir.resolve()
    selected = toolchain_packages.selected(work / 'tmp/.packagedeps')
    if toolchain_packages.ensure_packages(repo, args.m2_dir.resolve(), repo_dir,
                                          work / 'tmp/.effective.config', work, selected):
        sync_repo_metadata_to_workspace(repo, repo_dir, repo_dir / '.repo-index.flock', work)
    return 0


def _prepare_workspace(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    prepare_workspace(
        repo=repo,
        m2_dir=(args.m2_dir or (repo / 'build_dir/native-m2')),
        root_dir=(args.root_dir or (repo / DEFAULT_NATIVE_ROOT_REL)),
        root_manifest=(args.root_manifest or (repo / DEFAULT_NATIVE_ROOT_MANIFEST_REL)),
        repo_dir=(args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)),
        work_dir=(args.work_dir or (repo / DEFAULT_NATIVE_WORK_REL)),
        kernel_manifest=args.kernel_manifest,
        m2_experimental=args.m2_experimental,
    )
    return 0


def _repo_command(sub, name, handler, *, m2=False):
    cmd = sub.add_parser(name)
    cmd.set_defaults(handler=handler)
    cmd.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    if m2:
        cmd.add_argument('--m2-dir', type=Path)
    return cmd


def _publication_options(cmd):
    cmd.add_argument('--auto-index', action='store_true')
    cmd.add_argument('--sign-key', type=Path)
    cmd.add_argument('--pub-key', type=Path)
    cmd.add_argument('--track', choices=sorted(VALID_TRACKS), default='userspace')
    cmd.add_argument('--source', default='')


def _register_bootstrap(sub) -> None:
    p_asm = _repo_command(sub, 'assemble-bootstrap', _assemble_bootstrap, m2=True)
    p_asm.add_argument('--m1-dir', type=Path)
    p_asm.add_argument('--output-dir', type=Path)
    p_asm.add_argument('--force', action='store_true')

    p_ver = _repo_command(sub, 'verify-bootstrap', _verify_bootstrap, m2=True)
    p_ver.add_argument('--output-dir', type=Path)
    p_ver.add_argument('--fast', action='store_true')

    p_seed = _repo_command(sub, 'seed-m2-baseline', _seed_m2_baseline, m2=True)
    p_seed.add_argument('--stage-dir', type=Path, required=True)

    p_w1 = _repo_command(sub, 'assemble-wave1', _assemble_wave1, m2=True)
    p_w1.add_argument('--stage-packages-dir', type=Path)
    p_w1.add_argument('--output-dir', type=Path)
    p_w1.add_argument('--force', action='store_true')
    for command in (p_asm, p_seed, p_w1):
        command.add_argument('--bootstrap-repo', type=Path,
                             help='Signed compiler and builder support repository for M3 bootstrap')

    p_vw1 = _repo_command(sub, 'verify-wave1', _verify_wave1, m2=True)
    p_vw1.add_argument('--output-dir', type=Path)
    p_vw1.add_argument('--fast', action='store_true')

    p_m3 = _repo_command(sub, 'assemble-m3', _assemble_m3, m2=True)
    p_m3.add_argument('--source-repo', type=Path, action='append', default=[])
    p_m3.add_argument('--output-dir', type=Path)
    p_m3.add_argument('--add-pkg', action='append', default=[])
    p_m3.add_argument('--force', action='store_true')

    p_vm3 = _repo_command(sub, 'verify-m3', _verify_m3, m2=True)
    p_vm3.add_argument('--output-dir', type=Path)
    p_vm3.add_argument('--fast', action='store_true')

    p_ref = _repo_command(sub, 'refresh-m3', _refresh_m3, m2=True)
    p_ref.add_argument('--stage-packages-dir', type=Path, action='append', default=[])
    p_ref.add_argument('--output-dir', type=Path)
    p_ref.add_argument('--add-pkg', action='append', default=[])

    p_prep = _repo_command(sub, 'prepare-stage', _prepare_stage, m2=True)
    p_prep.add_argument('--m1-dir', type=Path)
    p_prep.add_argument('--base-dir', type=Path)
    p_prep.add_argument('--seed-dir', type=Path)
    p_prep.add_argument('--kernel-manifest', type=Path)
    p_prep.add_argument('--stage-dir', type=Path, required=True)
    p_prep.add_argument('--root-stage', default='m3-wave1-bootstrap')


def _register_repository(sub) -> None:
    p_dh = sub.add_parser('write-dev-hash')
    p_dh.set_defaults(handler=_write_dev_hash)
    p_dh.add_argument('--idir', type=Path, required=True)
    p_dh.add_argument('--output', type=Path, required=True)

    p_idx = _repo_command(sub, 'refresh-repo-index', _refresh_repo_index)
    p_idx.add_argument('--package-dir', type=Path, required=True)
    p_idx.add_argument('--lock-file', type=Path, required=True)
    p_idx.add_argument('--sign-key', type=Path, required=True)
    p_idx.add_argument('--pub-key', type=Path, required=True)
    p_idx.add_argument('--force', action='store_true')

    p_pub = _repo_command(sub, 'publish-apks', _publish_apks)
    p_pub.add_argument('--package-dir', type=Path, required=True)
    p_pub.add_argument('--lock-file', type=Path, required=True)
    p_pub.add_argument('--apk', action='append', default=[], required=True)
    p_pub.add_argument('--abi-pkg-info-dir', type=Path)
    p_pub.add_argument('--abi-payload', action='append', default=[])
    p_pub.add_argument('--dev-hash', action='append', default=[])
    _publication_options(p_pub)
    p_pub.add_argument('--no-verify-signatures', action='store_true')

    p_rm = _repo_command(sub, 'remove-apks', _remove_apks)
    p_rm.add_argument('--package-dir', type=Path, required=True)
    p_rm.add_argument('--lock-file', type=Path, required=True)
    p_rm.add_argument('--pkg', action='append', default=[])
    p_rm.add_argument('--pkgs', default='')
    _publication_options(p_rm)

    p_srm = _repo_command(sub, 'sync-repo-metadata', _sync_repo_metadata)
    p_srm.add_argument('--repo-dir', type=Path)
    p_srm.add_argument('--work-dir', type=Path)


def _register_overlay(sub) -> None:
    p_tool_inputs = sub.add_parser('overlay-tool-inputs')
    p_tool_inputs.set_defaults(handler=_overlay_tool_inputs)
    p_tool_inputs.add_argument('--repo', type=Path, required=True)
    p_tool_inputs.add_argument('--root-dir', type=Path, required=True)
    p_tool_inputs.add_argument('--repo-dir', type=Path, required=True)
    p_tool_inputs.add_argument('--lock-file', type=Path, required=True)
    p_tool_inputs.add_argument('--output', type=Path, required=True)
    p_tool_inputs.add_argument('tools', nargs='+')

    p_ovl = _repo_command(sub, 'overlay-install', _overlay_install)
    p_ovl.add_argument('--root-dir', type=Path)
    p_ovl.add_argument('--root-manifest', type=Path)
    p_ovl.add_argument('--repo-dir', type=Path)
    p_ovl.add_argument('--root-stage', default=None)
    p_ovl.add_argument('--seed-dir', type=Path)
    p_ovl.add_argument('--state-dir', type=Path, required=True)
    p_ovl.add_argument('--package-dir', type=Path)
    p_ovl.add_argument('--m2-repo-dir', type=Path)
    p_ovl.add_argument('--pkg-info-dir', type=Path, required=True)
    p_ovl.add_argument('--lock-file', type=Path, required=True)
    p_ovl.add_argument('--dev-depends', default='')
    p_ovl.add_argument('--tool-depends', default='')
    p_ovl.add_argument('--tool-inputs', type=Path)
    p_ovl.add_argument('--build-only', action='store_true')
    p_ovl.add_argument('--ninja-inputs', action='store_true')
    p_ovl.add_argument('--cpp-cache', action='store_true')
    p_ovl.add_argument('--extra-repo-dir', type=Path, action='append', default=[])


def _register_root(sub) -> None:
    p_im2 = _repo_command(sub, 'import-m2', _import_m2, m2=True)
    p_im2.add_argument('--repo-dir', type=Path)

    p_im3 = _repo_command(sub, 'migrate-m3-closure', _migrate_m3_closure)
    p_im3.add_argument('--m3-dir', type=Path)
    p_im3.add_argument('--repo-dir', type=Path)
    p_im3.add_argument('--packageinfo', type=Path)

    for cname in ('assemble-root', 'refresh-root'):
        p_ar = _repo_command(sub, cname, _assemble_root, m2=True)
        p_ar.add_argument('--repo-dir', type=Path)
        p_ar.add_argument('--root-dir', type=Path)
        p_ar.add_argument('--root-manifest', type=Path)
        p_ar.add_argument('--add-pkg', action='append', default=[])
        p_ar.add_argument('--force', action='store_true')
        p_ar.add_argument('--nonblocking', action='store_true')

    p_vr = _repo_command(sub, 'verify-root', _verify_root, m2=True)
    p_vr.add_argument('--root-dir', type=Path)
    p_vr.add_argument('--root-manifest', type=Path)
    p_vr.add_argument('--fast', action='store_true')
    p_vr.add_argument('--no-apk-audit', action='store_true')

    p_tc = _repo_command(sub, 'prepare-toolchain-packages', _prepare_toolchain_packages)
    p_tc.add_argument('--m2-dir', type=Path, required=True)
    p_tc.add_argument('--repo-dir', type=Path, required=True)
    p_tc.add_argument('--work-dir', type=Path, required=True)

    p_pw = _repo_command(sub, 'prepare-workspace', _prepare_workspace, m2=True)
    p_pw.add_argument('--root-dir', type=Path)
    p_pw.add_argument('--root-manifest', type=Path)
    p_pw.add_argument('--repo-dir', type=Path)
    p_pw.add_argument('--work-dir', type=Path)
    p_pw.add_argument('--kernel-manifest', type=Path)
    p_pw.add_argument('--m2-experimental', action='store_true')


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Bootstrap root assembly, M2 baseline seeding, and Make-to-APK helpers (M3+).'
    )
    sub = parser.add_subparsers(dest='cmd', required=True)
    _register_bootstrap(sub)
    _register_repository(sub)
    _register_overlay(sub)
    _register_root(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if getattr(args, 'bootstrap_repo', None):
            repo = args.repo.resolve()
            m2_dir = (args.m2_dir or repo / 'build_dir/native-m2').resolve()
            toolchain_packages.verify_bootstrap_repo(repo, m2_dir, args.bootstrap_repo.resolve())
        return args.handler(args)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f'native-root ERROR: {exc}', file=sys.stderr)
        return 1
