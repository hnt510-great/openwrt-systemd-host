# GitLab source synchronization validation (2026-12-05b)

Integrated GitLab main updates after `42f76760f6d96deca2912b98d7c4ba0733ae7d8b`
through `ee843ae213` onto the public tree on branch `sync/gitlab-20261205b`.
All 10 incoming non-merge commits (5 OpenWrt upstream commits, 5 local
integration commits) were replayed with individual provenance records
(`GitLab-source:` trailers). Original author names, email addresses, dates, and
`Signed-off-by` / `Co-Authored-By` trailers were preserved and verified against
GitLab. Private GitLab history is not a merge parent.

Major changes integrated include Zyxel XGS1930-28 support (`realtek`: new
`rtl9301_zyxel_xgs1930.dtsi` shared board design, RTL8218D PHY package nodes,
`rtl9301_zyxel_xgs1930-28.dts`, `rtl930x.mk` image definitions and
`platform.sh` upgrade entry), `airoha` AN7581 SerDes ports wired to the SCU PHY
provider, `generic` `ARM64_ERRATUM_2738461` kernel config addition, Sunshine
remote capture improvements (1024-frame minimum via client-specific
PipeWire-Pulse rule `50-sunshine-capture.conf`, KRdp preallocated capture
queue with allocation and mutexes kept out of the realtime callback) plus the
`desktop-audio` documentation pair, refreshed cumulative feed mirror snapshots
(`configs/feed-mirrors-snapshot.json`), and custom package recipe updates
(`gtk-vnc` 1.6.1, `libvte3` 0.84.3, `passt` 2026.12.04).

The two host test isolation fixes from `dfa8cc3c39` and `ee843ae213` were also
integrated, preventing host test scripts from touching real host XDG
directories, session D-Bus endpoints, or system syslog:

- `scripts/tests/test-desktop-sessions.py`: mocks `gdbus` by default and
  redirects the `desktop-user-stop` runtime dir to the temporary test
  directory in `DesktopSessionPluginsTest`. Previously
  `test_plasma_pre_start_and_stop_clean_compositor_and_seat_env` invoked the
  real host `gdbus` against `/run/user/1000/bus` and called
  `org.kde.Shutdown.logout`, logging out the host KDE Plasma session when
  running host tests on a KDE desktop.
- `scripts/tests/desktop-rdp-config.py`: isolates `HOME`/XDG/D-Bus env, stubs
  `gdbus`, and redirects `/run/user/$(id -u)` in `desktop-rdp-configure` to the
  temp dir.
- `scripts/tests/test-desktop-ime.py`: isolates `XDG_CONFIG_HOME` /
  `XDG_DATA_HOME` / D-Bus env and stubs `gdbus` when invoking
  `desktop-plasma-settings`.
- `scripts/tests/test-systemd-router-decoupling.py`: stubs `logger` in
  `test_virt_manager_validate_user_semantics` so negative validation cases do
  not spam the host journal.

Merge and conflict resolutions against public-only tree differences:

- `docs/desktop-audio-validation.md`: retained the public heading
  `# GNOME desktop audio validation`; the GitLab source heading
  `# Desktop audio validation` is a pre-existing public delta. All other added
  lines match upstream byte-for-byte.
- No cherry-pick conflicts occurred across all 10 replayed commits.

Personal identifier audit: none of the 10 incoming root commits or the 2
updated feed merges introduced private LAN IPs, personal paths, domains,
accounts, VM names, or boot IDs. The only path-like additions are the generic
XDG relative directories (`tmp / '.local/share'`) and the shell placeholder
`/run/user/$(id -u)`, both resolved to temporary test directories at runtime.
Author names, email addresses, and patch `From:` / `Signed-off-by:` /
`Co-Authored-By:` headers were preserved unmodified.

The two updated ignored `feeds/*` repositories were also merged locally
(`--no-ff`) and re-indexed with `./scripts/feeds update -i -a` and
`./scripts/feeds install -a`; the remaining six feeds had zero incoming
commits (`passwall_luci` `42c6d041`, `passwall_packages` `d96887a`, `routing`
`ea8633d`, `taskplan` `0368067`, `telephony` `fa3a5f0`, `video` `0738deb`):

- `feeds/luci`: `b3b5f24051` (merged `gitlab/master` `087b7079a7`, 19 commits)
- `feeds/packages`: `ffc698474` (merged `gitlab/master` `7c67d48cf`, 7 commits)

| Check | Result |
| --- | --- |
| Author attribution | All 10 replayed commits on `sync/gitlab-20261205b` match original author names, emails, dates, and `GitLab-source:` trailers (`0` mismatches) |
| Personal marker scan | Scanned all 10 replayed commit messages and added diff lines plus both updated feed merges; `0` leaked personal IPs, domains, paths, accounts, VM names, or boot IDs (author names and emails preserved per policy) |
| Content parity | 19 of 20 modified files in `main..sync/gitlab-20261205b` match `gitlab/main` byte-for-byte; the single differing file is the pre-existing public `docs/desktop-audio-validation.md` heading delta. Per-commit patch comparison shows only `index` blob-hash lines differ (expected under replay onto a different parent) |
| Whitespace (`git diff --check`) | Checked `main..sync/gitlab-20261205b`; `0` issues |
| `scripts/feeds update -i -a` & `install -a` | Exited 0; feed indexes regenerated cleanly |
| `scripts/audit-hotplug-merge.py` | Passed; 14/14 hotplug JSON classifications verified (root repo: `package/custom/sunshine/Makefile` install-rule change and the pre-existing upstream `qualcommax` `11-ath11k-caldata` change; `feeds/packages`: upstream `net/travelmate/files/25-travelmate.hotplug` change; `0` other feed hotplug changes) |
| `scripts/audit-feed-mirrors.py` | Ran to completion after the feed merges; verified zero package drift vs cumulative mirror snapshots across `feeds/luci`, `feeds/packages`, `feeds/taskplan`, and `feeds/video` (only pre-existing public `README.md`/`README.en.md` and anonymized `feeds/video` `700-meson-prefer-machine-file-python.patch` differ) |
| Host test suite (`python3 scripts/tests/run-host-tests.py`, 85 scripts) | 48 passed, 7 passed with skips, 15 skipped, 15 failed: identical to the pre-sync baseline. All 15 failures are the pre-existing unbuilt-tree / host-environment prerequisites (`elftools` module, `staging_dir/host/bin/apk`, `staging_dir/hostpkg/bin/ucode`, `staging_dir/toolchain-x86_64_gcc-14.4.0_glibc` cross-compiler, and `test-irqbalance-netdev-cpus.py`) plus `test-systemd-router-decoupling.py` (`xdg-desktop-portal` recipe `r7` vs toolchain rebuild ledger `r8`). The integrated isolation fixes introduced no new failures; `test-desktop-sessions.py`, `test-desktop-ime.py`, and `test-desktop-audio.py` pass |

Scope: local source synchronization across `openwrt-systemd-host` and the
active `feeds/*` repositories plus host unit checks only. No firmware/package
build, VM execution, physical-router modification, APK feed publication, or
remote push was performed.
