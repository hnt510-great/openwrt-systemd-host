# Native build source sync, 2026-12-19

This update integrates 77 commits from `openwrt_native_build` after
`cbc585e159` through `f5ba310b92` into public revision `5944e3e726`.
It includes native package and kernel cache changes, VM scheduling,
TCP forwarding fixes and rootless Podman service isolation.

The 46 OpenWrt commits retain their original IDs. The 31 Gitea commits
retain author and committer identities, dates, messages and attribution.
Each has a `Gitea-source` trailer. The public history excludes the private
branch. The kernel upgrade console keeps the public example addresses
and supports the new `--lan-port` option.

## Matching source revisions

Three entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories and submodules unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `0eb88549aa` | `45a99a256f` | `3503462ad6` |
| luci | `1ff45b066a` | `18448687d3` | `5f35a1cb89` |
| passwall_luci | `3eb36ed795` | `dacc6d73c4` | `cfe22651fd` |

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
  git -C "$dest" checkout --detach 0eb88549aab255624684f2dafbfe97ad4035dfe2
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 3503462ad64a87853895e9dda3c245c2a8a70ea0
  printf 'Verified %s\n' "$dest"
)
```

Keep existing local changes separate. Once the verified checkouts are
in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

All six recovery patches reproduced the recorded trees in isolated Git
indexes. The review covered outgoing commit messages and file contents
across intermediate revisions, author metadata, whitespace, changed
Python, shell, Ucode, Perl and JSON files, and patch parsing.
No builds, test suites, VMs or device operations ran for this sync.
