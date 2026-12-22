# OpenWrt Systemd Host

This x86_64 OpenWrt system combines a router with a general-purpose Linux
host. Its userspace is built natively with glibc and delivered as signed
APKs. Systemd runs as PID 1. OpenWrt's UCI, ubus and netifd manage the
router stack, and procd provides the service API.

## Identity and discovery

- `/etc/os-release` (`/usr/lib/os-release`): `ID=openwrt-systemd`,
  `VARIANT_ID=native-systemd`, `OPENWRT_SYSTEM_DESCRIPTION_FILE` points here.
- `/etc/openwrt_release` and `/etc/openwrt_version`: OpenWrt compatibility
  identity and base-files build revision.
- Recorded image capabilities (`OPENWRT_FEATURES`): **@OPENWRT_FEATURES@**.

A `base-files` upgrade can change the revision and feature list independently
of the installed applications and kernel. Check the running system first.

```sh
cat /etc/os-release /etc/openwrt_release
uname -r
cat /proc/1/comm
ubus call system board
kernelctl list
cat /etc/apk/world
kernelctl check
systemctl --no-pager list-units 'openwrt-*@*.service'
findmnt --mountpoint /overlay
findmnt --mountpoint /boot
```

## Kernel and drivers

Use `uname -r` for the running kernel. Before upgrading packages, check
`kernelctl list` for every retained kernel, including fallback and rescue.
If any release lacks the `-amd64` suffix, keep `kmodloader-compat` installed
and listed in `/etc/apk/world` even when booted into amd64. When migrating
to the split loader packages, simulate and review the compatibility package
installation first, then complete it before the general upgrade. Verify with
`apk info -e kmodloader-compat` and check world again. New amd64-only images
omit this package.

- **Releases ending in `-amd64`** use `linux-image-amd64` to track a
  versioned `linux-image-<release>`. This metapackage selects matching
  `linux-base-<release>`, `linux-binary-<release>` and `linux-modules-<release>`.
  The kernel configuration is in `/usr/lib/linux/<release>/config`.
  All loadable drivers in the group share one module tree. Firmware has
  separate packages. The `kmod` utility supplies `modprobe` and `depmod`.
- **Releases ending in `-openwrt`** can still boot as fallback or rescue.
  Their versioned images bundle modules. Older `kmod-*` configuration
  packages or saved per-release rules provide autoload settings. Preserve
  the fallback rules when upgrading.

On amd64, early init builds module indexes before udev handles device
aliases. `systemd-modules-load` reads `/run/modules-load.d/10-native.conf`,
including `i2c_dev` for userspace I²C access. The IFB option `numifbs=0`
lets SQM create named interfaces on demand. The swap service loads `zram`
when needed. Generated files under `/run` are recreated at boot.

```sh
ls "/usr/lib/modules/$(uname -r)"
systemctl show systemd-modules-load.service -p Result
journalctl -b -u systemd-modules-load.service --no-pager
cat /proc/swaps
ip -brief link show type ifb
```

## Services and networking

- **PID 1 & logs**: systemd is the sole normal PID 1 (`systemctl`,
  `journalctl`). Service output goes to the journal; `logread` and LuCI System
  Log expose a compatibility view. systemd owns the hardware watchdog
  (`RuntimeWatchdogSec=30s`).
- **Router services**: `openwrt-procd.service` (`procd --systemd=units`) turns
  init-script instances into transient `openwrt-SERVICE@INSTANCE.service` units
  under `openwrt-SERVICE.slice` (falling back to `openwrt-*.scope` for vrf,
  trace, bundle or fd-passing). Control them via `/etc/init.d/NAME`,
  `systemctl <action> openwrt@NAME.service` (CLI bridge), LuCI or `ubus`. PID 1
  refuses direct start/stop/restart/reload on transient procd units.
- **Native units**: `sshd.service` and `dbus.service` run natively; NAS services
  (`samba4`, `wsdd2`, `avahi-daemon`) run in `nas.slice`; auxiliary services
  (`cron`, `nlbwmon`, `ddns-go`) run in `auxiliary.slice`.
- **Networking**: `netifd` owns interfaces (`ifstatus lan`,
  `ifstatus wan`); `systemd-networkd` and `systemd-resolved`
  are disabled. `openwrt-network-wait-online.service` holds
  `network-online.target` until autostart static local interfaces (e.g. `lan`)
  are up, timing out after 120s (WAN/PPPoE/VPN outages do not block it).

## Configuration history and audit

- **`uci-history`**: versions `/etc/config` and configured extra paths.
  Output masks secrets by default. History on disk contains real secrets,
  so protect backups and preserve root-only permissions. See LuCI
  *System → Configuration History* and
  `/usr/share/doc/uci-history/AGENT-GUIDE.md`. Wrap remote/UCI edits in a timed
  transaction (**begin → change → verify → confirm**): unconfirmed changes
  auto-revert on timer expiry or next boot. Use `sudo -n`, avoid LuCI apply
  while a CLI transaction is armed, and never log `--show-secrets`.

  ```sh
  sudo -n uci-history --json status
  sudo -n uci-history --json begin --timeout 300 --actor agent --note 'purpose'
  # apply, commit, reload and verify changes
  sudo -n uci-history --json diff
  sudo -n uci-history --json confirm   # or: abort
  ```

- **`router-audit`**: opt-in (`router-audit.main.enabled='0'` by default). When
  enabled, `router-audit-collect.service` writes read-only snapshots, minute
  samples, DNS query metadata and connection flows to root-only
  `/srv/router-audit` (≤ 256 MiB / 24h). Query with `router-audit-export
  capabilities|snapshot|incidents|dns`; off-router analysis scripts live in
  `/usr/share/router-audit/` (guide: `/usr/share/doc/router-audit/README.md`).
  Keep audit data inside the local environment.

## Router additions

Inspect UCI and the running kernel before assuming optional features are active:

- **Full cone NAT**: `firewall.@defaults[0].fullcone='2'` + `fw4 reload` enables
  IPv4 UDP full-cone masquerading (needs `CONFIG_NF_NAT_MASQUERADE_FULLCONE`;
  `srcnat_wan` shows `masquerade fullcone`).
- **dnsmasq nftset**: automatic netlink fast path for plain IP sets, falling
  back to libnftables.
- **daed**: eBPF transparent proxy, disabled by default and mutually exclusive
  with Passwall. Dashboard listens on port 2023 (LAN/WireGuard only; state in
  `/etc/daed/wing.db`); requires `/sys/kernel/btf/vmlinux`.
- **ttyd**: port 7681; reuses uhttpd's certificate/key when `ssl=1`.
- **PPP**: `pppd` and `/etc/ppp/ip-{up,down}.d` hooks run in ujail as user `ppp`
  (uid 454) with `CAP_NET_ADMIN`/`CAP_NET_RAW`.
- **LAN discovery notrack**: `notrack_lan` skips conntrack for SSDP (UDP 1900)
  and WS-Discovery (UDP 3702).
- **Wireless AP**. Check `iw list`, `iw reg get` and `/etc/config/wireless`.
  The tested Intel AX101 supported 2.4 GHz AP operation. Channels marked
  `no IR` cannot initiate an AP.
- **irqbalance**: optional `list netdev_cpus 'IFACE:CPULIST'` in
  `/etc/config/irqbalance` restricts matching PCI NIC IRQs to a CPU pool.

## Optional capabilities

`OPENWRT_FEATURES` includes `router` and can also list `desktop` (GNOME / KDE Plasma Wayland),
`virtualization` (libvirt/QEMU), `flatpak`, `containers` (Podman), `appimage`,
`distrobox`, `native-development` (GCC/headers).

### Desktop, audio and IME

- **Sessions & control (`openwrt-desktop-base`)**: runs an ordinary-user
  Wayland session on VT7 (`openwrt-desktop.service`, `/etc/config/desktop`) for
  GNOME (`gnome`) and/or KDE Plasma (`plasma`) via plugins in
  `/usr/libexec/openwrt-desktop/sessions.d/`. Provision with `desktop-setup
  USER`; inspect or switch via `desktop-ctl` (`--json status`, `switch
  --session gnome|plasma`) or LuCI *Services → Desktop*. Both share
  `gnome-keyring-daemon` (TPM2-sealed bootstrap creds in root-only
  `/etc/desktop/gnome/`, TLS identity in `/etc/desktop/tls/`—preserve across
  upgrades).
- **RDP**: `desktop-rdp-setup USER [--session gnome|plasma]` shares the active
  session over LAN IPv4 TCP 3389 (no VNC/xrdp): `gnome-remote-desktop` on
  GNOME, `krdp` (with PipeWire RDPSND audio) on Plasma.
- **Apps**: GNOME ships Nautilus (GVfs SMB/DNS-SD LAN discovery), Terminal,
  Settings, Tweaks and core utilities; Plasma ships Dolphin, Konsole and System
  Settings. Router networking remains in LuCI/UCI. Browsers: Firefox ESR and
  `google-chrome-bin` (Wayland, updated via APK).
- **Audio & streaming**: `desktop-audio-setup USER` enrolls PipeWire/WirePlumber
  (`wpctl status`, `pactl info`). The system path unit
  `openwrt-desktop-audio-acl.path` watches for sound device notifications.
  Its oneshot service normally returns to inactive after applying ACLs.
  Check `Result` and the path unit if access fails. `sunshine-setup USER
  --capture=portal|--enable-kms` configures Sunshine/Moonlight.
- **Scheduling**: RealtimeKit (`rtkit-daemon.service`) grants priority to Mutter
  (`kms_scheduling` in `/etc/config/desktop`, GNOME only) and PipeWire; kernel
  built with `PREEMPT_DYNAMIC`, `HZ=1000`, `RT_GROUP_SCHED_DEFAULT_DISABLED`.
- **IME (`openwrt-desktop-ime*`)**: Fcitx5 (GTK/Qt modules, Kimpanel on GNOME,
  `fcitx5-qt` on Plasma) with offline Chinese Pinyin; **Ctrl+Space** toggles on
  fresh profiles.
- Run `systemctl --user`, `wpctl`, `flatpak` and desktop commands in the
  ordinary user's session, not root's.

### Virtualization, containers and development

- **Libvirt/QEMU** (`qemu:///system`): KVM, OVMF/Secure Boot, emulated TPM 2.0
  (`swtpm`, state under `/srv/libvirt/state`), PCI/USB passthrough (check
  `virt-host-validate qemu`; never pass through a router NIC) and `virtio-fs`
  (`/srv/libvirt/shares`). Guests attach to OpenWrt bridges (`br-lan`; `virbr*`
  is not built). Restarting `virtqemud` does not stop guests.
- **Containers & apps**: Podman (rootful and rootless with systemd/Quadlets),
  Distrobox, Flatpak (per-user and `flatpak-system-helper.service` authorized by
  polkit/`sudo` group) and AppImage.
- **Native development**. GCC, pkg-config and library development APKs
  support local builds. For external modules use `linux-headers-amd64`
  on amd64 or `kernel-dev-headers` on older OpenWrt kernels. Verify that
  `/usr/lib/modules/$(uname -r)/build` matches the running kernel, especially
  after installing an upgrade before reboot. Qt development is optional.

## Packages, kernels and recovery

- **APK & LAN feed**: when configured with `repositories=native`,
  `lan-apk-feeds` generates `/etc/apk/repositories.d/lan-local.list` from
  `/etc/lan-apk-feeds.conf`. The LAN release at
  `http://apk.example.invalid:8088` serves the signed
  `/current/native/packages.adb` and `/kernel-upgrades/packages.adb` indexes.
  Use these matching native packages for upgrades. Run `apk update` and
  review `apk upgrade --simulate` first. Managed installations require an
  active APK cache, such as `/etc/apk/cache` pointing to `/var/cache/apk`.
- **Transaction recovery**: started APK commits defer Ctrl-C/SIGTERM/HUP;
  `apk-transaction-guard` isolates commits from caller restarts and shutdowns.
  Interrupted commits journal in `/lib/apk/db/transaction/` and resume on next
  boot via `apk-resume.service` (`apk-resume --status`; never delete the
  journal).
- **Parallel kernels (`openwrt-kernel-upgrade`)**. `apk upgrade` installs
  new kernels alongside the running one with a 3-attempt GRUB boot counter and
  automatic fallback. Manage with `kernelctl list|status|set-default|rollback|remove`
  (keeps default, fallback and rescue).
- **Restart advice**: `needrestart --cached --json` or LuCI *Restart Needed*
  (advisory only; does not restart workloads).
- **Firmware, failsafe & installer**: `sysupgrade` (`-b`, `-l`, `-r`) is for
  configuration backup/restore only; replace firmware via offline disk imaging
  or the hybrid BIOS/UEFI whole-disk installer ISO (GPT: ESP, base read-only
  rootfs, ext4/btrfs/xfs overlay, optional offline signed APK components;
  excludes untracked personal overlays). The GRUB failsafe entry boots native
  OpenWrt preinit (`mount_root`).
