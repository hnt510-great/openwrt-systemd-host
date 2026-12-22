# Desktop kernel support

The [amd64 kernel](native-kernel-m12.md) uses one configuration across
Router, Router Dev and Desktop. Check `CONFIG_NATIVE_AMD64_KERNEL=y` in
the input. The desktop profile and `configs/desktop-kernel.config` still
select firmware and helpers. Older `-openwrt` builds derive their module
selection from OpenWrt recipes. [Native build layout](local-build.md)

The additions cover vhost network and virtual-socket acceleration, VFIO PCI,
HDA analog/HDMI and USB audio, HID multitouch and userspace input, USB
Bluetooth, Intel Wi-Fi, UVC webcams, removable-media filesystems, SMB/NFS/9p
clients, USB serial/printers/Ethernet and temperature monitoring. On amd64, `linux-modules-<release>` supplies loadable drivers. Existing Intel graphics,
VirtIO, SATA/NVMe, networking, FUSE and XFS support remain available.

The Intel wireless firmware set covers 7265D, 8265, 9260, AX200/201/210/411
and BE200; Bluetooth firmware covers Intel and RTL8761BU. Other hardware may
need its matching firmware. Kernel drivers alone do not configure Wi-Fi,
Bluetooth pairing, desktop audio sessions or guest Windows VirtIO drivers.

The common kernel has `CONFIG_KVM_HYPERV=y`. This is
host-side Hyper-V emulation for Windows guests, separate from the existing
Hyper-V guest drivers. Without it, the Windows preset's `hv-time=on` causes
QEMU to abort while setting MSR `0x40000021`. See the
[QEMU Hyper-V documentation](https://www.qemu.org/docs/master/system/i386/hyperv.html).
KVM remains built into the kernel for both Intel and AMD processors.

The kernel also sets `CONFIG_IA32_EMULATION=y`, with
`CONFIG_IA32_EMULATION_DEFAULT_DISABLED` unset, so 32-bit x86 programs run
without an `ia32_emulation=` boot argument. Steam needs this because its client
and runtime include i386 binaries; the Flatpak Steam package supplies its own
32-bit libraries, so the host still has no i386 userspace. The legacy x32 ABI
and the iptables 32-bit compatibility layer stay disabled. Because enabling this
option changes the kernel ABI, it requires a new kernel generation and a reboot.

The image also enables performance counters, task/I/O accounting, pressure
stall information, process page monitoring, kprobes/BPF tracing and huge
pages. Transparent huge pages default to `madvise`, and no reserved huge-page
pool is configured. On amd64 read `/usr/lib/linux/$(uname -r)/config`.
Loading `configs` also exposes `/proc/config.gz` when IKCONFIG is modular. VFIO requires IOMMU protection; unsafe no-IOMMU support
remains disabled. No host PCI device is assigned automatically.

The common kernel includes input, virtualization, networking and audio
drivers. Load `vkms` or `snd-aloop` only when a virtual display or loopback
device is needed. For new hardware check `configs/kernel/amd64.config`,
the fragments, the generated kernel configuration and `modinfo MODULE`.
Check `modules.builtin` for built-in functionality. An old `kmod-*`
selection alone cannot establish that a driver was compiled.

The current x86/64 kernel configuration also includes these features.

- **Security and hardening**: `CONFIG_SECURITY=y`, `CONFIG_SECURITYFS=y`,
  `CONFIG_SECURITY_LANDLOCK=y`, `CONFIG_SECURITY_YAMA=y` (default
  `CONFIG_LSM="landlock,lockdown,yama,loadpin,safesetid,ipe,bpf"`),
  `CONFIG_RANDOMIZE_BASE=y` / `CONFIG_RANDOMIZE_MEMORY=y` (KASLR), and
  `CONFIG_STACKPROTECTOR_STRONG=y`.
- **Desktop/VM/container runtime & storage**: `CONFIG_BLK_WBT=y` /
  `CONFIG_BLK_WBT_MQ=y`, `CONFIG_BINFMT_MISC=y`, `CONFIG_USERFAULTFD=y` /
  `CONFIG_PTE_MARKER_UFFD_WP=y`, `CONFIG_NTSYNC=y`, `CONFIG_UDMABUF=y`,
  `CONFIG_FW_LOADER_COMPRESS=y` (`XZ` + `ZSTD`), `CONFIG_FUSE_PASSTHROUGH=y` /
  `CONFIG_FUSE_IO_URING=y`, `CONFIG_SQUASHFS_ZSTD=y` / `CONFIG_SQUASHFS_LZ4=y`,
  `CONFIG_NTFS3_LZX_XPRESS=y`, and `CONFIG_SND_HDA_RECONFIG=y` /
  `CONFIG_SND_HDA_PATCH_LOADER=y`.
- **Diagnostics & networking**: `CONFIG_UPROBES=y` / `CONFIG_UPROBE_EVENTS=y`,
  `CONFIG_SOFTLOCKUP_DETECTOR=y`, `CONFIG_CGROUP_PERF=y`, and
  `macvlan`, `macvtap`, `ipvlan`, `dummy`, `tls`,
  `unix_diag`, `af_packet_diag`.

Full kmod tools (`kmod` 34.3) use dependency/alias indexes. Native early init
generates them after mounting the overlay and before starting systemd. An APK
post-commit hook refreshes them after online package transactions, including
removal. Offline image assembly does not execute target binaries. `systemd-udevd`
owns raw device events, forwards compatibility events to procd and resolves
amd64 device aliases. [Boot policy and autoload audit](native-kernel-m12.md#auditing-legacy-module-loading)

Native images preserve kernel paths in `modules.builtin` so full kmod also
recognizes built-in modules whose names start with digits.

Build and inspect the selected kernel without publishing:

```sh
make defconfig
python3 scripts/build-and-publish.py build-only -j12 V=s
```

Native firmware and matching signed packages are under `bin/systemd`.
After booting a disposable VM from the rebuilt EFI image, run
`python3 /tmp/desktop-kernel-smoke.py` using the script from
`scripts/tests/desktop-kernel-smoke.py`. It queries the running KVM API,
loads representative modules and starts a diskless, networkless nested QEMU
with the same Hyper-V CPU flags as the failed Windows VM. A passing result
proves that startup path; it does not prove a complete Windows installation
or operation of unconnected physical peripherals.

See [desktop-kernel-validation.md](desktop-kernel-validation.md) for the
rebuilt image identity and validation results.
