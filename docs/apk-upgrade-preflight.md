# APK upgrade preflight

[M16](native-build-m16-plan.md) assigns installed-system checks to a separate,
explicitly authorized device upgrade. Publication and dry runs must not probe
a device or require its simulation results. A local publication receipt cannot
tell an administrator which packages an installed system will upgrade.

Run the following commands on a separately authorized device. First inspect
`/usr/share/doc/openwrt/system-description.md`, `uname -r`, `kernelctl list`,
`/etc/apk/world`, installed packages and any pending [APK journal](apk-transaction-recovery.md).
Include rescue and fallback kernels when applying the
[legacy module loader migration](native-kernel-m12.md#legacy-module-loader).
Check the simulation before executing the separately authorized installation.

The current native `apk-openssl` includes the
`--plan-json` and `--userspace-only` options. Check `apk upgrade --help` on
an older installation before following the commands.

```sh
sudo apk update
sudo apk upgrade --simulate --plan-json /root/apk-upgrade-plan.json
sudo apk upgrade
```

A managed upgrade honors world version and repository-tag constraints.
An exact [base-files pin](base-files-upgrade.md) can exclude a newer version
even when simulation passes. Check the actual planned changes. When
selecting a new kernel, APK installs `linux-image-<release>` alongside the
running kernel. Check on the device that the package-managed kernel state
(`packages`, schema 2) is ready and the running release is adopted. Legacy
schema-1 upgrades are covered by the historical migration workflow below.
The router state schema is independent of the [amd64 build manifest](native-kernel-m12.md)
which uses schema 3.

If a full upgrade is blocked, userspace can be selected explicitly:

```sh
sudo apk upgrade --userspace-only --simulate --plan-json /root/userspace-plan.json
sudo apk upgrade --userspace-only
```

This mode pins installed kernel packages, images, modules, native headers and
packages with actual kernel dependencies by identity in a private solver world.
It rejects transactions that would add, remove or reinstall ABI-bound packages.
It does not persist those extra constraints. It requires a full upgrade without
package arguments, `--available`, `--prune` or `--preupgrade-only`.

## Transaction checks

The patched APK shares its solver and kernel-policy checks between simulation,
normal commit, and the full preflight before an early APK/support-package
upgrade. The actual transaction uses the validated changeset under APK's
database lock. Existing kernel trial, protected-generation and recovery rules
remain enforced by `kernelctl`.

The patched native APK defers termination signals until the commit writes
its database. A journal under `/lib/apk/db/transaction/` lets
`apk-resume` finish a commit cut off by power loss, a crash or SIGKILL. While
that journal is pending, the device refuses other commits. Resolve it before
another upgrade. See [interrupted APK transactions](apk-transaction-recovery.md).

Before a managed transaction writes a package, APK downloads remote payloads
into its cache and verifies all new payloads against their index identities and
signatures, including local repository files and existing cache entries. A
managed remote transaction requires an active cache; `--cache-dir` can select
another suitable location. Simulation does not download payloads or change the
installed database, world or kernel state.

`--plan-json FILE` writes a private mode-0600 schema-1 report. The path is in the
caller's filesystem, even with `--root`. The fields are:

- `mode`, `status`, `blockers`: preflight mode, result and stable blocking codes.
- `inputs`: SHA-256 of world and installed metadata.
- `indexes`: printable repository URLs and SHA-256 of locally available index
  bytes; an unavailable index hash is `null`.
- `kernel`: before/after ABI and immutable image identities.
- `changes`: names, before/after versions, origins, APK metadata identity digests
  and reinstall flags. `package_digest` is an APK identity, not a whole-file hash.

A passed plan is not an installation receipt. Check the command exit status
for download, script, transaction and post-policy failures. A multi-stage APK
self-upgrade replans after re-execution. Kernel upgrades only request a reboot;
they do not reboot automatically.

## Publication gate

The native coordinator reads both staged indexes directly on the host.
It validates signatures, retained APKs, immutable identities, kernel groups,
ELF and ucode compatibility and dependency resolution with `--no-network`.
Neither device credentials nor an HTTP route to the staging area are needed.
The host rechecks the candidate before one atomic switch of `public/active`.
Private receipts under `<destination>/upgrade-receipts/` contain local evidence.
[Publication readiness](publication-readiness.md) and the
[LAN feed workflow](lan-apk-feeds.md) describe those checks.

A receipt cannot predict an installed system's transaction. Check its actual
world, pins, provider choices and third-party repositories. If it already runs
the selected kernel generation, verify that the upgrade simulation leaves
its immutable image, modules and headers intact. A feed rollback only changes
the files offered by the server. Device recovery and kernel rollback are
separate operations.

## Legacy schema-1 upgrade path

The old per-feed release coordinator uses the staged userspace-only migration
for schema-1 routers, followed by a target-ABI simulation when the running
and target ABI differ. The details below describe that historical workflow.
Use the matching historical checkout or the publisher's `--legacy` entry
with the old outputs and release destination.

## Explicit empty-package migrations

`configs/apk-migrations.json` is the central schema-1 registry. Each rule has
`from`, a nonempty `to` list, `type: empty-compat`, and an audit `reason`. The
initial rule maps `kmod-nf-log6` to `kmod-nf-log` after upstream removed the empty
IPv6 logging package.

The registry currently supports kernel packages. A shared Make template emits
normal hidden `KernelPackage` definitions and their symbolic
`default y if OPENWRT_KERNEL_UPGRADE`. Normal APK splitting creates both the
logical tracker and ABI-pinned generation payload. An existing upstream recipe
with that name, malformed rule, duplicate, cycle or missing replacement fails.
The registry and generator invalidate both package scanning and kernel-input
fingerprints; changing them requires the normal new-generation build workflow.
For an existing configuration that has not yet acquired a new hidden selection,
the template builds the compatibility APK for the channel without modifying
`.config` or forcing it into that image.

During publication, an empty migration may own only its package bookkeeping
list and generation metadata. Any real file in the installed tracker or its
payload blocks automatic migration. Changes involving modules, services or
configuration paths require a dedicated port/recipe and validation. Unknown
installed-module removal blocks publication until a real migration is supplied.

## Bootstrap and acceptance boundaries

An old APK r11 process can append existing protected constraints to world while
installing the first new APK. Before that separately authorized deployment,
capture world and protected state and simulate the exact signed transaction.
Compare the resulting world to the capture: restore only newly added entries
that exactly match protected constraints, retaining every original constraint.
Subsequent r13 transactions keep their extra pins solver-local. This bootstrap
behavior was reproduced and checked in a disposable VM. The subsequent
authorized physical deployment is recorded in `kernel-upgrade-validation.md`;
its original world was preserved exactly.

Source/unit checks, VM package/transaction/reboot checks and physical-router
read-only simulations are separate evidence. A solver simulation does not prove
device boot, driver functionality, package scripts or a full userspace rollback.
Publication and physical installation remain separate authorized operations.
