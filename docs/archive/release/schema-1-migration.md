# Historical device migration and preflight

> **Archived for reference only.** Commands and paths below belong to the original environment.
> Do not run them in a current checkout or against a live destination. See [native builds](../../local-build.md) and [publication](../../lan-apk-feeds.md).

## Legacy schema-1 upgrade path

The old per-feed release coordinator uses the staged userspace-only migration
for schema-1 routers, followed by a target-ABI simulation when the running
and target ABI differ. The details below describe that historical workflow.
The migration used the old checkout, outputs and release destination.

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
