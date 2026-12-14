# Kernel packages and upgrades on x86 native-systemd OpenWrt

See [M12 generic amd64 development](native-kernel-m12.md) for the opt-in split kernel group and migration test.

Kernels are installed and upgraded the way Debian, Fedora and similar
distributions do it:

- every kernel build is its own package, `linux-image-<release>`, carrying the
  kernel and **all of its modules**;
- several kernels are installed side by side, and `apk upgrade` installs the
  newest one next to the running kernel;
- installing a kernel builds its initramfs and GRUB entry (the equivalent of
  `kernel-install`/`update-grub`), and the newest kernel becomes the GRUB default;
- the new kernel runs after you reboot. GRUB gives it three attempts and then
  falls back to the previous kernel;
- userspace no longer depends on the kernel version.

The image's original kernel (`/boot/vmlinuz`) is never written. It stays as the
rescue entry, with a separate native failsafe entry. GRUB's core is
not reinstalled, and no disk is flashed.

Validation of this model is recorded in
[the kernel package validation report](kernel-packages-validation.md).

## Packages

For kernel build number N of Linux version V the build produces:

| Package | Version | Contents |
| --- | --- | --- |
| `linux-image-V-N-openwrt` | `V-rN` | vmlinuz, config, System.map and every selected module under `/usr/lib/modules/V-N-openwrt/` |
| `linux-headers-V-N-openwrt` | `V-rN` | prepared headers for on-device module builds (when `kernel-dev-headers` is selected) |
| `linux-image-openwrt` | `V-rN` | metapackage: always depends on the newest `linux-image-*` |
| `kernel-dev-headers` | `1000.N.V…` | metapackage for the newest headers |
| `kmod-*` | `1000.N.V-r…` | autoload (`/etc/modules.d`), `modprobe.d` rules and dependencies only |

`uname -r` is `V-N-openwrt`, for example `7.3.8-92-openwrt`. N is the build
number, which the build wrapper reserves. The OpenWrt configuration hash no
longer appears in the release, and patch-only rebuilds are ordinary new kernels.

Module binaries ship in the kernel package, so a `kmod-*` package only enables
autoloading. A module that was not selected when the running kernel was built
becomes available after the next kernel build that includes it and a reboot into
that kernel. The bundled modules follow the effective Track 1 selection. The first
native release includes 277 kmod packages.

## Build and publish

```sh
./scripts/build-and-publish.sh --explain-kernel
python3 scripts/build-and-publish.py build-only -j12 V=s
./scripts/publish-changed-feeds.sh --dry-run
```

The native wrapper compares the effective kernel and Track 1 inputs with
`kernel_inputs_sha256` in the published kernel manifest. Matching inputs
select the existing generation. A changed input advances the sequence beyond
published generations. The wrapper passes an effective configuration to Make.
An ordinary `make` uses its selected sequence, so use the wrapper when
preparing a release. [Kernel generation history](kernel-generation-reuse-plan.md)

Track 1 uses a separate tree at `build_dir/kernel-tree/` and prepares the
kernel, module packages, firmware, headers and bare-metal GRUB. The kernel
package hooks collect the module tree, vmlinuz and prepared headers for
`scripts/kernel-bundle.py`. The image and module configuration packages
follow the same manifest and are imported into the unified signed
`bin/systemd/packages/x86_64/` repository. The image builder installs the
matching `linux-image-openwrt` and checks that its vmlinuz matches the
boot assets. Plain `make images` consumes previously built assets.

With authorization, run `./scripts/publish-changed-feeds.sh` for those
outputs, or `./scripts/build-and-publish.sh --rolling -j16` to build and publish
packages in one operation. The publisher prepares two signed indexes.

- `/current/native/packages.adb` contains userspace and kernel-independent
  `kmod-*` configuration packages.
- `/kernel-upgrades/packages.adb` contains kernel images, headers, trackers
  and upgrade support packages. It keeps up to three kernel generations.

One atomic release pointer activates both indexes after the real router's
coordinated upgrade preflight. On a router already running the selected
generation, the simulation must leave its kernel, headers and kmods intact.
See [LAN APK feeds](lan-apk-feeds.md) and [APK upgrade preflight](apk-upgrade-preflight.md).

## Using it on the router

```sh
apk update
apk upgrade          # installs linux-image-<new> next to the running kernel
kernelctl list       # running / default / fallback / known-good / rescue / counting
reboot               # when convenient
```

`apk upgrade` prints the usual package changes. During the transaction, the APK
hook runs `kernelctl apk-post`, which does the following for each new kernel package:

1. runs `depmod -a <release>`;
2. builds `/boot/kernels/<release>/initramfs.gz`, a small bootstrap with the
   kernel's early-boot modules (from the kmod packages' standard
   `/etc/modules-boot.d` rules) and their firmware;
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
schema 2. The native release path requires the ready schema-2 baseline.
Refer to the [historical upgrade record](kernel-upgrade-validation.md) and
[legacy preflight](apk-upgrade-preflight.md#legacy-schema-1-upgrade-path)
when reproducing the old migration.

## Adoption of a fresh image

On the first boot of an image built with kernel packages, `kernelctl boot`
adopts the system after router services are healthy:

- it records the running kernel package as the rescue, default and known-good kernel;
- it snapshots `grub.cfg` to `grub.cfg.rescue` and installs the GRUB dispatcher
  and loadenv modules;
- it writes the retention list;
- it replaces the image's exact `kernel=` world pin with `kernel` and adds
  `linux-image-openwrt`.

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
[the validation report](kernel-upgrade-validation.md).
