# Gitea feed main synchronization, 2026-12-28

The Gitea root repository's `main` branch remains at `3da51f1c36`,
already integrated into public `main` at `e2f7eab546`. The eight Git
feed repositories were then synchronized from their Gitea `main`
branches into the public GitHub repositories. Six feeds advanced; the
`telephony` and `taskplan` public branches already contained their Gitea
`main` revisions plus the existing public README commits.

| Feed | Public branch | Previous public | Synced public | Gitea `main` source |
| --- | --- | --- | --- | --- |
| packages | `master` | `697bc3dea9` | `736b7c18ca` | `7814c6a8b1` |
| luci | `master` | `e06a82a334` | `b03b2f56e6` | `3ea9f0062d` |
| video | `master` | `0e827fbd6a` | `1b126c92e6` | `9c6d086fdc` |
| routing | `master` | `ee8dc3a` | `d731630dfe` | `519acc39b1` |
| passwall_packages | `main` | `b94f2f6` | `cb7c9a4b4e` | `78e0adc6c4` |
| passwall_luci | `main` | `3a1b2bb4` | `8879e4eb9f` | `6a51f95ab3` |
| telephony | `master` | `8204de9` | unchanged | `fa3a5f0dc9` |
| taskplan | `main` | `1a75b8a` | unchanged | `58d44892a9` |

Seventy-one Gitea commits were replayed with a `Gitea-source` trailer
while retaining author and committer identities, dates, messages and
attribution: 34 in `packages`, 10 in `luci`, 7 in `video`, 8 in
`passwall_packages` and 12 in `passwall_luci`. Upstream feed commits
retain their original IDs and ancestry through the replayed merge
commits. The public `routing` branch merged upstream `main` through
`519acc39b13a`, and the PassWall branch-migration merge commits were
preserved without importing private branch history into public ancestry.

Each synchronized public feed tree matches its Gitea `main` tree except
for the preserved top-level public `README.md` and `README.en.md` files.
The incoming feed changes add no personal paths, private network
addresses, account names or device identifiers; contributor names,
email addresses and attribution headers remain unchanged. No submodules
changed in this update.

## Checks

The review covered feed commit messages, file contents, author metadata,
trailers and README preservation. Content parity against the Gitea feed
`main` trees was exact outside the public READMEs. The root static checks
`python3 -B scripts/tests/static_checks.py --base e2f7eab546` and
`git diff --check` passed, and the commit-gated host suite passed with
62 passed, 3 passed with skips, 1 skipped and 0 failed. No builds, VM
suites, device operations or APK publication ran for this sync.
