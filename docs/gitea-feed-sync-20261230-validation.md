# Gitea feed main synchronization, 2026-12-30

The Gitea root repository's `main` branch remains at `42104e89ae`,
already integrated into public `main`. The eight Git feed repositories
were then synchronized from their Gitea `main` branches into the public
GitHub repositories. All eight feeds advanced.

| Feed | Public branch | Previous public | Synced public | Gitea `main` source |
| --- | --- | --- | --- | --- |
| packages | `master` | `73201c7f3b8f8b5e5e79cae95a467720178f7ce7` | `1ecbf57bddfd94a9d5612edc85618d836119c724` | `6965cfdb74d2ea11da03646df4678052c19e1325` |
| luci | `master` | `c0f4ce7139fb3d830f03070ef30b07f4244ec8c3` | `d0026ed83d5d8b1bc35719bf312c637dde74f2ec` | `621fbf243ff8fdcb9bbbd03c31d4e05766b88a00` |
| video | `master` | `2698f7a86bbd29a7b579de7ac182f91ab59a1e26` | `67bf419800e28bcd23188931dda2ebe797faf6d7` | `470dc7548dc97174d0bd83d9df081a658ab4ba1b` |
| routing | `master` | `d731630dfe694f0a7f79aa3db5219a33e5b5e11d` | `868e2c98a2e7bcd0352595da242fc947f93d1f22` | `7c13c4385f963d91d02cbecb8e1eb9de1e9df377` |
| passwall_packages | `main` | `956c94640b929274065dafb81fc0b14e889b520f` | `bc23cff29f29b91f34dbf65eea0ef6d3e601443d` | `e4d551b9999c22ddafcf7180e461ad47fc13e57e` |
| passwall_luci | `main` | `7dac0a69ec6896c805cf1c0263e1d572fb18e35d` | `b0cd04da8d057401ab1b3dea45ea76f53201a92e` | `c3277a93f2d741bbd8ad51a6127ff652c4ecbc91` |
| telephony | `master` | `8204de91b7b8ef60e32a4ed0e0809778b0180b46` | `a83efc51ce93558cdc41b5a35fe8ab7f04a668cc` | `bc45a4078d5ecd19506e6d83476fd09148de29e7` |
| taskplan | `main` | `b80a46b671c05d35533abd9462d3d4a964214bdc` | `f634d5cb6832f5e1635d3da681c275d78b560886` | `f9ca718aebe80768a679585e67a038432683cd62` |

Twenty-three Gitea commits were replayed with a `Gitea-source` trailer
while retaining author and committer identities, dates, messages and
attribution: nine in `packages`, three in `luci`, two in `video`, one in
`routing`, three in `telephony`, one in `taskplan`, three in
`passwall_packages` and one in `passwall_luci`. The four replayed Gitea
merge commits are `43db6267dfff`, `9cd7cd06ac05`, `5c70e2f30fab` and
`c3277a93f2d7`; the `luci` weblate merge `8e3056ce869b` retains its
original ID. One hundred fifty-seven upstream feed commits retain their
original IDs and ancestry through the replayed merge commits.

The upstream feed updates refresh packages (including minidlna, collectd,
OpenSSH 10.7_p2, gophish, crun, luajit, libmraa, podman, radicale3, gensio,
rsync, iozone, moreutils, liboping, hdparm, netatop, speexdsp, vips, fd,
mhz, beep, pigz, tailscale and sexpect), LuCI (including security and
permission fixes for dockerman, ocserv, qosify, weechat, openvpn routes,
radicale3, tailscale-community, ksmbd, aria2, uhttpd, ddns, tinyproxy and
statistics, plus translation updates), video (native graphics libraries
and Qt tools with consistent Qt and Weston provider selection),
routing (native dependencies for routing daemons and the cjdns
generator), telephony (native voice libraries and plugins, plus kamailio
6.0.9, test-version and 32-bit fixes), PassWall packages (native tools,
locked smartdns UI inputs, v2ray-geodata shared assets and xray-core
backup rules), PassWall LuCI (node selector rendering, cached node
switching and temporary UCI write avoidance) and taskplan (native Go
configuration inputs). The incoming Gitea merge resolutions preserve the
existing public feed trees; their replayed trees match the Gitea feed
`main` trees.

Each synchronized public feed tree matches its Gitea `main` tree except
for the preserved top-level public `README.md` and `README.en.md` files.
All six recorded feed patches replay to their manifest trees. The
incoming feed changes add no personal paths, private network addresses,
account names or device identifiers; contributor names, email addresses
and attribution headers remain unchanged. No submodules changed in this
update. All eight synchronized feed branches were pushed to GitHub.

## Checks

The review covered feed commit messages, file contents, author metadata,
trailers and README preservation. Content parity against the Gitea feed
`main` trees was exact outside the public READMEs; `git diff --check`
passed on every synchronized feed branch. The root static checks
`python3 -B scripts/tests/static_checks.py --base 58334480fb` and
`git diff --check` passed, and the commit-gated host suite passed with
62 passed, 3 passed with skips, 1 skipped and 0 failed;
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites,
device operations or APK publication ran for this sync.
