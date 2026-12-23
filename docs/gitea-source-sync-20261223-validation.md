# Native build source sync, 2026-12-23

This update integrates upstream Gitea work after `d642f10572` through
`bc4830a433` into public revision `b6222e62f5`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes the OpenWrt merge through `dad8b7a101`,
background DHCP probing and boot reload changes in dnsmasq, base-files
network availability helpers, MangoPi M28K support, rtl_otto DSA module
consolidation and fixes, the lantiq PCIe MSI PIC driver, iw EHT fixes,
expat and cmake updates, meson bindgen target fixes, refreshed feed
snapshots, D-Bus private ABI pinning, native APK release reservations, and
the Gemini review scope and timeout updates.

All 48 upstream commits in that range are new to the public branch:
40 OpenWrt commits retain their original IDs and 8 Gitea commits,
including the upstream merge `5002f4f48d`, retain author and committer
identities, dates, messages and attribution. Each Gitea commit has a
`Gitea-source` trailer. The private branch is outside public ancestry.
Public example addresses, service names, CI environment hooks and
documentation are preserved; `AGENTS.md` and `CLAUDE.md` remain excluded.
Previously published test addresses and paths (`192.0.2.0/24` VM networks,
`/home/example` paths and the `example-user` account) remain unchanged.
The incoming changes add no personal paths, account names, private network
addresses or device identifiers; contributor names, email addresses and
attribution headers remain unchanged.

The tracked `luci-theme-argon` submodule advances to public merge
`7eb740f532`, the sanitized equivalent of upstream `30a3b55e0c` for Argon
3.2.3. Its four upstream Argon commits retain their original IDs, and the
merge carries a `Gitea-source` trailer.

## Matching source revisions

Five entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `dbd6a3adaf41ffd69cfb17f7427e10d5efd60e48` | `188e70dd1cfd084346ec29300a84bb7ab879e2c7` | `4b79d365a2bbdd12c45acea7c33e3153caab07ad` |
| luci | `b014e845e02764842b309435002adaea60263940` | `def0d4322231426763aa9f68a8c89c9daac642fc` | `9d64332af5fbe22f0beeab902c722002da3ca97b` |
| video | `dcc17f1e849233246aac8f3233e0a2e04213f993` | `86c445a69c2aeec6dcc0fa0851636888768dbdad` | `dafcd0b26fc211a368593f7a1fb1460ae235f2d1` |
| passwall_packages | `2cf716e4682d31f7ec882c04a3f9bfcdcd6c9d8f` | `6d4c439bb8c10c77af19274ae634a9a39d45a4a1` | `f39715b5907e2eb4b1631b70a9e7b5451dcf6bed` |
| passwall_luci | `1a3ce4c003cbd1d1aa4234e98e22d79beb8cab09` | `ec52df23e360eef9c45a9ece2c41ab8f472a83d4` | `014e634fe1cb3c3fb770a6b4513b2a8d7ab42f87` |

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
  git -C "$dest" checkout --detach dbd6a3adaf41ffd69cfb17f7427e10d5efd60e48
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 4b79d365a2bbdd12c45acea7c33e3153caab07ad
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
`python3 -B scripts/tests/static_checks.py --base b6222e62f5` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 8 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
