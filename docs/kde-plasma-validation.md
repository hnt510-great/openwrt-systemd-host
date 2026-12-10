# KDE Plasma 6.8.3 Validation Record

- **Date**: 2026-11-24
- **Installer ISO**: `bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-installer.iso`
- **ISO SHA-256**: `03bdb6efe163f860e9a68c9ab22fc1e1ce5213010abf63a823428849c76af257`
- **Kernel release**: `7.3.5-86-openwrt`
- **Evidence directory**: `/srv/openwrt-validation/kde-plasma-validation-20261124/`

## Validation Scope

- **Source & host tests**: Executed in full on the build host (Python `unittest`, Node.js LuCI view assertions, APK offline component dependency closure & forbidden-package sanity checks, `git diff --check`).
- **Disposable KVM VM validation**: Executed end-to-end from scratch in a single disposable OVMF KVM VM (`scripts/tests/test-kde-plasma-vm.py`) with `virtio-vga-gl` (`egl-headless` on `/dev/dri/renderD128`), `intel-hda` + `hda-duplex`, and real host FreeRDP 3.33.1 (`xfreerdp3`) under `xvfb-run`.
- **Physical router hardware**: **Not tested** (per project guardrails; no deployment to the physical router or LAN feed publication was performed).
- **Moonlight client**: Not installed on this headless build host; Sunshine enrollment and `app-dev.lizardbyte.app.Sunshine.service` activation were verified in-guest, while end-to-end Moonlight client streaming was not run.

## Results Summary

| Check | Scope | Result |
| --- | --- | --- |
| `python3 scripts/tests/test-desktop-sessions.py` | Host unit test | PASS (6/6) |
| `python3 scripts/tests/test-luci-desktop.py` | Host unit test | PASS (4/4) |
| `node scripts/tests/test-luci-desktop-view.js` | Host LuCI view test | PASS |
| `python3 scripts/tests/test-installer-components.py` | Host unit test | PASS (12/12) |
| `python3 scripts/tests/test-openwrt-installer.py` | Host unit test | PASS (11 passed, 1 skipped) |
| `python3 scripts/tests/test-custom-package-updates.py` | Host unit test | PASS (51/51) |
| `build-installer-components.py` offline repo & forbidden-package checks | Build host | PASS (525 signed offline APKs; zero GNOME/Flatpak/IME leaks in pure `plasma`) |
| Step 0: Offline ISO install (`components: ["plasma","audio","ime","rdp","sunshine"]`) | Disposable KVM VM | PASS |
| Step 1: Pure Plasma isolation (no `gnome-shell`/`mutter`/`gdm`/`openwrt-desktop-core`) | Disposable KVM VM | PASS (1397 packages, 0 GNOME leaks) |
| Step 1: Plasma 6.8.3 Wayland session ready (`kwin_wayland`, `plasmashell`, `kactivitymanagerd`, `xdg-desktop-portal-kde`, `gnome-keyring-daemon`) | Disposable KVM VM | PASS (`session_ready: true`, `keyring_unlocked: true`) |
| Step 1: Konsole launch inside Plasma Wayland | Disposable KVM VM | PASS (`KONSOLE_WAYLAND_OK`) |
| Step 1: Fcitx5 Chinese Pinyin (`openwrt-fcitx5-plasma.service`) | Disposable KVM VM | PASS (`fcitx5-remote --check` = 1, `DefaultIM=pinyin`, `pinyin` addon loaded) |
| Step 1: PipeWire 1.6.11 audio playback (`pw-play`) | Disposable KVM VM | PASS (`AUDIO_PLAY_OK`) |
| Step 2: Same-VM signed offline GNOME install (`openwrt-desktop-core`, `openwrt-desktop-rdp`, `openwrt-desktop-ime`) | Disposable KVM VM | PASS (verified against ISO public key) |
| Step 2: LuCI HTTPS + `/ubus` `luci.desktop.switch` (`Plasma → GNOME → Plasma`) | Disposable KVM VM | PASS (both sessions reached `session_ready: true`; `KONSOLE_AFTER_SWITCH_OK`) |
| Step 3: KRdp LAN-only bind (`desktop-rdp-setup alice --session plasma`) | Disposable KVM VM | PASS (`192.168.71.1:3389` only) |
| Step 3: FreeRDP 3.33.1 (`xfreerdp3`) connection, RDPSND audio, Chinese clipboard | Host client -> KVM VM | PASS (`connected: True`, 115+ 48kHz stereo S16 PCM RDPSND Wave2 packets, clipboard `你好OpenWrt Plasma剪贴板测试` matched) |
| Step 3: KRdp stability after client disconnect | Disposable KVM VM | PASS (`app-org.kde.krdpserver.service` remained `active`) |
| Step 3: Sunshine setup (`sunshine-setup alice --capture=portal`) | Disposable KVM VM | PASS (`app-dev.lizardbyte.app.Sunshine.service` `active`; Moonlight client not installed on host) |
| Physical router deployment / LAN feed publication | Physical device | NOT RUN (out of scope without explicit authorization) |

The 2026-12-06 native image regression probe copied Chinese text once in
Plasma before connecting from FreeRDP. With the original KRdp package,
the first connection received the text and two reconnections had an empty
clipboard. KRdp now reads the current local text when the authenticated
desktop session starts, as well as when KDE reports a clipboard change.
The focused VM test keeps the Wayland selection unchanged across
connections and requires a clipboard match in both. After reinstalling
the repaired signed KRdp APK, the first connection and two reconnections
all received the original text.

## Issues Found & Resolved During VM Validation

1. **`kwin` XWayland flag**: `-DKWIN_BUILD_X11=OFF` disabled XWayland in KWin 6.8, causing `kwin_wayland_wrapper --xwayland` to fail with `Unknown option 'xwayland'`. Switched to `-DKWIN_BUILD_X11=ON`.
2. **Qt SQLite driver & GLib event loop**: `kactivitymanagerd` aborted without `qt6base-plugin-sqldrivers-sqlite` (blocking `plasmashell`), and `plasma-pa` required Qt's GLib event loop (`-DFEATURE_glib=ON` + `+glib2` in `qt6base-core`). Both added and verified.
3. **Plasma systemd boot**: `startplasma-wayland` fell back to classic `plasma_session` because OpenWrt omits `xdg-desktop-autostart.target`. Added `startkderc` `General/systemdBoot=force` in `desktop-plasma-settings`.
4. **KRdp config filename & disconnect cleanup**: `krdpserver` reads `krdpserverrc` (not `krdprc`), and `rdpsnd_server_context_free()` freed non-heap `server_formats`/`src_format` pointers on client disconnect. Fixed both and verified `krdpserver` stays `active` after disconnect.
5. **Fcitx5 & hot-switch cleanup**: Added `openwrt-fcitx5-plasma.service` (bound to `plasma-workspace.target`) in `openwrt-desktop-ime-plasma`, moved `desktop-ime-session` to `openwrt-desktop-ime-base`, added `systemctl --user daemon-reload` in `desktop-session`, and stopped `graphical-session.target` + `openwrt-fcitx5-plasma.service` in `sessions.d/plasma`'s `desktop_session_stop`.

## Desktop activation and keyring regression on 2026-12-10

A disposable KVM guest upgraded to the signed `systemd-262-r2`,
`gcr3-3.41.2-r2` and `openwrt-desktop-plasma-core-1-r2` packages and their
matching runtime packages. The old systemd package reported a missing
executable for `initrd-parse-etc.service`. The new package removes the
unused unit along with that executable, and the OpenWrt guest booted
normally after upgrading.

Plasma 6.8.4 started with the default `systemdBoot` setting. The generator
created a user unit for an `OnlyShowIn=KDE;` desktop entry and the entry
ran at session start. The Plasma user bus successfully activated both
GCR prompter names. A Secret Service request to create a temporary
collection opened the GTK password dialog. Pressing Escape returned a
dismissed result to the caller.

GNOME and Plasma both opened the login keyring with the existing
file-based credential path. The guest then provisioned a TPM2 credential
using a virtual TPM and rebooted. GNOME reported the login collection as
`Locked=false`, and switching to Plasma with the same credential also
unlocked the collection. The signed `systemd-creds` executable and its
shared library had identical hashes in revisions 1 and 2.

Native release `native-4o4etcbz` passed the coordinated router preflight
and published 15 APKs for kernel generation 95. The physical router
upgraded the 14 packages already installed. It retained its boot ID,
encrypted credential hash, APK world and GNOME, user manager and
`virtqemud` service instances. Secret Service still returned
`Locked=false` for the TPM2-backed login keyring. WAN, DNS, the CIFS
mount, `windows-guest` and the media services were healthy. `needrestart`
identified the live system and user systemd managers as using the prior
executables. Device reboot and a new physical desktop login were outside
this deployment check.

## RDP provisioning and Sunshine after desktop switches on 2026-12-10

A disposable KVM guest installed four signed APKs. Before Plasma RDP
provisioning, the status reported `rdp_configured: false` and the KRdp
journal showed the setup command. After running that command, FreeRDP
connected to the LAN listener and KRdp activated RDPSND audio. The
LuCI view test covered the missing-configuration message and the running
and idle states.

Sunshine captured the virtual display and opened its LAN HTTPS listener
after approval in each desktop. The guest saved distinct
`portal_token.gnome` and `portal_token.kde` files. With the final signed
packages, switching to GNOME and back to Plasma restored both grants.
Sunshine started once per switch and resumed capture without a consent
prompt. The TPM2-backed login keyring was unlocked after each switch.
The source tests covered delayed Wayland and portal initialization,
KMS startup without a portal, and restarting on a LAN address change.

Native release `native-npk83cf5` passed the coordinated router preflight
for the existing `7.3.8-95-openwrt` kernel. The physical router upgraded
five APKs, including the independently versioned Simplified Chinese
LuCI catalog. The boot ID, APK world, desktop UCI configuration and
encrypted keyring credential were unchanged. The active GNOME session,
RDP listener, Sunshine HTTPS listener and VM continued running, and the
TPM2-backed keyring remained unlocked. The router will load the new
Sunshine executable on its next Sunshine service start.
