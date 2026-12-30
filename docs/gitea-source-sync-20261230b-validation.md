# Native build source sync, 2026-12-30b

This update integrates upstream Gitea work after `42104e89ae` through
`25ef89f87a` into public revision `56166a1d7e`. The upstream
`openwrt_native_build` branch remains at `0f0c2daf40`; this range continues
on Gitea `main` and contains a documentation update clarifying reuse of the
native build workspace across runs, retries and frozen candidates in
`GEMINI.md`, the build and validation guides and the test guide.

The single upstream commit in that range is new to the public branch and
retains its author and committer identities, dates, message and attribution.
It has a `Gitea-source` trailer. The private branch is outside public
ancestry. `AGENTS.md` and `CLAUDE.md` remain excluded, and the project-specific
`README.md` and `README.en.md` are preserved. Public-only wording in
`GEMINI.md`, `docs/README.md`, `docs/local-build.md`, `docs/lan-apk-feeds.md`,
`docs/native-build-m16-validation.md`, `docs/native-gcc16-plan.md` and
`scripts/tests/README.md` is retained while taking the incoming changes.
The incoming `GEMINI.md` update drops the validation evidence-path example
and adds the workspace reuse guidance. No personal paths, account names,
private network addresses or device identifiers are added; contributor
names, email addresses and attribution headers remain unchanged. No
submodules changed in this sync.

## Matching source revisions

No feed manifest entries or submodules changed in this sync. The eight Gitea
feed `main` branches remain at the revisions already integrated and
synchronized earlier on 2026-12-30; the feed revisions in the
[previous record](gitea-source-sync-20261230-validation.md#matching-source-revisions)
remain current, and the GitHub feed repositories with their top-level public
READMEs are unchanged. See the [feed sync record](gitea-feed-sync-20261230-validation.md)
for the public feed branch revisions.

## Static checks

The review covered outgoing commit messages and file contents, author
metadata, whitespace, changed files and personal-identifier redaction.
`python3 -B scripts/tests/static_checks.py --base 56166a1d7e` and
`git diff --check` passed. The commit-gated host suite
`python3 -B scripts/tests/run-host-tests.py --gate commit -j4` passed
with 62 passed, 3 passed with skips, 1 skipped and 0 failed.
`test-main-branch-ci.py` passed all 11 tests. No builds, VM suites, device
operations or APK publication ran for this sync.
