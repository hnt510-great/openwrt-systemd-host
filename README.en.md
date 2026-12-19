# OpenWrt Systemd Host

[简体中文](README.md) | **English**

<img width="1931" height="1085" alt="Screenshot From 2026-11-05 22-06-51" src="https://github.com/user-attachments/assets/5694540a-657b-4a43-9fa8-368ae20a1a75" />

An x86_64 OpenWrt fork that runs either as a standalone **pure router** or as a
combined **router, GNOME 51 / KDE Plasma 6.8.4 desktop, container, VM, and native development host**.
It keeps UCI, LuCI, netifd, and the procd service API while building on
**self-hosted native glibc, GCC 15, signed APK packages, and native systemd**, tracking the
**Linux 7.3 mainline kernel**.

## Key features

- **Base system & supervision**: glibc, GCC 15.3.0, signed APK packages (ELF/ucode ABI enforcement and interrupted-commit recovery via `apk-resume`), merged `/usr`; **systemd as the sole normal PID 1** (`procd --systemd=units` transient units, `systemctl openwrt@NAME.service` CLI bridge, native `nas.slice` / `auxiliary.slice` supervision, and a native OpenWrt `failsafe=true` GRUB console)
- **Native userspace build & profiles**: built with the self-hosted x86_64 native userspace pipeline (M11 uses one workspace for the kernel and userspace), providing standalone pure-router (`configs/x86-64-native-router.config`), router + native dev toolchain (`configs/x86-64-native-router-dev.config`), and full dual-desktop + virtualization + offline installer ISO (`configs/x86-64-native-desktop.config`) profiles alongside stackable fragments
- All three native profiles enable the [common amd64 kernel](docs/native-kernel-m12.md) with `CONFIG_NATIVE_AMD64_KERNEL=y`. See [kernel migration and rollback](docs/kernel-upgrade.md) and [on-device checks](package/base-files/system-description.systemd.md).
- **Desktop & media**: switchable GNOME 51 and KDE Plasma 6.8.4 Wayland desktops on local VT7 with RDP (`gnome-remote-desktop` / `krdp`) and Sunshine/Moonlight sharing the same session; TPM2-sealed keyring credentials (`systemd-creds`, falling back to plaintext), RealtimeKit (`rtkit`) low-latency scheduling, Fcitx5 CJK input, PipeWire audio, Firefox ESR, Google Chrome, and KF6/Konsole terminal stack
- **Apps, containers & development**: Flatpak (both per-user and D-Bus/polkit-authorized system-wide installation, plus Xwayland cookie forwarding), AppImage, rootless Podman/Quadlet, Distrobox, and native development packages (`native-libs-dev`, `kernel-dev-headers`, Qt6 dev)
- **Virtualization**: QEMU/KVM, libvirt, virt-manager, SPICE/VirGL, OVMF (UEFI/Secure Boot), `swtpm` (TPM 2.0 for Windows 11), `virtiofsd`, PCI/USB passthrough, and per-guest nftables network filters
- **Routing & operations**: full cone NAT, dnsmasq nftset netlink fast path, LAN discovery `notrack`, unprivileged `pppd` (`ujail`), HTTPS `ttyd`, `irqbalance` per-netdev CPU pools; Passwall by default with optional daed (eBPF, disabled by default); built-in `uci-history` (Git-versioned config with timed auto-rollback), `needrestart`, and opt-in `router-audit` (disabled by default)
- The **hybrid BIOS/UEFI installer** offers signed offline components. LZ4 SquashFS speeds up image packaging. `kernelctl` manages numbered kernel packages and falls back after three failed GRUB trial boots. The build host checks signed APK dependencies and ELF compatibility locally. Run the [device upgrade preflight](docs/apk-upgrade-preflight.md) separately.

## Build

You need a Linux host with the
[OpenWrt build prerequisites](https://openwrt.org/docs/guide-developer/build-system/install-buildsystem);
building the installer ISO also requires `xorriso`. The main tree, feeds, and
Argon theme are public GitHub repositories and can be cloned over HTTPS without
signing in:

```sh
git clone https://github.com/hnt510-great/openwrt-systemd-host.git
cd openwrt-systemd-host
./scripts/feeds update -a     # also checks and bumps package/custom recipe versions
./scripts/feeds install -a
```

The GitHub feed mirrors may differ from the pinned revisions. To reproduce the feeds for this branch, follow the [snapshot instructions](docs/gitea-source-sync-20261219b-validation.md#matching-source-revisions).

On a fresh checkout, build directly from the top-level `Makefile` with `NATIVE_CONFIG` selecting one of the three native profiles (or copy a profile to `.config` and run `make defconfig && make -j16 V=s`):

```sh
# Full dual desktop (GNOME 51 + KDE Plasma 6.8.4) + virtualization + containers + dev tools + installer ISO
make -j16 V=s NATIVE_CONFIG=configs/x86-64-native-desktop.config
# Pure router + native development toolchain
# make -j16 V=s NATIVE_CONFIG=configs/x86-64-native-router-dev.config
# Standalone pure router
# make -j16 V=s NATIVE_CONFIG=configs/x86-64-native-router.config
```

To build a single recipe or rebuild producers by APK name:

```sh
make package/custom/openwrt-desktop/compile V=s
make rebuild-targets NATIVE_REBUILD_PACKAGES='openwrt-desktop'
```

### Build without publishing

With a configured checkout, run `python3 scripts/build-and-publish.py build-only -j16 V=s`.
To inspect existing signed outputs without publishing, run
`./scripts/publish-changed-feeds.sh --explain-publish`.
**Without a preview option, the publication wrappers can change the live feed.**
Review the [release criteria](docs/publication-readiness.md) first.
For installations using [Gitea source checks](scripts/tests/README.md#daily-pushes), [select VM cases](docs/vm-test-selection.md) for the frozen candidate before submitting it to [Jenkins](docs/lan-apk-feeds.md#jenkins).

For optional fragments such as `configs/daed.config` or `configs/desktop-setup.config`,
merge them into a writable copy of the profile with `scripts/kconfig.pl` as
shown in the [local build guide](docs/local-build.md#叠加功能片段).

Outputs go to `bin/systemd/`. See the [documentation index](docs/README.md), [local build guide](docs/local-build.md), and [router profile validation](docs/systemd-router-decoupling-validation.md).

## Install

### Installer ISO (recommended)

The hybrid installer supports both **UEFI and legacy BIOS** boot; a target disk
of 16 GB or more is recommended. The ISO ships a clean base system plus a
**signed offline APK repository verified against `/rom/etc/apk/keys`**, allowing
you to select optional components (desktop, RDP, audio/IME, Flatpak, containers,
virtualization, browsers) during installation.

Write the ISO raw to a dedicated USB stick using Etcher, Rufus in **DD mode**,
or `dd` (replace `/dev/REPLACE_USB` with the actual USB device; this erases the
USB drive):

```sh
sudo dd if=bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-installer.iso of=/dev/REPLACE_USB bs=4M conv=fsync status=progress
sync
```

1. Boot from USB and choose **Install OpenWrt** (or **Install OpenWrt (serial console)**).
2. Pick the target disk and partition layout in the whiptail TUI: FAT32 ESP,
   read-only LZ4 squashfs root, writable `rootfs_data` (`ext4` by default, or
   `btrfs`/`xfs`), and optional extra data partitions.
3. Assign WAN/LAN interfaces by MAC, driver, and link status; configure
   networking, firewall, and root password (default LAN is `192.168.1.1/24`;
   WAN supports DHCP, PPPoE, static IP, or none).
4. Select optional offline components (preflight checks exact APK installed
   sizes against the overlay), and optionally create a regular user and
   configure GNOME startup. Confirm the summary to install:
   **the selected target disk is repartitioned and all existing data is erased.**
5. Remove the USB drive and reboot into the target disk (UEFI install does not
   require NVRAM boot entry edits).

In VMs, attach the same ISO as a **SATA CD-ROM** ahead of a writable target disk
(validated with **Standard VGA** in virt-manager) and eject it after install.
Rufus ISO mode and Ventoy are not supported. See
[USB/optical installer](docs/installer-iso.md) for details and `--answers`
unattended installation.

### Direct disk image

Alternatively, write `combined-efi` directly to the target disk from another OS
or live environment and boot via **UEFI** (replace `/dev/REPLACE_DISK`; this
erases the entire disk):

```sh
gunzip -c bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-squashfs-combined-efi.img.gz | sudo dd of=/dev/REPLACE_DISK bs=4M conv=fsync status=progress
sync
```

> **Reinstallation & recovery**: systemd is the sole normal init and there is no `procd recovery` GRUB entry; `sysupgrade` is for configuration backup and restore (`-b`/`-l`/`-r`) only. Routine userspace and kernel updates are delivered through APK. To replace the whole firmware image, use the installer ISO or offline disk imaging and restore your configuration archive. GRUB provides a native OpenWrt `failsafe` preinit console for emergency recovery.

## First use

1. Boot the default GRUB entry and confirm `cat /proc/1/comm` prints `systemd`.
   Use the root password set in the installer, or set one on the console after
   direct disk imaging.
2. Open `https://LAN-IP/` (or `http://LAN-IP/`) in a browser, log in to LuCI,
   and adjust WAN/LAN, DNS, and time zone as needed.
3. Open **System → Desktop Setup Wizard** (optional `luci-app-desktop-setup`) in
   LuCI to create or select a regular user and enable desktop/RDP, Moonlight,
   containers, Flatpak, and VMs (or reuse the user created by the installer).
   When both desktops are installed, switch between GNOME and KDE Plasma via
   **Services → Desktop** or `desktop-ctl`. See [desktop setup](docs/desktop-setup.md)
   and [session switcher](docs/desktop-session-switcher.md).

Or provision manually in a root shell (replace `alice` with your username):

```sh
useradd -m -U alice && passwd alice && usermod -aG sudo alice
desktop-setup alice                            # enable VT7 desktop (add --no-autostart to disable autostart)
desktop-ctl switch --session plasma            # optional: switch to KDE Plasma 6.8.4 (default: gnome)
desktop-rdp-setup alice --session gnome        # set the RDP password (or --session plasma) and print fingerprint
desktop-audio-setup alice                      # optional: PipeWire audio
sunshine-setup alice --capture=portal          # optional: Moonlight streaming
podman-rootless-setup alice                    # optional: rootless containers
flatpak-user-setup alice                       # optional: per-user Flatpak
virt-manager-setup alice                       # optional: local VM management
/etc/init.d/desktop restart
```

Quick reference:

| Feature | Use |
| --- | --- |
| Local desktop | Attach a monitor, keyboard, and mouse; **Ctrl+Alt+F7** (`desktop-ctl` or LuCI **Services → Desktop** to switch GNOME / Plasma) |
| RDP | `LAN-IP:3389`, user `alice`, RDP password |
| Moonlight | Create the Sunshine account at `https://LAN-IP:47990`, then pair with a PIN in Moonlight |
| Containers / VMs | `podman`, LuCI **Services → Rootless Podman**; virt-manager on `qemu:///system` |
| Proxy | Add nodes in LuCI **Services → Passwall**; to switch to daed see [daed](docs/daed.md) |
| Full cone NAT | Enable in LuCI **Network → Firewall → General Settings** |
| Config history / rollback | LuCI **System → Configuration History** or `uci-history` (timed auto-rollback transactions) |
| Restart advice | LuCI **System → Restart Needed** or `needrestart` |

## Upgrade

If any installed kernel uses the earlier OpenWrt layout, including a rescue
kernel, complete the [one-time module loader migration](docs/native-kernel-m12.md#legacy-module-loader)
before upgrading `ubox`. Keep `kmodloader-compat` installed while those kernels remain.

Devices receive rolling userspace and kernel updates from a unified signed LAN
APK feed (`/current/native/packages.adb` and `/kernel-upgrades/packages.adb`)
published by the build host. After publishing per
[LAN APK feeds](docs/lan-apk-feeds.md), set the real `base_url` and
`repositories=native` in `/etc/lan-apk-feeds.conf` on the device, then run:

```sh
lan-apk-feeds-sync
apk update
apk upgrade --simulate   # review the plan first (or --userspace-only to keep the current kernel)
apk upgrade
```

New kernels install alongside the running kernel as numbered
`linux-image-<release>` APKs and receive a 3-attempt GRUB trial boot on the next
reboot, automatically falling back to the previous kernel on failure; check
status with `kernelctl list` / `kernelctl check`. Live APK commits are protected
by `apk-transaction-guard` and resumed offline on next boot by
`apk-resume.service` if interrupted by power loss. Do not mix official musl or
Alpine repositories, and back up home directories, container volumes, and VM
disks before upgrading. See [kernel upgrade](docs/kernel-upgrade.md),
[APK upgrade preflight](docs/apk-upgrade-preflight.md), and
[APK transaction recovery](docs/apk-transaction-recovery.md).

## Documentation

- For **builds and bootstrapping**, see the [local native build guide](docs/local-build.md), [M1–M10 archive](docs/archive/native/native-userspace-build-redo-plan.md), [building OpenWrt on OpenWrt](docs/openwrt-self-host.md), [reusable device settings](docs/openwrt-runtime-settings.md)
- **System & init**: [native systemd](docs/systemd.md), [systemd-only plan](docs/systemd-only-plan.md), [router decoupling](docs/systemd-router-decoupling-validation.md), [service bridge](docs/systemd-service-bridge.md), [NAS & auxiliary supervision](docs/nas-systemd.md), [udev boundary](docs/systemd-udev-boundary.md), [multi-user](docs/multiuser.md)
- **Install & upgrades**: [USB/optical installer](docs/installer-iso.md), [offline components](docs/installer-components-implementation-validation.md), [kernel upgrade](docs/kernel-upgrade.md), [LAN APK feeds](docs/lan-apk-feeds.md), [APK rebuild diagnosis](docs/apk-rebuild-release.md), [LZ4 squashfs](docs/squashfs-lz4.md)
- **Desktop & media**: [GNOME](docs/gnome-desktop.md), [KDE Plasma 6.8.4](docs/kde-plasma.md), [session switcher](docs/desktop-session-switcher.md), [desktop setup](docs/desktop-setup.md), [input methods](docs/desktop-ime.md), [audio](docs/desktop-audio.md), [Firefox ESR](docs/firefox.md), [Google Chrome](docs/google-chrome.md), [Konsole](docs/konsole.md), [hardware & kernel](docs/desktop-kernel.md)
- **Apps, containers & dev**: [Flatpak](docs/flatpak.md), [AppImage](docs/appimage.md), [Podman](docs/podman-rootless.md), [Distrobox](docs/distrobox.md), [libvirt](docs/libvirt.md), [virt-manager](docs/virt-manager.md), [native development](docs/native-development.md), [Qt6 development](docs/qt6-development.md)
- **Routing & ops**: [full cone NAT](docs/fullcone-nat.md), [DNS fast path](docs/dnsmasq-nftset.md), [daed](docs/daed.md), [irqbalance netdev pools](docs/irqbalance-netdev-cpus.md), [uci-history](docs/uci-history.md), [router-audit](docs/router-audit.md), [needrestart](docs/needrestart.md)
- **Sources & release**: [feed repository list](configs/github-source-repositories.json), [GitHub source hosting](docs/github-source-hosting.md), [publication readiness](docs/publication-readiness.md)

Each feature has a matching `docs/*-validation.md` validation record.

## License

Based on [OpenWrt](https://github.com/openwrt/openwrt) and licensed under
GPL-2.0; see [COPYING](COPYING). Each package is distributed under its own
license.
