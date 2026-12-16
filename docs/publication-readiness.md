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

## VM validation policy (updated 2026-11-14)

VM validation is not a blanket prerequisite for publication. When a change
introduces no major behavior change and no new functionality, do not require
or run a VM solely to publish it. Examples include documentation changes,
routine compatible package updates, release/ELF metadata corrections and
small fixes within an already validated behavior. Classify the actual diff
and dependency impact: a version bump alone does not prove a change is small.

Major behavior changes or new functionality need relevant runtime validation
before publication. Kernel changes require VM validation for a kernel series
upgrade (for example, 7.3 to 7.4) or broad kernel configuration changes. Routine
point releases, small patches and narrow configuration changes use the package,
module, ABI and coordinated publication checks. Use a disposable VM for relevant
boot/init, installer/storage, APK transaction/recovery and routing/firewall changes.
For hardware or desktop/client behavior a VM cannot cover,
record the appropriate device/client checks and any remaining gaps instead
of treating a generic boot/network VM pass as acceptance. Follow explicit
user-requested checks and applicable feature validation procedures.

For routine publication, run the relevant source and package checks. M16
keeps verification of signed payloads and indexes, immutable historical
identities, retained APKs, kernel generations, ELF/ucode ABI and dependencies.
The host uses the two signed views and an empty APK root with networking disabled
for dependency resolution. This cannot establish that an installed system's
world, third-party repositories, kernel pins or local files permit an upgrade.

Record the change scope, checks performed and why VM validation was unnecessary
(for example, “VM not run: routine compatible package update; no major behavior
change or new functionality”). Keep source/build results, VM results, feed
publication, physical installation, reboot and client acceptance separate.
Historical VM results describe their dated artifacts, not a newly built image.

The build and publish wrappers do not start a VM. Use the frozen media
for any applicable runtime tests. The disabled legacy scheduled runner has its
own exact-image VM gate. See [scheduled maintenance](scheduled-maintenance.md).

## Build and validate

For a rolling candidate that skips media generation:

```sh
python3 scripts/build-and-publish.py build-only --rolling -j16
```

This builds from the effective native configuration, including selected
`=y` and `=m` APKs, and checks the Make inventory against the signed repository.
This command stops before publication.
The full build also assembles media. When runtime checks are required, use
`build-only --vm-artifacts` and publish the resulting frozen bundle after
testing the exact image or ISO. [Frozen artifact workflow](incremental-build-acceleration-validation.md#vm-validation)

Inspect an existing signed repository with
`./scripts/publish-changed-feeds.sh --explain-publish`. The JSON exit codes
are 0 for a clear selection, 1 for a blocker and 2 for missing or unstable
evidence. Package filters leave all global blockers visible. An explanation
does not run the full ABI or installability checks.

`./scripts/publish-changed-feeds.sh --dry-run` prepares both views locally
and removes them after the checks. A same-version conflict may stop the
run before these checks. An `allocation-preview` only describes potential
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

## Native release evidence

The first native release at `7.3.8-92-openwrt` passed the frozen ISO VM
installation and the physical router's coordinated preflight. The router
fetched both feeds and installed `colrm` in a separate transaction.
[Publication and router record](lan-apk-feeds.md#native-first-release-validation)

## Legacy validation on 2026-10-30

The focused suites passed 136 tests: 59 coordinator, 28 upgrade preflight,
23 ELF ABI and 26 LAN publisher tests. They include signed APK fixtures,
multiple missing/malformed inventories in one report, unselected/local/retained
migration outputs, preservation of explicit selections and protected pins,
early rejection before feed staging, baseline changes and long solver errors.
Complete-build argument forwarding is tested with mocked make; no new full
firmware build is implied.

The real `publish-changed-feeds.sh --dry-run` completed successfully against the
router running g40. Tracker/lock readiness ran at 4.7 seconds and the full
preflight passed; active feed aliases and `.config` were unchanged. No feed
promotion, router package transaction or reboot was performed for this change.
Evidence is under `bin/validation/publication-prevention-20261030/`.
