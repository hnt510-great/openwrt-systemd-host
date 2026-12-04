# GitLab source synchronization validation (2026-12-05)

Integrated GitLab main updates after `d92751db7133708985db2edabeb97a138684c6e3`
through `42f76760f6d96deca2912b98d7c4ba0733ae7d8b` onto the public tree on
branch `sync/gitlab-20261205`. All 175 incoming non-merge commits (152 OpenWrt
upstream commits across three upstream merges `d289dd375f`, `68745eefbb`, and
`01f477a833`, plus 23 local integration commits) were replayed with individual
provenance records (`GitLab-source:` trailers). Original author names, email
addresses, dates, and `Signed-off-by` / `Co-Authored-By` trailers were
preserved and verified against GitLab. Private GitLab history is not a merge
parent.

Major changes integrated include mainline Linux 7.3.7 update and ported 6.18
DRM/HDMI/DMA-BUF module hacks (`7.3`), KDE Plasma 6.8.4 + `kirigami-addons`
1.16.2 and 20 custom package recipe updates (`evolution-data-server`,
`fastfetch`, `fcitx5*`, `freerdp`, `gjs`, `gnome-shell`, `google-chrome-bin`,
`libime`, `libtpms`, `mutter`, `node-bin`, `ovmf-bin`, `pipewire`, `tpm2-tss`),
`libcanberra` tdb event cache and `libibus` native host linker fixes, decoupled
`glibc-distro-compat`/`glibc-gconv`/`glibc-getent` releases, `ipkg-remove` APK
package-name matching (`scripts/tests/test-ipkg-remove.py`), hardened rebuild
allocation for derived versions (`scripts/allocate-rebuild-releases.py`) plus
the 2026-12-01 toolchain-generation and 2026-12-04 publication rebuild ledgers,
refreshed cumulative feed mirror snapshots (`configs/feed-mirrors-snapshot.json`,
`patches/feeds/0056..0058`), and upstream target/package updates (`apk`
`libuclient` backend, `base-files` `/usr/lib/profile.d` migration and RSTP LAN
bridge default, `dnsmasq` CVE fixes & `--hostsdir`, `hostapd`, `netifd`,
`ubus`, `unetd` PQC key support, `mac80211` `rtw89` USB & `ath12k` calibration,
`toolchain/gcc` ext-dce backports, `kernel` 6.18.65/6.18.66 & DMA-BUF/HDMI/DRM
modules, `realtek`, `airoha`, `qualcommax`, `qualcommbe`, `bcm27xx`, `bcm53xx`,
`ath79`, `mediatek`, `rockchip`).

Merge and conflict resolutions against public-only tree differences and
upstream merges:

- `package/custom/luci-theme-argon` (`51911d8baf`, `8a398926c7`): kept the
  public submodule gitlink at `9e263d988b7be4d6319442f297f4105871e12808`
  because `9c672c6017df0a2429fc38a2815e0e8a8dba5923` and
  `dc589fc6867b567161d139ea5738df338e136a71` are not present on the public
  GitHub remote.
- Upstream merge `d289dd375f` conflict resolutions adopted during replay:
  `package/utils/busybox/Makefile` (`3f94513f11`, `PKG_RELEASE:=19`),
  `package/network/services/dnsmasq/Makefile` (`cdc3827a7b`, `d61504b463`,
  `7e7770d865`, `PKG_RELEASE:=19`), `package/system/apk/Makefile` (`c38dbc941b`,
  `PKG_RELEASE:=21` retaining `PROVIDES:=apk openwrt-kernel-policy`),
  `package/network/services/hostapd/Makefile` (`5fb8f35f60`,
  `PKG_RELEASE:=12`), `include/toplevel.mk` & `package/kernel/linux/Makefile`
  (`ec619a6d71`), and `include/rootfs.mk` (`593f84bb75`).
- `scripts/tests/run-host-tests.py`: registered newly added
  `test-ipkg-remove.py` under `HOST_SUITES['publish']` so the host test
  inventory guard passes cleanly.
- Personal identifier audit: none of the 175 incoming root commits or 5 updated
  feed merges introduced private LAN IPs, personal paths, domains, accounts, VM
  names, or boot IDs (upstream commit `ad380bb8a4` retains generic U-Boot TFTP
  example addresses `192.168.2.254`/`192.168.2.100`, and upstream `feeds/luci`
  retains generic DHCP/IPsec placeholder examples `192.168.2.1`). Author names,
  email addresses, and patch `From:` / `Signed-off-by:` / `Co-Authored-By:`
  headers were preserved unmodified.

The five updated ignored `feeds/*` repositories were also merged locally
(`--no-ff`) and re-indexed with `./scripts/feeds update -i -a` and
`./scripts/feeds install -a`; `feeds/routing` (`2ae1f6d`), `feeds/taskplan`
(`8417a64`), and `feeds/telephony` (`5dbc0e9`) had zero incoming commits:

- `feeds/luci`: `0979ca6df2` (merged `gitlab/master` `f63acf5e84`, 92 commits)
- `feeds/packages`: `cd551a4cf` (merged `gitlab/master` `cbd25cc7a`, 86 commits;
  resolved `lang/python/python3/Makefile` in favor of upstream `d8a1dd76b` and
  local `684bcd921` matching `gitlab/master`)
- `feeds/passwall_luci`: `1469b958` (merged `gitlab/main` `42c6d041`, 17
  commits)
- `feeds/passwall_packages`: `923cbb6` (merged `gitlab/main` `d96887a`, 8
  commits)
- `feeds/video`: `6d927d5` (merged `gitlab/master` `0738deb`, 26 commits)

| Check | Result |
| --- | --- |
| Author attribution | All 175 replayed commits on `sync/gitlab-20261205` match original author names, emails, dates, and `GitLab-source:` trailers (`0` mismatches) |
| Personal marker scan | Scanned all 175 replayed commit messages and added diff lines plus all 5 updated feed merges; `0` leaked personal IPs, domains, paths, accounts, VM names, or boot IDs (author names and emails preserved per policy) |
| Content parity | All 1,642 modified files in `main..sync/gitlab-20261205` (excluding `run-host-tests.py` and this validation doc) match `gitlab/main` byte-for-byte; the 164 differing files vs `gitlab/main` before public test registration are confined to pre-existing public deltas (including public `package/custom/luci-theme-argon` gitlink) |
| Whitespace (`git diff --check`) | Checked `main..sync/gitlab-20261205`; `0` issues in local commits (2 trailing blank lines at EOF in upstream `realtek` files `upgrade_dualboot_rtl9607c.sh` and `rtl960x.mk`) |
| `scripts/feeds update -i -a` & `install -a` | Exited 0; feed indexes regenerated cleanly |
| `scripts/audit-hotplug-merge.py` | Passed; 14/14 hotplug JSON classifications verified (1 upstream `qualcommax` `11-ath11k-caldata` change flagged; 0 feed hotplug changes) |
| `scripts/audit-feed-mirrors.py` | Verified zero package drift vs cumulative mirror snapshots across `feeds/luci`, `feeds/packages`, `feeds/taskplan`, and `feeds/video` (only pre-existing public `README.md`/`README.en.md` and anonymized `feeds/video` `700-meson-prefer-machine-file-python.patch` differ) |
| Host test suite (`python3 scripts/tests/run-host-tests.py`, 85 scripts) | 48 passed, 7 passed with skips, 15 skipped (including new `test-ipkg-remove.py` without built host `apk`), 15 failed: the 14 pre-existing unbuilt-tree / host-environment prerequisites (`elftools`, `staging_dir/host/bin/apk`, `staging_dir/hostpkg/bin/ucode`, cross-compiler toolchain, and `test-irqbalance-netdev-cpus.py`) plus `test-systemd-router-decoupling.py` (`xdg-desktop-portal` recipe `r7` vs toolchain rebuild ledger `r8` from `be32e2b9a9`). Newly updated runnable tests (`test-custom-package-updates.py` 59 tests, `test-mainline-kernel-updates.py` 20 tests) passed |

Scope: local source synchronization across `openwrt-systemd-host` and the
active `feeds/*` repositories plus host unit checks only. No firmware/package
build, VM execution, physical-router modification, APK feed publication, or
remote push was performed.
