# KDE Plasma 6.8.4 Desktop on OpenWrt x86_64 (Native systemd)

This tree supports **KDE Plasma 6.8.4 (Wayland)** alongside GNOME 51 on x86_64/glibc native-systemd OpenWrt, sharing the same PAM/logind VT7 session lifecycle, TPM2-sealed Secret Service keyring unlock (`openwrt-desktop-keyring`), PipeWire audio (`openwrt-desktop-audio`), Fcitx5 Chinese Pinyin IME (`openwrt-desktop-ime-plasma`), Sunshine/Moonlight streaming, and LuCI `Services → Desktop` session switcher (`luci-app-desktop`).

## Architecture & Package Layout

- **Qt 6.12.1 (`feeds/video/frameworks/qt6/*`, `package/custom/qt6*`)**:
  - The `qt6base` recipe supplies `qt6waylandclient`, `qt6waylandclient-dev` and `qtwaylandscanner`. A signed native APK supplies `wayland-scanner`. The optional `qt6wayland-extras` package adds the Adwaita decoration plugin and both the IVI and Qt shell integrations.
  - Keep all 13 Qt source modules on the same release. Before publishing a new minor series, rebuild consumers of private Qt APIs against the matching [Qt development packages](qt6-development.md) and regenerate compiled QML caches.
  - `qt6base-core` enables `-DFEATURE_glib=ON` (required by `pulseaudio-qt` / `plasma-pa`) and `qt6tools` packages `libQt6UiTools.so.*` (required by `aurorae` and `kwin`).
  - Added `qt65compat`, `qt6positioning`, `qt6location`, `polkit-qt6` (0.201.1), `qcoro6` (0.13.0), `qtkeychain-qt6` (0.18.0 with `libsecret`), `kirigami-addons` (1.16.2), and `pulseaudio-qt` (1.9.0).
- **KDE Frameworks 6.33.0 (`package/custom/extra-cmake-modules`, `package/custom/kf6-*`)**:
  - Build Extra CMake Modules and all 54 KF6 recipes together. The [custom package updater](custom-package-updates.md) tracks them as the `extra-cmake-modules` group. Rebuild KWin, Plasma Workspace, and Dolphin against the updated development APKs.
  - `kf6-kwallet` builds only the client library (`-DBUILD_KSECRETD=OFF -DBUILD_KWALLETD=OFF -DBUILD_KWALLET_QUERY=OFF`) so KWallet never contends with `gnome-keyring-daemon` over `org.freedesktop.secrets`.
- **KDE Plasma 6.8.4 & Dolphin 26.12.0 (`package/custom/*`)**:
  - 32 Plasma 6.8.4 packages plus `dolphin` 26.12.0 and `konsole` 26.12.0 (with optional Fcitx integration).
  - `kwin` builds with `-DKWIN_BUILD_X11=ON` to provide XWayland support for `kwin_wayland_wrapper --xwayland`.
  - `plasma-workspace` builds with `-DWITH_X11=OFF -DBUILD_xembed-sni-proxy=OFF -DBUILD_GEOTIMEZONED=OFF` and optional Flatpak notification integration disabled (`001-disable-optional-flatpak.patch`) so pure Plasma never pulls unselected `flatpak`.
  - `kscreenlocker` ships `/etc/pam.d/kde` (`pam_unix.so`, without `pam_rootok`).
  - `krdp` 6.8.4 includes `001-add-rdpsnd-pipewire-playback.patch` (implementing an independent FreeRDP 3 RDPSND audio playback channel that captures PipeWire default sink monitor audio at `48kHz stereo S16 PCM` through a preallocated queue and streams it to RDP clients) and `002-publish-local-clipboard-on-session-start.patch`.
- **OpenWrt Desktop Integration**:
  - `openwrt-desktop-plasma-core`: session plugin `/usr/libexec/openwrt-desktop/sessions.d/plasma`, `/usr/libexec/desktop-plasma-settings` (disables idle suspend and initializes Fcitx5), `/usr/libexec/desktop-plasma-remotes`, `openwrt-plasma-remotes.service`, and `/etc/xdg/xdg-desktop-portal/kde-portals.conf` (routes `org.freedesktop.impl.portal.Secret` to `gnome-keyring`).
  - `openwrt-desktop-plasma`: daily metapackage pulling `openwrt-desktop-plasma-core`, `systemsettings`, `kscreen`, `dolphin`, `konsole`, `openwrt-desktop-audio`, `plasma-pa`, and `openwrt-desktop-ime-plasma` (KWin launches Fcitx5 natively via `/usr/share/applications/org.fcitx.Fcitx5.desktop` and `kwinrc` `[Wayland] InputMethod` + `VirtualKeyboardEnabled=true`).
  - `openwrt-desktop-plasma-rdp`: KRdp integration with `/usr/libexec/desktop-plasma-rdp-configure` (reads password from stdin into Secret Service under QtKeychain `KRDP` schema and writes `krdpserverrc`) and `/usr/libexec/desktop-krdp-wrapper` drop-in (`app-org.kde.krdpserver.service.d/openwrt.conf`) enforcing LAN IPv4 binding and active-session gating.

Plasma starts `xdg-desktop-autostart.target` through the user systemd manager.
The generator turns matching XDG autostart entries into services, including
entries under `~/.config/autostart/`. GCR's GTK prompter supplies interactive
Secret Service dialogs requested by GNOME Keyring in the Plasma session.

## Configuration Fragments

The native desktop profile `configs/x86-64-native-desktop.config` builds both GNOME and Plasma and enables the offline ISO. Plasma remains an optional component during ISO installation. Use these fragments when composing another profile.

- `configs/plasma-packages.config`: builds Plasma 6.8.4, KRdp, Dolphin, and integration APKs (including `luci-app-desktop=m`) as `=m` without preinstalling Plasma into the default GNOME base image, and enables the required Qt 6 OpenGL ES 2 (`CONFIG_BUILD_qt6base-gui_OPENGL_OPENGLES2=y`) and SQL (`CONFIG_BUILD_qt6base_SQL=y`) build flags.
- `configs/plasma.config`: selects Plasma packages as `=y` (along with the required Qt 6 OpenGL ES 2 and SQL build flags) for Plasma-preinstalled images.
- `configs/installer-components.json`: registers the optional `plasma` component (`default: false`) alongside `gnome` (`default: true`), with `depends_any: ["gnome", "plasma"]` for `audio`, `ime`, `rdp`, `sunshine`, `flatpak`, and `appimage` (and conditional `virt-manager` installation under `virtualization` when a desktop is selected).

## On-Device Provisioning & Usage

```sh
# Provision desktop user & keyring (shared across GNOME and Plasma)
desktop-setup USER

# Switch between installed desktop sessions (or use LuCI Services -> Desktop)
desktop-ctl switch --session plasma
desktop-ctl switch --session gnome
desktop-ctl --json status

# Configure LAN-only RDP for Plasma (KRdp + PipeWire RDPSND audio)
desktop-rdp-setup USER --session plasma [--password-stdin]

# Configure Sunshine/Moonlight portal capture
sunshine-setup USER --capture=portal
```

Run RDP setup for Plasma even when GNOME RDP already works for the same
account. Each backend stores its own RDP password. LuCI shows the Plasma setup
command when RDP is enabled and KRdp has no configured user.

KRdp starts the user PipeWire socket and WirePlumber for KWin screen capture even when
desktop audio is disabled. This does not grant access to speakers or
microphones. Use `desktop-audio-setup USER` separately for device audio.

Sunshine waits for the Wayland socket and, in portal mode, the ScreenCast
portal. GNOME and Plasma save separate portal restore tokens. If prompted on
first use in either desktop after upgrading, approve Sunshine capture in that
desktop's portal dialog.

## Offline Installer ISO

In the `openwrt-installer` TUI (or `--answers FILE`), select `plasma` (and optional `audio`, `ime`, `rdp`, `sunshine`). Answer files support `accounts.user.desktop_session` (`"gnome"` or `"plasma"`) and `accounts.user.desktop_autostart` (with backward compatibility for legacy `gnome_autostart`).
