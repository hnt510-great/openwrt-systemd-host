# GEMINI.md

For an installed system start with `/usr/share/doc/openwrt/system-description.md`,
`uname -r` and `kernelctl list`. [Image assembly](docs/base-files-upgrade.md)
selects exact base packages from a signed index. Check the device's actual
`/etc/apk/world` before predicting a rolling upgrade.

This file provides project memory, architectural context, and operational rules for Gemini / Antigravity when working in this repository.

---

## Native userspace development

Use the [documentation index](docs/README.md), [local build guide](docs/local-build.md) and the [LAN APK guide](docs/lan-apk-feeds.md)
for releases. Use `python3 scripts/build-and-publish.py build-only -j16 V=s`
for routine builds. Both publishing wrappers can change the active feed.
Start with `./scripts/publish-changed-feeds.sh --explain-publish` for existing outputs.
Archived procedures and dated validation results describe earlier environments.

For `build-and-publish`, [reuse the same workspace](docs/local-build.md#复用同一套构建目录)
on every run and retry. Serialize builds, overwrite logs in `logs/ai-native-current/`
and leave output paths unchanged unless the user requests isolation.

[M11](docs/native-build-m11-validation.md) unified the build;
[M12](docs/native-kernel-m12.md) covers the common amd64 kernel. Reproduce M4 only
with the [historical checkout and configuration](docs/archive/native/native-userspace-m4-plan.md).

For build changes, start with the [M13 module map](docs/native-build-m13.md) and
[reuse rules](docs/kernel-generation-reuse-plan.md). Before clearing caches, run
`python3 scripts/native-release.py build-only --explain-m2` for [M14 toolchain inputs](docs/native-build-m14-plan.md)
and `./scripts/build-and-publish.sh --explain-kernel` for [M15 kernel inputs](docs/native-build-m15-plan.md).
Compare with the [M14/M15 release acceptance](docs/native-build-m14-m15-release.md).

## 1. Project Overview & Core Divergences

This repository is a customized OpenWrt fork tracking `openwrt/openwrt` `main`. It targets `x86/64` as a router and a general-purpose Linux desktop, virtualization, and container host.

- **C Library (`glibc`)**: Uses `glibc` instead of `musl` (`CONFIG_LIBC_USE_GLIBC=y`, `CONFIG_USE_GLIBC=y`), with Debian multiarch compatibility (`/lib/x86_64-linux-gnu`, `/usr/lib/x86_64-linux-gnu`) via `glibc-distro-compat`.
- **Package Manager (`APK`)**: Uses signed APK packages (`CONFIG_USE_APK=y`, `CONFIG_SIGNED_PACKAGES=y`) with explicit ELF SONAME (`so:<SONAME>=0`) and ucode ABI contracts instead of `opkg`.
- **Init & Supervision (`native systemd` + `procd`)**. Runs native `systemd` as the sole x86/64 PID 1 (`CONFIG_OPENWRT_SYSTEMD=y`) with a merged `/usr` filesystem (`scripts/merge-usr.py`) and reviewed `99-systemd.rules` device boundaries (`docs/systemd-udev-boundary.md`), while retaining `procd` as the OpenWrt ubus, hotplug, and rc service API. `samba4`, `wsdd2`, and `avahi-daemon` run natively in `nas.slice`. `cron`, `nlbwmon`, and `ddns-go` run natively in `auxiliary.slice`.
- **Kernel (`Mainline Linux 7.4`)**. Target `x86/64` runs mainline Linux 7.4 (`CONFIG_LINUX_7_4=y`, point release in `target/linux/generic/kernel-7.4`, toolchain `GCC 15.3.0`, with `CONFIG_GRUB_BOOTOPTS="split_lock_detect=off"`). The 6.18 configuration and patch directories remain available. The common amd64 group and earlier OpenWrt kernels can coexist under `kernelctl`.
- **Desktop Stack (`GNOME 51` & `KDE Plasma 6`)**: Decoupled shared-user Wayland desktop on VT7 (`openwrt-desktop-base`, `desktop-ctl`, `luci-app-desktop`, TPM2-sealed keyring credentials) supporting both GNOME 51 (`openwrt-desktop`) and KDE Plasma 6 (`openwrt-desktop-plasma`, Qt 6, KF6, Konsole), started via PAM/logind without a display manager, shared over LAN IPv4 RDP (`gnome-remote-desktop` / `krdp`) and Sunshine/Moonlight, with Fcitx5 (`openwrt-desktop-ime` / `-plasma`), PipeWire (`openwrt-desktop-audio`), `firefox-esr-bin`, and `google-chrome-bin`.
- **Core Build-System Surgery**: Directly modifies upstream build and core files (`include/kernel.mk`, `include/package-pack.mk`, `include/package.mk`, `include/rootfs.mk`, `package/base-files`, `package/system/{apk,procd,systemd}`, `package/network/{services/dnsmasq,utils/nftables,config/firewall4}`, `package/libs/libnftnl`, `target/linux/x86/image`).

Check `package/custom/` recipes for exact desktop versions and per-package overrides.
Check `configs/native-apk-releases.mk` and the signed index for effective APK releases.

Build outputs:
- **Native systemd firmware & APK feeds**: `bin/systemd/` (e.g., `bin/systemd/targets/x86/64-glibc/`).

---

## 2. Essential Commands

- `./scripts/feeds update -i -a` regenerates indexes for the pinned feed checkouts.
- `./scripts/feeds install -a` populates package links.
- Use the top-level `Makefile` for `make defconfig`, `make menuconfig`, `make -j16 V=s`,
  and `make package/<source-path>/compile V=s`. Select the native router, router-dev, or desktop
  profile with `NATIVE_CONFIG`. Use `make rebuild-targets NATIVE_REBUILD_PACKAGES='PACKAGE …'`
  to build by APK name.
- Use `make native-kernel` for the kernel and bare-metal GRUB assets.
  Verify existing assets with `python3 scripts/native-kernel-track.py --verify-only`.
  Use `make native-host` for dedicated host packaging tools.

Preserve the root configuration and verified seed and kernel artifacts. Register new custom
packages in `configs/custom-package-updates.json`.

## 3. Architecture & Subsystems

### 3.1 Systemd-Only Init & Native Supervision
- **Boot path**: On x86/64, systemd is the sole normal init (`docs/systemd-only-plan.md`). OpenWrt preinit mounts the overlay and hands PID 1 to systemd. The native failsafe console uses `failsafe=true`.
- **Integration (`package/system/systemd-openwrt/`)**:
  - `openwrt-ubusd.service`: Runs `ubusd`.
  - `openwrt-procd.service` runs `procd --systemd=units`. `procd` provides the ubus service, system, and hotplug API and runs handlers in `/etc/hotplug.d` and `/etc/rc.button` for events forwarded by `openwrt-udev-forward` through `procd.udev event`. Each normal service instance registered via `procd.sh` becomes a transient `openwrt-SERVICE@INSTANCE.service` under `openwrt-SERVICE.slice` (procd patch `130-systemd-transient-units.patch`). Instances requiring `vrf`, `trace`, `bundle`, or descriptor passing run as procd children in `openwrt-*.scope`.
  - `openwrt-services.service`: Runs enabled `/etc/init.d/*` rc scripts in sequence.
  - `openwrt-network-wait-online.service`: Holds `network-online.target` until `netifd` brings up autostart static local interfaces (e.g., `lan`), up to 120s.
- **CLI Service Bridge (`package/system/systemd-openwrt-services/`)**:
  - Maps `systemctl start|stop|restart|reload|enable|status openwrt@NAME.service` onto `/etc/init.d/NAME`. Excludes `dbus`, `sshd`, `samba4`, `wsdd2`, `avahi-daemon`, `cron`, `nlbwmon`, `ddns-go`, `podman`, `apk-resume` (which use native units), and the old `umount` script, while classifying `wifi_schedule` and other one-shot setup scripts in `files/service-kinds`. PID 1 refuses direct start/stop/restart/reload jobs on transient `openwrt-SERVICE@INSTANCE.service` units from non-procd clients so init script hooks are not bypassed.
- **Device, NAS & Auxiliary Supervision Boundaries**:
  - `systemd-udev` installs a reviewed subset (`package/system/systemd/files/99-systemd.rules`) enabling `.device` units, including `dev-tpmrm0.device`. `netifd` manages networking, `fstools` and `blockd` manage mounts, and udev resolves amd64 device aliases (`docs/systemd-udev-boundary.md`). Single-writer device rules live in `libvirt-daemon` (`65-libvirt-devices.rules` for `0660` KVM and render nodes) and `openwrt-desktop-base`, `openwrt-desktop-audio`, and `sunshine` (`80-openwrt-*.rules` and `.path`/oneshot units). `scripts/audit-hotplug-merge.py` checks upstream and feed hotplug merges (`docs/systemd-udev-hotplug-migration-validation.md`).
  - `samba4`, `wsdd2`, and `avahi-daemon` run as native static systemd units under `nas.slice` (`CPUWeight=100`, sibling of `openwrt.slice`), and `cron`, `nlbwmon`, and `ddns-go` run natively under `auxiliary.slice` (`docs/samba4.md`, `docs/nas-systemd.md`, `docs/auxiliary-systemd.md`).
- **Merged `/usr` (`scripts/merge-usr.py`)**:
  - Invoked from `include/package-pack.mk` and `include/rootfs.mk` to rewrite `/bin`, `/sbin`, `/lib` into `/usr/...`. `ALTERNATIVE_COMMANDS` handles BusyBox applet collisions (`dmesg`, `mount`, `passwd`, `ping`, `reboot`, etc.).

### 3.2 Whole-Disk USB & Optical Installer ISO
- Enabled via `configs/installer-iso.config` (`CONFIG_INSTALLER_ISO_IMAGES`), producing `bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-installer.iso`.
- Built with a clean base router/ops squashfs using Git-tracked `files/` defaults and an embedded same-build signed offline APK repository. `configs/x86-64-native-desktop.config` enables the ISO and selects the ten optional components in `configs/installer-components.json`. The installer can also offer `full-profile` for the remaining combined-image packages.
- Boots via hybrid BIOS/UEFI from raw USB (partition 3) or optical/virtual SATA CD-ROM (external initramfs loop-mounts the appended plain-LZ4 squashfs read-only) with `fstools_overlay=tmpfs` into an English whiptail TUI (`package/custom/openwrt-installer`, supports `openwrt-installer --answers FILE [--dry-run]`).
- Creates a fresh GPT (p128 BIOS gap, p1 FAT32 ESP `/boot`, p2 read-only `rootfs` squashfs, p3 `rootfs_data` overlay with `ext4`/`btrfs`/`xfs`, optional p4+ data partitions), installs selected components offline, configures LAN/WAN/firewall/accounts, and schedules a firstboot unit for optional regular user + `desktop-setup` (supporting `desktop_session` and `desktop_autostart`). See `docs/installer-iso.md`.

### 3.3 Shared Desktop Stack (GNOME 51 & KDE Plasma 6), Audio, IME & Remote Access
- **Decoupled packages** include `openwrt-desktop-base`, `openwrt-desktop-keyring`, `openwrt-desktop-rdp-base`, `openwrt-desktop-core` / `openwrt-desktop-rdp` / `openwrt-desktop` (GNOME 51), `openwrt-desktop-plasma-core` / `openwrt-desktop-plasma-rdp` / `openwrt-desktop-plasma` (KDE Plasma 6, Qt 6, KF6, KRdp), `luci-app-desktop`, `luci-app-desktop-setup`, `openwrt-desktop-ime-base` / `-ime` / `-ime-plasma` (Fcitx5), `openwrt-desktop-audio` (PipeWire, WirePlumber, and PulseAudio compatibility), `openwrt-flatpak-base` / `openwrt-flatpak`, `openwrt-appimage`, `sunshine`, `firefox-esr-bin`, and `google-chrome-bin`.
- **Session model**: Runs as an ordinary user on VT7 via PAM/logind (`openwrt-desktop.service`), with pluggable session plugins under `/usr/libexec/openwrt-desktop/sessions.d/` (`gnome`, `plasma`) managed via `desktop-ctl` and LuCI `Services -> Desktop`. Shares the local Wayland display over LAN IPv4 RDP (`gnome-remote-desktop` / `krdp`) and Sunshine/Moonlight. Keyring bootstrap secrets live under root-only `/etc/desktop/gnome/` (shared by GNOME and Plasma); when TPM2 is available, `desktop-setup` seals `UID.keyring-passphrase.cred` to the TPM2 SRK via `LoadCredentialEncrypted` (falling back to plaintext `LoadCredential` otherwise), and `desktop-gpu-coldplug` waits briefly for `/dev/tpmrm0`.
- **On-device provisioning commands (run as root)**:
  ```sh
  desktop-setup USER [--no-autostart]
  desktop-rdp-setup USER [--session gnome|plasma] [--password-stdin]
  sunshine-setup USER --capture=portal|--enable-kms
  desktop-audio-setup USER
  desktop-ctl status|switch|action ...
  ```
- See `docs/gnome-desktop.md`, `docs/kde-plasma.md`, `docs/desktop-session-switcher.md`, `docs/desktop-ime.md`, `docs/desktop-audio.md`, and `docs/google-chrome.md`.

### 3.4 Mainline Kernel & Parallel Generations
- **Series updates** use `scripts/update-mainline-kernel.py --check|--update` to check kernel.org, verify the source SHA-256, and test the generic and x86 patch stacks with zero fuzz before updating version metadata. See [the kernel patch review](docs/mainline-kernel-patch-review.md) and the patch directories' Git history.
- **Distribution-style kernel packaging**:
  - `CONFIG_NATIVE_AMD64_KERNEL=y` explicitly selects schema 3. `linux-image-amd64` tracks a versioned image depending on matching base, binary and modules APKs. Use `linux-headers-amd64` for external modules. The [userspace UAPI recipe](package/devel/linux-uapi-headers/Makefile) pins its version and hash independently of the boot kernel. The manifest lives under `build_dir/native/kernel-amd64/`.
  - `kmod` provides userspace tools. The effective configuration removes separate `kmod-*` APKs while retaining selected firmware and helpers. For a new driver check `configs/kernel/amd64.config` and the signed modules. Older `-openwrt` kernels use schema 2 bundled images and autoload packages under the original policy.
  - New amd64 images, live installers and offline repositories exclude `kmodloader-compat` (feed-only `m` from `ubox`). Early storage and EFI drivers are built in; after overlay mount, use `depmod`, `systemd-modules-load` and udev. Schema 2 defaults to installing the compatibility package. If any retained kernel is non-amd64, including rescue, follow the [M12 migration](docs/native-kernel-m12.md) before upgrading that device and keep `kmodloader-compat` installed and in APK world even on amd64 boots. See [validation](docs/native-kmodloader-validation.md).
  - Each amd64 Linux major.minor series starts its own sequence. Compare the series before the sequence when reviewing [kernel upgrades](docs/kernel-upgrade.md).
  - For schema 3, changes to Linux compilation or packaging require a new generation. Firmware/GRUB-only changes can refresh support in the same generation. Image settings affect image assembly only. Native userspace recipes embedding `CONFIG_OPENWRT_KERNEL_SEQUENCE` must declare it in `PKG_CONFIG_DEPENDS`; including `kernel.mk` alone is insufficient.
  - On the router, `/usr/sbin/kernelctl` (`package/custom/openwrt-kernel-upgrade`, state schema 2 in `/etc/openwrt-kernel/`) installs new kernels alongside the running kernel, updates GRUB with a 3-attempt boot counter, blesses healthy boots via `openwrt-kernel-boot.service`, and prunes kernels other than default, fallback, and rescue.
  - Use installation media or offline disk imaging to replace firmware. `sysupgrade` is for configuration archives.

### 3.5 ELF ABI, Signed APKs & Native Publication
- **ABI scanning**: `scripts/elf-abi.py` generates `/usr/lib/apk/packages/<name>.elf.json` (`so:<SONAME>=0` providers/requires; private loader paths in `configs/elf-abi-policy.json`). `scripts/ucode-abi.py` locks ucode interpreter/module ABI.
- **Native release ledger**. `configs/native-apk-releases.mk` maps exact package versions to new effective releases.
- **Production APK immutability and rebuild evidence**: Published APK identities are immutable. Ship changed bytes under a new effective release. `scripts/diagnose-apk-rebuild.py` reports actions such as `reuse_published`, `allocate_release`, and `review_before_allocate`. Both wrappers support `--allocate-rebuilds`. For a digest-bound approval, use `publish-changed-feeds.sh --allocate-rebuilds --approval FILE`. See `docs/apk-rebuild-release.md` for the evidence and preview workflow.
- **Native publication**. [M16](docs/native-build-m16-plan.md) requires local verification of signed userspace and kernel views, dependencies, ABI, release history and rollback receipts. Keep the single `public/active` switch. Never probe a router during publication, dry runs, retries or rollback. Use `--explain-publish` for read-only selection and `--dry-run` for full local checks on a separate writable destination. See [M16 validation](docs/native-build-m16-validation.md). Device checks and deployment require separate authorization. See the [LAN feed guide](docs/lan-apk-feeds.md).

- **VM scope** — Before [Jenkins submission](docs/lan-apk-feeds.md#jenkins), follow the [local AI selection procedure](docs/vm-test-selection.md). Assess cumulative changes against the active release and frozen artifacts, explain the case selection and preview the plan. Request `--all` when uncertain. Jenkins validates and executes the plan, always including `network-smoke`. Keep all feature-specific and coordinated repository checks. See [publication readiness](docs/publication-readiness.md).
- **Interrupted APK recovery**. APK journals live commits under `/lib/apk/db/transaction/`. `apk-transaction-guard` isolates commits and resumes them at boot with `apk-resume.service`. A pending journal blocks other commits on that device. See `docs/apk-transaction-recovery.md` for recovery.

### 3.6 Router Configuration History (`uci-history`) & Observability (`router-audit`)
- **`uci-history` (`package/custom/uci-history`, `luci-app-uci-history`, `docs/uci-history.md`)**:
  - Versions `/etc/config` and configured `extra_path`s (`/etc/sysupgrade.conf`, `/etc/nftables.d`, `/etc/crontabs`) in a bare Git repo (`/etc/uci-history/repo`, mode 0700) with automatic secret masking and timed rollback transactions (`uci-history-revert-ID.timer` + boot recovery `uci-history-boot.service`).
- **`router-audit` (`package/custom/router-audit`, `docs/router-audit.md`)**:
  - Read-only collector (`router-audit-collect.service`, spool `/srv/router-audit` ≤ 256 MiB / 24h, schema 1.1) and exporter (`/usr/sbin/router-audit-export`). Background collection is opt-in (`router-audit.main.enabled='0'`). Manual exports and historical samples remain available.
  - When enabled, receives nonblocking DNS query metadata (`dns_queries`, `dns_minute`) from `dnsmasq` and `daed` (`ROUTER_AUDIT_DNS=1`), per-flow proxy dial metadata (`conn_flows`) from `daed` (`ROUTER_AUDIT_CONN=1`), and minute conntrack snapshots (`connections`).
  - Companion off-router Debian scripts in `/usr/share/router-audit/`: `pull.py` (SQLite ingestion via restricted `router-audit` SSH account), `analyze.py` (deterministic rates, 7-day baselines, findings, LLM text formatting), `explain.py` (local OpenAI-compatible LLM runner, defaulting to Qwen3.5-4B Q6_K with thinking off), and `mcp_server.py` (read-only stdio MCP server).

### 3.7 Router Datapath & Service Additions
- **Full Cone NAT** (`docs/fullcone-nat.md`) uses kernel `CONFIG_NF_NAT_MASQUERADE_FULLCONE`, `libnftnl`/`nftables`/`firewall4` patches, and a LuCI checkbox. Enable it with `firewall.@defaults[0].fullcone='2'`.
- **dnsmasq `nftset` Netlink Fast Path** (`docs/dnsmasq-nftset.md`): Direct netlink insertion for plain IP address sets, falling back to `libnftables`.
- **`daed` eBPF Transparent Proxy** (`package/custom/daed`, `luci-app-daed`, `configs/daed.config`, `docs/daed.md`): Shipped disabled beside default Passwall (init script prevents running both simultaneously); requires kernel BTF (`/sys/kernel/btf/vmlinux`). The [recipe](package/custom/daed/Makefile) downloads the upstream dae core separately from the dae-wing and dashboard submodule. Keep core and outbound changes in `patches/`.
- **`ttyd` over HTTPS** (`docs/ttyd-https.md`): Reuses `uhttpd` cert/key when `ssl=1` so LuCI's terminal iframe avoids mixed-content blocking.
- **LAN Discovery `notrack`** (`docs/lan-discovery-notrack.md`): `firewall4` adds `upnp_ssdp_notrack` (UDP 1900) and `wsd_ipv4_notrack`/`wsd_ipv6_notrack` (UDP 3702) in `notrack_lan`.
- **`irqbalance` Netdev CPU Pools** (`docs/irqbalance-netdev-cpus.md`) adds repeatable `--netdev-cpus` and UCI `netdev_cpus` rules to pin specified PCI NIC IRQs within a CPU pool.
- **x86 Boot Option (`split_lock_detect=off`)** is set in the three `configs/x86-64-native-*.config` profiles via `CONFIG_GRUB_BOOTOPTS`.
- **Unimplemented Design Studies/Plans**: `docs/resource-governor-plan.md` (approved 2026-11-07 cgroup v2 resource governor design) and `docs/dae-kernel-proxy-study.md` (kernel proxy plane design study) are design records only, not yet built.

---

## 4. Feed & Submodule Structure

- **Independent Feed Repos**: `feeds/packages`, `feeds/luci`, `feeds/video`, `feeds/routing`, `feeds/telephony`, `feeds/taskplan`, `feeds/passwall_packages`, and `feeds/passwall_luci` are independent Git repositories ignored by the root `.gitignore` but containing live local commits.
  - Follow the public GitHub branches in `feeds.conf.default` and `configs/github-source-repositories.json`, tracking the matching `origin/<branch>` and recording recoverable commits at milestones. Compare the code with `configs/feed-mirrors-snapshot.json` before using `patches/feeds/` for recovery on matching clean baselines.
  - Never `git reset --hard` or wipe `feeds/` repositories. Do not re-apply `patches/feeds/*` if the feed repo already contains those commits.
- **Submodules**: `package/custom/luci-theme-argon` (branch `master`) and `package/custom/daed/src` (branch `main`) are tracked Git submodules (`.gitmodules`, relative sibling URLs). Commit submodule changes in their own repositories and record only the gitlink in the parent.
- **Custom Packages (`package/custom/`)**: Linked as the `custom` feed (`src-link custom ../package/custom`). Includes prebuilt binary repacks (`cmake-bin`, `node-bin`, `firefox-esr-bin`, `google-chrome-bin`), glibc compatibility packages, on-device development headers (`native-libs-dev`, `kernel-dev-headers`, `native-build-deps`), X11/Wayland/GNOME/virtualization recipes (`xorg-client.mk`, `xorg-meson.mk`), Rust helpers (`include/rust-*.mk`), and system tools (`openwrt-installer`, `openwrt-kernel-upgrade`, `openwrt-needrestart`, `uci-history`, `router-audit`).

---

## 5. Testing & Validation Conventions

Run the narrowest applicable test suite from the repository root.
Check [legacy test prerequisites](scripts/tests/README.md#legacy-build-fixtures)
and report skipped cases. Use the [native build root](docs/local-build.md#构建组件与产物)
to inspect signed development and tool dependencies.

```bash
# Host Python unit tests
python3 scripts/tests/test-custom-package-updates.py
python3 scripts/tests/test-native-m2.py
python3 scripts/tests/test-native-release.py
python3 scripts/tests/test-native-publish-plan.py
python3 scripts/tests/test-native-amd64.py
python3 scripts/tests/test-native-autoload.py
python3 scripts/tests/test-elf-abi.py
python3 scripts/tests/test-apk-upgrade-preflight.py
python3 scripts/tests/test-kernel-upgrade.py
python3 scripts/tests/test-mainline-kernel-updates.py
python3 scripts/tests/test-merge-usr.py
python3 scripts/tests/test-systemd-udev-boundary.py
python3 scripts/tests/test-udev-hotplug-migration.py
python3 scripts/audit-hotplug-merge.py
python3 scripts/tests/test-nas-systemd.py
python3 scripts/tests/test-samba4-systemd.py
python3 scripts/tests/test-uci-history.py
python3 scripts/tests/test-router-audit.py
python3 scripts/tests/test-router-audit-config.py
python3 scripts/tests/test-router-audit-connections.py
python3 scripts/tests/test-openwrt-installer.py

# Host Node.js LuCI view assertions
node scripts/tests/test-luci-needrestart.js
node scripts/tests/test-luci-daed-view.js
node scripts/tests/test-luci-firewall-fullcone.js
node scripts/tests/test-luci-uci-history-view.js

# Shell & patch checks
sh scripts/tests/test-alternatives.sh
scripts/checkpatch.pl <patch>
git diff --check
```

- **VM / Target-only checks**: `scripts/tests/*-guest*.sh|py` (including `nas-systemd-guest.py`, `samba4-systemd-guest.py`, `systemd-service-bridge-guest.py`), `scripts/test-image-network.py`, `scripts/tests/test-daed-vm.py`, `scripts/tests/test-libvirt-secondary-drivers.py` (target-only with `sudo`), and hardware/display probes (`firefox-smoke.sh`, `desktop-kernel-smoke.py`, `sunshine-stream-*`). Always report source checks, disposable VM results, and physical router validation separately.
- **Documentation pairs** record the image path, SHA-256, results table, scope and a pointer to retained evidence in `docs/<topic>-validation.md` alongside `docs/<topic>.md`. Keep the evidence compact and reuse the build workspace. Match the language of neighboring files.

---

## 6. Coding Style, Safety & Operational Guardrails

- **Indentation & Naming**:
  - Use **tabs** in Makefiles, C, shell scripts, and LuCI JS/HTML.
  - Use **4 spaces** in Python.
  - Name patches `NNN-description.patch` and refresh with `make package/<pkg>/refresh` or `make target/linux/refresh` (never `git format-patch`).
  - Use `component: imperative summary` for commit messages and stage explicit file paths.
  - On a configured Gitea checkout, when authorized to push the main repository's `main` branch, use `git push-and-wait`. Follow the [source CI guide](scripts/tests/README.md#daily-pushes) to inspect failures, fix and resubmit within scope, and confirm the exact commit merged. Plain `git push` is asynchronous. APK publication requires separate authorization.
- **Workspace & Security Guardrails**:
  1. **Scheduled Maintenance is Disabled**: Automatic 72-hour maintenance (`scripts/scheduled-maintenance.py`) was disabled on 2026-10-18. Never reinstall its cron job or run it unless explicitly requested.
  2. **Protect `files/` Overlay**: `.gitignore` ignores `/files`. Only **11 files** under `files/` are tracked (`etc/config/fstab`, `etc/skel/.zshrc`, `etc/ssh/sshd_config.d/00-openwrt-access.conf`, `etc/sudoers.d/10-multiuser`, `etc/uci-defaults/{99-multiuser,99-openssh-access,99-uhttpd-luci,99-zsh-default}`, `etc/zsh/zshrc`, `lib/upgrade/keep.d/{multiuser,openssh-access}`). Never stage or commit personal overlays (`99-zz-example-user`, credentials, network/DDNS/proxy configs) or root `private-key.pem`/`public-key.pem`.
  3. **Publication vs. Deployment**: [Jenkins feed publication](docs/lan-apk-feeds.md#jenkins) and physical device installation are separate operations requiring explicit user authorization.
  4. **Safe Router Configuration (`uci-history`)**: Over SSH, always wrap UCI changes in a timed transaction:
     ```sh
     sudo -n uci-history --json status
     sudo -n uci-history --json begin --timeout 300 --actor agent --note 'purpose'
     # apply authorized changes, verify connectivity and service health
     sudo -n uci-history --json diff
     sudo -n uci-history --json confirm
     ```
     Never include `--show-secrets` output in transcripts, and use existing `sudo -n` root access without modifying sudoers.
