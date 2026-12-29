# Native build source sync, 2026-12-29

This update integrates upstream Gitea work after `3da51f1c36` through
`2b7ec8b054` into public revision `34c19131b4`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes two OpenWrt merges through `30e256f721` and
`1a0bec5ae6`, Lantiq VRX320 PCIe EP and PTM TC drivers with DrayTek
Vigor 2860ac support and the VRX320/VRX318 VDSL variants, Realtek PCS
SerDes separation, DSA L3/PIE/TC routing refactoring with IPv4 and IPv6
flower templates, debugfs and gateway retry handling, RTL839x EEE and
RTL83xx flow-control fixes, RTL93xx RMA flooding and LAG hashing,
qualcommax QCA PPE flow/shaping and EDMA shutdown updates, mediatek
filogic EMI loading, the hostapd BTM PMKSA backport, netifd `id` support,
wireguard-tools host route and watchdog updates, Linux 7.2 linux-atm
tools, uqmi, mac80211/ath11k shared Atheros options, mwlwifi firmware
removal, mvebu Turris MOX firmware and PCIe/PSE backports, plus the
Fedora GCC 16 toolchain receipt and version-pin work, the full x86-64
native GCC profile, GCC add-on packaging rules, Gemini review input
escaping, full-profile artifact and VM checks, FreeRDP 3.35.1, refreshed
packages, LuCI, video, taskplan and PassWall snapshots, and the x86/64
kernel reviews through `30e256f721` and `1a0bec5ae6`.

All 103 upstream commits in that range are new to the public branch:
90 OpenWrt commits retain their original IDs and 13 Gitea commits,
including the upstream merges `deedbb29d6` and `dd2c53a90d`, retain
author and committer identities, dates, messages and attribution. Each
Gitea commit has a `Gitea-source` trailer. The private branch is outside
public ancestry. Public example addresses, service names, CI environment
hooks and documentation are preserved; `AGENTS.md` and `CLAUDE.md` remain
excluded, as do the pre-existing private account document and helper
scripts. The Gitea merge resolutions retain the generation- and
variant-scoped Module.symvers paths, hostapd r11, netifd r4 and
wireguard-tools r8, and normalize whitespace in the new Lantiq sources.
The full-profile documentation removes the private host wording, while
the public Gitea confirmation row and the public GitHub/Gitea feed and
test workflow wording are retained alongside the new escaping and
full-profile sections. The incoming changes add no personal paths,
account names, private network addresses or device identifiers;
contributor names, email addresses and attribution headers remain
unchanged. No submodules changed in this sync.

## Matching source revisions

Six entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `7e5bbc818d7d6e7a3f51c2a4e82b1477cd79f1de` | `76f420ea7f08022c983c0c01a3b59aaa21421011` | `dd5f90ae3c570f02b173724854343d7d59e76ccf` |
| luci | `1db0ae9141363f166bcca188f8cbf3d4cce9a7d8` | `efbf236e5c9aa375bf5e725f817335aa297971a3` | `d36b3e53906bbcde9a50cd746811e7156d3d94ac` |
| video | `c8482fac2429a5b62d396ca66b49cd43214a115e` | `8b0d6c5e4759f1bd9985c8f77cc27b62e297e368` | `75321cf57921985d84b59866b04fb401ebb12a2e` |
| taskplan | `f3f42f9a91f5bf78accbeb2b98c0d8b41a94631e` | `d4d9289b83d4572a541686b71ee36e0ee3e92ca9` | `083df3b95dc7d30ed91d6f064854f482918e38f0` |
| passwall_packages | `dbfcde844f84613eb6af24fbc4d59623bb5cbd6b` | `b15a1c957dbc4e06e9239ca70fc573aebdfb7841` | `bc38c3879455f74f9d71dafbb71347ec93813f6f` |
| passwall_luci | `1d248b9247e73462f8d692c3e2b812e9f0d9cf27` | `bacb391110155c12c2cc0287fd1caffca6537dd7` | `29f5190564292e6c58313afb6e43c5f883327e0a` |

The source revision may be absent from the public mirror. To reproduce
any manifest entry, clone its `url` into a fresh directory, check out the
full `base` and apply the listed `patch` once. Compare the resulting Git
tree with `tree`. For example, run this from the main repository root.

```sh
(
  set -eu
  root=$PWD
  dest=$(mktemp -d)/packages
  git clone --no-checkout https://github.com/openwrt/packages.git "$dest"
  git -C "$dest" checkout --detach 7e5bbc818d7d6e7a3f51c2a4e82b1477cd79f1de
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = dd5f90ae3c570f02b173724854343d7d59e76ccf
  printf 'Verified %s\n' "$dest"
)
```

Keep existing local changes separate. Once the verified checkouts are
in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

The review covered outgoing commit messages and file contents across
intermediate revisions, author metadata, whitespace, changed files and
personal-identifier redaction. All seven recovery patches parse.
`python3 -B scripts/tests/static_checks.py --base 34c19131b4` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
