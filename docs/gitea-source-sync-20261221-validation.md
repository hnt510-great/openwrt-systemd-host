# Native build source sync, 2026-12-21

This update integrates upstream Gitea work after `f264bcd6c1` through
`e6b2d6047f` into public revision `b7ace5e674`. It includes the
`openwrt_native_build` merge `0f0c2daf40` and subsequent development on
`main`: main-branch CI gating, OpenWrt upstream merges through
`56161168d7`, Linux 7.3.10, glibc 2.44 kernel floor and split releases,
APK transaction recovery, native package rebuild reuse, feed snapshots,
and custom package updates including passt, fastfetch, appstream and
librsvg.

The 125 upstream commits in that range include 15 Gitea `main` commits
already represented publicly on this branch, which are not duplicated.
The public tree gains 110 commits: 87 OpenWrt commits retain their
original IDs and 23 Gitea commits, including the three upstream merges,
retain author and committer identities, dates, messages and attribution.
Each Gitea commit has a `Gitea-source` trailer. The private branch is
outside public ancestry. Public example addresses, service names, CI
environment hooks and documentation are preserved; `AGENTS.md` and
`CLAUDE.md` remain excluded. The incoming changes add no personal paths,
account names, private network addresses or device identifiers;
contributor names, email addresses and attribution headers remain
unchanged.

## Matching source revisions

Five entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories and submodules unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `d8be63e2a51dd803886486011e8b2a98a50c4c6a` | `b64877cc231c766264b4698bd60d4c2f00123e49` | `dc4da7a442f422e34fec9b7aa31094fd9b071524` |
| luci | `357a6d4fcd0d9d4dddf75ade177e8756d01c2493` | `188000b34a68d08e9d709da66274ce9981aff9ee` | `7c04438f0fe3eea411dfe174348e9a6c63847b6a` |
| video | `55ed35b106afe87ce287fc5362509460d395a80f` | `c802c93e25a4dc32f79124d6cf23126b66f2518f` | `fe9183d368a478bd9664d77f951bda5fdba81f86` |
| passwall_packages | `bebbcc24c9d6b2736763d0b35f478ca294d4d52c` | `6ed3e8c9b63a454547dc967f86889f08a1a6f6b6` | `8f4a83658f4292d50b614ed08e9ae5d8a607db1f` |
| passwall_luci | `a84a571facfba3fa0f7eed96639e5069d40f2be7` | `4ae3c75b4e74aeee30205bb3e8018c278f10be8b` | `087cf4351181737d2aabaa86930752d9c0e05ec2` |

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
  git -C "$dest" checkout --detach d8be63e2a51dd803886486011e8b2a98a50c4c6a
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = dc4da7a442f422e34fec9b7aa31094fd9b071524
  printf 'Verified %s\n' "$dest"
)
```

Keep existing local changes separate. Once the verified checkouts are
in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

The review covered outgoing commit messages and file contents across
intermediate revisions, author metadata, whitespace, changed files and
personal-identifier redaction. All six recovery patches parse. The
source commit records that they replay to the recorded trees.
`python3 -B scripts/tests/static_checks.py --base b7ace5e674`,
`git diff --check`, `test-main-branch-ci.py`, `test-vm-helpers.py`,
`test-vm-runner.py` and the native package input tests passed.
No builds, VM suites, device operations or APK publication ran for this
sync.
