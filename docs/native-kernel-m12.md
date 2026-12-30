# M12 generic amd64 kernel

Select **Native amd64 kernel with a single modules package** under Global
build settings, or set `CONFIG_NATIVE_AMD64_KERNEL=y` in the input configuration.
The native build and release coordinator then use manifest schema 3.
Profiles without that selection continue to use schema 2.

The [M15 input format](native-build-m15-plan.md) records Linux compilation,
packaging and support separately. The [M15 validation](native-build-m15-validation.md)
shows how to check the provenance of cached inputs and verify signed originals.

The input profile still carries OpenWrt package selections, including the
driver options that Kconfig uses to select firmware and other helpers.
The normalized `build_dir/native/tmp/.effective.config` drops the obsolete
kernel, driver and development-header package requests before generating the
Make graph. The package named `kmod` supplies modprobe, depmod and related
utilities. No individual `kmod-*` driver packages are needed in a new image.

## Package layout

All native x86_64 profiles use the release format R = V-N-amd64.
The seven Linux packages below have version V-rN. Never reuse an allocated identity.

| Package | Contents or exact dependency |
| --- | --- |
| linux-base-R | config, System.map and image.json under /usr/lib/linux/R |
| linux-binary-R | /usr/lib/linux/R/vmlinuz |
| linux-modules-R | /usr/lib/modules/R with kernel/, extra/ and built-in metadata |
| linux-image-R | base, binary and modules at the same version, plus the upgrade policy |
| linux-headers-R | prepared external build tree, build symlink and a dependency on base |
| linux-image-amd64 | linux-image-R |
| linux-headers-amd64 | linux-headers-R plus the compiler and build tools |

The kernel has its own defconfig in `configs/kernel/amd64.config`.
Fragments in `configs/kernel/fragments/` enforce boot, module and wireless
requirements. Kbuild compiles the in-tree wireless stack and the external
sources listed in `external-modules.json` against the same tree. Preinit needs
ext4, F2FS, Btrfs and XFS built in to mount persistent overlays before the
new kernel's module directory becomes accessible. Firmware remains a separate
profile selection. The native wireless database uses the
signed upstream files. This restores the upstream world-domain NO-IR policy
on channels 36–48. Check the configured country and access point operation.

## Build and check

Use the standard native host, M2, build root and signed tool inputs.
The ordinary kernel phase prepares Linux from the main checkout. The
coordinator allocates a sequence using published history, the local signed
candidate and isolated development groups. The sequence in the input profile
is a floor. The allocated value goes into the effective configuration.
Each Linux major.minor series has its own counter starting at 1. For example,
`7.4.0-1-amd64` follows `7.3.10-108-amd64`. Patch releases continue the counter.
The coordinator checks inactive releases too, so rollback preserves every
published identity. See [generation selection](kernel-generation-reuse-plan.md).

```sh
./scripts/build-and-publish.sh --explain-kernel
python3 scripts/build-and-publish.py build-only -j16 V=s native-kernel
python3 scripts/build-and-publish.py build-only -j16 V=s
python3 scripts/native-kernel-track.py --verify-only
# Optional comparison with retained schema 2 assets
python3 scripts/tests/test-amd64-group.py build_dir/native/kernel-amd64
```

The group test needs the signed repository and a verified baseline. It reads
module names from the baseline `linux-image-R` APK. It defaults to
`build_dir/native/kernel/kernel-manifest.json`. Use `--baseline PATH` for a
retained schema 2 manifest elsewhere. A schema 3 image is a metapackage, so
using it as the baseline would leave the old module list empty.

The signed manifest and immutable assets live in
`build_dir/native/kernel-amd64/`. The disposable Linux tree is under
`build_dir/native/build_dir/linux-x86_64/amd64-phase/`. Both paths are
separate from schema 2. With `kernel_inputs_version=1`, a change to compilation
or packaging requires a fresh sequence. Both the release embedded in Linux
and the seven APK identities use that sequence. Firmware and GRUB have their
own fingerprint. A support-only update copies the seven original signed APKs,
their index, bzImage and linux.config from the verified batch. An older
manifest without an input version remains valid for offline verification.
The coordinator selects a new generation on the first format transition.
Router Dev and Desktop install the matching header tracker. A build-only
selection of legacy headers does not install it on Router.

Review new driver requirements against the generic defconfig. A removed APK
dependency alone cannot prove the kernel supplies a feature. For release
checks and promotion follow [the native feed workflow](lan-apk-feeds.md).

## Isolated development

This section applies only to an explicitly requested M12 development group.
For normal builds and retries, [reuse the active workspace](local-build.md#复用同一套构建目录).

The separate M12 targets require exactly one prepared `linux-[0-9]*` tree
under `build_dir/native/build_dir/linux-x86_64/kernel-phase/`. The build target
also verifies GRUB assets from the manifest in `NATIVE_KERNEL_DIR`. A schema 3
build prepares its tree under `amd64-phase/` and cannot supply that source
directory on its own. Select an unused development sequence in the group's
dedicated workspace. Reuse that workspace for retries of the same group.
Replace `N` with that sequence. These targets do not allocate formal releases.

```sh
make native-kernel-config NATIVE_AMD64_SEQUENCE=N
make native-kernel-check NATIVE_AMD64_SEQUENCE=N
make native-kernel-amd64 NATIVE_AMD64_SEQUENCE=N NATIVE_JOBS=16
group="build_dir/native/m12/$(cat build_dir/native/m12/linux/include/config/kernel.release)"
python3 scripts/native-kernel-track.py --verify-only --manifest "$group/kernel-manifest.json"
python3 scripts/tests/test-amd64-group.py "$group"
```

For interactive changes use `native-kernel-menuconfig` followed by
`native-kernel-savedefconfig` before rebuilding. The latter writes the
tracked defconfig. The check target checks the prepared config. The signed
group verifier checks the actual packages and loose boot files. The group
test also regenerates the index, compares modules with the baseline and
checks headers and channel assembly.

To import a development group read-only, point `NATIVE_KERNEL_MANIFEST`
at its manifest. Start the isolated import with empty `NATIVE_WORK_DIR`,
`NATIVE_REPO_DIR` and `NATIVE_IMAGES_DIR` directories, then reuse those same
paths for that import. The coordinator rejects development groups
without the formal kernel input record and asset directory.

## Legacy module loader

All current native profiles select schema 3. The existing `ubox` recipe builds
`kmodloader-compat` as a feed-only APK (`m`). New amd64 disk images, live
installers and their offline repositories exclude it. The six module tool
alternatives point to `/usr/sbin/kmod`. Early storage and EFI drivers are
built in. After mounting the overlay, `depmod`, systemd-modules-load and udev
handle the running kernel. The amd64 bootstrap uses `modprobe` with one
module name per line in `/etc/kernel/initramfs-modules.d`.

Schema 2 defaults to installing the compatibility package (`y`). It owns
the preinit and rcS hooks, old autoload rules, APK hooks, saved-rule handling
and the legacy bootstrap loader. Keep pre-overlay storage drivers available
in the original root or the matching bootstrap. Systemd builds of fstools
no longer scan the raw overlay upper directory.

For an existing installation, inspect `kernelctl list` and `/etc/apk/world`
before upgrading that device to the split packages. Any retained non-amd64 kernel, including a
rescue entry, needs the following one-time migration.

1. Prepare the signed candidate userspace repository and check the APK
   payloads. Simulate `apk --repository "$candidate_index" add --simulate kmodloader-compat`
   with the existing client. Leave out `--upgrade` to keep this first
   transaction small. In the migration VM that option also selected
   `procd` and `logd` before publication. Verify the transaction includes the split
   `ubox` (at least `2026.12.12~e3465c53-r3`) and `systemd-openwrt` (at least
   `4`) if their old versions still own the files. Check that the kernel
   selection, saved rules and recovery entries are preserved.
2. During the authorized device upgrade, repeat that transaction without
   `--simulate`. Keep `kmodloader-compat` in world. Verify `apk info -e kmodloader-compat`
   and `readlink /usr/sbin/modprobe`. Check the installed package, world and
   final simulated transaction on that device. [Host publication](lan-apk-feeds.md)
   cannot establish the device’s retained kernel set or satisfy this migration check.
3. Retain the package while any old kernel still needs it. A system booted
   into amd64 with a generation 92 `-openwrt` rescue entry still needs it.
   The compatibility loading hooks skip amd64 boots.

An existing read-only SquashFS may invoke the old loader before the overlay
is visible. Its `/tmp/overlay/upper/etc/modules-boot.d` warnings can persist
until the next full image replacement. This migration leaves the ROM and
existing boot archives untouched.

## Upgrade contract and validation gates

On a managed schema 2 system with the patched APK, a full `apk upgrade`
detects the new tracker in the signed repository. The solver converts a copy
of world, keeps installed helpers and firmware, carries headers forward and
protects existing images. A residual dependency on the old tracker or missing
fallback protection stops the transaction. Before package removal the
compatibility package's APK hook snapshots old autoload files for fallback. The new kernel uses depmod,
udev and systemd-modules-load. The original kernel, preinit failsafe, minimal
initramfs and GRUB boot counting remain in place.

The following test requires an isolated host build of APK including patches
0110 and 0111, the native signing keys and a user namespace. It uses synthetic
old packages, a stub kernel policy executable and real signed new kernel APKs.
It exercises a real package transaction and fallback hook without booting.

```sh
unshare -Ur python3 scripts/tests/test-amd64-upgrade.py "$patched_apk" "$group"
python3 scripts/tests/test-native-amd64.py
python3 scripts/tests/test-kernel-upgrade.py
```

Development group 7.3.8-103-amd64 passed signature, index, isolated import,
module inventory, header and channel checks. It contains 398 modules.
Six former modules are built in and the backports-only compat.ko is gone.
All three profiles generated dependency graphs without per-module build
targets. The standalone button-hotplug header probe skipped BTF because the
headers do not ship vmlinux.

Older APK clients may finish the first full upgrade with the updated package
manager and policy but the original kernel tracker still in world. Check
`kernelctl list` and `/etc/apk/world` after each transaction.

* From generation 99 with `apk-openssl-3.0.5-r5`, the first transaction
  installed r6 and the new policy. The running kernel remained known-good.
* From generation 96 with r3, the first transaction also installed the
  retained generation 99. If the new default is still marked `counting`,
  boot it and confirm `kernelctl check` and `kernelctl list` show a healthy
  running kernel before continuing. Keep the rescue image.

When the old tracker remains, simulate and run a second full upgrade with
the updated client. Verify `linux-image-amd64`, any selected headers and the
protected fallback before rebooting. The second transaction removes the
legacy configuration packages. Do not remove them by hand.

If booting the rescue kernel after `kernelctl rollback` has withdrawn the
newer kernel's GRUB entry, verify the versioned image is still installed.
Use `kernelctl install RELEASE` to re-register that image before
`kernelctl set-default RELEASE`. Check the boot result with `kernelctl check`.

## Generation 105 validation

Generation 104 was a local candidate. An offline XFS installation could not
mount its overlay during preinit. Generation 105 includes the overlay
filesystems in the kernel. Its signed `linux-modules-7.3.8-105-amd64` contains
390 modules. Fourteen formerly loadable modules are built in, and the
backports-only `compat.ko` is absent.

The upgrade guests started from reconstructed generation 96 and 99 disks.
Their packages were verified against published signed APKs. Both guests
booted 105 with the matching headers and zero individual driver packages.
The generation 99 guest also booted its fallback and returned to 105.
These checks used isolated virtual disks and the staged signed feeds.

The frozen Desktop image loaded mac80211, iwlwifi, iwlmvm, r8169, WireGuard
and button-hotplug in QEMU. It created and removed a WireGuard interface
and ran the hostapd and wpa_supplicant version probes. Real Wi-Fi hardware,
country settings, access point operation and physical boot still need
device validation.

Router, Router Dev and Desktop all passed the two-guest routing tests.
The latter two built and loaded an external module with the installed
headers. The frozen installer passed the following offline installations,
including cold boot, package version checks and LAN access.

| Profile | Firmware and disk | Overlay | Packages | Additional checks |
| --- | --- | --- | ---: | --- |
| Base | UEFI NVMe | ext4 | 598 | Failsafe and recovery |
| GNOME | BIOS SATA | Btrfs | 804 | GNOME selection |
| Full desktop | UEFI virtio | XFS | 1,251 | GNOME to Plasma and back |
| Headless | BIOS virtio | ext4 | 697 | Virtualization and container selections |

The APK interruption test on the original 8 GiB root partition reset the
guest during a 17-package reinstall. The journal completed offline before
router services started. Checksums and `apk fix --simulate` passed.
The 81-package case passed with a 16 GiB root partition on a disposable
copy. The larger transaction had exhausted the writable overlay on the
8 GiB generation 104 guest, leaving its journal pending. Allow space for
both the staged journal and the replacement files before a large reinstall.

## Auditing legacy module loading

Run this read-only comparison while the previous generation is installed.

```sh
ssh "$router" 'sudo -n python3 - 7.3.8-99-openwrt' < scripts/audit-native-autoload.py > autoload.json
```

The report retains source paths from both legacy autoload directories and
flags entries with parameters. It compares normalized names with builtins,
sysfs modules, depmod inventory and bus modaliases. Several drivers may
match a device. Check which one bound. Aliases and transitive dependencies
describe possible load paths. Check kernel requests, application behavior,
soft dependencies and options separately.

### Router comparison from 7.3.8-99-openwrt to 7.3.8-105-amd64

The 291 legacy files named 405 distinct modules. Counts changed as follows
when zram-swap and openwrt-desktop-audio were upgraded to 1-r2.

| Classification | Before | After |
| --- | ---: | ---: |
| Built in | 59 | 59 |
| Present in sysfs, excluding builtins | 90 | 93 |
| Current bus match without a loaded module | 0 | 0 |
| Other alias | 187 | 187 |
| Dependency reachable from an alias | 40 | 39 |
| Requires review | 27 | 25 |
| Absent from inventory | 2 | 2 |

The absent names ehci_atmel and ehci_orion were also unavailable via
modinfo for the previous release. The four explicit native requests
(button-hotplug, nf_conntrack, br_netfilter and tcp_bbr) were present.

* The swap script loads zram before looking for the device. Both zram
  and zsmalloc left the review group. The router enabled Zstd swap at
  priority 100 during upgrade. The desktop VM enabled swap on reboot.
* The previous 51-i2c-core entry loaded i2c_dev. Ten adapters existed
  without /dev/i2c-* nodes. Programs opening those nodes need i2c_dev
  loaded first. The lm-sensors startup error predates the migration.
* The old ifb option numifbs=0 was absent from modprobe configuration.
  ifb0 and ifb1 were DOWN alongside the SQM interface. The former e1000e
  options IntMode=1 and InterruptThrottleRate=4,4,4,4,4,4,4,4 were also
  absent. This machine uses igc. Neither option was changed live.
* Check sg, drivetemp and nbd with the relevant storage workloads. Their
  character-major, platform and netlink aliases respectively do not ensure
  that nodes or temperature sensors exist at enumeration time.

The remaining 24 review entries need workload-specific tests if used.

| Workload | Modules |
| --- | --- |
| Device mapper and keys | dm_crypt, dm_log, dm_mirror, dm_region_hash, encrypted_keys, trusted |
| Legacy packet filtering and text search | ip_tables, ipt_ECN, ipt_REJECT, iptable_filter, iptable_mangle, iptable_nat, ts_bm, ts_fsm, ts_kmp |
| Traffic equalization | sch_teql |
| Wireless firmware variants | iwldvm, iwlmld |
| Board sensors | nct6775 |
| NFSv3 | nfsv3 |
| Media and MIDI | snd_compress, snd_seq_midi, v4l2_dv_timings |
| VFIO | vfio_iommu_type1 |

Audio ACL reconciliation has a separate systemd start limit. The helper
waits 200 ms before consuming the pending marker, leaving events during the
scan for another pass. The oneshot permits 60 starts per 10 seconds.
The VM reproduced the old failure and processed 80 notifications after
upgrade and again after reboot. The router processed 20 synthetic events
with a successful service result, active path and no pending marker.

### Follow-up boot policy

On amd64, `openwrt-systemd-prepare` adds `i2c_dev` to the native module
list and writes `options ifb numifbs=0` to
`/run/modprobe.d/10-native-ifb.conf` before coldplug. SQM can load ifb
on demand and create its own named interfaces. The option takes effect
when the module loads. Leave an active SQM interface in place until reboot.
Fallback OpenWrt kernels continue to use their saved rules.

The lm-sensors init script skips `sensors -s` successfully when neither
`/etc/sensors.conf` nor `/etc/sensors3.conf` exists. With either file
present, the script returns the command's exit status.

Batch `native-sl3kwz46` retained kernel 7.3.8-105-amd64. A desktop VM
upgraded the six runtime packages and rebooted with i2c_dev loaded,
no default IFBs, working named IFB creation and no lm-sensors startup
error. The VM had no I²C adapters. On the running router, a manual load
of i2c_dev exposed all ten adapter nodes after upgrade. The lm-sensors
script returned success and the existing SQM qdisc stayed in place.
After the physical reboot on 2026-12-14, generation 105 was known-good
with 99 as fallback and 92 as rescue. All ten I²C nodes appeared automatically.
Only the named SQM IFB remained. Upload CAKE ran at 130 Mbit/s. Zstd swap
started at priority 100. Six audio ACL passes completed without rate limiting.
The lm-sensors boot error did not recur. The audit then reported 24 review
entries and zero matched but unloaded drivers.

Early mount_root still logged a legacy kmodloader lookup failure on both
boots. Check the later systemd module load result and the actual device
nodes separately. The S95done exit status also predates these changes.
