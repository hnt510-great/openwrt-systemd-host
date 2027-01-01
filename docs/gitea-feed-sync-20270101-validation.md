# Gitea feed main synchronization, 2027-01-01

The Gitea root repository's `main` branch advanced through `e84b07d23d`,
already integrated into public `main`. The eight Git feed repositories
were then synchronized from their Gitea `main` branches into the public
GitHub repositories. Five feeds advanced; routing, telephony and taskplan
remain at their previously synchronized revisions.

| Feed | Public branch | Previous public | Synced public | Gitea `main` source |
| --- | --- | --- | --- | --- |
| packages | `master` | `1ecbf57bddfd94a9d5612edc85618d836119c724` | `5ff584cd31085a0d74c3faf44bea068c809dc5a1` | `866da55d2efc5828946f88f1c72d92331518939c` |
| luci | `master` | `d0026ed83d5d8b1bc35719bf312c637dde74f2ec` | `b15773b0655a26985b9fccae5bec44f1463c6162` | `1184d67eea1298296e9dd02dd3d82a3a85ceb27c` |
| video | `master` | `67bf419800e28bcd23188931dda2ebe797faf6d7` | `1d7d0a77e58f581beb16e90e35aa3a4f3c89d02a` | `e4e0659856b5905cfb8fc406145064e813b95221` |
| routing | `master` | `868e2c98a2e7bcd0352595da242fc947f93d1f22` | `868e2c98a2e7bcd0352595da242fc947f93d1f22` | `7c13c4385f963d91d02cbecb8e1eb9de1e9df377` |
| passwall_packages | `main` | `bc23cff29f29b91f34dbf65eea0ef6d3e601443d` | `b707fea717b818db10d5c22d04dda7f9d5412687` | `d45d3b9781c5a2d6a4c33b7651c93611910b9e6d` |
| passwall_luci | `main` | `b0cd04da8d057401ab1b3dea45ea76f53201a92e` | `0dc8dc90832df2783510845945a7dd8f99f60e62` | `691cbb9d3654b480d5251ed5d19ec221f5ed3774` |
| telephony | `master` | `a83efc51ce93558cdc41b5a35fe8ab7f04a668cc` | `a83efc51ce93558cdc41b5a35fe8ab7f04a668cc` | `bc45a4078d5ecd19506e6d83476fd09148de29e7` |
| taskplan | `main` | `f634d5cb6832f5e1635d3da681c275d78b560886` | `f634d5cb6832f5e1635d3da681c275d78b560886` | `f9ca718aebe80768a679585e67a038432683cd62` |

Thirteen Gitea commits were replayed with a `Gitea-source` trailer
while retaining author and committer identities, dates, messages and
attribution: three in `packages`, two in `luci`, four in `video`, two in
`passwall_packages` and two in `passwall_luci`. The nine replayed Gitea
merge commits are `22c57dc5caac`, `866da55d2efc`, `fa8059276944`,
`1184d67eea12`, `9a0a92733a07`, `46cc37b446c7`, `d45d3b9781c5`,
`b9afd38f363d` and `691cbb9d3654`. Sixty-seven upstream feed commits
retain their original IDs and ancestry through the replayed merge
commits.

The upstream feed updates refresh packages (including openvpn management
socket support, wireguard-endpoint-log, mdns-gate, netdata and cpupower
retirement, openblas, dmapd, pciutils, picocom, openldap, python-passlib,
ffmpeg and ddns-scripts), LuCI (including adblock-fast fixes, luci-base
form and network handling, the AmneziaWG protocol, the mdns-gate
application, cjdns JavaScript conversion and theme updates), video
(sdl3 libwayland dependency and qt6quick QML type ordering and resource
dates), PassWall packages (v2ray-geoip and v2ray-geosite updates, smartdns
48.5.20261230, xray-core 26.12.31, sing-box 1.14.13 and CI workflow
updates) and PassWall LuCI (nftables reload leak protection, subscription
link parsing, Xray outbound migration, SmartDNS TTL handling, HAProxy
configuration, DHCP hosts permissions, core update fixes and the 27.1.1
bump). The incoming Gitea merge resolutions preserve the existing public
feed trees; their replayed trees match the Gitea feed `main` trees.

Each synchronized public feed tree matches its Gitea `main` tree except
for the preserved top-level public `README.md` and `README.en.md` files.
All six recorded feed patches replay to their manifest trees. The
incoming feed changes add no personal paths, private network addresses,
account names or device identifiers; contributor names, email addresses
and attribution headers remain unchanged. No submodules changed in this
update. All five updated feed branches were pushed to GitHub; the three
unchanged branches remain at the revisions recorded above.

## Checks

The review covered feed commit messages, file contents, author metadata,
trailers and README preservation. Content parity against the Gitea feed
`main` trees was exact outside the public READMEs; `git diff --check`
passed on every synchronized feed branch. The root static checks
`python3 -B scripts/tests/static_checks.py --base 502c27928b` and
`git diff --check` passed, and the commit-gated host suite passed with
63 passed, 3 passed with skips, 1 skipped and 0 failed;
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites,
device operations or APK publication ran for this sync.
