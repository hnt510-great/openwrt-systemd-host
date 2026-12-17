# Native build source sync, 2026-12-17

The public tree at `c9c4091f2e` gained 57 commits from `openwrt_native_build`
between `23374fa9fd` and `cbc585e159`. The 41 OpenWrt commits keep their
original hashes. The other 16 preserve their author and committer identities,
timestamps, messages and attribution trailers, with a `Gitea-source` trailer
to identify the source revision. The private branch remains outside public
ancestry.

The public tree keeps its GitHub URLs and desktop setup integration.
[Jenkins status reporting](../scripts/tests/README.md#daily-pushes) uses
the configured Gitea repository and Jenkins build URL. The GitHub branch
does not require a Jenkins installation.

## Matching source revisions

Argon 3.2.2 release 2 at public commit `57af7e27c9` has the same tree as
source commit `b6edca4018`. The daed submodule is unchanged.

The GitHub feed branches were left unchanged. Five source revisions advanced
in the [snapshot manifest](../configs/feed-mirrors-snapshot.json).

| Feed | Base | Source revision |
| --- | --- | --- |
| packages | `6bf4706f4a` | `b7bdc69458` |
| luci | `936c3f4bc8` | `bfd2d6c7a5` |
| video | `55ed35b106` | `adf5322506` |
| passwall_packages | `aa4d4d7cc8` | `9e21c3959e` |
| passwall_luci | `bb0a007a77` | `df578a687a` |

To reproduce a feed, use a fresh checkout of its manifest `url` at the full
`base` commit. Apply the manifest `patch` once and compare the resulting
Git tree with `tree`. The source commit identifies the snapshot and may be
absent from GitHub. For example, run this from the main repository root
with an unused destination.

```sh
(
  set -eu
  root=$PWD
  dest=$(mktemp -d)/packages
  git clone --no-checkout https://github.com/openwrt/packages.git "$dest"
  git -C "$dest" checkout --detach 6bf4706f4a30c67df930b54a4a3c1d59bbba3d1e
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 608644d8526bad09df85512fd69e7015a75dfe5c
  printf 'Verified %s\n' "$dest"
)
```

Keep these checkouts separate from existing local changes. Once the matching
trees are in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

All six recovery patches, including taskplan, reproduced the recorded trees
in isolated Git indexes. The review covered outgoing messages and blobs across
intermediate commits, changed source syntax and whitespace, and Argon JavaScript
syntax. The test inventory lists 103 active scripts, including 63 for the
commit check. No test suites, builds, VMs, device operations or APK publication
were run for this sync.
