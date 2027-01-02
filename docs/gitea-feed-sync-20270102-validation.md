# Gitea feed main synchronization, 2027-01-02

The Gitea root repository's `main` branch advanced through `934c55c0de`,
already integrated into public `main`. The eight Git feed repositories
were then synchronized from their Gitea `main` branches into the public
GitHub repositories. Four feeds advanced; video, routing, telephony and
taskplan remain at their previously synchronized revisions.

| Feed | Public branch | Previous public | Synced public | Gitea `main` source |
| --- | --- | --- | --- | --- |
| packages | `master` | `5ff584cd31085a0d74c3faf44bea068c809dc5a1` | `999959eb335e1fd0d1c6685959a2daed6e1a6253` | `8bf69fc14af7792d2be3df1f0186aa15a3b0585c` |
| luci | `master` | `b15773b0655a26985b9fccae5bec44f1463c6162` | `36e73322be47337fd4d437aeddd4ef34aa379531` | `3b38da922371de60473a113e95e598c2e892b6fa` |
| video | `master` | `1d7d0a77e58f581beb16e90e35aa3a4f3c89d02a` | `1d7d0a77e58f581beb16e90e35aa3a4f3c89d02a` | `e4e0659856b5905cfb8fc406145064e813b95221` |
| routing | `master` | `868e2c98a2e7bcd0352595da242fc947f93d1f22` | `868e2c98a2e7bcd0352595da242fc947f93d1f22` | `7c13c4385f963d91d02cbecb8e1eb9de1e9df377` |
| passwall_packages | `main` | `b707fea717b818db10d5c22d04dda7f9d5412687` | `569618552f51d4b0c19a736e4f6e71c061cace72` | `f75272582961916eece508fea1864d372cec29de` |
| passwall_luci | `main` | `0dc8dc90832df2783510845945a7dd8f99f60e62` | `fe700edf8a28262fe78bdb59317b574496948f6a` | `a00501422fba8abaf39cc8a5ecddda76bff5adda` |
| telephony | `master` | `a83efc51ce93558cdc41b5a35fe8ab7f04a668cc` | `a83efc51ce93558cdc41b5a35fe8ab7f04a668cc` | `bc45a4078d5ecd19506e6d83476fd09148de29e7` |
| taskplan | `main` | `f634d5cb6832f5e1635d3da681c275d78b560886` | `f634d5cb6832f5e1635d3da681c275d78b560886` | `f9ca718aebe80768a679585e67a038432683cd62` |

Four Gitea commits were replayed with a `Gitea-source` trailer while
retaining author and committer identities, dates, messages and
attribution: one in `packages`, one in `luci`, one in `passwall_packages`
and one in `passwall_luci`. The four replayed Gitea merge commits are
`8bf69fc14af7`, `3b38da922371`, `f75272582961` and `a00501422fba`.
Twenty-five upstream feed commits retain their original IDs and ancestry
through the replayed merge commits.

The upstream feed updates refresh packages (license corrections and SPDX
identifiers, mdns-gate 0.5.0), LuCI (Irish translation update and mdns-gate
0.5.0), Passwall packages (CI workflow update) and Passwall LuCI (Xray and
sing-box shunt rule validation and DNS blocking fixes, XHTTP support,
advanced settings tabs, Tailscale mark preservation, rule update logging and
core readiness waiting). The incoming Gitea merge resolutions preserve the
existing public feed trees; their replayed trees match the Gitea feed `main`
trees.

Each synchronized public feed tree matches its Gitea `main` tree except
for the preserved top-level public `README.md` and `README.en.md` files.
All six recorded feed patches replay to their manifest trees. The
incoming feed changes add no personal paths, private network addresses,
account names or device identifiers; contributor names, email addresses
and attribution headers remain unchanged. No submodules changed in this
update. All four updated feed branches were pushed to GitHub; the four
unchanged branches remain at the revisions recorded above.

## Checks

The review covered feed commit messages, file contents, author metadata,
trailers and README preservation. Content parity against the Gitea feed
`main` trees was exact outside the public READMEs; `git diff --check`
passed on every synchronized feed branch. The root static checks
`python3 -B scripts/tests/static_checks.py --base 34cf9cc185` and
`git diff --check` passed, and the commit-gated host suite passed with
63 passed, 3 passed with skips, 1 skipped and 0 failed;
`test-main-branch-ci.py` passed all 13 tests. No builds, VM suites,
device operations or APK publication ran for this sync.
