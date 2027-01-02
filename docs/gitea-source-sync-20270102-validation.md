# Native build source sync, 2027-01-02

This update integrates upstream Gitea work after `e84b07d23d` through
`934c55c0de` into public revision `34cf9cc185`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes one OpenWrt merge through `80e89d38d9`, the
small-flash MAC80211 debugfs default, configurable `ETHTOOL_NETLINK` selection
with DIMLIB packaging, the IPQ9574 2500BASE-X SGMII fix, the dnsmasq DHCP
probe cgroup fix and systemd rc scope retention, 7z 26.07, i915 and regulatory
firmware selection for the live installer with forced sysfs fallback disabled,
refreshed packages, LuCI and Passwall snapshots, GNOME Text Editor 51.1, the
amd64 ethtool and DIMLIB kernel review records, GNAT and multilib r3 releases,
and sandboxed shell checks with documentation lookup for the review service.

All 20 upstream commits in that range are new to the public branch: 9
OpenWrt commits retain their original IDs and ancestry through the replayed
merge `1dcd13cadf`, and 11 Gitea commits, including the upstream merge
`20d5170b4c`, retain author and committer identities, dates, messages and
attribution. Each Gitea commit has a `Gitea-source` trailer. The private
branch is outside public ancestry. `AGENTS.md` and `CLAUDE.md` remain
excluded, as do the pre-existing private account document and helper scripts,
and the project-specific `README.md` and `README.en.md` are preserved.
Public-only wording and layout in `scripts/tests/README.md` and the sanitized
example identifiers in `scripts/tests/installer_media.py` are retained while
taking the incoming changes; the other public-only entries in
`docs/README.md`, `docs/local-build.md`, `include/native-prep.mk`, `Makefile`,
`scripts/tests/README.md`, `scripts/tests/run-host-tests.py` and
`scripts/tests/test-native-run.py` remain unchanged. The incoming changes add
no personal paths, account names, private network addresses or device
identifiers; contributor names, email addresses and attribution headers
remain unchanged. No submodules changed in this sync.

## Matching source revisions

Four entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
The public GitHub feed repositories were synchronized to the matching
Gitea feed `main` revisions separately; see the
[feed sync record](gitea-feed-sync-20270102-validation.md). The video and
taskplan entries are unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `170d52703edf2c53406edd286eb26c37bf6afbbe` | `8bf69fc14af7792d2be3df1f0186aa15a3b0585c` | `4fae49209eb96fd67c590fb32bb348f827739b88` |
| luci | `edad81ff6e02ad4303cf60023ce2799be96b1207` | `3b38da922371de60473a113e95e598c2e892b6fa` | `bc69ced34fb90939ae0a6546fe4b17eb37012147` |
| passwall_packages | `3dbd5ed7947c55cd79f1f87324e1f90eedb6847d` | `f75272582961916eece508fea1864d372cec29de` | `7251eb0df87c1fab80d2b6edfa42bc07fe2729ff` |
| passwall_luci | `16e92a93511dbc362f78993f0aa08c38cfbea555` | `a00501422fba8abaf39cc8a5ecddda76bff5adda` | `c6815c796e1b18d9c9ed0fe39b970e3607042c48` |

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
  git -C "$dest" checkout --detach 170d52703edf2c53406edd286eb26c37bf6afbbe
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 4fae49209eb96fd67c590fb32bb348f827739b88
  printf 'Verified %s\n' "$dest"
)
```

Keep existing local changes separate. Once the verified checkouts are
in place under `feeds/`, use the [index-only update](local-build.md#feed-来源)
to preserve their contents.

## Static checks

The review covered outgoing commit messages and file contents across
intermediate revisions, author metadata, whitespace, changed files and
personal-identifier redaction. All six recorded feed patches replay to
their manifest trees. `python3 -B scripts/tests/static_checks.py --base
34cf9cc185` and `git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 63 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 13 tests. No builds, VM suites,
device operations or APK publication ran for this sync.
