# Native build source sync, 2026-12-19b

This update integrates 34 commits from `openwrt_native_build` after
`f5ba310b92` through `f264bcd6c1` into public revision `552c2bb5f7`.
It includes the host-only needrestart scanner, M17 planning documents,
packages, LuCI and PassWall feed snapshots, custom package updates,
shared VM test console work and OpenWrt realtek, qualcommax, dnsmasq,
zram-swap and toolchain updates.

The 26 OpenWrt commits retain their original IDs. The eight Gitea
commits, including the upstream merge, retain author and committer
identities, dates, messages and attribution. Each has a `Gitea-source`
trailer. The public history excludes the private branch. The existing
public example addresses in the kernel upgrade console and the public
edits in the needrestart validation record and test guide are preserved.
The incoming changes add no personal paths, account names, private
network addresses or device identifiers; contributor names, email
addresses and attribution headers remain unchanged.

## Matching source revisions

Four entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
This sync leaves the separate GitHub feed repositories and submodules unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `581b933afaa3da3819d1859b93f9f70aa49a0927` | `ccf333e82a3c2849cbf9a6afe50deb04b85a9f48` | `5dfad51ea7b0eae2755b6c452c0cdf85890c1137` |
| luci | `1210823bb4b42fa326b9301ba5552866099a3c8a` | `edfa6a2fee1c6996c9965ebb4ec48ae21d8b152a` | `83e1b3fa03ec53e6f967b09101346ab90bd0f49a` |
| passwall_packages | `bebbcc24c9d6b2736763d0b35f478ca294d4d52c` | `cce0fd1f3f894c6eeb6ba064e46320ea12b8a75e` | `1ef7cda9957d2392d71ef419c5a50688c9abb2ed` |
| passwall_luci | `311ca339ca3aed036e148b6222e7c6a815bac5a8` | `db5eba9eb82eee5cd670be7115706df057e31d4d` | `b6c62644553ae9f0cee226978c49a7fa261715b0` |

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
  git -C "$dest" checkout --detach 581b933afaa3da3819d1859b93f9f70aa49a0927
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 5dfad51ea7b0eae2755b6c452c0cdf85890c1137
  printf 'Verified %s\n' "$dest"
)
```

Keep existing local changes separate. Once the verified checkouts are
in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

The review covered outgoing commit messages and file contents across
intermediate revisions, author metadata, whitespace, changed files and
personal-identifier redaction. All six recovery patches parse; the
source commit records that they replay to the recorded trees.
`python3 -B scripts/tests/static_checks.py --base 552c2bb5f7`,
`git diff --check`, `test-vm-helpers.py`, `test-vm-runner.py` and the
LuCI needrestart JavaScript test passed. No builds, VM suites, device
operations or APK publication ran for this sync.
