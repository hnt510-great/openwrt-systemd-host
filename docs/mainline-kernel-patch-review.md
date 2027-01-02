# Mainline 7.4 Kernel Patch Review

The complete per-patch JSON ledger (`configs/mainline-kernel-patches.json`) has been retired because it had no build, test, or script consumers and drifted from live `PKG_RELEASE` bumps.

The authoritative source of truth for the Linux 7.4 patch stack is:
- Git history on `target/linux/generic/*-7.4/` and `target/linux/x86/patches-7.4/`
- Zero-fuzz patch verification performed by `scripts/update-mainline-kernel.py --update`

Non-OpenWrt-upstream kernel/module patches carried in tree:
- `target/linux/generic/hack-7.4/252-netfilter-keep-nfnetlink-modular.patch`
- `target/linux/generic/hack-7.4/982-netfilter-add-bcm-fullcone-masquerade.patch`
- `target/linux/generic/hack-7.4/983-netfilter-nft_masq-add-fullcone-attribute.patch`
- `target/linux/x86/patches-7.4/992-drm-i915-load-huc-on-gen9-11.patch`
- `package/kernel/mac80211/patches/build/021-kernel-7.3-hex-helpers.patch`

## OpenWrt upstream sync, 2026-12-06

OpenWrt's upstream changes through `9a7dadf52f` contain no x86-specific
6.18 patches. The generic BPDU filter rebase and modular DMA-BUF heap
support are already in the 7.3 stack. Linux 7.3 already supports a modular
system heap, and the ath12k calibration backport is carried in the
mac80211 recipe. The remaining generic changes are 6.18 patch refreshes,
fixes already in the newer kernel, or changes for other hardware or
build hosts.

The x86 entries in the 6.18.65–6.18.67 stable changelogs are covered by
the 7.3.6–7.3.8 changelogs or by source already in 7.3.8. The source
checks cover Hyper-V timer shutdown, the shared x86 string helpers,
the scattered CPUID flags and the HP WMI board tables.

Updating to 7.3.8 required two changes to the existing patch stack.
Disabled bridge ports still pass accepted packets to the host without
forwarding them, using the new bridge/netfilter skb ownership rules.
The BCM57766 DMA mask patch was retired in favor of the 7.3.8 driver
fix, which tries the 31-bit coherent mask and keeps probing when it
is unavailable. All 359 carried kernel patches apply with zero fuzz
to the SHA256-verified 7.3.8 tarball.

The isolated x86/64 desktop kernel build produced and verified 303
signed APKs, including 277 kmods, for `7.3.8-92-openwrt`. This
verification covers the kernel, modules, firmware, headers and BIOS/EFI
GRUB assets. Runtime validation remains pending.

## OpenWrt upstream sync, 2026-12-08

OpenWrt main advanced from `9a7dadf52f` to `e516585280`. The range adds
no patches under the x86 or generic 6.18 patch directories. The generic
6.18 config change disables a MediaTek SoC PHY by default. The
DesignWare I²C package change restricts BCM27xx board selection and
leaves x86/64 selection unchanged. The mac80211 recipe now passes module
flags through `CFLAGS_MODULE` and keeps the local `KCFLAGS` path remapping.

Kernel.org lists 7.3.8 as the latest final release and 7.4-rc6 as the
development release. The `linux-6.18.y` tip matches the 6.18.67 tag
already covered by the previous review. No additional x86/64 backport
was needed.

## OpenWrt upstream sync, 2026-12-09

OpenWrt main advanced from `e516585280` to `8e9e284c88`. The x86
6.18 patch directory and the 6.18 kernel version metadata have no
changes in this range. The five generic pending patch changes concern
MediaTek Ethernet and Wi-Fi flow offload. The generic config change
disables the Allwinner A31 MIPI CSI-2 receiver. The Gemini and Realtek
patches in this range apply to their respective SoC targets.

The updated mac80211 patches are carried in the wireless backports
recipe used by the x86/64 kernel build. The TPM TIS selection change
relaxes a package dependency for additional targets and keeps the
x86/64 selection.

The mt76 update calls the new MediaTek WED statistics API from MT7996
flow offload code. The driver now builds and registers those callbacks
only when WED is enabled, so the x86/64 PCIe driver can use the 7.3
headers with WED disabled. The diagnostic CLI and its libnl-tiny link
flags are enabled when the `mt76-test` package is selected.

Kernel.org lists 7.3.8 as the latest final release and 7.4-rc6 as the
development release. The Linux `linux-6.18.y` branch points to the
same commit as the reviewed 6.18.67 tag. No additional x86/64 backport
was needed. All 359 carried patches apply with zero fuzz to the
SHA256-verified 7.3.8 archive.

The isolated desktop Track 1 build produced and verified 303 signed
APKs, including 277 kmods. QEMU booted the bundled
`7.3.8-92-openwrt` kernel and loaded and unloaded mac80211. The
optional MT7996 PCIe modules also built against that kernel and loaded
in QEMU. The `mt76-test` APK built with the signed libnl-tiny inputs.
Physical wireless validation remains pending.

## OpenWrt upstream sync through `cc5b339bb5`, 2026-12-09

OpenWrt main added the libdeflate image and archive compression changes
and removed the Raspberry Pi display VRAM helper. The range from
`8e9e284c88` made no changes to x86 or generic kernel sources, 6.18
patches or x86/64 kmod recipes. The x86 systemd disk-image path continues
to use pigz. The legacy rootfs cache key now includes libdeflate-gzip.

Kernel.org still lists 7.3.8 as the latest stable release and 7.4-rc6
as the development release. The `linux-6.18.y` tip and the peeled
`v6.18.67` tag both resolve to `18432203ad73`. The previous 6.18 review
therefore covers the current branch and no additional x86/64 backport
was needed. Track 1 verified the existing `7.3.8-94-openwrt` assets,
including 303 signed APKs and 277 kmods.

## OpenWrt upstream sync through `6fb4399f59`, 2026-12-10

OpenWrt main advanced from `cc5b339bb5` with no changes to the x86 or
generic 6.18 kernel patches, overlays, configuration or version metadata.
The 6.18 kernel changes are specific to Airoha I²C, Qualcomm SPI NAND,
and Realtek Ethernet switching and PoE. The hostapd changes are userspace.

Kernel.org lists 7.3.8 as the latest final release and 7.4-rc6 as the
development release. Linux `linux-6.18.y` still resolves to the reviewed
`v6.18.67` commit `18432203ad73`. No new x86/64 backport was needed.
Track 1 verified the existing `7.3.8-94-openwrt` assets, including 303
signed APKs and 277 kmods.

## OpenWrt upstream sync through `dbb8aa82ac`, 2026-12-10

Linux 7.3.8 remains the latest final release. The `linux-6.18.y` tip is
still the reviewed `v6.18.67` commit `18432203ad73`. OpenWrt main added
no x86-specific 6.18 patches in this range. Its new Rockchip media
patches apply to Rockchip hardware.

OpenWrt removed the generic `spidev.h` workaround in `2dd0996e5c`.
The 7.3 stack carried the same hardcoded 13-bit size limit. Removing
that patch restores x86's 14-bit `_IOC_SIZEBITS` and allows ioctl
messages with 256–511 transfers. Linux 7.3.8 already includes the
needed `linux/ioctl.h` header. All 358 remaining patches apply with
zero fuzz to the SHA-256-verified archive. An x86/64 compile check
confirmed the ioctl size for 256 and 511 transfers and rejection at 512.

The upstream `985c0709aa` kmod split assigns `tpm_tis_core.ko` to
`kmod-tpm-tis-core`. The existing MMIO and optional SPI driver recipes
select the shared core through their package dependencies.

The isolated desktop Track 1 build and `--verify-only` passed for
`7.3.8-60001-openwrt`, with 304 signed APKs and 278 kmods. The kernel
bundle contains both TPM TIS modules, and the driver APK declares the
shared core dependency. Sequence `60001` identifies this isolated
validation build.

The desktop image booted under UEFI QEMU with systemd and kernel BTF.
The TIS driver loaded its shared core and detected the emulated TPM 2.0.

## OpenWrt upstream sync through `28cabc6858`, 2026-12-11

Linux 7.3.8 remains the latest stable release. Linux 7.4 is at rc6, and
the `linux-6.18.y` branch still points to the previously reviewed
`v6.18.67` commit `18432203ad73`.
[Kernel.org release table](https://www.kernel.org/)

The 7.3 x86/64 config enables the ACPI embedded controller to restore
firmware support for batteries, lids, and buttons. The 7.3 bridge patch
now compares the MAC address read with `neigh_ha_snapshot()`.
The Realtek PHY module carries the RTL8251BE engineering-sample rename
and the production RTL8251B Clause 45 support. Its existing RTL826x
patch uses the new probe as context. All 360 patches apply with zero
fuzz to the SHA-256-verified 7.3.8 source.
[OpenWrt patch range](https://github.com/openwrt/openwrt/compare/dbb8aa82ac...28cabc6858)

The QCA8K device-tree voltage selection and Macronix SPI flash reboot fix
target hardware outside the x86/64 profiles. EROFS MTD splitting concerns
flash partitions, while the x86/64 images use disk partitions. The
mac80211 backports recipe supplies the new wireless changes and exports
its patched nl80211 header in a signed development APK for hostapd.

The isolated desktop Track 1 build produced and verified 305 signed
APKs, including 278 kmods, for `7.3.8-60003-openwrt`. The signed nl80211
header matches the prepared backports source byte for byte.

The desktop EFI image booted under QEMU with systemd and kernel BTF.
The Realtek and mac80211 modules loaded with matching vermagic.
Physical ACPI EC and RTL8251B link validation remains pending.

## OpenWrt upstream sync through `d5ef2f6245`, 2026-12-12

[Kernel.org](https://www.kernel.org/) lists 7.3.8 as stable and 7.4-rc6
as mainline. The [linux-6.18.y branch](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/log/?h=linux-6.18.y)
still points to `v6.18.67` (`18432203ad73`), reviewed on December 11.

The [OpenWrt changes since 28cabc6858](https://github.com/openwrt/openwrt/compare/28cabc6858...d5ef2f6245)
leave the x86 tree, 6.18 patch directories, kernel recipes and 6.18.66
version pin unchanged. The shared MTD splitter now logs an absent EROFS
signature at debug level. The overlay already applies to 7.3, and the
x86/64 desktop kernel has `CONFIG_MTD` disabled. The Zyxel image changes
are specific to the Realtek target. No additional backport is needed.

All 360 patches applied with zero fuzz to the SHA-256-verified Linux 7.3.8
source with the merged overlays. Track 1 verification passed for the
existing `7.3.8-97-openwrt` build (305 signed APKs including 278 kmods).

## OpenWrt upstream sync through `afb0e4724a`, 2026-12-13

[Kernel.org](https://www.kernel.org/releases.json) lists 7.3.8 as stable,
7.4-rc6 as mainline and 6.18.67 as longterm. The
[OpenWrt changes since d5ef2f6245](https://github.com/openwrt/openwrt/compare/d5ef2f6245...afb0e4724a)
advance the 6.18 pin to 6.18.67. The x86 changes concern GRUB, with no
changes under `target/linux/x86/patches-6.18`.

- Ported the generic DMA-BUF fixes from `0affa4be03`, `86802f000c` and
  `34a0e8e9da`. LOCKDEP defaults the core to built-in. SW_SYNC and UDMABUF
  require a built-in core. UDMABUF builds separately and the 7.3 KUnit
  tests already have their own object. Modular sync files and heaps remain
  supported.
- Dropped the ineffective host modpost guards and the MyLoader parser
  whose shared header upstream removed. Adjusted the RouterBoot patch offsets.
- The disabled-port bridge patch in 7.3 already uses `nf_hook()`, and
  `nbp_state_should_learn()` excludes disabled ports. The tg3 coherent DMA
  mask fix is already in 7.3.8. The remaining device-tree and hardware
  changes, including CESA, SPI NAND, SI3474 and YT922x, do not require
  backports for the native x86/64 profiles.

All 359 patches applied with zero fuzz to the SHA-256-verified Linux 7.3.8
source with the merged overlays. This sync covered source checks only.
No kernel, package or image build or runtime validation was requested.

## OpenWrt upstream sync through `16caa1fe55`, 2026-12-14

[Kernel.org](https://www.kernel.org/releases.json) still lists 7.3.8 as
stable, 7.4-rc6 as mainline and 6.18.67 as longterm. The
[OpenWrt changes since afb0e4724a](https://github.com/openwrt/openwrt/compare/afb0e4724a...16caa1fe55)
leave both `target/linux/x86` and `target/linux/generic` unchanged.
The 6.18 driver changes affect only Realtek RTL Otto switches.
No x86/64 backport is needed.

The shared dummy module recipe now sets `numdummies=0` on load. The
ath9k LED GPIO fix belongs to the mac80211 backports package. Both
changes came in through the main tree merge. All 359 Linux 7.3.8 patches
and 439 mac80211 backports 7.2 patches applied with zero fuzz to their
respective SHA-256-verified sources. No build or runtime checks were run.

## OpenWrt upstream sync through `14d187f4a3`, 2026-12-15

Linux moves from 7.3.8 to 7.3.9, the latest stable release. Linux 7.4
is at rc7. The Linux 6.18.y tip matches the v6.18.68 tag at
`a3c82e3f4eda`. The 7.3.9 changelog covers the x86 and KVM fixes in
6.18.68. The 7.3.9 source already contains Granite Rapids D SNC support
and the LAPIC timer cleanup that appear only in the 6.18.68 changelog.
[Kernel.org releases](https://www.kernel.org/releases.json)

OpenWrt main added no x86-specific 6.18 patches in this range. Its
generic changes target MediaTek Ethernet, DSA and WED. The 7.3 stack
already carries the MediaTek DSA transmit padding patch, so it also takes
the fix from `9492d0fb9e`. On 7.3 the tagger owns the skb on error and
returns immediately if `eth_skb_pad()` fails.
[OpenWrt patch range](https://github.com/openwrt/openwrt/compare/16caa1fe55...14d187f4a3)

All 359 patches applied with zero fuzz to the SHA-256-verified Linux 7.3.9
archive with the x86 overlays. The sync covered source checks only.
The subsequent [M14 and M15 release run](native-build-m14-m15-release.md)
built and verified the signed 7.3.9 generation 106 packages.

## OpenWrt upstream sync through `5e5b4b3dbe`, 2026-12-16

[Kernel.org](https://www.kernel.org/releases.json) lists Linux 7.3.9 as
stable and 7.4-rc7 as mainline. The `linux-6.18.y` tip still matches
v6.18.68 at `a3c82e3f4eda`, covered by the previous review.

The [OpenWrt changes since 14d187f4a3](https://github.com/openwrt/openwrt/compare/14d187f4a3...5e5b4b3dbe)
leave `target/linux/x86` unchanged. The only generic 6.18 patch adds
the IC Plus IP804AR I²C PoE controller for the ramips Cudy C200P.
The generic config leaves it disabled. None of the native x86/64
profiles selects the driver, so no 7.3 backport is needed.

All 359 patches applied with zero fuzz to the SHA-256-verified 7.3.9
archive with the x86 overlays. This sync covered static checks only.

## OpenWrt upstream sync through `9670200177`, 2026-12-17

[OpenWrt main](https://github.com/openwrt/openwrt/compare/5e5b4b3dbe...9670200177)
advanced to Linux 6.18.68 and left `target/linux/x86` unchanged.
The nine new generic backports apply to the ARM-only Orion watchdog.
Of the 20 refreshed generic patches, 19 changed only hunk headers.
The PHY detach patch now moves the protected access to `dev->hwprov`
that Linux 7.3.9 already has in `drivers/net/phy/phy_device.c`.
No additional x86/64 backport is needed.

[Kernel.org](https://www.kernel.org/releases.json) lists 7.3.9 as stable
and 7.4-rc7 as mainline. The 7.3.y and 6.18.y branch tips match their
respective v7.3.9 and v6.18.68 tags. All 359 patches applied with zero
fuzz to the SHA-256-verified 7.3.9 archive with the generic and x86
overlays. This sync covered static checks only.

## OpenWrt upstream sync through `eab5d6e0f2`, 2026-12-18

[OpenWrt main](https://github.com/openwrt/openwrt/compare/9670200177...eab5d6e0f2)
left the x86 tree and the 6.18.68 version unchanged. The only new
generic 6.18 patch, [207-rust-kbuild](https://github.com/openwrt/openwrt/commit/27ddd2cd934bbf68f0a63956c24e67ecc40c4802),
aligns the Rust and C `wchar_t` attributes for 32-bit ARM with LLVM 23.
Native x86/64 disables kernel Rust and needs no backport. The local
mt7996 WED guards still apply to mt76 `8ff5a5a13ace`.

[Kernel.org](https://www.kernel.org/releases.json) lists 7.3.9 as stable
and 7.4-rc7 as mainline. The 7.3.y and 6.18.y tips match the v7.3.9
and v6.18.68 tags. All 359 patches applied with zero fuzz to the
SHA-256-verified Linux 7.3.9 archive with the generic and x86 overlays.
This sync covered static checks only.

## OpenWrt upstream sync through `2d24f29baa`, 2026-12-20

[OpenWrt main](https://github.com/openwrt/openwrt/compare/e6c2d4b406...2d24f29baa)
kept 6.18.68 and the x86 tree unchanged. The three generic backports
add Micron M68A SPI NAND support and fix W25Q64 locking and duplicate
JEDEC ID matching. Linux 7.3.10 lacks these changes, but the amd64
configuration disables MTD. The CAAM and SPE recipes target other
platforms. GPIO latch (added since the previous review), ath10k-ct
and AmneziaWG are absent from the native selections and the 390-module
inventory for 7.3.9-107-amd64. No additional driver was selected.

The [6.18.69 changelog](https://cdn.kernel.org/pub/linux/kernel/v6.x/ChangeLog-6.18.69)
includes the Hygon XSAVES workaround and conntrack master depth limit
from [7.3.9](https://cdn.kernel.org/pub/linux/kernel/v7.x/ChangeLog-7.3.9).
[7.3.10](https://cdn.kernel.org/pub/linux/kernel/v7.x/ChangeLog-7.3.10)
covers the x86 kprobe boundary check and KVM MMU reload. Source checks
also confirmed the IPv6 header reload after proxy handling, the TDLS
peer check, the BPF stack offset guard and subsystem ownership of NVMe
command effects logs. No extra x86/64 backport was needed.

The 7.3.10 ROX cache change renamed `use_cache` to `use_rox_cache`.
Refreshing the context of `301-01` preserves the weak architecture hooks
and the upstream allocation fallback. All 359 patches applied with zero
fuzz after the generic and x86 overlays on the SHA-256-verified archive.
Static checks only. No kernel generation was allocated.

## OpenWrt upstream sync through `56161168d7`, 2026-12-21

[OpenWrt main](https://github.com/openwrt/openwrt/compare/2d24f29baa...56161168d7)
kept the 6.18.68 pin and left the x86, generic and package/kernel trees
unchanged. Kernel Rust remains disabled in the native amd64 configuration.
The new packages feed extension xtables-wgobfs is absent from the three
native profiles, the amd64 configuration and fragments, and the 390-module
inventory for 7.3.10-108-amd64. That inventory includes tun and wireguard.

The [6.18.70 changelog](https://cdn.kernel.org/pub/linux/kernel/v6.x/ChangeLog-6.18.70)
lists two related reverts. In [6.18.69](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/tree/net/core/filter.c?h=v6.18.69),
`sk_filter_trim_cap()` can succeed without writing the drop reason.
The backported `sk_filter_reason()` returned that output unconditionally.
In 7.3.10, `net/core/filter.c` initializes the success value to zero and
returns the reason directly. The wrapper in `include/linux/filter.h` and
its caller in `net/core/sock.c` use that return value. The
[7.3.10 TUN change](https://cdn.kernel.org/pub/linux/kernel/v7.x/ChangeLog-7.3.10)
keeps the filter on the device and honors each queue's `IFF_NOFILTER`.
Retain it to avoid reusing a caller's filter pointer on queue attachment.
Neither 6.18 revert is needed for this implementation.

The stable branch tips matched v7.3.10 and v6.18.70. All 359 patches
applied with zero fuzz after the generic and x86 overlays on the
SHA-256-verified Linux 7.3.10 archive. Static checks only.

## Linux 7.4 port and OpenWrt sync through `4c9b8b49c4`, 2026-12-22

[Kernel.org](https://www.kernel.org/releases.json) released Linux 7.4
on December 20. The [OpenWrt range](https://github.com/openwrt/openwrt/compare/56161168d7...4c9b8b49c4)
leaves x86 and the 6.18.68 pin unchanged. The latest 6.18.y release is
still 6.18.70, covered above. Linux 7.4 still cleared `IPS_OFFLOAD_BIT`
before testing `NF_FLOW_TEARDOWN`. Backport 707 from `e8dd3e1e15` now
guards both the clear and the conntrack fixup. The three accompanying
6.18 patch changes only adjust hunk offsets. Qualcomm PPE preinit and
Exynos display dependencies concern other targets.

The x86/64 stack carries 333 patches. Of the previous 359, 11 are now
covered by 7.4, including the PHY interrupt fixes, RTL8261CE support,
the Quectel RM500Q-AE entry and the TP-LINK TL-SM410U quirk. Retain
the OEM SFP+ONU-XGSPON quirk because 7.4 only matches vendor YV for
this part number. Keep GD25Q05 support for JEDEC ID c8 40 10.

The 16 YT922x switch and MediaTek tag handling patches depend on the
old YT921x driver layout. Linux 7.4 split that driver under `drivers/net/dsa/motorcomm`.
The x86/64 stack omits those patches and retains the separate YT8824 PHY
and PPE subflow fixes. The 6.18 stack keeps its YT922x support.

- Moved BPDU transmit filtering to `br_flood_port()` so the check applies
  to both VLAN and ordinary flooding. Retained the ARP address snapshot
  and made both MAP-E wildcard lookups use the local-address hash.
- Adapted uncompressed kallsyms to binary output and kept `dma-buf-io.o`
  in the DMA-BUF core. Updated the initramfs generator path, the Realtek
  and PCS patches, and the Qualcomm PAS calls. CAKE retains its debugfs
  directory pointer for cleanup.
- Compared the generic, x86 and amd64 settings with 7.4 Kconfig symbols.
  The previous `7.3.10-108-amd64` configuration built in VUB300 and
  disabled DSA. Its 390-module inventory includes phylink, realtek,
  nf_flow_table and button-hotplug. No native profile selects YT922x,
  mwlwifi or rtw89. The 7.4 source no longer provides VUB300.
- All 333 patches applied with zero fuzz after the overlays on the
  [SHA-256-verified archive](https://cdn.kernel.org/pub/linux/kernel/v7.x/sha256sums.asc).
  The separate mac80211 7.2 and mwlwifi stacks applied with zero fuzz
  (446 and 8 patches respectively). Native amd64 uses in-tree wireless.

This was a source-only port. No generation was allocated. Kernel and
external module builds, boot, upgrade and hardware checks remain pending.

## OpenWrt upstream sync through `dad8b7a101`, 2026-12-23

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/4c9b8b49c4...dad8b7a101)
leaves `target/linux/x86`, `target/linux/generic` and the 6.18.68 pin
unchanged. [Kernel.org](https://www.kernel.org/releases.json) lists 7.4
and 6.18.70. The stable branch tips match the corresponding tags at
`87b69755cfd3` and `faea3d7bf80f`. The previous review covers 6.18.70.
No additional x86/64 backport is needed.

The mac80211 recipe now splits the mwifiex core from its PCIe and SDIO
drivers and backports the ath6kl RTNL fix. In Linux 7.4,
`ath6kl_cfg80211_del_iface()` already calls the cleanup function without
reacquiring RTNL. The amd64 config disables both wireless vendors.
Neither driver is selected in the three profiles or listed in the
existing `7.4.0-1-amd64` manifest.

The same 390-module manifest includes btusb and btrtl. Linux 7.4's
`btrtl.c` requests the two RTL8851BU filenames supplied by the new
optional firmware package. The verified 20261124 firmware archive contains
`rtl8851bu_fw.bin` and the shared `rtl8761bu_config.bin` installed as
`rtl8851bu_config.bin`. The Intel microcode 20261110 archive matches the
recipe hash and contains both microcode input directories.

All 333 kernel patches applied with zero fuzz after the overlays on the
SHA-256-verified Linux 7.4 source. All 447 mac80211 patches applied with
zero fuzz to the verified backports 7.2 source. These were static checks.
No kernel generation was allocated.

## OpenWrt upstream sync through `6940081090`, 2026-12-24

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/dad8b7a101...6940081090)
leaves x86, the module recipes and the 6.18.68 pin unchanged. The only
generic changes are three 6.18 backports for Qualcomm QPIC SPI-NAND.
Linux 7.4 already calls `qcom_spi_cmd_mapping()` from the read path and
handles quad reads with both 0xeb and Macronix 0x6b. No native profile,
amd64 fragment or module in the 390-entry `7.4.0-1-amd64` inventory
selects this driver.

[Kernel.org](https://www.kernel.org/releases.json) lists 7.4 and 6.18.71.
The stable branch tips match the release tags at `87b69755cfd3` and
`68322516d397`. Of the 336 changes in [6.18.71](https://cdn.kernel.org/pub/linux/kernel/v6.x/ChangeLog-6.18.71),
273 share upstream commit IDs with [7.3.11](https://cdn.kernel.org/pub/linux/kernel/v7.x/ChangeLog-7.3.11).
Comparing both incremental patches with 7.4 and checking the patched
sources found no additional x86/64 fix to carry.

- The Hyper-V patch adds a PCI/MSI retrigger callback. In 7.4,
  `fixup_irqs()` already calls `irq_chip_retrigger_hierarchy()` directly.
  The Hyper-V domain has `x86_vector_domain` as its parent, where the
  vector chip provides `apic_retrigger_irq()`. The amd64 configuration
  enables Hyper-V and PCI MSI.
- The 6.18 TUN/TAP locking change covers older netfilter readers.
  In 7.4, `nfqnl_put_sk_uidgid()` takes a single `READ_ONCE()` snapshot of
  the file pointer. The SMB1 offset correction likewise assumes an older
  layout. The 7.4 `smb_hdr` starts with `Protocol` and has no RFC1002 prefix.
- The 7.4 bridge code excludes user namespaces from br_netfilter setup.
  SKB shifting and coalescing use checked fragment references. KVM cancels
  the hypervisor timer before the hrtimer. Virtiofs releases DAX ranges
  even on an inactive superblock, and iomap limits polling to a single
  asynchronous bio covering the request.

The updater reported `current`. A separate `validate_patches()` run applied
all 333 patches with zero fuzz after the overlays on the SHA-256-verified
Linux 7.4 archive. Static checks only. No kernel generation was allocated.

## OpenWrt upstream sync through `204b548ec5`, 2026-12-25

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/6940081090...204b548ec5)
leaves `target/linux/x86` and `target/linux/generic` unchanged, including
the 6.18.68 pin. The Microchip fan, Realtek switch and Siflower PCIe
changes stay in their respective targets. [Kernel.org](https://www.kernel.org/releases.json)
still lists 7.4 and 6.18.71. The two stable branch tips match the tags
at `87b69755cfd3` and `68322516d397`, unchanged since the previous review.
No additional x86/64 backport is needed.

The only change under `package/kernel` replaces `strncpy()` with
`strscpy()` in the external r8101 driver's bus information copy.
All four patches applied with zero fuzz to the SHA-256-verified
r8101 1.039.00 source. The new line retains the vendor's space
indentation, which checkpatch flags. The working configuration and
all three native profiles select r8169 and leave r8101 disabled.
The amd64 defconfig sets `CONFIG_R8169=m`. The 390-module inventory
for `7.4.0-2-amd64` includes `r8169.ko` and has no `r8101.ko`.

The updater reported `current`. A separate `validate_patches()` run
applied the overlays and all 333 patches with zero fuzz to the
SHA-256-verified Linux 7.4 archive. Static checks only. No kernel
generation was allocated.

## OpenWrt upstream sync through `b1a5dd519a`, 2026-12-26

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/204b548ec5...b1a5dd519a)
leaves x86 and the 6.18.68 pin unchanged. [Kernel.org](https://www.kernel.org/releases.json)
still lists 7.4 and 6.18.71. The stable branch tips match the release
tags at `87b69755cfd3` and `68322516d397`, unchanged since the previous
review. No additional x86/64 backport is needed.

The generic changes cover six PowerPC Book-E watchdog patches and the
6.18 default timeout. Reversing patches 112-02 and 112-01 on a copy of
7.4's `booke_wdt.c` and reapplying both restored the exact file. The
remaining four patches include the conversion from period indices to
seconds. In 7.4 the driver requires `BOOKE || 4xx` and the non-e500
period range is still 0–3. Keep the value 3 in `config-7.4`.

The mac80211 recipe adds `linux/hex.h` to cfg80211's `sysfs.c`. Keep
the local compatibility include for other backports 7.2 callers of
`mac_pton()`, including iwlwifi and mt7615. Both rtw89 delay commands
already use `RTW89_FW_CMD_OFLD_SRC_MAC` in 7.4. The rt2x00 receive,
station and TX status changes and the ath11k and ath12k dependency
removals stay in the wireless recipe. The native amd64 config disables
the Atheros, Ralink and Realtek WLAN drivers. The existing
`7.4.0-2-amd64` configuration enables `PAGE_POOL` and its 390-module
inventory contains iwlwifi, cfg80211 and mac80211 but none of rt2x00,
rtw89, ath11k or ath12k.

All 333 Linux 7.4 and 626 Linux 6.18.68 patches applied with zero fuzz
after the respective generic and x86 overlays. All 457 mac80211 patches
applied with zero fuzz to backports 7.2. All three archives matched
their SHA-256 pins. These were static checks. No kernel generation was
allocated.

## OpenWrt upstream sync through `1e7005674e`, 2026-12-27

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/b1a5dd519a...1e7005674e)
leaves x86, the 6.18.68 pin and the generic configs, overlays, pending
and hack patches unchanged. [Kernel.org](https://www.kernel.org/releases.json)
still lists 7.4 and 6.18.71. The stable branch tips match their release
tags at `87b69755cfd3` and `68322516d397`, as in the previous review.
No additional x86/64 backport is needed.

Both new generic 6.18 backports are covered in 7.4. In
`gpio_regmap_set()`, aliased data and set registers force a write with
`regmap_write_bits()`. Distinct registers use `regmap_update_bits()`.
The runtime PM and value translation code around this logic differs
from 6.18. The Marvell SD8787 binding and the mac80211 mwifiex patch
both reverse cleanly with zero fuzz on 7.4. The new device tree flag
applies to the mvebu WRT3200ACM and WRT32X. The amd64 defconfig and
the saved `7.4.0-2-amd64` config disable `WLAN_VENDOR_MARVELL`, and
the 390-module manifest has no mwifiex driver.

After SHA-256 verification, all 333 Linux 7.4 and 628 Linux 6.18.68
patches applied with zero fuzz over the generic and x86 overlays.
All 458 mac80211 patches applied with zero fuzz to backports 7.2.
These were static checks. No kernel generation was allocated.

## OpenWrt upstream sync through `30e256f721`, 2026-12-28

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/1e7005674e...30e256f721)
leaves the x86 and generic trees, the 6.18.68 pin, the Linux module
recipes under `package/kernel/linux` and mac80211 unchanged.
[Kernel.org](https://www.kernel.org/releases.json) lists 7.4 and 6.18.71.
The stable branch tips still match the release tags at `87b69755cfd3`
and `68322516d397`. No additional x86/64 backport is needed.

The new VRX320 PCIe and PTM modules target ipq806x, intel_mips and
lantiq. Neither the amd64 defconfig and fragments nor the three native
profiles select them. The saved `7.4.0-2-amd64` inventory contains
neither module among its 390 entries. The local `include/kernel.mk`
already stages separate symbol files per build variant and kernel
generation, covering upstream `8ecd50f508`. Keep the atomic rename and
the dependency filter for `KBUILD_EXTRA_SYMBOLS`.

The updater reported `current`. A separate `validate_patches()` run
applied the overlays and all 333 patches with zero fuzz to the
SHA-256-verified Linux 7.4 archive. This was a static check. No kernel
generation was allocated.

## OpenWrt upstream sync through `1a0bec5ae6`, 2026-12-29

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/30e256f721...1a0bec5ae6)
leaves x86, the 6.18.68 pin, the generic configs, overlays, backports
and hack patches unchanged. [Kernel.org](https://www.kernel.org/releases.json)
lists 7.4 and 6.18.71. Their stable branch tips still match the tags at
`87b69755cfd3` and `68322516d397`.

The generic 6.18 pending series moves power retries out of
`_pse_pi_disable()` and revises Si3474 interrupt handling to let the
PSE core control port power. The intervening patches adjust context
and offsets. Linux 7.4 still retries before clearing the administrative
or detection state. Its Si3474 driver handles interrupts but lacks the
new semi-automatic control. Revisit both changes before enabling PoE.
`PSE_CONTROLLER` requires `REGULATOR`, which is disabled in the saved
`7.4.0-2-amd64` configuration. The amd64 defconfig, fragments and four
native profiles do not select these drivers. No x86/64 backport is
needed for this configuration.

The shared ath11k options and removal of two mvebu mwlwifi firmware
packages do not change the native wireless selection. Both WLAN vendors
are disabled and the saved 390-module inventory contains none of
ath11k, mwlwifi, pse_core or si3474.

The updater reported `current`. Separate `validate_patches()` runs
applied the generic and x86 overlays and all 333 Linux 7.4 and 629
Linux 6.18.68 patches with zero fuzz to SHA-256-verified archives.
These were static checks. No generation was allocated.

## OpenWrt upstream sync through `218fac3ebf`, 2026-12-30

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/1a0bec5ae6...218fac3ebf)
advances the LTS pin from 6.18.68 to 6.18.71. The x86 tree, generic
configs and overlays, and 7.4 patch stack are unchanged. The updater
reported `current`. [Kernel.org](https://www.kernel.org/releases.json)
lists 7.4 and 6.18.71, with stable branch tips matching the tags at
`87b69755cfd3` and `68322516d397`.

The December 20, 21 and 24 reviews cover the three LTS updates.
Rechecking the changelogs and 7.4 sources confirmed the xHCI disconnect
guards and separate endpoint-zero cleanup, the TUN per-queue filter
flag, and the KVM timer cancellation order. The eight retired backports
cover xHCI, Book E and Orion watchdogs and MediaTek RX DMA. The other
33 refreshed patches retain their added and removed lines. Linux 7.4
already handles MediaTek Gen3 reset and link timing and DesignWare
Root Port MSI removal with all six i.MX exceptions.

Linux 7.4 lacks the mv88e6xxx default CPU port fix and the mwifiex
SD8887 firmware delay. Revisit them before enabling those devices.
The amd64 defconfig, fragments, local input and four profiles do not
select them. The saved `7.4.0-2-amd64` config disables `NET_DSA` and
`WLAN_VENDOR_MARVELL` and its 390 modules include neither driver.
XOR is built in. The module recipe retains the 7.3 path split and
recognizes both ARM NEON filenames. The VRX320 and IPQ changes target
other platforms. No additional amd64 backport was needed.

After SHA-256 verification, `validate_patches()` applied the generic
and x86 overlays and all 627 Linux 6.18.71 patches with zero fuzz.
All 459 mac80211 patches applied with zero fuzz to backports 7.2 in
recipe order. Static checks only. No kernel generation was allocated.

## OpenWrt upstream sync through `396cb9911d`, 2026-12-31

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/218fac3ebf...396cb9911d)
leaves the x86 tree, generic configs and overlays, and Linux 7.4 patches
unchanged. The updater reported `current`. The final releases listed by
[kernel.org](https://www.kernel.org/releases.json) remain 7.4 and 6.18.71.

The two 6.18 backports from 7.5 exclude the port being changed from the
DSA ageing time minimum and clear its cached time on bridge leave.
Pending patches 643 and 644 only move hunk offsets. In the patched 7.4
source, `dsa_switch_fastest_ageing_time()` still considers every port
and `dsa_port_switchdev_unsync_attrs()` leaves the cached time intact.
Revisit both fixes before enabling DSA. The amd64 defconfig, fragments,
local input and four native profiles do not select it. The saved
`7.4.0-7-amd64` config disables `NET_DSA` and its 616-module inventory
contains no DSA driver. The Realtek changes and the MXS-only i.MX23
audio package require no amd64 backport.

After SHA-256 checks, `validate_patches()` applied the generic and x86
overlays and all 629 Linux 6.18.71 and 333 Linux 7.4 patches with zero
fuzz. Static checks only. No kernel generation was allocated.

## OpenWrt upstream sync through `dc90bac4ce`, 2027-01-01

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/396cb9911d...dc90bac4ce)
leaves x86, generic configs and overlays, the 6.18 backport and hack
directories and the 7.4 stack unchanged. The updater reported `current`.
[Kernel.org](https://www.kernel.org/releases.json) still lists 7.4 and
6.18.71, so there is no new 6.18.y stable interval to review.

Five generic 6.18 pending patches address VSC73xx port reset, the reset
controller and its binding, scheduling during VLAN table clearing and
halting the internal CPU. The 7.4 setup loop still writes to MAC block 4
on every iteration. It also lacks the reset controller, VLAN loop yield
and CPU halt changes. The platform module recipe only fixes its description.

The mac80211 recipe gains three mwifiex patches. The ath6kl and mwifiex
950 edits only adjust offsets. In Linux 7.4 the SDIO worker still reads
`card->adapter` repeatedly, interface cleanup precedes command timer
shutdown and AP group frames have no dedicated TID. Revisit these fixes
and VSC73xx before enabling the affected drivers. The amd64 defconfig,
fragments, local input and four native profiles do not select them.
The saved `7.4.0-7-amd64` config disables `NET_DSA` and
`WLAN_VENDOR_MARVELL`. Neither driver appears in its 616-module inventory.

The external gpio-button-hotplug source now clears the GPIO descriptor
when skipping an interrupt-only button. The current amd64 group contains
only the separate button-hotplug driver. No extra amd64 backport was
needed. After SHA-256 verification, `validate_patches()` applied the
overlays and 634 Linux 6.18.71 and 333 Linux 7.4 patches with zero fuzz.
All 462 mac80211 patches applied to backports 7.2 in recipe order with
zero fuzz. Static checks only. No kernel generation was allocated.

## OpenWrt upstream sync through `80e89d38d9`, 2027-01-02

The [OpenWrt range](https://github.com/openwrt/openwrt/compare/dc90bac4ce...80e89d38d9)
leaves x86, generic overlays and the generic backport, pending and hack
stacks unchanged. The updater reported `current` for 7.4.
[Kernel.org](https://www.kernel.org/releases.json) still lists 6.18.71,
so there is no new stable interval to compare. The IPQ9574 PCS change
applies only to qualcommbe.

OpenWrt moves `ETHTOOL_NETLINK` out of the generic 6.18 config into a
build option enabled by default outside small-flash targets. The full
ethtool and PSE-PD recipes select it. Linux 7.4 already requires it for
IGC and STMMAC and selects DIMLIB through it. The amd64 defconfig
selects both drivers as modules. The local input and four native profiles
request both drivers and enable mac80211 debugfs. The small-flash debugfs
default change does not affect these profiles.

The saved `7.4.0-7-amd64` config matches its manifest digest and has
`ETHTOOL_NETLINK=y` and `DIMLIB=y`. Its 616-module inventory includes
`igc.ko` and `stmmac.ko`. ICE, BNXT and MLX5_CORE are disabled, so the
conditional dimlib package dependency requires no extra amd64 module.
No backport was needed. After SHA-256 verification, `validate_patches()`
applied the generic and x86 overlays and all 333 Linux 7.4 patches with
zero fuzz. Static checks only. No kernel generation was allocated.
