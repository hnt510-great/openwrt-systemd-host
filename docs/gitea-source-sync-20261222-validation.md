# Native build source sync, 2026-12-22

This update integrates upstream Gitea work after `e6b2d6047f` through
`50e7d4aa12` into public revision `3e0cbaa54e`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`, already merged
publicly on 2026-12-21; this range continues on Gitea `main` and includes
the OpenWrt upstream merge through `4c9b8b49c4`, the x86/64 Linux 7.4 port
and flowtable teardown fix, per-series amd64 generation numbers, the
gen_init_cpio helper audit, decoupled userspace UAPI header updates,
Intel Bluetooth firmware aliases, refreshed feed snapshots and Argon
3.2.2-r3.

All 37 upstream commits in that range are new to the public branch:
28 OpenWrt commits retain their original IDs and 9 Gitea commits,
including the upstream merge `5058bc3de7`, retain author and committer
identities, dates, messages and attribution. Each Gitea commit has a
`Gitea-source` trailer. The private branch is outside public ancestry.
Public example addresses, service names, CI environment hooks and
documentation are preserved; `AGENTS.md` and `CLAUDE.md` remain excluded.
The incoming changes add no personal paths, account names, private
network addresses or device identifiers; contributor names, email
addresses and attribution headers remain unchanged.

The tracked `luci-theme-argon` submodule advances to public merge
`4fad994985`, the sanitized equivalent of upstream `cccf0784a6` for
Argon 3.2.2-r3. Its eight upstream Argon commits retain their original
IDs, and the merge carries a `Gitea-source` trailer.

## Matching source revisions

Five entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `a5f51165695e871400e9c436d97facd8d19137a5` | `82d2540b9be115e49928f408b009754af15e18fd` | `bf04348638054eb8679b3d061a8931bc871897ba` |
| luci | `363c31d557c3503867f769f4b711115b7ca5ac38` | `f36dfb176e986c0648f8bbdb0b4eead921cf245d` | `c2e350659dda63d429ad03fdd236c3bf8533b7f8` |
| video | `8bdd129485b718a7a9534e0e153c62facb1a0ed4` | `b94549dd79987b9119f0e5e84e95183298d1e429` | `b66b0147533768dbc7565c7e9fb685de8e5d303e` |
| passwall_packages | `c64fa3fe4454989e709855d18fd2a4392351fdf5` | `c29c90d8ebab0b76fb147f38625c59190af7946b` | `5eac3dd2d228a4596330d171beaf82c5991155e7` |
| passwall_luci | `77225adbcf38815b608e4698add8855477fc960f` | `a326e04bc379011be570bbc207ff39d814d7e1dd` | `59a79561f03d74a2e6125ccb4ba944cae81d9fde` |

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
  git -C "$dest" checkout --detach a5f51165695e871400e9c436d97facd8d19137a5
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = bf04348638054eb8679b3d061a8931bc871897ba
  printf 'Verified %s\n' "$dest"
)
```

Keep existing local changes separate. Once the verified checkouts are
in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

The review covered outgoing commit messages and file contents across
intermediate revisions, author metadata, whitespace, changed files and
personal-identifier redaction. All six recovery patches parse.
`python3 -B scripts/tests/static_checks.py --base 3e0cbaa54e` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed. The
modified native suites `test-native-amd64.py`, `test-native-m14.py`,
`test-native-m15.py`, `test-native-image.py` and
`test-native-package-inputs.py` passed; `test-native-release.py` passed
with 12 artifact-dependent skips. The remaining cases in
`test-native-root.py` and `test-native-seed.py` expect a built
`build_dir/native-host` apk and fail without it in this source-only
checkout. No builds, VM suites, device operations or APK publication ran
for this sync.
