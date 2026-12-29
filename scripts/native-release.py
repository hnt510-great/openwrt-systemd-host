#!/usr/bin/env python3
"""Freeze and publish signed native OpenWrt release batches."""
import sys

if any(flag in sys.argv for flag in ('--explain-kernel', '--explain-m2', '--explain-publish')):
    sys.dont_write_bytecode = True

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

TREE = Path(__file__).resolve().parent.parent
if str(TREE / 'scripts') not in sys.path:
    sys.path.insert(0, str(TREE / 'scripts'))

# Keep the existing import surface for CLI consumers and test substitutions.
# Release modules import each other directly and never load this entry point.
from native_build.compat import checkout_lock as LOCK, load_script
from native_build.image import repository as IMAGE
from native_build.image.selection import parse_packageinfo
from native_build.kernel.decision import same_originals
from native_build.kernel.history import manifest_at, published_history
from native_build.kernel.profile import default_kernel_dir
from native_build.release.kernel import explain, normalize, plan_kernel
from native_build.kernel.verification import validate_amd64_packages, validate_release_record, verify_assets
from native_build.release.retention import published_replacements, reviewed_apks
from native_build.root import toolchain_packages
from native_build.root.repository.producers import read_producers_ledger, write_producers_ledger
from native_build.root.workspace import sync_repo_metadata_to_workspace

from native_build.release import candidate, coordinator, transaction
from native_build.release.transaction import atomic_link, release_aliases, stage_view, managed_elf_apks
from native_build.release.allocation import allocate_releases
from native_build.release.common import GUARD, KERNEL, LAN, configuration, read_json, write_json
from native_build.release.candidate import (
    KERNEL_SUPPORT, check_make_inventory, copy_checked, freeze, stage_packages, verify_bundle, workspace_kernel,
)
from native_build.release.history import published_hashes, verify_release_identities
from native_build.release.progress import Progress


def layout(tree, make_args=()):
    overrides = {key: value for item in make_args if '=' in item
                 for key, value in [item.split('=', 1)]}

    def path(key, default):
        return (tree / overrides.get(key, os.environ.get(key, default))).resolve()

    host = path('NATIVE_HOST_ROOT', 'build_dir/native-host')
    work = path('NATIVE_WORK_DIR', 'build_dir/native')
    config = path('NATIVE_CONFIG', '.config')
    kernel = path('NATIVE_KERNEL_DIR', default_kernel_dir(work, config))
    images = path('NATIVE_IMAGES_DIR', 'bin/systemd/targets/x86/64-glibc')
    return argparse.Namespace(
        repo=path('NATIVE_REPO_DIR', 'bin/systemd/packages/x86_64'),
        apk=path('NATIVE_HOST_DIR', host / 'staging_dir/host') / 'bin/apk',
        keys=host / 'keys',
        work=work,
        m2=path('NATIVE_M2_DIR', 'build_dir/native-m2'),
        root=path('NATIVE_ROOT_DIR', 'build_dir/native-root'),
        kernel_dir=kernel,
        kernel=path('NATIVE_KERNEL_MANIFEST', kernel / 'kernel-manifest.json'),
        config=config,
        root_manifest=path('NATIVE_ROOT_MANIFEST', 'build_dir/native-root.manifest.json'),
        images=images,
        image_manifest=path('NATIVE_IMAGE_MANIFEST',
                            images / 'openwrt-x86-64-generic-squashfs-combined-efi.manifest.json'),
    )


def prepare_generation(data, native, kernel, packages, path):
    return candidate.prepare_generation(data, native, kernel, packages, path,
                                        validate=validate_release_record, history=published_history)


def coordinate(tree, data, paths, bundle, *, dry_run, progress, **kwargs):
    return transaction.coordinate(tree, data, paths, bundle, dry_run=dry_run, progress=progress,
                                  verify=verify_bundle, prepare=prepare_generation,
                                  check_identities=verify_release_identities, link=atomic_link, **kwargs)


def rollback(data, paths, release):
    return transaction.rollback(data, paths, release, link=atomic_link)


@contextmanager
def checkout(tree):
    with LOCK.acquire_checkout_lock(tree) as (fd, identity, _):
        yield fd, {**os.environ, LOCK.ENV_FD: str(fd), LOCK.ENV_ID: identity}


def rebuild_targets(args):
    ledger_path = args.packages_dir / IMAGE.PRODUCERS_LEDGER_NAME
    ledger = read_json(ledger_path)['packages'] if ledger_path.is_file() else {}
    metadata, _ = parse_packageinfo(args.packageinfo)
    targets = {}
    selected = []
    repack = set()
    for name in args.packages.split():
        entry = ledger.get(name)
        if entry and entry['track'] != 'userspace':
            raise ValueError(f'{name} is produced by {entry["track"]}, outside userspace rebuilds')
        source = entry['source'].split(':', 1)[0] if entry else None
        candidates = {record['source_makefile'].removesuffix('/Makefile') for record in metadata.get(name, [])}
        if source is None:
            if len(candidates) != 1:
                raise ValueError(f'No unique native recipe for {name}; resolve it in the signed repository first')
            source = candidates.pop()
        if not re.fullmatch(r'package/[a-zA-Z0-9_./+-]+', source):
            raise ValueError(f'Invalid native producer for {name}: {source}')
        # These compile targets are satisfied by M2. Explicit requests can
        # include outputs absent from this profile's .packagedeps.
        if name in toolchain_packages.OUTPUTS.get(source, ()):
            repack.add(name)
            continue
        targets[source] = None
        base_names = [base for base, records in metadata.items() if name.startswith(base) and any(
            record['source_makefile'] == source + '/Makefile' for record in records)]
        if not base_names:
            raise ValueError(f'Cannot resolve Kconfig name for native APK {name}')
        selected.append(max(base_names, key=len))
    if not targets and not repack:
        raise ValueError('Set NATIVE_REBUILD_PACKAGES to the APK names to rebuild')
    if repack and toolchain_packages.ensure_packages(
            args.repo, args.m2_dir, args.packages_dir, args.config, args.work_dir, repack):
        sync_repo_metadata_to_workspace(args.repo, args.packages_dir,
                                        args.packages_dir / '.repo-index.flock', args.work_dir)
    if not targets:
        return
    subprocess.run([args.make, '-r', f'NATIVE_CONFIG={args.config}',
                    f'NATIVE_EXTRA_PACKAGES={" ".join(selected)}', *(p + '/compile' for p in targets)],
                   check=True, cwd=args.repo, pass_fds=tuple(
                       int(os.environ[name]) for name in (LOCK.ENV_FD,) if name in os.environ))


def explain_m2(tree, paths):
    from native_build.m2 import toolchain
    from native_build.hashing import sha256_file

    scan = paths.work / 'tmp'
    conf = tree / 'scripts/config/conf'
    required = [paths.config, conf, tree / 'Config.in',
                *(scan / name for name in ('.packageinfo', '.config-package.in',
                                            '.config-target.in', '.config-feeds.in'))]
    missing = [str(path) for path in required if not path.is_file()]
    result = dict(decision='unknown', missing_inputs=missing, verification=[], changes=[],
                  unchecked=['host', 'signatures', 'M2 root', 'native root'])
    if missing:
        return result
    try:
        with tempfile.TemporaryDirectory(prefix='native-m2-plan-') as tmp:
            effective = normalize(tree, paths, Path(tmp), workspace_kernel(paths))
            result['config_sha256'] = sha256_file(effective)
            current = toolchain.effective_build_inputs(tree, effective)
            def verify():
                if not paths.apk.is_file():
                    raise FileNotFoundError(str(paths.apk))
                result['unchecked'] = ['host identity', 'native root']
                return toolchain.verify_m2_root(paths.m2, repo=tree, host_apk=paths.apk)

            result.update(toolchain.decide(paths.m2 / toolchain.M2_MANIFEST_NAME, current, verify))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        missing.append(str(exc))
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'rebuild-targets':
        parser = argparse.ArgumentParser(description='Rebuild native APK producers')
        for key in ('repo', 'packageinfo', 'packages-dir', 'config', 'work-dir', 'm2-dir'):
            parser.add_argument('--' + key, type=Path, required=True)
        parser.add_argument('--make', required=True)
        parser.add_argument('--packages', required=True)
        rebuild_targets(parser.parse_args(argv[1:]))
        return
    mode = argv.pop(0) if argv and argv[0] in ('build', 'build-only') else 'publish'
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--config', type=Path, default=TREE / 'configs/lan-apk-feeds.json')
    parser.add_argument('--source-root', type=Path, default=TREE)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--base-url')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--incremental', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--no-progress', action='store_true')
    parser.add_argument('--artifacts', type=Path)
    parser.add_argument('--explain-publish', action='store_true',
                        help='Explain existing signed APKs and publication history without staging')
    parser.add_argument('--package', help='Limit --explain-publish details to an exact APK name')
    parser.add_argument('--explain-m2', action='store_true')
    parser.add_argument('--explain-kernel', action='store_true')
    parser.add_argument('--allocate-rebuilds', action='store_true')
    parser.add_argument('--approval', type=Path, help='Digest-bound approval for an allocation under review')
    parser.add_argument('--rollback', metavar='RELEASE', help='Restore an authorized native batch')
    if mode == 'publish':
        args, make_args = parser.parse_args(argv), []
    else:
        parser.add_argument('--rolling', action='store_true')
        parser.add_argument('--vm-artifacts', type=Path)
        args, make_args = parser.parse_known_args(argv)
    tree = args.source_root.resolve()
    if args.package is not None and (not args.explain_publish or not args.package):
        parser.error('--package requires --explain-publish and an APK name')
    if args.explain_publish:
        from native_build.release import plan
        if (args.dry_run or args.explain_kernel or args.explain_m2 or args.rollback or args.allocate_rebuilds
                or getattr(args, 'rolling', False) or getattr(args, 'vm_artifacts', None)
                or (args.approval and args.artifacts)
                or any(not re.fullmatch('NATIVE_[A-Z0-9_]+=.+', item) for item in make_args)):
            parser.error('--explain-publish runs independently on existing inputs')
        try:
            data = configuration(args.config, args.destination, args.base_url)
            report = plan.explain_publish(tree, data, layout(tree, make_args), bundle=args.artifacts,
                                          package=args.package, approval=args.approval)
        except (*plan.INPUT_ERRORS, ValueError) as error:
            report = plan.empty_report(args.artifacts)
            report['missing_inputs'].append(str(error))
        print(json.dumps(report, indent=2))
        return plan.EXIT_CODES[report['local_status']]
    if args.artifacts and (mode == 'build-only' or make_args or getattr(args, 'rolling', False)
                           or getattr(args, 'vm_artifacts', None)):
        parser.error('Frozen artifacts cannot be combined with a build')
    if args.allocate_rebuilds and (args.artifacts or mode == 'build-only'):
        parser.error('Release allocation requires a publication from rebuildable local inputs')
    if args.explain_m2:
        if mode != 'build-only' or args.explain_kernel or args.rollback:
            parser.error('--explain-m2 requires build-only and runs independently')
        print(json.dumps(explain_m2(tree, layout(tree, make_args)), indent=2))
        return
    data = configuration(args.config, args.destination, args.base_url)
    paths = layout(tree, make_args)
    if args.explain_kernel:
        if args.rollback or args.allocate_rebuilds or args.artifacts:
            parser.error('--explain-kernel runs independently')
        print(json.dumps(explain(tree, data, paths), indent=2))
        return
    if mode != 'build-only' and data['destination'] == Path('/srv/openwrt-feeds'):
        parser.error('Production Feeds are managed by Jenkins. Use build-only --vm-artifacts and submit-candidate.sh')
    if args.rollback:
        if (mode == 'build-only' or args.dry_run or args.artifacts or args.allocate_rebuilds or args.approval
                or make_args or getattr(args, 'rolling', False) or getattr(args, 'vm_artifacts', None)):
            parser.error('Rollback is a standalone publication operation')
        print(json.dumps(rollback(data, paths, args.rollback), indent=2))
        return
    scratch = paths.work.parent
    scratch.mkdir(parents=True, exist_ok=True)
    with checkout(tree) as (fd, env), tempfile.TemporaryDirectory(prefix='.native-release-', dir=scratch) as tmp, \
            Progress(enabled=not args.no_progress) as progress:
        temporary = Path(tmp)
        def make(arguments):
            subprocess.run(['make', *arguments], cwd=tree, check=True, env=env,
                           pass_fds=(fd,), umask=0o022)

        result = coordinator.run(tree, data, paths, temporary, mode, args, make_args, make, progress,
                                 freeze=freeze, coordinate=coordinate, allocate=allocate_releases,
                                 plan_kernel=plan_kernel)
        if result is not None:
            print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f'Native release failed: {error}')
