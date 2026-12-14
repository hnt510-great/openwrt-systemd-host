# APK upgrade preflight

The native release coordinator tests both prepared signed indexes against
the configured router. The current native `apk-openssl` includes the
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
running kernel. The native coordinator requires a ready package-managed
(`packages`, schema 2) baseline whose running release is adopted. Legacy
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
that journal is pending, other commits and publication (router baseline) are
refused. See [interrupted APK transactions](apk-transaction-recovery.md).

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

Use `scripts/publish-changed-feeds.sh`, including `--dry-run` for a complete
publication preflight. The canonical production destination in
`configs/lan-apk-feeds.json` requires `upgrade_preflight.ssh_target`; it currently
identifies `builder@192.0.2.1`. Direct low-level production publication is
rejected. Low-level dry runs only validate their individual repository view.

Under the publication lock, the native coordinator:

1. Captures the router's APK database, world, kernel state, protection pins,
   trust and configuration hashes, boot ID and installed-file ELF fingerprint.
   The gate stops for an unreachable router or an interrupted APK transaction.
2. Stages signed userspace and kernel indexes. The router fetches candidate
   indexes through the direct LAN `fetch_origin` in the host settings and
   checks their digests. The simulation substitutes the candidate for the
   managed LAN repositories and keeps unrelated repositories.
3. Runs a full `apk upgrade --simulate --no-preupgrade` against the two
   candidate indexes, then validates the planned ELF transaction. On the
   same running generation it also checks for any kernel, header or kmod
   changes.
4. Rehashes the staged files and repeats the full router scan. A changed
   baseline or staged file requires retrying. After a passing preflight, one
   atomic release pointer activates the two prepared views.

The host stores private receipts under `<destination>/upgrade-receipts/`.
The receipt binds the candidate hashes, policy, tool hashes, native release
ledger, simulation and router baseline. It records reused APK digests when
applicable. Router probes have a 60-second SSH timeout, with 180 seconds
for the full installed-file scan. Dry-run removes the staged views and
leaves the active pointer in place.

Publication and installation are separate operations. The first native
release passed the real router's simulation with zero planned changes.
[Publication and validation](lan-apk-feeds.md#native-first-release-validation) ·
[VM validation policy](publication-readiness.md#vm-validation-policy-updated-2026-11-14)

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
