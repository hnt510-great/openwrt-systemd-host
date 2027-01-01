# Native build source sync, 2027-01-01

This update integrates upstream Gitea work after `25ef89f87a` through
`e84b07d23d` into public revision `502c27928b`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes two OpenWrt merges through `396cb9911d` and
`dc90bac4ce`, the VSC73xx reset and CPU-halt patches, lan969x MMC and QSPI
updates, mwifiex SDIO and AP fixes, ath79 AP83 support, dnsmasq hosts
directory and hostname updates, libunwind 1.10.0 with `udbg` split from
`ucode`, the wifi-scripts 160/320 MHz htmode fix, refreshed feed snapshots
with mdns-gate, cjdns and netdata and cpupower changes, the Fastfetch 2.74.0,
cargo-c-bin 0.10.29 and xorgproto 2026.2 updates, native coverage and kernel
review records, Qt/KDE QML build-order and resource-date fixes, sccache
0.18.0-r3 cache correctness patches, and incremental Ninja object reuse with
C/C++ build caching, tests, diagnostics and validation documentation.

All 92 upstream commits in that range are new to the public branch: 73
OpenWrt commits retain their original IDs and 19 Gitea commits, including
the upstream merges `ffcf5e1c75` and `30c49b93fe`, retain author and
committer identities, dates, messages and attribution. Each Gitea commit has
a `Gitea-source` trailer. The private branch is outside public ancestry.
`AGENTS.md` and `CLAUDE.md` remain excluded, as do the pre-existing private
account document and helper scripts, and the project-specific `README.md`
and `README.en.md` are preserved. Public-only wording, layout and test
entries in `docs/README.md`, `docs/local-build.md`, `include/native-prep.mk`,
`Makefile`, `scripts/tests/README.md`, `scripts/tests/run-host-tests.py` and
`scripts/tests/test-native-run.py` are retained while taking the incoming
changes. The incoming changes add no personal paths, account names, private
network addresses or device identifiers; contributor names, email addresses
and attribution headers remain unchanged. No submodules changed in this
sync.

## Matching source revisions

Five entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
The public GitHub feed repositories were synchronized to the matching
Gitea feed `main` revisions separately; see the
[feed sync record](gitea-feed-sync-20270101-validation.md). The taskplan
entry is unchanged.

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `239931a05db436c129b508d421ab9aa385953b01` | `866da55d2efc5828946f88f1c72d92331518939c` | `8765d76b9c285da5ae0ecbe3da006457d4820b5a` |
| luci | `9e20a76d20622946096bccacbe4557ddcc2adcd2` | `1184d67eea1298296e9dd02dd3d82a3a85ceb27c` | `536c2f270ab4865bbc2107438bae903862895b31` |
| video | `4089200dfcc0f7a0448a9b7e3900a250f0c020e2` | `e4e0659856b5905cfb8fc406145064e813b95221` | `c934b8e9a3bf57e418d2cf2214ef2f13a80f375a` |
| passwall_packages | `e44861ad311a8674732960b05ff7c4bd25985eec` | `d45d3b9781c5a2d6a4c33b7651c93611910b9e6d` | `f13da5acacd83ff007dd627da5270e538370904a` |
| passwall_luci | `b68d07151acf7ececda2e00194d337a77bdf3562` | `691cbb9d3654b480d5251ed5d19ec221f5ed3774` | `3bcc291b42b918ad6fd16952c80f5628d2f87b13` |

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
  git -C "$dest" checkout --detach 239931a05db436c129b508d421ab9aa385953b01
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = 8765d76b9c285da5ae0ecbe3da006457d4820b5a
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
502c27928b` and `git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 63 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
