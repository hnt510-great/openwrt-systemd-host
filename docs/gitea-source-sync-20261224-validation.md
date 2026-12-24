# Native build source sync, 2026-12-24

This update integrates upstream Gitea work after `bc4830a433` through
`c6866c21cd` into public revision `d6a6a331e6`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes the OpenWrt merge through `6940081090`,
wifi-scripts iwinfo AICSemi radio support, qualcommax QCA PPE and EDMA
fixes, realtek DSA and MDIO updates, mpc85xx xz-compressed zImage sizing,
QPIC SPI-NAND quad-mode backports, turris-omnia status LED aliases,
netifd and firewall4 updates, refreshed feed snapshots with Argon
3.2.3-r2, libostree 2026.8 and passt 2026.12.23, the Linux 7.4 and
6.18.71 review, signed Kbuild tool payload fingerprints for amd64 reuse,
development payload tracking and incremental build input stabilization,
and configurable Gemini review settings in Jenkins.

All 38 upstream commits in that range are new to the public branch:
32 OpenWrt commits retain their original IDs and 6 Gitea commits,
including the upstream merge `cf4a8f1107`, retain author and committer
identities, dates, messages and attribution. Each Gitea commit has a
`Gitea-source` trailer. The private branch is outside public ancestry.
Public example addresses, service names, CI environment hooks and
documentation are preserved; `AGENTS.md` and `CLAUDE.md` remain excluded.
The incoming changes added a Jenkins controller LAN address in
`docs/lan-apk-feeds.md` and `scripts/tests/README.md`; both references
were redacted to the documentation example `192.0.2.119`. Contributor
names, email addresses and attribution headers remain unchanged.

The tracked `luci-theme-argon` submodule advances to public merge
`df6862d559707428f551ddb692662d1fe4005856`, the sanitized equivalent of
upstream `77b6ced71c` for Argon 3.2.3-r2. Its upstream Argon commit
`2480bac3c5` retains its original ID, and the merge carries a
`Gitea-source` trailer.

## Matching source revisions

Four entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `09f22a340fb63957c74b19448d2c81a55dac4af8` | `13b6181c7c96291111308a3dfef7fda755584431` | `8872188f62e1000a0887eb9ec3b2fd9837475f51` |
| video | `dcc17f1e849233246aac8f3233e0a2e04213f993` | `e2037929f1f733f6bce42822b756d15bed183eb0` | `d1b7471bd3daf1ccd194c691525befb716f23c04` |
| passwall_packages | `2aa6a1db882bc0d3d00d2a74d39c343b4dbcebbe` | `2883023dbcc01eba9947c436f585369e4457d2bb` | `67fd17c884a04aef0a98f2c2e9cae65e9c010add` |
| passwall_luci | `745dd761da5d6553a8eb757895e832ecceab9d8a` | `4b41429ff4aa0cee589f16b374e09853459a358b` | `e9a31c74740f8b2ab806a9f257fa5b2e5eab90be` |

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
  git -C "$dest" checkout --detach 09f22a340fb63957c74b19448d2c81a55dac4af8
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 8872188f62e1000a0887eb9ec3b2fd9837475f51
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
`python3 -B scripts/tests/static_checks.py --base d6a6a331e6` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 10 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
