# Native build source sync, 2026-12-22b

This update integrates upstream Gitea work after `50e7d4aa12` through
`d642f10572` into public revision `997656b8d6`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and includes the documentation refresh, advisory Gemini
review queue and worker, Jenkins review hook, documentation-only review
skip, and related CI documentation.

All 7 upstream commits in that range are new to the public branch and
retain author and committer identities, dates, messages and attribution.
Each Gitea commit has a `Gitea-source` trailer. The private branch is
outside public ancestry. Public example addresses, service names, CI
environment hooks and documentation are preserved; `AGENTS.md` and
`CLAUDE.md` remain excluded. The docs refresh reintroduced a personal
validation-host path in `docs/distrobox-validation.md`; it was redacted to
the existing `/srv/openwrt-validation` location. Contributor names, email
addresses and attribution headers remain unchanged.

## Matching source revisions

No feed manifest entries or submodules changed in this sync. The five feed
revisions recorded in the [previous record](gitea-source-sync-20261222-validation.md#matching-source-revisions)
remain current. The GitHub feed repositories are unchanged.

## Static checks

The review covered outgoing commit messages and file contents across
intermediate revisions, author metadata, whitespace, changed files and
personal-identifier redaction. `python3 -B scripts/tests/static_checks.py
--base 997656b8d6` and `git diff --check` passed. The commit-gated host
suite `python3 -B scripts/tests/run-host-tests.py --gate commit -j4`
passed with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 8 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
