# Gitea native-build source synchronization validation (2026-12-10)

Integrated the sanitized M1–M10 native userspace build branch
`upstream/openwrt_native_build` (`7dd16e8b17`, branched from `b2fbe61765` on
2026-12-01 and tracking upstream OpenWrt `main` through `6fb4399f59` on
2026-12-09) onto the public tree via `sync/native-build-20261210`, backed up
beforehand at `backup/pre-upstream-20261210` (`21876948de`). Private Gitea
history is not a merge parent of `main`.

Major changes integrated include:

- **Native userspace build pipeline (M1–M10)**: six-component top-level
  `Makefile` orchestration (`native-host`, `native-m2`, `native-root`,
  `kernel-tree`, `packages`, `images`), `NATIVE_CONFIG=` profile selection
  (`configs/x86-64-native-router.config`,
  `configs/x86-64-native-router-dev.config`,
  `configs/x86-64-native-desktop.config`), `configs/native-apk-releases.mk`,
  `scripts/native-*.py` runners/auditors, and `docs/native-userspace-*` plans
  and validation records.
- **Upstream OpenWrt `main` through `6fb4399f59`** plus native desktop,
  virtualization, container, installer ISO, Samba 4 share enumeration, rootless
  Podman/desktop shutdown ordering (`e9b11dc6d7`), `apk` `libuclient` polling
  fix (`3b4c3f6dae`), and custom package updates (`firefox-esr-bin`,
  `google-chrome-bin`, `node-bin`, `freerdp`, `libgtop`, `wireplumber`,
  `cups`, `krdp` clipboard patch `002-publish-local-clipboard-on-session-start.patch`).
- **Preserved `main` post-divergence fixes** that had not yet landed on
  `openwrt_native_build`:
  - `71821a9f4f` (`desktop-audio: improve remote capture under load`): kept
    `package/custom/sunshine/files/50-sunshine-capture.conf` and its
    `package/custom/sunshine/Makefile` install rule, plus the preallocated
    capture-queue update in
    `package/custom/krdp/patches/001-add-rdpsnd-pipewire-playback.patch`
    alongside the new `002-publish-local-clipboard-on-session-start.patch`.
  - `dfa8cc3c39` & `ee843ae213` (host test isolation): retained `gdbus`, XDG,
    and `logger` isolation in `scripts/tests/test-desktop-sessions.py` (merged
    with `desktop-user-stop-as` / `openwrt-desktop-stop.conf` assertions),
    `scripts/tests/desktop-rdp-config.py`, `scripts/tests/test-desktop-ime.py`,
    and `scripts/tests/test-systemd-router-decoupling.py`.
- **Public repository deltas preserved and adapted**:
  - Kept public GitHub feed URLs in `feeds.conf.default`, relative submodule
    URLs in `.gitmodules`, public `README.md` / `README.en.md` (updated for
    native profiles), sanitized `GEMINI.md` (keeping `AGENTS.md` and
    `CLAUDE.md` excluded), `configs/lan-apk-feeds.json` (`example.invalid`,
    empty `ssh_target`, omitted private `fetch_origin`), and
    `configs/lan-apk-feeds.service` (`User=openwrt-feeds`).
  - Retained `package/custom/luci-app-desktop-setup` (with its
    `configs/custom-package-updates.json` registration, tests, and docs) and
    adapted its `Makefile` dependencies for native packaging (`+shadow`
    replacing retired `+shadow-chpasswd`; removed legacy
    `openwrt-desktop (>=26)` release floor).
  - Classified the 10 new `scripts/tests/test-native-*` and
    `scripts/tests/test-qt6-native-guest.sh` scripts in
    `scripts/tests/run-host-tests.py`.

Six updated `feeds/*` repositories and the `package/custom/luci-theme-argon`
submodule were merged locally (`--no-ff`, each backed up at
`backup/pre-upstream-20261210`) and re-indexed with
`./scripts/feeds update -i -a` and `./scripts/feeds install -a` (`feeds/routing`
`ea8633d`, `feeds/telephony` `fa3a5f0`, and `package/custom/daed/src` `530bab4`
had no incoming commits):

- `feeds/luci`: `79933fa9f3` (merged `upstream/openwrt_native_build` `29809900a1`, 72 commits)
- `feeds/packages`: `93517abbf` (merged `upstream/openwrt_native_build` `bfe410f7c`, 150 commits)
- `feeds/passwall_luci`: `ec06cb0c` (merged `upstream/openwrt_native_build` `0d946c8c`, 4 commits)
- `feeds/passwall_packages`: `89f4291` (merged `upstream/openwrt_native_build` `b2a4a7c`, 7 commits)
- `feeds/taskplan`: `d7e2370` (merged `upstream/openwrt_native_build` `58d4489`, 2 commits)
- `feeds/video`: `6f29a02` (merged `upstream/openwrt_native_build` `ecdcb8c`, 7 commits; removed superseded `700-meson-prefer-machine-file-python.patch`)
- `package/custom/luci-theme-argon`: `4403c4f` on `master` (merged `upstream/openwrt_native_build` `e64accb`, Argon 3.2.1 + accent contrast fix)

Personal identifier & secret audit: sanitized all incoming LAN IPs
(`192.168.2.x` -> `192.0.2.x`), local Gitea/feed URLs and personal domains
(`apk.example.invalid`), personal usernames (`desktop-user` / `example-user` /
`openwrt-feeds`), and host build/evidence paths (`/srv/openwrt-validation/...`,
`/home/example/...`) across `configs/`, `docs/`, `package/`, `GEMINI.md`, and
`scripts/tests/`. Verified zero leaked passwords, private keys, VLESS URIs,
tokens, LAN IPs, or personal paths in the root diff, commit messages, synced
feeds, and `luci-theme-argon` submodule (the only 3 `BEGIN PRIVATE KEY`
matches in added root lines are dummy mock strings in
`scripts/tests/test-native-{m2,pkg,seed}.py`).

| Check | Result |
| --- | --- |
| Personal marker & secret scan | Scanned full root diff vs `backup/pre-upstream-20261210`, all 7 synced feed/submodule histories, and all tracked files in `luci-theme-argon`; `0` leaked credentials, private keys, VLESS URIs, private LAN IPs, personal domains, or personal host paths (only 3 dummy test strings in `test-native-{m2,pkg,seed}.py` and upstream OpenWrt Hebrew DHCP example in `feeds/luci`) |
| Feed & submodule parity | All 6 synced feeds match `upstream/openwrt_native_build` byte-for-byte except public `README.md`/`README.en.md`; `package/custom/luci-theme-argon` matches `e64accb` byte-for-byte |
| Whitespace (`git diff --check`) | Checked full `sync/native-build-20261210` diff; `0` issues |
| `scripts/feeds update -i -a` & `install -a` | Exited 0; feed indexes regenerated cleanly |
| `scripts/audit-hotplug-merge.py` | Passed; 14/14 hotplug JSON classifications verified |
| `scripts/audit-feed-mirrors.py` | Verified zero package drift across all 6 synced feeds (only public `README.md`/`README.en.md` differ) |
| Targeted feature & native unit tests | `test-desktop-sessions.py` (8), `test-desktop-setup.py` (19), `test-desktop-audio.py` (3), `test-lan-apk-client.py` (10), `test-custom-package-updates.py` (58+1 skip), `test-luci-desktop-setup.js`, `test-native-image.py` (10), `test-native-m2.py` (25), `test-native-release.py` (8), `test-native-run.py` (6), `test-native-seed.py` (12) all passed |
| Host test suite (`python3 scripts/tests/run-host-tests.py -j4`, 92 scripts) | Inventory verified OK; 52 passed, 11 passed with skips, 17 skipped, 12 failed (down from 15 failed pre-sync; all 12 are unbuilt-tree host prerequisites or upstream native-branch test assertions matching `openwrt_native_build`: `apk`/`ucode`/`.config`/cross-toolchain prerequisites, `test-rtkit-desktop.py` `user@1000.service` `After=` expectation, `test-systemd-router-decoupling.py` legacy recipe patterns, and `test-router-audit.py`) |

Scope: local sanitized source synchronization across `openwrt-systemd-host`,
the six updated `feeds/*` repositories, and `package/custom/luci-theme-argon`
plus host unit and audit checks only. No firmware/package build, VM execution,
physical-router modification, APK feed publication, or remote push to GitHub
was performed.
