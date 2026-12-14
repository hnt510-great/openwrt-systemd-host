# M12 generic amd64 kernel development

The schema 3 path is opt-in. Keep its work directory, repository and images
separate from published assets. The default kernel build and release allocator
still produce schema 2. The shared userspace recipes have changed, so a normal
rebuild of this checkout also needs validation before publication.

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
sources listed in `external-modules.json` against the same tree. Firmware
remains a separate profile selection. The native wireless database uses the
signed upstream files. This restores the upstream world-domain NO-IR policy
on channels 36–48. Check the configured country and access point operation.

## Build and check

Start with a prepared M11 kernel phase, verified kernel manifest and GRUB
media, native root, native host and signed tool repository. The isolated
builder copies prepared sources on first use. A changed preparation stamp
requires a fresh workspace. It does not prepare a Linux tree from a clean
checkout. Select an unused development sequence. This example assumes 104
is free. The commands do not allocate a formal release.

```sh
make native-kernel-config NATIVE_AMD64_SEQUENCE=104
make native-kernel-check NATIVE_AMD64_SEQUENCE=104
make native-kernel-amd64 NATIVE_AMD64_SEQUENCE=104 NATIVE_JOBS=16
group=build_dir/native/m12/7.3.8-104-amd64
python3 scripts/native-kernel-track.py --verify-only --manifest "$group/kernel-manifest.json"
python3 scripts/tests/test-amd64-group.py "$group"
```

For interactive changes use `native-kernel-menuconfig` followed by
`native-kernel-savedefconfig` before rebuilding. The latter writes the
tracked defconfig. The check target checks the prepared config. The signed
group verifier checks the actual packages, the regenerated index and the
loose boot files. The group test additionally compares module names with
the previous verified generation and checks headers and channel assembly.

Supply `NATIVE_KERNEL_MANIFEST` pointing to that group for the native
workspace. Use fresh `NATIVE_WORK_DIR`, `NATIVE_REPO_DIR` and
`NATIVE_IMAGES_DIR` values. The preparation pass normalizes the existing
profile, removes obsolete package requests and uses the manifest sequence.
The package graph and APK dependency formatter drop driver package edges.
Router Dev and Desktop install the header tracker. Firmware and GRUB recipes
move to the userspace graph. Verify these builds before using an image.
The original profiles still contain OpenWrt Kconfig selections. New driver
requirements must be reviewed against the generic defconfig because removing
a package edge cannot by itself prove the feature exists.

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

Before cutover, rebuild the userspace repository with new immutable releases
for changed consumers and both policy capabilities. The current signed
repository lacks openwrt-kernel-components=1 and openwrt-kernel-groups=1.
Exercise the original APK self-upgrade and re-exec from a released image.
The original binary checks the full solve before upgrading itself. The
isolated test starts with the new binary and cannot prove this step. Also
verify interruption recovery, GRUB rollback, hardware discovery and network
health on all three profiles. Integrate clean kernel preparation, automatic
sequence allocation and reuse, then retire the old default packaging path.
Do not publish the development group as an upgrade channel.
