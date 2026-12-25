# Native build source sync, 2026-12-25

This update integrates upstream Gitea work after `c6866c21cd` through
`0e39dd5c05` into public revision `e63f34d5ba`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes the OpenWrt merge through `204b548ec5`,
Realtek DSA, PHY and ethernet fixes including the 802.1ad provider port
roles, the Microchip LAN9696x fan controller backport and tactical-1000
thermal fan changes, Siflower BPI-RV2 build and PCIe fixes, wifi-scripts
iwinfo QCA6006 support, the r8101 `strscpy()` fix for Linux 7.2 and later,
linux-atm debug tool meta packages, refreshed packages, LuCI and PassWall
LuCI snapshots with glib2-gir 2.90.3, the x86 and r8101 kernel review
through `204b548ec5`, and the native GCC 16 toolchain upgrade plan.

All 24 upstream commits in that range are new to the public branch:
20 OpenWrt commits retain their original IDs and 4 Gitea commits,
including the upstream merge `93af89488b`, retain author and committer
identities, dates, messages and attribution. Each Gitea commit has a
`Gitea-source` trailer. The private branch is outside public ancestry.
Public example addresses, service names, CI environment hooks and
documentation are preserved; `AGENTS.md` and `CLAUDE.md` remain excluded.
The incoming changes add no personal paths, account names, private network
addresses or device identifiers; contributor names, email addresses and
attribution headers remain unchanged. The existing public wording in
`docs/README.md` is preserved alongside the new GCC 16 plan link. No
submodules changed in this sync.

## Matching source revisions

Three entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `58bf5fea64eb187bb616ee52ac44763f4a480886` | `1dcd17baaa0cc4c38f52a7626ff2496f405aa691` | `9cbbb900c47850373aa72f03ab50dc3942156eaa` |
| luci | `ac46e145d209df3fe499ce20b815fdf01b37bcb1` | `29a7a3b048ce9a3b0c7fe526158274822d826027` | `2216e25d7ca5922816fd0f9087634ed565957676` |
| passwall_luci | `c6f8a8a3133b1cea3cee21dc50fe01595614cbb4` | `6de07d23bd129b352f15efbb8ed43febf82434e7` | `b360e0aa6851a5064b76f52bbc167286bbae7e40` |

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
  git -C "$dest" checkout --detach 58bf5fea64eb187bb616ee52ac44763f4a480886
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 9cbbb900c47850373aa72f03ab50dc3942156eaa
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
`python3 -B scripts/tests/static_checks.py --base e63f34d5ba` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 10 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
