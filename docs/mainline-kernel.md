# x86-64 mainline kernel

The x86/64 subtarget selects Linux 7.4. Other x86
subtargets and boards retain their existing kernel selection. The versioned 6.18 configuration and patch
directories remain available.

The profiles retain built-in KVM with Hyper-V support. Linux 7.4 removed
the VUB300 USB-to-SDIO driver previously built into the amd64 kernel. The x86/64 desktop kernel enables dynamic full
preemption (`CONFIG_PREEMPT=y`, `CONFIG_PREEMPT_DYNAMIC=y`, `CONFIG_HZ_1000=y`,
and `CONFIG_RT_GROUP_SCHED_DEFAULT_DISABLED=y`; runtime preemption remains
selectable via `preempt=` / `/sys/kernel/debug/sched/preempt`, see
[gnome-desktop.md](gnome-desktop.md#realtime-scheduling-and-kernel-preemption)).
The PHY package accommodates the renamed `mdio_bus.ko`. The downstream DT
MTD concat driver has a distinct configuration symbol so it can coexist with
the new upstream virtual-concat core.

On [amd64](native-kernel-m12.md), Kbuild uses the common defconfig,
in-tree mac80211 and the declared external modules. Loadable drivers
ship in `linux-modules-<release>`. Changes to legacy OpenWrt driver
packaging or the mac80211 backports recipe alone do not change that
kernel. Check the selected layout when reviewing upstream changes.

The current tracked source in `target/linux/generic/kernel-7.4` is Linux
`7.4` (`https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.4.tar.xz`,
SHA-256 `59e4a4492710120c2bbbb4308a230137d40e5c3addfda656ef443153f02c5db6`,
verified against kernel.org's `v7.x/sha256sums.asc`).
The initial release has an empty version suffix. The amd64 package builder
reads `7.4.0` from the Linux Makefile. The [userspace UAPI recipe](../package/devel/linux-uapi-headers/Makefile)
pins its own source version and hash. Leave both unchanged during a kernel
update unless userspace needs new interfaces. External modules still use
headers from the selected kernel generation.
Build and boot validation of this series are pending.

## Explicit synchronization

Run from this checkout:

```sh
python3 scripts/update-mainline-kernel.py --check
python3 scripts/update-mainline-kernel.py --update
```

Both commands accept `--root /path/to/checkout`. Checking is the default.
There is no integration with `scripts/feeds`, scheduled maintenance, feed
publication, or physical-device installation.

The checker compares numeric versions from kernel.org's mainline and stable
release entries. It excludes release candidates and linux-next. When the
development mainline advances to an RC, the newest final stable release
remains eligible, including its subsequent point releases. An older remote
version never downgrades this checkout.

Exit status 0 means current or successfully updated; 1 means an update is
available in check mode; 2 means a new-series port is required or an error
occurred. The JSON report identifies current/latest versions and status.

`--update` supports point releases within the already ported series. It
verifies the source archive against kernel.org's SHA256, copies the source
overlays into an isolated build directory, and applies the generic backport,
pending, hack, and x86 patch stacks in build order with zero fuzz. Only after
that succeeds does it replace the version/hash metadata. This validates
source preparation; it does not prove compilation or runtime compatibility.

An unported series requires an explicit configuration, patch,
driver, build, and VM port. The updater reports `port-required` and leaves
the working kernel selected. It does not copy the previous patch stack and
claim that the new series is supported.

Updates also stop on checksum/patch errors, concurrent coordinated builds or syncs,
uncommitted edits to tracked kernel selection/version metadata, and inputs
changed during validation. Keep local edits and inspect the reported error;
do not force a metadata bump past a failed patch. A corrupt existing source
archive is reported and preserved for inspection. Failed staging directories
are temporary; tracked configuration and patch files are not rewritten.

## Build and validate

Retain the existing `.config` and normalize it after a series migration:

```sh
make defconfig
python3 scripts/build-and-publish.py build-only -j12 V=s
```

The native release wrapper compares Track 1 inputs and selects the kernel
generation. The top-level build runs the isolated kernel builder and emits
matching signed image, module and development-header APKs into
the unified repository. Check the assets with
`python3 scripts/native-kernel-track.py --verify-only`. Use the same generation
for the image, modules and headers. Publication is a separate operation.

Use the exact generated EFI image in a disposable VM with a fresh qcow2
overlay. Follow the native systemd, desktop kernel, and kernel-upgrade smoke
procedures; include a real reboot and recovery/rollback checks. Keep existing
host VMs and the physical router independent of validation. Physical
peripherals require separate hardware acceptance.

See the [7.4 patch review](mainline-kernel-patch-review.md) for source checks
and outstanding hardware coverage. The [mainline validation report](mainline-kernel-validation.md)
records the earlier builds and their individual test scope.
