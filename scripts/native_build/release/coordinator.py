"""Build outside the publication lock. Freeze and retry at most three allocations."""
import shutil

from native_build.release import allocation, candidate, transaction
from native_build.release.common import KERNEL, LAN, read_json
from native_build.release.kernel import plan_kernel
from native_build.release.retention import reviewed_apks
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME

ALLOCATION_ROUNDS = 3


def run(tree, data, paths, temporary, mode, args, make_args, make, progress, *,
        freeze=candidate.freeze, coordinate=transaction.coordinate,
        allocate=allocation.allocate_releases, plan_kernel=plan_kernel):
    options = [arg for arg in make_args if arg.startswith('-') or '=' in arg or arg.isdecimal()]
    inventory = None
    reviewed = {}
    build_media = None
    full_build = False

    def images_from_selection(repo):
        make([*make_args, f'NATIVE_REPO_DIR={repo}', 'images'])

    if not args.artifacts and (mode != 'build-only' or args.vm_artifacts):
        reviewed = reviewed_apks(paths.work)

    if mode != 'publish' and not args.artifacts:
        targets = [arg for arg in make_args if not arg.startswith('-') and '=' not in arg and not arg.isdecimal()]
        if (args.rolling or args.vm_artifacts) and targets:
            raise ValueError('Rolling and VM artifact builds require the default package selection')
        if not targets or targets in (['world'], ['native-kernel'], ['kernel-tree']):
            make([*(arg for arg in make_args if arg not in ('world', 'native-kernel', 'kernel-tree')), 'kernel-tools'])
            config = plan_kernel(tree, data, paths, temporary, config_path=paths.work / 'tmp/.effective.config')
            make_args = [*make_args, f'NATIVE_CONFIG={config}', f'NATIVE_KERNEL_PLAN={temporary}/kernel-plan.json']
        if args.rolling or args.vm_artifacts:
            inventory = temporary / 'make-inventory'
            make_args = [*make_args, f'ROLLING_APK_DIR={inventory}']
        full_build = not args.rolling and (not targets or targets == ['world'])
        if reviewed and full_build:
            # The same package graph as world. Assemble both media from the
            # reviewed repository instead of the development repository.
            make_args = [arg for arg in make_args if arg != 'world']
            build_media = images_from_selection

        make([*make_args, *(['rolling-packages'] if args.rolling or build_media else [])])
        if mode == 'build-only' and not (args.vm_artifacts or args.rolling):
            return
    bundle = args.artifacts.resolve() if args.artifacts else temporary / 'artifacts'
    if mode != 'publish' and args.vm_artifacts:
        bundle = args.vm_artifacts.resolve()
    approval_sha = LAN.sha256(args.approval) if args.approval else None
    approvals = LAN.ALLOCATE.load_approvals(args.approval) if args.approval else None
    required = {}
    checked = set()
    for attempt in range(ALLOCATION_ROUNDS + 1):
        if not args.artifacts:
            if (mode != 'build-only' or args.vm_artifacts) and reviewed_apks(paths.work) != reviewed:
                raise ValueError('Reviewed APK selections changed during preparation')
            manifest = freeze(paths, bundle, include_media=mode != 'publish' and bool(args.vm_artifacts),
                              inventory=inventory, active=data['destination'] / 'public/active',
                              reviewed=reviewed, build_media=build_media)
            try:
                checked.update(allocation.check_rebuilt(tree, paths, bundle / 'packages', required=required.values()))
            except BaseException:
                # Do not leave a failed rebuild behind as a publishable --vm-artifacts bundle.
                shutil.rmtree(bundle)
                raise
        if mode == 'build-only':
            return {'status': 'built', 'release': manifest['release'],
                    **({'artifacts': str(bundle)} if args.vm_artifacts else {})}
        allocation.check_approval(args.approval, approvals, approval_sha)
        try:
            result = coordinate(tree, data, paths, bundle, dry_run=args.dry_run, progress=progress,
                                frozen=bool(args.artifacts), approval=args.approval, approval_sha256=approval_sha)
        except (LAN.SameVersionRebuildError, KERNEL.SameVersionRebuildError) as error:
            if not args.allocate_rebuilds or args.artifacts or attempt == ALLOCATION_ROUNDS:
                raise
            choices = allocate(tree, data, paths, error.entries, approvals, dry_run=args.dry_run,
                               approval_path=args.approval, approval_sha256=approval_sha,
                               expected_state=getattr(error, 'publication_state', None))
            if args.dry_run:
                return dict(status='allocation-preview', releases=choices,
                            blockers=[choice['blocked'] for choice in choices if choice.get('blocked')],
                            repository_checks='not_run', preflight='not_run')
        else:
            if not args.artifacts and not args.dry_run:
                for record in sorted(checked):
                    original = read_json(record)['evidence']['new_sha256']
                    record.unlink()
                    (record.parent / (original + '.apk')).unlink(missing_ok=True)
            return result

        # Keep the original options. Never feed a previous attempt's generated
        # config, kernel plan or stale inventory into a new graph.
        shutil.rmtree(bundle)
        make([*options, 'rebuild-targets', 'NATIVE_REBUILD_PACKAGES=' +
              ' '.join(entry['name'] for entry in choices)])
        producers = read_json(paths.repo / PRODUCERS_LEDGER_NAME)['packages']
        for entry in choices:
            if producers.get(entry['name'], {}).get('version') != entry['after']:
                raise ValueError(f"Native rebuild did not produce {entry['name']}-{entry['after']}")
        # Another checkout can have published a reserved version while make
        # was running. Only the latest rebuild of each name stays in the repo.
        required.update((entry['name'], entry) for entry in choices)
        make([*options, 'kernel-tools'])
        # Each plan verifies a fresh extraction of the signed kernel tools.
        scratch = temporary / f'kernel-retry-{attempt + 1}'
        scratch.mkdir()
        config = plan_kernel(tree, data, paths, scratch, config_path=paths.work / 'tmp/.effective.config')
        inventory = temporary / f'make-inventory-{attempt + 1}'
        make_args = [*options, f'NATIVE_CONFIG={config}', f'NATIVE_KERNEL_PLAN={scratch}/kernel-plan.json',
                     f'ROLLING_APK_DIR={inventory}']
        make([*make_args, 'rolling-packages'])
        if full_build:
            # Initial world media still refer to the pre-allocation index.
            build_media = images_from_selection
