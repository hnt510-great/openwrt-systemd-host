# Gitea feed main synchronization, 2026-12-29

The Gitea root repository's `main` branch remains at `2b7ec8b054`,
already integrated into public `main` at `909790aea9`. The eight Git
feed repositories were then synchronized from their Gitea `main`
branches into the public GitHub repositories. Six feeds advanced; the
`routing` and `telephony` public branches already contained their Gitea
`main` revisions plus the existing public README commits.

| Feed | Public branch | Previous public | Synced public | Gitea `main` source |
| --- | --- | --- | --- | --- |
| packages | `master` | `736b7c18ca6ae44df49bd96eee0343a7583e6d30` | `73201c7f3b8f8b5e5e79cae95a467720178f7ce7` | `76f420ea7f08022c983c0c01a3b59aaa21421011` |
| luci | `master` | `b03b2f56e6101071a6f349d4e431cda0c04e5013` | `c0f4ce7139fb3d830f03070ef30b07f4244ec8c3` | `efbf236e5c9aa375bf5e725f817335aa297971a3` |
| video | `master` | `1b126c92e680072115f2ce69fc24319f477a7a4a` | `2698f7a86bbd29a7b579de7ac182f91ab59a1e26` | `8b0d6c5e4759f1bd9985c8f77cc27b62e297e368` |
| routing | `master` | `d731630dfe694f0a7f79aa3db5219a33e5b5e11d` | unchanged | `519acc39b13a55272937b13dee6c837c9dba1a8d` |
| passwall_packages | `main` | `cb7c9a4b4e43bf57c283f86d2f637d90d1b5f2c2` | `956c94640b929274065dafb81fc0b14e889b520f` | `b15a1c957dbc4e06e9239ca70fc573aebdfb7841` |
| passwall_luci | `main` | `8879e4eb9fa9245dd09f843c1c1d5d9ece6cfb80` | `7dac0a69ec6896c805cf1c0263e1d572fb18e35d` | `bacb391110155c12c2cc0287fd1caffca6537dd7` |
| telephony | `master` | `8204de91b7b8ef60e32a4ed0e0809778b0180b46` | unchanged | `fa3a5f0dc9ad04de19533f50de368a0a9c15ceab` |
| taskplan | `main` | `1a75b8a071a8ada009544a21ac3ac09612445cf9` | `b80a46b671c05d35533abd9462d3d4a964214bdc` | `d4d9289b83d4572a541686b71ee36e0ee3e92ca9` |

Ten Gitea merge commits were replayed with a `Gitea-source` trailer
while retaining author and committer identities, dates, messages and
attribution: two in `packages`, two in `luci`, one in `video`, two in
`passwall_packages`, two in `passwall_luci` and one in `taskplan`.
Eighty-two upstream feed commits retain their original IDs and ancestry
through the replayed merge commits. The upstream feed updates refresh
packages (including QEMU configure ordering and explicit feature
exclusion, FFmpeg ARM fix, libnvme, libopusenc, libvorbisidec,
domoticz, adblock, banip and adblock-fast), LuCI (including travelmate
and network encryption choices), video (including Venus protocol,
OpenCL headers and loader, and Mesa/libglvnd updates), PassWall
packages (smartdns and sing-box), PassWall LuCI (firewall rule
snapshot/restore and node handling updates) and taskplan (ddns-go
6.17.8 and release workflow), while retaining the native QEMU/FFmpeg,
Mesa/LLVM and PassWall adjustments. The incoming Gitea merge resolutions
preserve the existing public feed trees; their replayed trees match the
Gitea feed `main` trees.

Each synchronized public feed tree matches its Gitea `main` tree except
for the preserved top-level public `README.md` and `README.en.md` files,
and all six recorded feed patches replay to their manifest trees. The
incoming feed changes add no personal paths, private network addresses,
account names or device identifiers; contributor names, email addresses
and attribution headers remain unchanged. No submodules changed in this
update. The six synchronized feed branches were pushed to GitHub.

## Checks

The review covered feed commit messages, file contents, author metadata,
trailers and README preservation. Content parity against the Gitea feed
`main` trees was exact outside the public READMEs. The root static
checks `python3 -B scripts/tests/static_checks.py --base 34c19131b4`
and `git diff --check` passed, and the commit-gated host suite passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed;
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites,
device operations or APK publication ran for this sync.
