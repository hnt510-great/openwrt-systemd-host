# GNOME desktop for native systemd

This profile provides a shared-user **GNOME 51** Wayland desktop on VT7 on
x86_64/glibc native-systemd OpenWrt (coexisting with optional **KDE Plasma
6.8.4** via `openwrt-desktop-base` and `sessions.d/`). Local display, GNOME
Remote Desktop's RDP screen sharing, and Sunshine/Moonlight share one ordinary
user's Wayland session. There is no VNC backend or separate RDP login session.
Desktop validation starts in a disposable VM. Publication and installation
on the physical router are separate operations.

The RDP server is `gnome-remote-desktop`, using FreeRDP libraries internally.
`xfreerdp3` is the validation client. This profile does not use xrdp.

## Configuration and build

The native desktop profile `configs/x86-64-native-desktop.config` builds
both GNOME and Plasma and enables the offline installer. To compose a
separate GNOME profile, merge `configs/gnome-desktop.config` for the full
stack or `configs/gnome-desktop-core.config` for the core stack into a
working copy, then normalize with `make defconfig`. The fragment requires
x86_64, glibc and native systemd. `CONFIG_PACKAGE_libudev-zero`, Weston, seatd
and the old desktop launcher must be absent from the resulting profile. Keep
GTK-VNC if virt-manager needs it; that library does not provide a desktop VNC
listener.

`package/custom/openwrt-desktop` splits shared and GNOME-specific
functionality across six packages:

- `openwrt-desktop-base`: DE-agnostic launcher, `/etc/config/desktop`, PAM
  config, `desktop-setup`, `desktop-ctl`, `desktop-session`,
  `openwrt-desktop-services.service`, `sessions.d/` plugin dispatcher,
  `openwrt-desktop-coldplug.service`, icon-theme APK commit hook, and `+rtkit`.
- `openwrt-desktop-keyring`: shared TPM2/plaintext Secret Service unlock
  helpers used by both GNOME and KDE Plasma.
- `openwrt-desktop-rdp-base`: shared `desktop-rdp-setup` CLI (`--session gnome|plasma`).
- `openwrt-desktop-core`: `sessions.d/gnome`, GNOME 51 shell/session/core apps,
  `openwrt-gnome-remotes.service`, and gschema overrides (no RDP server).
- `openwrt-desktop-rdp`: `gnome-remote-desktop`, `desktop-rdp-configure`, and
  systemd drop-in.
- `openwrt-desktop`: compatibility metapackage (`openwrt-desktop-core` +
  `openwrt-desktop-rdp` + `rtkit`).

GNOME Shell/Mutter/session/settings use the 51 series. GTK4, libadwaita, GJS
and SpiderMonkey are built from pinned upstream archives. Build tools are
staged separately; Cargo dependencies are locked and compilation runs offline
after preparation. Every custom recipe is registered in
`configs/custom-package-updates.json`. Feed changes in `feeds/packages` and
`feeds/video` belong to their own repository histories.

GTK4 includes Wayland and X11 backends for GNOME's Xwayland frame helper and
applications. Character conversion modules come from the target glibc
toolchain and require its exact libc release. GNOME audio clients use the
optional PulseAudio GLib main-loop adapter with PipeWire's Pulse server.
Blueprint and the introspection generators run in the native sandbox with
the signed PyGObject, GLib and build-tool dependencies.
The selected `glibc-locale-utf8` package supplies `C.UTF-8`, `en_US.UTF-8`
and `zh_CN.UTF-8`. It also accepts `en_us.utf-8` through a directory alias
to the English locale, without duplicating its data. Login shells default to
`C.UTF-8` when this locale is installed and `LANG` and `LC_ALL` are unset.
Set `LANG=en_US.UTF-8` in a user profile to use English regional formatting.
First-boot cache initialization registers the SVG image loader as well as
schemas, GIO modules and input modules, so GNOME application icons can load.
GNOME Shell and GTK rescan an icon theme only when the theme's top directory
or its `icon-theme.cache` changes, but packages add icons to size
subdirectories such as `hicolor/48x48/apps`. The APK commit hook
`/usr/lib/apk/commit_hooks.d/70-icon-theme-refresh` (from `openwrt-desktop-base`)
therefore touches each theme whose subdirectories changed, refreshing an
existing cache first. Applications installed into a running session, such as
`google-chrome-bin`, then show their icons without logging out. Its host
test is `scripts/tests/test-desktop-icon-theme-hook.py`.

The native desktop profile includes `xdg-utils` and the `gio` command from
the packages feed (commit `290097b30665d81757211497a7b8c71b5b6242f3`).
On an existing desktop, install both with `sudo apk add xdg-utils gio`.
Run `gio mime x-scheme-handler/https` in the desktop session to inspect
the browser selection. A process started over SSH may lack access to the
graphical session even if it can find `xdg-open`.

GNOME Shell depends on `libgio-gnutls` (built by the `glib-networking`
recipe) and `ca-bundle` for HTTPS extension downloads. Extension Manager
delegates installation to Shell, so installing a TLS-capable browser alone
does not provide this backend. After adding it to a running system, refresh
the GIO cache with `/usr/libexec/glib2-cache-update` and restart the desktop
session if Shell has already cached the unavailable TLS backend.

GNOME Files (`nautilus`) is included. LocalSearch's indexer is optional in
this profile; Nautilus handles its missing settings schema and retains basic
file browsing and filesystem search without indexed content search.
Nautilus depends on `gvfs`, which supplies the Trash, Recent, Network,
Computer, FTP, SFTP, DNS-SD, SMB, and keyring backends along with the metadata
daemon; without it the Trash and Network sidebar entries fail with "Operation
not supported" and "volume doesn't implement mount". Backends needing absent
services are disabled: removable-media mounting (no `udisksd`), MTP/gphoto2,
WebDAV, and FUSE.

GNOME Tweaks (`gnome-tweaks`) is included for additional appearance, font,
keyboard, mouse, startup-application and window preferences. Its Python
modules install into the target Python site-packages directory, with explicit
PyGObject, GTK4, libadwaita, GUdev, Notify and desktop-schema dependencies.

`openwrt-desktop-core` also includes Wayland clipboard utilities and core desktop
applications:

- `wl-clipboard` (`wl-copy`, `wl-paste`) for Wayland clipboard access,
  including CLI tools that paste `image/png` data on Wayland.
- Resources (`resources`, `net.nokyan.Resources`), a GTK4/libadwaita system
  and process monitor built with offline locked Cargo dependencies.
- GNOME Text Editor (`gnome-text-editor`) with GtkSourceView 5
  (`gtksourceview`) and `libspelling`.
- GNOME Image Viewer (`loupe`) backed by `glycin`.
- GNOME Calculator (`gnome-calculator`), Disk Usage Analyzer (`baobab`),
  Archive Manager (`file-roller` with `libarchive` and Nautilus actions) and
  Document Viewer (`evince` with `poppler`).

GNOME Shell 51 provides the built-in interactive screenshot and screencast UI
(`/org/gnome/shell/ui/screenshot.js` in `libshell-51.so`), the Overview
`Take a Screenshot` search action (`/org/gnome/shell/misc/systemActions.js`),
the Quick Settings `ScreenshotItem` button, the `Print` / `<Shift>Print` /
`<Alt>Print` / `<Ctrl><Shift><Alt>R` keybindings
(`/usr/share/gnome-control-center/keybindings/50-gnome-shell-screenshots.xml`)
and the `org.gnome.Shell.Screenshot` / `org.gnome.Shell.Screencast` D-Bus
services. Patch `002-screenshot-search-and-screencast-service.patch` expands
Overview search keywords (`take a screenshot`, `photo`, `截图`, `截屏`, `录屏`)
and registers `org.gnome.Shell.Screencast` unconditionally instead of exiting
before D-Bus ownership when a pipeline probe fails. Video recording uses the
PipeWire GStreamer element (`/usr/lib/gstreamer-1.0/libgstpipewire.so` from
`package/custom/pipewire`) together with `gst1-mod-videoconvertscale`,
`gst1-mod-opengl`, `gst1-mod-vpx` (`vp8enc`) and `gst1-mod-matroska`
(`webmmux`). On user setup and session startup, `desktop-user-setup --xdg-dirs`
creates default XDG directories and `~/.config/user-dirs.dirs` when absent so
screenshots save to `~/Pictures/Screenshots` and screencasts save to
`~/Videos/Screencasts`.

The desktop ships DejaVu Sans/Sans Mono as primary fonts and
`noto-sans-symbols2` (Noto Sans Symbols 2, OFL-1.1) as a fontconfig fallback.
DejaVu lacks several Miscellaneous Technical and pictograph code points, such
as U+23F5 used by terminal UIs like Claude Code's `⏵⏵` mode line; without
the fallback, GTK terminals render them as hex boxes (`23F5`). Check coverage
on the device with `fc-list :charset=23f5 family`.

Full systemd libudev and udevd provide device tags for logind seats. The udev
package installs identification, seat and access rules. On amd64 the
[boot preparation step](systemd-udev-boundary.md#driver-loading-on-amd64)
also enables driver matching. netifd retains network naming. udevd is the only receiver of
device events; `80-openwrt-desktop.rules` notifies `openwrt-desktop-drm.path` /
`openwrt-desktop-drm.service` to run `/etc/init.d/desktop autostart` (serialized
with `desktop-ctl` and `desktop.init` under `/var/lock/procd_desktop.lock` so
DRM events never clear an operator `manual-stop`), while OpenWrt compatibility
events are forwarded via `openwrt-udev-forward` (`procd.udev event`) to procd (see
[systemd supervision](systemd-native-supervision.md)). netifd, firewall and
router service configuration are unchanged. A coldplug unit identifies
DRM/input/audio devices before starting the desktop. PCI GPUs with an already
bound driver are left alone, including built-in bochs DRM in installer VMs;
only unbound display controllers need a module probe.
The native library also provides the legacy `libudev-zero` virtual name and
excludes the old implementation. An existing unpinned `libudev-zero` world
selection therefore migrates to native libudev in one APK transaction.

GNOME Settings includes display, keyboard, mouse, sound, background,
multitasking, notifications, power, applications, privacy, search,
accessibility, wellbeing and system settings. This profile omits network,
WWAN, Bluetooth, Wacom, online-account, printer and color panels. Configure
router networking through LuCI/netifd. The UDisks client library supports
Settings queries without introducing a disk-management daemon.

## Provisioning

Create an ordinary user with a nonempty login password and a writable home,
then run as root:

```sh
desktop-setup USER [--no-autostart]
desktop-rdp-setup USER [--session gnome] [--password-stdin]
sunshine-setup USER --capture=portal
desktop-ctl --json status
```

Use `desktop-ctl` or LuCI `Services -> Desktop` (`luci-app-desktop`) to inspect
status, restart the session, or switch between installed sessions (GNOME and
KDE Plasma). Sunshine enrollment also enables desktop audio. For an RDP-only
setup, run `desktop-audio-setup USER` to enable playback and microphone access.

`desktop-setup` creates or preserves TLS credentials, provisions unattended
GNOME keyring unlock, enables the desktop service and starts the user's
session on VT7 through native PAM/logind. An existing login keyring prompts
for its current passphrase; a new keyring receives a random passphrase.
The bootstrap secret is stored root-only under `/etc/desktop/gnome/`: when TPM2
is available (`systemd-analyze has-tpm2`), `desktop-setup` seals the passphrase
with `systemd-creds encrypt --with-key=tpm2 --tpm2-pcrs=""` (SRK-only, no PCR
mask and no `host` key dependency on `/var/lib/systemd/credential.secret`) into
`UID.keyring-passphrase.cred` (`0600`), verifies decryption and unlock, and
shreds any legacy plaintext file. This keeps unattended unlock working across
kernel upgrades and configuration backups/restores (`sysupgrade -b`/`-r`, which
retain `/etc/desktop/` via `/lib/upgrade/keep.d/desktop` without retaining
`/var/lib/systemd/`). On
non-TPM2 targets or pre-migration nodes, `desktop.init` falls back to legacy
plaintext `LoadCredential`. Re-running `desktop-setup USER` on a TPM2 host
automatically migrates an existing legacy plaintext file to `.cred`. The
bootstrap unlock addresses the existing keyring daemon's control socket;
it does not launch another daemon with `gnome-keyring-daemon --unlock`.
RDP's separate password is read without terminal echo or through
`desktop-rdp-setup USER --password-stdin`, then sent to `grdctl` through a
pipe. Do not embed user passwords or bootstrap credentials in firmware.

A reboot starts the configured session without a local login. Keyring
availability is a startup condition, not an assumption based on an active
RDP service. Root-only configuration and user keyring files must be retained
across upgrades. Changing the login-keyring passphrase requires running
`desktop-setup USER --refresh-keyring` to update its bootstrap credential
before testing reboot persistence. An invalid replacement leaves the existing
credential file intact.

The local session can start before LAN readiness. GNOME-specific
`openwrt-gnome-remotes.service` (`desktop-gnome-remotes`) waits for Mutter and
starts `gnome-remote-desktop.service` only when the root service has supplied a
LAN address, while DE-agnostic `openwrt-desktop-services.service`
(`desktop-session-services`, from `openwrt-desktop-base`) supervises PipeWire
audio, Flatpak session targets, and Sunshine under `graphical-session.target`.
LAN changes replace the listener environment and restart remote services without
replacing GNOME. RDP does not negotiate another port or bind a wildcard address.
The default is TCP 3389 on LAN IPv4 only.

RDP shares the local monitor, so changing its mode or scale in Settings >
Displays during a session closes Mutter's screen-cast stream. The server
creates a new stream, resets the RDP graphics pipeline, and the client follows
the new desktop size without reconnecting. Each new stream renegotiates its
buffers right after it starts. Upstream 51.0 kept only PipeWire's borrowed
dma-buf fd. If PipeWire closed it while a frame was still queued, the import
used a dead or reused fd. The log then shows
`Failed to import DMA buffer as EGL image: 12291` followed by
`ERRINFO_GRAPHICS_SUBSYSTEM_FAILED`, and the client disconnects. Patch 007
(`gnome-remote-desktop` 51.0-r8) keeps the server's own duplicate of each
dma-buf fd for the buffer's lifetime. See the
[r8 validation](gnome-desktop-validation.md#rdp-mode-changes-during-a-session--2026-11-12).

`gnome-remote-desktop` requires a working Vulkan device before it initializes
`GrdHwAccelVaapi` for hardware H.264 (AVC420/AVC444) RDP encoding. In `feeds/video`,
`libmesa-virtualization` (`feeds/video/libs/mesa/Makefile`)
builds and packages the `intel`, `intel_hasvk` and `virtio` Vulkan ICDs
(`/usr/lib/libvulkan_*.so` and `/usr/share/vulkan/icd.d/*_icd.*.json`) alongside
the shared GLVND/EGL/GBM/Gallium stack. `package/custom/freerdp`
builds `libfreerdp3` and `libwinpr3` with `-O3`, `-DWITH_SIMD=ON`,
`-DWITH_RDPEUDP=ON` and `-DWITH_VERBOSE_WINPR_ASSERT=OFF`.

Sunshine retains its user's configuration, pairing state, PipeWire audio,
uinput enrollment and the Intel 8086:4e61 H.264-only encoder workaround.
Portal capture may require an initial screen-selection permission in GNOME;
reboot persistence of that permission is an acceptance check. Explicit
`sunshine-setup USER --enable-kms` selects KMS and grants the enrolled binary
its capture capability. Portal enrollment removes that capability. Configure
Sunshine Web UI credentials and pair Moonlight on its LAN endpoint.

Fcitx5 remains the input daemon (`openwrt-desktop-ime-base` +
`openwrt-desktop-ime`). Its IBus compatibility frontend serves GNOME's
native text-input path; `sessions.d/gnome` exports `QT_IM_MODULE=fcitx` and
the pinned GNOME 51 Kimpanel extension supplies candidate popups. GTK3/GTK4
modules support other clients. Provisioning does not overwrite existing Fcitx
profiles, dictionaries or shortcuts. A global GTK input-module override is not
imposed on native Wayland or Flatpak clients. New profiles use `Control+Space`
and `Control+Shift+Return` as input-method shortcuts. Fcitx is supervised for
the lifetime of the GNOME session (`openwrt-fcitx5.service`) and also recovers
after a clean process exit; an explicit service/session stop still stops it.
See [desktop IME](desktop-ime.md).

## Realtime scheduling and kernel preemption

`openwrt-desktop-base`, `openwrt-desktop`, and `openwrt-desktop-audio` depend on RealtimeKit (`rtkit`
0.14 from `gitlab.freedesktop.org/pipewire/rtkit`). `rtkit-daemon.service` is
D-Bus activated as `org.freedesktop.RealtimeKit1`, runs as the `rtkit` system
user (UID/GID 193), chroots into `/proc` and keeps only `CAP_SYS_NICE` and
`CAP_DAC_READ_SEARCH`. A drop-in pins its system bus address to
`/run/dbus/system_bus_socket`. Mutter 51 and PipeWire 1.6 do not change their
own scheduling; both request it from RealtimeKit over D-Bus:

| Thread | Request | Expected `ps -eLo cls,rtprio,ni` |
|---|---|---|
| `rtkit-daemon` watchdog | built in | `RR`, priority 99 |
| gnome-shell `KMS thread` (default) | `MakeThreadHighPriority(-15)` | `TS`, nice -15 |
| gnome-shell `KMS thread` (`realtime`) | `MakeThreadRealtime(20)` | `RR`, priority 20 |
| PipeWire/WirePlumber `data-loop.0` | `MakeThreadRealtime(20)` (clamped from 88) | `RR`, priority 20 |
| PipeWire main thread | `MakeThreadHighPriority(-11)` | `TS`, nice -11 |

The upstream polkit action allows active and inactive local sessions. The
`/usr/share/polkit-1/rules.d/20-openwrt-rtkit.rules` rule also authorizes
members of `audio` (from `desktop-audio-setup`) and `video` (from
`desktop-setup`), which covers user services in RDP-only, headless and VM
sessions without a `seat0` session. `render` is deliberately excluded because
`libvirt-qemu` belongs to it. RealtimeKit's own limits (`MaxRealtimePriority`
20, `RLIMIT_RTTIME` 200 ms and its canary watchdog) apply to every caller.

`/etc/config/desktop` selects the Mutter KMS thread policy:

| Option | Values | Default | Effect |
|---|---|---|---|
| `kms_scheduling` | `high-priority`, `realtime`, `normal` | `high-priority` | Mutter's upstream nice -15 policy, `SCHED_RR` 20, or no elevation. `high-priority` and `realtime` enable Mutter's KMS deadline timer. |

```sh
uci set desktop.main.kms_scheduling='realtime'
uci commit desktop
/etc/init.d/desktop restart
```

The init script rejects other values. Non-default modes are passed to Mutter
as `MUTTER_DEBUG_KMS_SCHEDULING_PRIORITY`; the session clears that variable
from a surviving user manager first, so returning to `high-priority` takes
effect on the next desktop restart.

Desktop kernels (`configs/gnome-desktop.config`) are built with
`CONFIG_PREEMPT_DYNAMIC=y` defaulting to `preempt=full`, `CONFIG_HZ_1000=y`
and `CONFIG_RT_GROUP_SCHED_DEFAULT_DISABLED=y`. With RT group scheduling
active, cgroup v2 slices have no realtime runtime, so `sched_setscheduler()`
returns `EPERM` for `rtkit-daemon`, PipeWire and gnome-shell even with
`CAP_SYS_NICE`. The x86_64 target configuration carries `HZ=1000` and
`PREEMPT_DYNAMIC`; the preemption model and the RT group default come from
the top-level `CONFIG_KERNEL_PREEMPT` and
`CONFIG_KERNEL_RT_GROUP_SCHED_DEFAULT_DISABLED`, which the fragment selects
(`include/kernel-defaults.mk` appends top-level `CONFIG_KERNEL_*` values after
the target configuration). These change the kernel ABI and need a new
reserved kernel generation.

Boot-time controls, no rebuild required:

- `rt_group_sched=0` enables realtime grants on a kernel built before this
  baseline; `rt_group_sched=1` restores RT group scheduling on a new kernel.
  `kernelctl` preserves `rt_group_sched=` from the running command line.
- `preempt=lazy`, `preempt=voluntary` or `preempt=none` select another model;
  with debugfs mounted, `/sys/kernel/debug/sched/preempt` shows and changes it.
- `kernelctl rollback` returns to the previous kernel generation.

Check the result in a running session:

```sh
zcat /proc/config.gz | grep -E 'CONFIG_(PREEMPT|HZ|RT_GROUP_SCHED)'
cat /sys/kernel/debug/sched/preempt
systemctl status rtkit-daemon.service
ps -eLo pid,tid,cls,rtprio,ni,comm | grep -E 'rtkit|KMS thread|pipewire|data-loop'
journalctl -b _UID=$(id -u USER) | grep "KMS thread"
```

gnome-shell logs `Failed to make thread 'KMS thread' high priority` when the
request is refused. See the [RealtimeKit validation](rtkit-validation.md).

## Validation boundary

Use [GNOME validation](gnome-desktop-validation.md) for the required build,
VM, session, audio, input and persistence checks. Package builds alone do not
establish a working graphical session. VM rendering/encoding results do not
establish physical GPU stability or target streaming performance.

Device-unit visibility and OpenWrt ownership are described in
[device management boundary](systemd-udev-boundary.md). The reviewed udev rules
restore TPM device notifications while retaining the bounded desktop coldplug
probe; they do not restore the former hard-coded TPM device dependency.

Pluggable desktop session selection (`sessions.d/`), `desktop-ctl`, and the
`Services -> Desktop` LuCI panel (`luci-app-desktop`) are documented in
[desktop session switcher](desktop-session-switcher.md); see also
[KDE Plasma 6.8.4](kde-plasma.md) and
[desktop package decoupling validation](desktop-package-decoupling-validation.md).
