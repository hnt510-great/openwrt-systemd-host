# Kernel packages and upgrades on x86 native-systemd OpenWrt

Check `uname -r` and `kernelctl list` before choosing a package name.
The [M12 amd64 group](native-kernel-m12.md) and an earlier OpenWrt
generation can coexist. A full APK upgrade installs the next generation
alongside the running kernel. The APK hook prepares its initramfs and GRUB
entry. GRUB allows three attempts to boot a new default before fallback.

The image's original kernel (`/boot/vmlinuz`) is never written. It stays as the
rescue entry, with a separate native failsafe entry. GRUB's core is
not reinstalled, and no disk is flashed.

See the [amd64 validation](native-kernel-m12.md#generation-105-validation)
and [earlier bundled kernel tests](archive/release/kernel-packages-validation.md).

## Packages

With `CONFIG_NATIVE_AMD64_KERNEL=y` the release is `V-N-amd64`, where
V is the Linux version and N the allocated sequence. For example,
`7.3.8-105-amd64` uses APK version `7.3.8-r105`. The schema 3 build
manifest describes seven packages. See the [package table](native-kernel-m12.md#package-layout).

Each amd64 Linux major.minor series starts a new sequence. The upgrade
channel and `kernelctl` order kernels by series and then by sequence, so
`7.4.0-1-amd64` supersedes `7.3.10-108-amd64`. Images from 7.4 onward require
`openwrt-kernel-upgrade>=1-r4` for this ordering. The running, fallback
and rescue protections still apply.

- `linux-image-amd64` tracks `linux-image-<release>`. That metapackage
  depends on matching `linux-base-<release>`, `linux-binary-<release>` and
  `linux-modules-<release>` packages.
- `linux-headers-amd64` selects `linux-headers-<release>` and build tools.
  Use the build tree matching the target release for external modules.
- `kmod` supplies userspace tools. Check the common configuration and
  `modinfo -k "$(uname -r)" MODULE` for a driver. Firmware is separate.

Without this selection, schema 2 uses `V-N-openwrt`, a bundled image,
`linux-image-openwrt`, optional `kernel-dev-headers` and `kmod-*` autoload
packages. A full managed migration with the updated APK client carries
forward firmware, helpers and header selection. Preserve kernel protection
pins and the fallback's saved rules. Install [kmodloader-compat](native-kernel-m12.md#legacy-module-loader)
before upgrading a system that retains an older kernel, including a rescue
entry. See the [migration checks](native-kernel-m12.md#upgrade-contract-and-validation-gates).

## Build and publish

```sh
./scripts/build-and-publish.sh --explain-kernel
python3 scripts/build-and-publish.py build-only -j12 V=s
./scripts/publish-changed-feeds.sh --explain-publish
```

The [generation planner](kernel-generation-reuse-plan.md) compares verified
local and published inputs against the configured sequence floor and
reservation history. On amd64, changes to Linux compilation or packaging
need a new generation. Firmware or GRUB changes alone can refresh support
without replacing the Linux group. The wrapper passes the effective
configuration to Make. Plain Make does not reserve a generation.

The top-level Makefile builds the kernel in the main checkout using
signed tools and separate staging. Check the selected manifest under
`build_dir/native/kernel-amd64/` or `build_dir/native/kernel/`.
The image builder verifies the signed package set and boot assets.
See the [build guide](local-build.md) for overrides and cache locations.

For an authorized [Jenkins release](lan-apk-feeds.md#jenkins), add
`--vm-artifacts "$candidate"` to the build-only command to freeze the media
and packages. Have the [local AI select VM cases](vm-test-selection.md)
against the active release, accounting for boot, upgrade and rollback risks.
The publisher prepares two signed indexes.

- `/current/native/packages.adb` supplies userspace packages, including
  the `kmod` utilities, and selected firmware.
- `/kernel-upgrades/packages.adb` supplies the versioned Linux group,
  trackers, headers and upgrade support. It retains rollback generations.

[M16](native-build-m16-plan.md) verifies both signed indexes on the host and
activates them with one atomic pointer switch. Publication does not inspect
installed systems. Before upgrading a device already running the selected
generation, verify that its simulation leaves the kernel group and headers intact.
See [LAN APK feeds](lan-apk-feeds.md) and [APK upgrade preflight](apk-upgrade-preflight.md).

## Using it on the router

```sh
apk update
apk upgrade --simulate
apk upgrade          # installs linux-image-<new> next to the running kernel
kernelctl list       # running / default / fallback / known-good / rescue / counting
reboot               # when convenient
```

`apk upgrade` prints the usual package changes. During the transaction, the APK
hook runs `kernelctl apk-post`, which does the following for each new kernel package:

1. runs `depmod -a <release>`;
2. builds `/boot/kernels/<release>/initramfs.gz`, a small bootstrap with the
   early modules from `/etc/kernel/initramfs-modules.d` on amd64 or
   `/etc/modules-boot.d` on older kernels, plus their firmware;
3. writes `/boot/kernels/<release>/microcode.cpio` with the running CPU's
   microcode for early loading (see [early CPU microcode](early-microcode.md));
4. writes GRUB entries for every installed kernel, newest first, each with
   normal systemd and native failsafe variants;
5. makes the newest kernel the default and arms the boot counter.

Nothing changes for the running system until you reboot. `needrestart` and
LuCI's Restart Needed page report `reboot-pending` while a newer default kernel
is installed but not running.

### Boot counting and automatic fallback

A newly installed default kernel gets three boot attempts:

- GRUB decrements `boot_left` in `grubenv` each time it starts the new default.
  When the count is exhausted, it boots `fallback_entry`, which is the previous
  known-good kernel.
- Early in boot, `kernelctl prepare` arms a runtime drop-in for the counted
  kernel only: `FailureAction=reboot` and a 15-minute job timeout on
  `openwrt-kernel-boot.service`.
- `openwrt-kernel-boot.service` (before `boot-complete.target`) runs
  `kernelctl boot`. On the counted kernel, it waits up to 180 s for the
  known-good static local interfaces and LAN addresses, the persistent overlay,
  the OpenWrt service units and SSH. If they come up, the kernel is *blessed*:
  the counter is cleared and the kernel becomes `known_good`. If not, the unit
  fails and the drop-in reboots, so GRUB uses the next attempt.
- WAN, PPPoE or VPN outages never count against a kernel. Only statically
  configured local interfaces are checked, as with
  `openwrt-network-wait-online`.
- A bootstrap (initramfs) failure reboots after 10 seconds through sysrq. A
  kernel panic reboots after 1 s (`CONFIG_PANIC_TIMEOUT=1`, `CONFIG_PANIC_ON_OOPS=y`).
- After the fallback boots, `kernelctl boot` marks the new kernel
  `failed boot`, makes the fallback the default again and clears the counter.

A hard hang without a reboot still needs a reset or a hardware watchdog. A
kernel chosen by hand from the GRUB menu is never counted as a failure.

### Commands

```sh
kernelctl list                     # installed kernels and their roles
kernelctl status                   # full state (JSON)
kernelctl set-default <release>    # like grubby --set-default; not counted
kernelctl rollback                 # make the previous kernel the default again
kernelctl remove <release>         # uninstall a kernel (not running/default/fallback/rescue)
kernelctl check                    # verify boot files and the rescue kernel
kernelctl microcode                # refresh early microcode in every generation
```

`apk del linux-image-<release>` is refused; use `kernelctl remove`, which
releases the retention pin and removes the package with APK.

## Retention

Installed kernels are listed in `/etc/openwrt-kernel/protected`. APK adds these
entries to every solve as transaction-only constraints (the `kernel_retain`
policy of the APK patches), so an upgrade never removes the running or previous
kernel. This is the counterpart of Debian's `NeverAutoRemove` or DNF's
installonly protection.

`kernelctl` keeps exactly one active or pending kernel (the default), one
fallback and the legacy rescue kernel. The running kernel is also kept while it
differs from the default, because it cannot be removed. When a new kernel is
installed, it becomes the pending default and the current kernel becomes the
fallback. The previous fallback is withdrawn immediately.
`openwrt-kernel-prune.service` removes withdrawn kernels with APK and deletes
their `/boot/kernels/<release>` directories. A kernel that failed its boots is
pruned once it is no longer the fallback. `kernelctl` applies dedicated command
timeouts (`apk` 240s, `depmod` 120s, fast probes 30s) aligned with
`openwrt-kernel-prune.service`'s `TimeoutStartSec=600` so deleting large
kernel/header packages under load does not terminate `apk` mid-transaction; any
timeout still unwinds `pruning.json` and restores package protection pins.

## Migration from per-generation kernels

Legacy releases used schema-1 trackers and per-module generation payloads.
The historical migration first upgraded userspace and kernelctl while pinning
the old kernel, then installed the first `linux-image-<release>` under
schema 2. Verify that the installed system has a ready schema-2 package
state before upgrading that device. The host can publish or roll back a
native batch without an installed system. The device state schema is
independent of the amd64 build manifest schema.
Refer to the [historical upgrade record](archive/release/kernel-upgrade-validation.md) and
[legacy preflight](archive/release/schema-1-migration.md#legacy-schema-1-upgrade-path)
when reproducing the old migration.

## Adoption of a fresh image

On the first boot of an image built with kernel packages, `kernelctl boot`
adopts the system after router services are healthy:

- it records the running kernel package as the rescue, default and known-good kernel;
- it snapshots `grub.cfg` to `grub.cfg.rescue` and installs the GRUB dispatcher
  and loadenv modules;
- it writes the retention list;
- it enrolls `linux-image-amd64` on amd64. On earlier kernels it releases
  the `kernel=` pin and enrolls `linux-image-openwrt`.

Adoption is resumable after its state is saved. APK refuses live installs of
kernel packages until adoption is complete; offline image assembly is allowed.

## Recovery

- In the GRUB menu, choose another installed kernel, or the original kernel
  (normal rescue boot or native failsafe).
- From a running system, use `kernelctl set-default <release>` or `kernelctl rollback`.
- The rescue entries are parsed before any mutable file. If
  `/boot/grub/openwrt.cfg` is missing or broken, the rescue entries still boot.

Rollback covers the kernel and its modules. Userspace, UCI configuration,
services, VM definitions and data are shared. Keep independent backups and
validate userspace changes separately.

## Scope and verification

```sh
python3 -B scripts/native-kernel-track.py --verify-only
python3 -B scripts/tests/test-native-release.py
python3 -B scripts/tests/test-kernel-upgrade.py
python3 -B scripts/tests/test-apk-upgrade-preflight.py
KERNEL_POLICY_APK="$PWD/build_dir/native-host/staging_dir/host/bin/apk" \
  python3 -B scripts/tests/test-kernel-apk-policy.py
```

The serial QEMU controller `scripts/tests/kernel-upgrade/vm-console.py` uses
qcow2 overlays, an independent NVMe extroot and isolated user networking. VM
proof is not physical-router proof.

The previous per-generation design and its validation history are kept in
[the validation report](archive/release/kernel-upgrade-validation.md).
