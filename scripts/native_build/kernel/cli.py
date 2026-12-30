"""Build, migrate, verify and synchronize signed native kernel batches."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from functools import partial
import json
import os
import sys
import tempfile
from pathlib import Path

from native_build.compat import checkout_lock
from native_build.hashing import sha256_file
from native_build.filesystem import write_text_atomic
from native_build.inputs import digest
from native_build.kernel.assets import (
    install_amd64, install_assets, recover_assets, sync_track1_to_unified_repo,
)
from native_build.kernel.cache import record_objects
from native_build.kernel.decision import check_plan, input_series, manifest_series, reuse_action
from native_build.kernel.inputs import (
    cached_inputs, firmware_only_change, kernel_build_inputs, manifest_inputs, original_inputs,
)
from native_build.kernel.evidence import verify_overlay, verify_roots
from native_build.kernel.history import check_allocation, default_public
from native_build.kernel.legacy import extract_kernel_config_signature
from native_build.kernel.phase import build_unified, normalize_phase
from native_build.kernel.profile import amd64_enabled, default_kernel_dir, select_packages, validate_config
from native_build.kernel.tools import package_input, prepare_kernel_tools
from native_build.kernel.verification import (
    MANIFEST_NAME, collect_and_verify_track1, resolve_assets, verify_assets,
)
from native_build.paths import DEFAULT_UNIFIED_REPO_REL, SCRIPTS_DIR, find_host_apk, native_host_root


DEFAULT_KERNEL_TREE_REL = 'build_dir/kernel-tree'
DEFAULT_CONFIG_REL = '.config'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--config', '--router-config', dest='config', type=Path, default=None)
    parser.add_argument('--m2-dir', type=Path)
    parser.add_argument('--root-dir', type=Path)
    parser.add_argument('--root-manifest', type=Path)
    parser.add_argument('--packageinfo', type=Path)
    parser.add_argument('--migrate-from', type=Path, default=None)
    parser.add_argument('--sync-repo', type=Path, default=None)
    parser.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 8)
    parser.add_argument('--prepare-tools-only', action='store_true')
    parser.add_argument('--reset', action='store_true')
    parser.add_argument('--print-linux-config', action='store_true')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    workspace = (repo / os.environ.get('NATIVE_WORK_DIR', 'build_dir/native')).resolve()
    default = default_kernel_dir(workspace, repo / (args.config or os.environ.get('NATIVE_CONFIG', '.config')))
    topdir = (repo / (args.output_dir or os.environ.get('NATIVE_KERNEL_DIR', default))).resolve()
    manifest_path = (repo / (args.manifest or os.environ.get('NATIVE_KERNEL_MANIFEST', topdir / MANIFEST_NAME))).resolve()
    effective = workspace / 'tmp/.effective.config'
    cfg_path = (repo / (args.config or os.environ.get('NATIVE_CONFIG', effective if effective.is_file() else DEFAULT_CONFIG_REL))).resolve()
    if args.print_linux_config:
        if not manifest_path.is_file() or manifest_path.with_name(manifest_path.name + '.pending').exists():
            return 1
        data = json.loads(manifest_path.read_text())
        if data['schema_version'] == 3:
            verified = verify_assets(repo, manifest_path, native_host_root(repo) / 'keys/public-key.pem',
                                     find_host_apk(repo))
            print(verified['linux_config_path'])
        elif data['schema_version'] == 2:
            print(resolve_assets(manifest_path)['linux_config_path'])
        else:
            actual = Path(data['bzimage_path']).parents[3] / '.config'
            if not actual.is_file() or not actual.resolve().is_relative_to(topdir):
                return 1
            print(actual)
        return 0
    if not args.verify_only and ((topdir / 'Makefile').exists() or topdir == repo / DEFAULT_KERNEL_TREE_REL):
        raise ValueError('Unified kernel output overlaps a legacy TOPDIR')
    host_apk = find_host_apk(repo)
    host_root = native_host_root(repo)
    priv_key = host_root / 'keys/private-key.pem'
    pub_key = host_root / 'keys/public-key.pem'

    if args.sync_repo:
        args.sync_repo = (repo / args.sync_repo).resolve()
    if not args.migrate_from and not args.verify_only and amd64_enabled(cfg_path) and manifest_path.is_file():
        selected = json.loads(manifest_path.read_text())
        if selected.get('schema_version') != 3:
            raise ValueError('Native amd64 selection conflicts with the specified kernel manifest')
        if not selected.get('kernel_inputs_sha256'):
            # Explicitly supplied development groups are read-only.
            args.verify_only = True
    if not args.verify_only:
        recover_assets(repo, manifest_path, priv_key, pub_key, host_apk, args.sync_repo)
    if args.migrate_from is not None:
        old = (repo / args.migrate_from).resolve()
        for dest in (topdir, manifest_path.parent):
            if dest.is_relative_to(old) or old.is_relative_to(dest):
                raise ValueError('Kernel migration source and destination overlap')
        source = collect_and_verify_track1(repo, old, priv_key, pub_key, host_apk, build_index=False)
        if source['schema_version'] != 1:
            raise ValueError('Migration requires v1 evidence')
        install_assets(repo, manifest_path, source, priv_key, pub_key, host_apk, args.sync_repo)
        print(f'Verified migrated kernel {source["kernel_release"]}: {manifest_path}')
        return 0
    for p in (host_apk, pub_key, *((cfg_path, priv_key) if not args.verify_only else ())):
        if not p.is_file():
            raise FileNotFoundError(f'Missing prerequisite: {p}')

    if args.verify_only:
        if manifest_path.with_name(manifest_path.name + '.pending').exists():
            raise RuntimeError('Incomplete kernel transaction')
        manifest = collect_and_verify_track1(repo, topdir, priv_key, pub_key, host_apk, build_index=False,
                                             manifest_path=manifest_path)
        if args.sync_repo is not None:
            sync_track1_to_unified_repo(repo, manifest, args.sync_repo.resolve(), priv_key, pub_key)
        modules = (f"modules={len(manifest['modules'])}" if manifest.get('schema_version') == 3
                   else f"kmods={len(manifest.get('kmods', []))}")
        print(
            f"Track 1 verify OK: release={manifest['kernel_release']} "
            f"pkgs={len(manifest['packages'])} {modules} "
            f"bzImage={manifest['bzimage_sha256'][:16]}..."
        )
        return 0

    validate_config(cfg_path)
    outer_packageinfo = (repo / (args.packageinfo or workspace / 'tmp/.packageinfo')).resolve()
    wanted = select_packages(repo, cfg_path, outer_packageinfo)
    for name in ('grub2', 'grub2-efi'):
        if name not in wanted:
            raise RuntimeError(f'Missing Track 1 bootloader selection: {name}')

    root = (repo / (args.root_dir or os.environ.get('NATIVE_ROOT_DIR', 'build_dir/native-root'))).resolve()
    root_manifest = (repo / (args.root_manifest or os.environ.get('NATIVE_ROOT_MANIFEST', 'build_dir/native-root.manifest.json'))).resolve()
    work = outer_packageinfo.resolve().parent.parent / 'kernel-tools'
    apk_repo = (repo / (args.sync_repo or os.environ.get('NATIVE_REPO_DIR', DEFAULT_UNIFIED_REPO_REL))).resolve()
    m2_dir = (args.m2_dir or Path(os.environ.get('NATIVE_M2_DIR', repo / 'build_dir/native-m2'))).resolve()
    os.environ['NATIVE_M2_DIR'] = str(m2_dir)
    tools = prepare_kernel_tools(repo, cfg_path, outer_packageinfo, work, m2_dir,
                                 root, root_manifest, apk_repo, args.jobs)

    if args.prepare_tools_only:
        return 0

    modern = amd64_enabled(cfg_path)
    config_signature = extract_kernel_config_signature(cfg_path)
    sequence = int(config_signature['CONFIG_OPENWRT_KERNEL_SEQUENCE'])
    phase_config = topdir / 'config'
    if normalize_phase(repo, cfg_path, outer_packageinfo, phase_config) != wanted:
        raise RuntimeError('Kernel selection changed during tool preparation')
    original = sha256_file(manifest_path) if manifest_path.is_file() else None
    existing = verify_assets(repo, manifest_path, pub_key, host_apk) if original else {}
    previous = cached_inputs(topdir / 'cache/inputs.json', existing) if existing else None
    plan = None
    if plan_path := os.environ.get('NATIVE_KERNEL_PLAN'):
        plan = json.loads(Path(plan_path).read_text())
        if not isinstance(plan, dict) or 'original' not in plan or not plan.get('public'):
            raise RuntimeError('Incomplete kernel plan. Run the release coordinator again')
        if plan['original'] != original:
            raise RuntimeError('Local kernel manifest changed since planning')
        public = Path(plan['public'])
    else:
        public = default_public(repo)
    paths = argparse.Namespace(work=work.parent, root=root, m2=m2_dir, root_manifest=root_manifest,
                               apk=host_apk, keys=host_root / 'keys', repo=apk_repo)
    resolve = partial(package_input, paths, public)

    def collect(config, selection, record, previous):
        inputs = kernel_build_inputs(repo, config, selection, record, previous=previous, package_input=resolve)
        if existing.get('sequence') == sequence:
            return original_inputs(inputs, existing, record, resolve)
        return inputs

    batch_inputs = collect(phase_config, wanted, tools, previous)
    fields = manifest_inputs(batch_inputs)
    build_inputs_sha256 = fields['kernel_inputs_sha256']
    schema = batch_inputs['schema']
    series = input_series(batch_inputs)
    local = existing if manifest_series(existing) == series else {}
    action = reuse_action(local, sequence, schema, fields)
    if args.reset and action != 'build':
        raise ValueError('Reset requires an unallocated kernel sequence')
    if plan is not None:
        check_plan(plan, sequence, schema, fields, digest(tools), action)

    def check_originals(*, committing=False):
        if original != (sha256_file(manifest_path) if manifest_path.is_file() else None):
            raise RuntimeError('Local kernel manifest changed during build')
        check_allocation(public, workspace, manifest_path, sequence, local, series=series, committing=committing)

    check_originals()
    if action == 'reuse':
        if args.sync_repo:
            sync_track1_to_unified_repo(repo, existing, args.sync_repo, priv_key, pub_key)
        print(f"Verified kernel reuse: {existing['kernel_release']}")
        return 0

    effective_sha = sha256_file(cfg_path)
    phase_sha = sha256_file(phase_config)

    def recheck():
        check_originals(committing=True)
        with tempfile.TemporaryDirectory() as td:
            scratch = Path(td)
            verify_roots(repo, paths, cfg_path, scratch, {})
            current = verify_overlay(repo, paths, cfg_path, scratch)
        if (current != tools or effective_sha != sha256_file(cfg_path) or phase_sha != sha256_file(phase_config)
                or wanted != select_packages(repo, cfg_path, outer_packageinfo)
                or batch_inputs != collect(phase_config, wanted, current, batch_inputs)):
            raise RuntimeError('Kernel inputs changed during build')

    common_make_vars = [
        f'NATIVE_KERNEL_CHECKOUT={repo}', f'KBUILD_NATIVE_ROOT={root}',
        f'KBUILD_NATIVE_MANIFEST={root_manifest}', f'KBUILD_NATIVE_OVERLAY={work}/overlay/upper',
        f'KBUILD_NATIVE_JOBS={args.jobs}', f'KBUILD_NATIVE_REPO={apk_repo}',
        f'KBUILD_INPUT_KEY={build_inputs_sha256}-{config_signature["CONFIG_OPENWRT_KERNEL_SEQUENCE"]}',
        f'BUILD_KEY_APK_SEC={priv_key}',
        f'BUILD_KEY_APK_PUB={pub_key}',
        'USE_PREBUILT_HOST_APK=1',
        # The signed Track 1 manifest records these APKs before they enter the unified repo.
        'ROLLING_APK_DIR=',
    ]

    reuse_grub = action == 'support' and firmware_only_change(previous, batch_inputs)
    prepare_sources = modern and action != 'support' and batch_inputs['linux'].get('external_recipes')
    external_sources = tempfile.TemporaryDirectory(dir=topdir, prefix='external-') if prepare_sources else nullcontext()
    with external_sources as directory:
        stage = Path(directory) if directory else None
        phase, linux = build_unified(repo, topdir, cfg_path, outer_packageinfo, tools, common_make_vars,
                                     args.jobs, batch_inputs, collect=collect, reuse_linux=action == 'support',
                                     previous_manifest=original, verified_grub=existing if reuse_grub else None,
                                     external_stage=stage)
        if modern:
            options = argparse.Namespace(action='build', external_stage=stage,
                                         series=series, host=host_root, sequence=sequence, jobs=args.jobs,
                                         config=topdir / 'config', root=root, manifest=root_manifest)
            manifest = install_amd64(repo, manifest_path, phase, linux, options, work, wanted,
                                     fields, tools, existing if action == 'support' else None, args.sync_repo, recheck)
            print(f"Verified amd64 group: {manifest['kernel_release']} ({len(manifest['modules'])} modules)")
        else:
            manifest = collect_and_verify_track1(
                repo, phase, priv_key, pub_key, host_apk, build_index=True,
                build_inputs_sha256=build_inputs_sha256, kernel_config_signature=config_signature,
                tools=tools, linux_dir=linux, phase_config=topdir / 'config')
            manifest.update(fields)
            install_assets(repo, manifest_path, manifest, priv_key, pub_key, host_apk, args.sync_repo, recheck)
    registry = topdir / 'objects.json'
    record = json.loads(registry.read_text())
    record['manifest'] = sha256_file(manifest_path)
    record_objects(record, phase, linux)
    write_text_atomic(registry, json.dumps(record))
    return 0


def run_cli():
    if ('-h' in sys.argv or '--help' in sys.argv
            or '--verify-only' in sys.argv and not any(a.startswith('--sync-repo') for a in sys.argv)
            or '--print-linux-config' in sys.argv):
        return main()
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    tree = parser.parse_known_args()[0].repo.resolve()
    with checkout_lock.acquire_checkout_lock(tree) as (fd, identity, _):
        os.environ.update({checkout_lock.ENV_FD: str(fd), checkout_lock.ENV_ID: identity})
        return main()
