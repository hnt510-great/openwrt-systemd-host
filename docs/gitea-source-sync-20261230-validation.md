# Native build source sync, 2026-12-30

This update integrates upstream Gitea work after `2b7ec8b054` through
`42104e89ae` into public revision `58334480fb`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes one OpenWrt merge through `218fac3ebf`,
Linux 6.18.69 through 6.18.71, siflower SF21 PCIe and XGMAC DMA fixes,
Realtek DSA/PCS flower rule, LAG, broadcast trap and DAC calibration
updates, apm821xx EMAC phylink conversion, ath79 Archer-C and TL-WDR4900
LED/variant updates, mediatek ZBT-Z8102AX V2 eMMC support, firewall4
updates, the mwifiex SD8887 firmware-ready delay, qualcommax EAP650-Wall
v1 and WN-DAX5400QR support with LED, partition and cmdline fixes,
ipq-wifi updates, the mv88e6xxx default CPU port fix, the wifi-scripts
`iwregget` ucode utility, lantiq Vigor 2860 USB LED and VBUS supplies,
VRX320 TC RX buffer invalidation, plus the full x86/64 native repository
baseline, plan, manifest and validation records, optional kernel module
configs and external module builds, cgif, libimagequant and trousers
recipes, cgif 0.5.4 and SourceForge project archive tracking, the native
Linux tools recipe, refreshed feed snapshots, bootstrap and package
dependency fixes with the native repository build record, and 235 native
APK revision reservations with the GNAT and multilib follow-ups.

All 50 upstream commits in that range are new to the public branch: 40
OpenWrt commits retain their original IDs and 10 Gitea commits, including
the upstream merge `f4f5d3dc6d`, retain author and committer identities,
dates, messages and attribution. Each Gitea commit has a `Gitea-source`
trailer. The private branch is outside public ancestry. Public example
addresses, service names, CI environment hooks and documentation are
preserved; `AGENTS.md` and `CLAUDE.md` remain excluded, as do the
pre-existing private account document and helper scripts. The public
`docs/README.md`, `configs/custom-package-updates.json`,
`include/native-prep.mk` and `scripts/tests/run-host-tests.py` keep their
public-only entries while taking the incoming changes. The incoming
changes add no personal paths, account names, private network addresses or
device identifiers; contributor names, email addresses and attribution
headers remain unchanged. No submodules changed in this sync.

## Matching source revisions

Six entries changed in the [feed manifest](../configs/feed-mirrors-snapshot.json).
The public GitHub feed repositories were synchronized to the matching
Gitea feed `main` revisions separately; see the
[feed sync record](gitea-feed-sync-20261230-validation.md).

| Feed | Base | Source revision | Resulting tree |
| --- | --- | --- | --- |
| packages | `52336aab4fe15139f90f136de9e1debe5df53ede` | `6965cfdb74d2ea11da03646df4678052c19e1325` | `c66d7ed29aaab587fba48b3aebe0b9c30ce869bf` |
| luci | `ff50f328bfa7de48669c3605274138ad77923eb0` | `621fbf243ff8fdcb9bbbd03c31d4e05766b88a00` | `420febc3b40f6a131883d4de754fa25cd1e5dc6b` |
| video | `c8482fac2429a5b62d396ca66b49cd43214a115e` | `470dc7548dc97174d0bd83d9df081a658ab4ba1b` | `095da841ee1814faaf0c64deef83983960286992` |
| taskplan | `f3f42f9a91f5bf78accbeb2b98c0d8b41a94631e` | `f9ca718aebe80768a679585e67a038432683cd62` | `1e6c6cb1068c5c6945e62d6d9ddc197b2d79670d` |
| passwall_packages | `dbfcde844f84613eb6af24fbc4d59623bb5cbd6b` | `e4d551b9999c22ddafcf7180e461ad47fc13e57e` | `a87340754e2052cfa5427ea3b829bbc7e507f4d3` |
| passwall_luci | `0a520028e8e6a7927bfb5414b47a71b17f5fdd53` | `c3277a93f2d741bbd8ad51a6127ff652c4ecbc91` | `8456f7ca7f87a7fc598b48f825464cc2d070660d` |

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
  git -C "$dest" checkout --detach 52336aab4fe15139f90f136de9e1debe5df53ede
  git -C "$dest" apply --index --whitespace=nowarn "$root/patches/feeds/0056-packages-local-snapshot.patch"
  test "$(git -C "$dest" write-tree)" = c66d7ed29aaab587fba48b3aebe0b9c30ce869bf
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
`python3 -B scripts/tests/static_checks.py --base 58334480fb` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
