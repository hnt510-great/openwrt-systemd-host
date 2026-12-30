# Publication readiness

## Publication and device checks

[M16](native-build-m16-plan.md) requires native publication to work on a
host with signed build outputs and no installed router. The publisher checks
the repository. A device administrator separately checks whether a particular
installation can upgrade. Publication, dry runs, allocation retries and feed
rollback must never contact a router, even if an old SSH target is configured.

The native coordinator verifies local signed indexes and APKs and checks
each userspace and kernel identity separately in an empty APK root. The result reports
`repository_checks=passed` and `preflight=not_run`. Only a changed, promoted
batch gets a private schema 2 receipt. Rollback also accepts the historical
schema 1 receipts after verifying their original local evidence.
See the [LAN feed guide](lan-apk-feeds.md) and [device checks](apk-upgrade-preflight.md).

## VM validation policy

Every [Jenkins release](lan-apk-feeds.md#jenkins) runs VM checks on the frozen
candidate. Source CI and ordinary local builds do not start this job.
Before submission the local AI [selects cases](vm-test-selection.md) based
on behavior, dependencies and cumulative changes since the active release,
including feeds and actual package contents. Explain coverage and exclusions.
Use all applicable cases when impact is uncertain or a full run is requested.
Jenkins validates the plan and always runs `network-smoke`. It runs all
applicable cases if the plan is absent or stale and rejects invalid input.

Major behavior changes and new functionality need relevant runtime validation.
For example, assess boot, upgrade and rollback behavior for a kernel series
upgrade or broad configuration change. Include applicable feature checks
for installer, storage, APK recovery, routing and firewall changes. Record gaps
and separate client or hardware checks for behavior a VM cannot exercise.
A generic boot and network pass covers only those functions. Follow explicit
user-requested checks and feature validation procedures.

For routine publication, run the relevant source and package checks. M16
keeps verification of signed payloads and indexes, immutable historical
identities, retained APKs, kernel generations, ELF/ucode ABI and dependencies.
The host uses the two signed views and an empty APK root with networking disabled
for dependency resolution. This cannot establish that an installed system's
world, third-party repositories, kernel pins or local files permit an upgrade.

Record the plan, actual cases, skips and reasons for uncovered behavior.
Keep source/build results, VM results, feed publication, physical installation,
reboot and client acceptance separate.
Historical VM results describe their dated artifacts, not a newly built image.

The build and publish wrappers do not start a VM. Use the frozen media
for any applicable runtime tests. The disabled legacy scheduled runner has its
own exact-image VM gate. See [scheduled maintenance](scheduled-maintenance.md).

## Build and validate

Keep the [same build workspace](local-build.md#复用同一套构建目录) through
rolling builds, fixes and retries. Each new frozen candidate has a separate
bundle path. To skip media generation, run the rolling build.

```sh
python3 scripts/build-and-publish.py build-only --rolling -j16
```

This builds from the effective native configuration, including selected
`=y` and `=m` APKs, and checks the Make inventory against the signed repository.
This command stops before publication and lacks the media for a Jenkins
release. Use `build-only --vm-artifacts` to [freeze the complete candidate](incremental-build-acceleration-validation.md#vm-validation),
prepare the [test plan](vm-test-selection.md) and submit it for [Jenkins validation](lan-apk-feeds.md#jenkins).

Inspect an existing signed repository with
`./scripts/publish-changed-feeds.sh --explain-publish`. The JSON exit codes
are 0 for a clear selection, 1 for a blocker and 2 for missing or unstable
evidence. Package filters leave all global blockers visible. An explanation
does not run the full ABI or installability checks.

On a separate writable destination, `./scripts/publish-changed-feeds.sh --dry-run`
prepares both views locally and removes them after the checks. A same-version
conflict may stop the run before these checks. An `allocation-preview` only describes potential
release numbers. A separately authorized publication rechecks the actual
candidate, policy, history and aliases and persists a private receipt
before switching both views atomically. See [M16 validation](native-build-m16-validation.md).

The ABI audit covers included and retained packages. To rebuild an APK by
name, use `make rebuild-targets NATIVE_REBUILD_PACKAGES='package-name'`. The
native release ledger is `configs/native-apk-releases.mk`. Diagnose
same-version changes before allocating a new version. Review solver
constraints individually and preserve explicit world selections and
protected kernel pins.

## Targeted userspace updates

When a device holds an exact constraint, a successful full simulation can
skip the requested package. Inspect `/etc/apk/world`, review a targeted
simulation and confirm the installed identity after deployment. For
[base-files](base-files-upgrade.md), compare the generated system description
and release metadata with the signed payload. Preserve local account files,
network settings and protected kernel pins.

## Validation records

Use [M16 validation](native-build-m16-validation.md) for current publication
checks. The [earlier release evidence](archive/release/publication-readiness.md)
records pre-M16 device checks and their original scope.
