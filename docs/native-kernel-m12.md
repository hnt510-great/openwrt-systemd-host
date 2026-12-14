# M12 generic amd64 kernel

Select **Native amd64 kernel with a single modules package** under Global
build settings, or set `CONFIG_NATIVE_AMD64_KERNEL=y` in the input configuration.
The native build and release coordinator then use manifest schema 3.
Profiles without that selection continue to use schema 2.

The input profile still carries OpenWrt package selections, including the
driver options that Kconfig uses to select firmware and other helpers.
The normalized `build_dir/native/tmp/.effective.config` drops the obsolete
kernel, driver and development-header package requests before generating the
Make graph. The package named `kmod` supplies modprobe, depmod and related
utilities. No individual `kmod-*` driver packages are needed in a new image.

## Package layout

All three x86_64 profiles use the same release R, formatted as V-N-amd64.
Every package in a build has version V-rN. Never reuse an allocated identity.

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

```sh
python3 scripts/build-and-publish.py build-only -j16 V=s
python3 scripts/native-kernel-track.py --verify-only
python3 scripts/tests/test-amd64-group.py build_dir/native/kernel-amd64
```

The signed manifest and immutable assets live in
`build_dir/native/kernel-amd64/`. The disposable Linux tree is under
`build_dir/native/build_dir/linux-x86_64/amd64-phase/`. Both paths are
separate from schema 2. The Linux fingerprint covers the common configuration,
patches, external modules and build tools. Firmware and GRUB have their own
fingerprint. Changing just this selection reuses the signed Linux group.
Router Dev and Desktop install the matching header tracker. A build-only
selection of legacy headers does not install it on Router.

Review new driver requirements against the generic defconfig. A removed APK
dependency alone cannot prove the kernel supplies a feature. For release
checks and promotion follow [the native feed workflow](lan-apk-feeds.md).

## Isolated development

The separate M12 targets still use a prepared Linux tree and verified GRUB
assets. Select an unused development sequence in a disposable workspace.
Replace `N` with that sequence. These targets do not allocate formal releases.

```sh
make native-kernel-config NATIVE_AMD64_SEQUENCE=N
make native-kernel-check NATIVE_AMD64_SEQUENCE=N
make native-kernel-amd64 NATIVE_AMD64_SEQUENCE=N NATIVE_JOBS=16
group=build_dir/native/m12/7.3.8-N-amd64
python3 scripts/native-kernel-track.py --verify-only --manifest "$group/kernel-manifest.json"
python3 scripts/tests/test-amd64-group.py "$group"
```

For interactive changes use `native-kernel-menuconfig` followed by
`native-kernel-savedefconfig` before rebuilding. The latter writes the
tracked defconfig. The check target checks the prepared config. The signed
group verifier checks the actual packages, the regenerated index and the
loose boot files. The group test additionally compares module names with
the previous verified generation and checks headers and channel assembly.

To import a development group read-only, point `NATIVE_KERNEL_MANIFEST`
at its manifest and use fresh `NATIVE_WORK_DIR`, `NATIVE_REPO_DIR` and
`NATIVE_IMAGES_DIR` values. The coordinator rejects development groups
without the formal kernel input record and asset directory.

## Upgrade contract and validation gates

On a managed schema 2 system with the patched APK, a full `apk upgrade`
detects the new tracker in the signed repository. The solver converts a copy
of world, keeps installed helpers and firmware, carries headers forward and
protects existing images. A residual dependency on the old tracker or missing
fallback protection stops the transaction. Before package removal the APK
hook snapshots old autoload files for fallback. The new kernel uses depmod,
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
