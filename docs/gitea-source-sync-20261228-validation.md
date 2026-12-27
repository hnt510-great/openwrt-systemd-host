# Native build source sync, 2026-12-28

This update integrates upstream Gitea work after `0e39dd5c05` through
`3da51f1c36` into public revision `ad4d3e0e99`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes two OpenWrt merges through `b1a5dd519a` and
`1e7005674e`, Realtek DSA, PHY, ethernet, PSE and L3 updates (Teltonika
TSW202 port LEDs, Linksys LGS310MPC v2, Banana Pi BPi-RT2, TP-Link SG2210MP
v1, PIOLINK TiFRONT CS2310GX, flow-control, EEE, mirroring, static FDB move
actions, ageing, WRED and LAG fixes), mac80211 rt2x00 page_pool and
NAPI/GRO TX status work, Zyxel WSQ50 support and upgrade script hardening,
ath79 PCIe host reset, booke_wdt backports, gpio-regmap and mvebu fixes,
qualcommax CPR updates, airoha Gemtek RTD2 disabling, needrestart 1.1.0-r2
coverage, refreshed packages, LuCI and video snapshots, the Fedora GCC 16
toolchain bootstrap and package split with its validation guides, desktop
package fixes, and the x86/64 kernel reviews through `1e7005674e`.

All 73 upstream commits in that range are new to the public branch:
45 OpenWrt commits retain their original IDs and 28 Gitea commits,
including the upstream merges `4d03ac1810` and `024ca48cb0`, retain author
and committer identities, dates, messages and attribution. Each Gitea
commit has a `Gitea-source` trailer. The private branch is outside public
ancestry. Public example addresses, service names, CI environment hooks
and documentation are preserved; `AGENTS.md` and `CLAUDE.md` remain
excluded, as do the pre-existing private account document and helper
scripts. The incoming feed-branch commit was adapted to keep the public
GitHub feed mirrors and branches in `feeds.conf.default` and
`configs/github-source-repositories.json`, while recording both PassWall
merges in the feed manifest and updating the public documentation to the
GitHub branch model. The public generalized diagnostic-path matcher in
`scripts/native-batch-audit.py` was retained when adding GCC 16
`diagnostics/context.h` handling, and the new test uses `/home/example`
fixtures. The GCC 16 plan omits the private agent-guide link. The incoming
changes add no personal paths, account names, private network addresses or
device identifiers; contributor names, email addresses and attribution
headers remain unchanged. No submodules changed in this sync.

## Matching source revisions

Five entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `2505457bf207829676ba452f58695447a42d8adf` | `7814c6a8b1f1b2f6d7d0db88eec25ef570b9a72e` | `1c63dc72e9b270e8bda05b89b2401dfbb21da8c1` |
| luci | `28ad5ea43adf49915dfa33cd6c1722421c9addfc` | `3ea9f0062dc631e95dc06c8e11d3638fc5558a49` | `e84d1c770967bdc814bce36f98b45acf7b986173` |
| video | `dcc17f1e849233246aac8f3233e0a2e04213f993` | `9c6d086fdc3f01c82a4e672b066661c8f4fca1f9` | `47889f4fdb16ed83b7d9c477e5811183d41ceef9` |
| passwall_packages | `41ad6296c9fc754d91d9859bed47f266241934b1` | `78e0adc6c412c8efbc60d01bedd316629f098d23` | `692cb1c89e74413f3a88416a5cf6d58b5399a8e3` |
| passwall_luci | `4458257edd9a5a2c9dd6b2997d1dccd171aa240e` | `6a51f95ab385447a4a2d9d28c8c8449d7d2621da` | `1f14b89f2e90f2bff3e6da0e8560ba65a9ee0873` |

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
  git -C "$dest" checkout --detach 2505457bf207829676ba452f58695447a42d8adf
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 1c63dc72e9b270e8bda05b89b2401dfbb21da8c1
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
`python3 -B scripts/tests/static_checks.py --base ad4d3e0e99` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 10 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
