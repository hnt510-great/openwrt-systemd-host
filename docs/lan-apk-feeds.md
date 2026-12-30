# Native LAN APK feeds

Use the [native build](local-build.md) and the M16 coordinator in this checkout.
Publication, dry runs, allocation retries and rollback run entirely on the host.
Device checks and installation require separate authorization.

## Jenkins

In the optional Gitea deployment, Jenkins owns `/srv/openwrt-feeds`. The direct publication, dry-run
and rollback commands below apply only to a separate writable destination.
Use `--explain-publish` for local inspection of the production repository.

Before submitting a release candidate, confirm that its exact source commit
has landed on the protected Gitea branch `main`. For an
authorized source push on this host, run [`git push-and-wait`](../scripts/tests/README.md#daily-pushes).
Only `openwrt-ci` advances the protected branch after checks pass. Plain
`git push` returns before those checks finish. Source CI writes reports under
`/var/lib/openwrt-ci/checks/<full-commit-sha>/` and never requests publication.

Reuse the [same build workspace](local-build.md#复用同一套构建目录) across runs
and retries. Only a new frozen candidate requires a new `--vm-artifacts`
path. Freeze the APKs and media together. To resume validation or submission
of an existing candidate, verify its manifest and reuse that exact bundle.

```sh
candidate=/srv/openwrt-ci/incoming/$(git rev-parse --short HEAD)-$(date +%s)
python3 scripts/build-and-publish.py build-only --vm-artifacts "$candidate" -j16
sha256sum "$candidate/manifest.json"
readlink /srv/openwrt-feeds/public/active
```

Before submission, the local AI follows the [VM selection guide](vm-test-selection.md).
Review changes since the active release against the actual frozen packages and
media. Save the plan outside the bundle, using the manifest digest and the
active symlink target shown above. Preview the cases without starting a VM.

```sh
plan=logs/ai-native-current/vm-test-plan.json
python3 -B scripts/tests/run-host-tests.py --gate vm --frozen "$candidate" --plan "$plan" --list
./scripts/submit-candidate.sh "$candidate" --plan "$plan"
```

For a requested full run or uncertain coverage, submit with
`./scripts/submit-candidate.sh "$candidate" --all` instead. Omitting both
options also requests all applicable cases. The script refreshes the local
Gitea mirror using your Git credentials and stages a supplied plan separately
at `/srv/openwrt-ci/incoming/<name>.vm-test-plan.json`.
The mirror fetches Gitea `main`. Submission and the installed launcher both
require the candidate commit to be reachable from that branch. A commit
found only on a feed, on `ci/main` or on the old native branch is ineligible.

In [openwrt-release](http://127.0.0.1:8080/job/openwrt-release/), use **Build with
Parameters** and enter the printed directory name as `CANDIDATE`. **Starting this
job requests automatic publication after the VM gate passes.** The job runs the
installed launcher under `/opt/jenkins/openwrt`. Update that deployment when
changing plan support. The launcher copies the frozen files into a private
workspace and checks out the candidate commit for the test runner.

Jenkins rejects invalid plans. A missing plan, stale candidate digest or
changed baseline at selection time triggers all applicable cases. Every run
includes `network-smoke`. The gate blocks publication if a required result is
missing, skipped or failed. The launcher checks the [network evidence](vm-test-selection.md#网络测试的双机要求)
from the required guest pairs, including the forwarded TCP transfers when
the image enables rootless pasta. For a selected run the coordinator also verifies
that the active release still matches the tested baseline before publication.
The active release supplies the kernel upgrade fixture. Router builds do not
need an ISO. M16 verifies the same frozen batch and checks
repository dependencies and ABI before switching the active release.

Read `/var/lib/openwrt-ci/logs/<number>/summary.json` for the commit, digest,
selection decision, stages and commands. Compare the submitted
`vm-test-plan.json` when present with `vm/vm-tests/summary.json` for actual
coverage. See `environment.json`, the stage logs and JUnit XML for failures.

### Controller job definitions

The controller loads [release.groovy](../scripts/jenkins-release.groovy) and
[push.groovy](../scripts/jenkins-push.groovy) from `$JENKINS_HOME/init.groovy.d`.
Keep one copy of each job definition there. The host's account bootstrap is
separate. Both definitions read their sandboxed pipelines from
`/opt/jenkins/openwrt` and replace the parameter definitions in one save.
The release job has one `CANDIDATE` field. The source job has `CI_REF` and
`CI_SHA`. Check the job configurations after updating the controller. Each
should have one `ParametersDefinitionProperty` and disallow concurrent builds.
The push script also registers the polling timer at startup. Replaying that
timer block on a running controller would add a second poller.

Install [jenkins-review.groovy](../scripts/jenkins-review.groovy) separately
as `$JENKINS_HOME/init.groovy.d/review.groovy` after installing the trusted
[review helper and queue worker](../scripts/tests/README.md#daily-pushes).
The hook creates [openwrt-review-settings](http://192.0.2.119:8080/job/openwrt-review-settings/).
Use **Build with Parameters** there to change the prompt or reasoning effort.
The settings job runs on this host as Jenkins and atomically saves
`$JENKINS_HOME/openwrt-review-settings.json` outside the watched queue directory.
Resetting removes the override. The helper supplies both the form defaults
and the runtime values. Keep the source and release job parameters unchanged.

This hook checks completed
`openwrt-ci` builds every ten seconds. It matches the archived summary,
build number, candidate SHA and base SHA before attaching the background
Gemini report. It updates the build description and preserves the CI result.
Loading this hook again replaces its own timer. It does not schedule builds.

## Choose an operation

| Goal | Entry point | Effect |
| --- | --- | --- |
| Build only | `python3 scripts/build-and-publish.py build-only -j16 V=s` | Builds the selected profile. Can reserve a kernel generation. |
| Inspect existing outputs | `./scripts/publish-changed-feeds.sh --explain-publish` | Reads the selection and history without staging or running the solver. |
| Validate existing outputs | `./scripts/publish-changed-feeds.sh --dry-run` | Prepares and checks both views locally. Leaves the active batch unchanged. |
| Build and validate | `./scripts/build-and-publish.sh --dry-run -j16` | Runs a build first. Can reserve a kernel generation. |

The shell wrappers default to **publication** when invoked without a preview
or inspection option. Running `python3 scripts/build-and-publish.py` without
a mode also requests publication of existing outputs. Check the
[release criteria](publication-readiness.md) before authorizing a change.

## Publishing from a source checkout

This checkout reads the LAN feed address and destination from
`configs/lan-apk-feeds.json`. For another server, pass your URL and writable
destination in a separate file via `--config FILE`. A new installation
needs the native build outputs and signing keys. The host reads local files and ignores
old `upgrade_preflight` settings, including when hashing publication policy.
No installed router, LAN address, staging web server or device credentials
are required.

```json
{
  "base_url": "http://apk.example.invalid:8088",
  "destination": "/srv/openwrt-feeds"
}
```

For existing signed outputs, start with the read-only explanation.

```sh
./scripts/build-and-publish.sh --explain-publish
./scripts/publish-changed-feeds.sh --explain-publish --package netifd
./scripts/publish-changed-feeds.sh --explain-publish --artifacts /path/to/frozen-bundle
```

Both wrappers and `python3 scripts/native-release.py` use the same native
entry point. The JSON includes input hashes, active batch, per-view coverage,
actions and package details. Compare `local_sha256`, `history_sha256` and
`selected_sha256`. An incremental carry-over can have no local producer.
`--package` filters only the details. Exit 0 means the checked selection
is clear, 1 means blocked and 2 means missing or unstable evidence. Check
`blockers`, `missing_inputs` and `unchecked` before proceeding. The report
neither approves changes nor replaces the full repository checks.

## Native kernel inputs

With `CONFIG_NATIVE_AMD64_KERNEL=y`, the standard workflow selects the
[common amd64 kernel](native-kernel-m12.md) in
`$(NATIVE_WORK_DIR)/kernel-amd64`. The image, binary, base, modules and
headers go to the kernel channel. Firmware, GRUB and the `kmod` command
remain available separately. The active userspace view retires individual
`kmod-*` configurations and obsolete consumers only after checking for
replacements. Previously signed releases remain available for rollback.

Profiles using schema 2 use the signed batch under `$(NATIVE_WORK_DIR)/kernel`.
An explicit `NATIVE_KERNEL_MANIFEST` takes precedence. Keep the complete
adjacent `assets/` directory with a v2 manifest for offline verification.
Run `scripts/native-release.py build-only --explain-kernel` before allocation.
Migrating v1 preserves the recorded fingerprint. Changed phase rules or tool
digests can require a new sequence. Never edit the published manifest to force reuse.

<a id="native-m10-publishing"></a>
## Native publication

The [M16 coordinator](native-build-m16-plan.md) freezes the unified signed
repository, producer ledger and kernel manifest. Under `.upgrade-publish.lock`
it verifies the frozen bytes, checks both views against all published batches,
including inactive ones, and validates the kernel group and ELF/ucode ABI.
It uses an empty APK root, both signed file indexes and `--no-network` to
solve each identity in both views separately, including retained image and
headers trackers. Installed files cannot satisfy missing dependencies.
The [ELF audit](elf-abi-upgrades.md#build-and-publication) checks each
solution's userspace libraries, GNU versions, strong imports and symbol types.
An older request may retain existing failures only when the same requirements
already fail in the active batch. The result reports affected paths in
`retained_abi_incompatibilities`. New failures block the batch.

A dry run removes the staged views without activation or a release receipt.
Allow space for both complete views. Staged APKs are isolated from the live
files so that a failed write cannot change a retained release.
An unchanged run also leaves the active batch in place. For a changed batch
the coordinator rechecks the files, policy, ledger, history and aliases, writes
a private mode 0600 schema 2 receipt under `<destination>/upgrade-receipts/`
and switches `public/active` once for both views. The result reports
`repository_checks=passed` and `preflight=not_run`. Neither publication nor
rollback inspects a device. See [M16 validation](native-build-m16-validation.md)
and [device checks](apk-upgrade-preflight.md).

### Publish an authorized batch

For production in the Gitea deployment, follow the [Jenkins workflow](#jenkins).
For a separate writable destination, after a successful preview publish
existing outputs with `./scripts/publish-changed-feeds.sh` only when authorized.
For a combined build and publication, `./scripts/build-and-publish.sh -j16`
also builds media. The [rolling option](incremental-build-acceleration-validation.md)
skips media generation.

For exact-image validation, use the existing workspace and give only the
frozen bundle a new, unused path. Check that candidate before submission.

```sh
python3 scripts/build-and-publish.py build-only --vm-artifacts /path/to/new-bundle -j16
./scripts/publish-changed-feeds.sh --artifacts /path/to/new-bundle --dry-run
```

Record the hashes and [VM results](incremental-build-acceleration-validation.md#vm-validation).
After authorization, publish that exact bundle with
`./scripts/publish-changed-feeds.sh --artifacts /path/to/new-bundle`.
The coordinator revalidates the bundle before switching the active batch.

### Same-version rebuilds

Inspect same-version conflicts before allocating releases.
Keep the original signed bytes for unchanged packages in a separate candidate.
Changed content needs a new identity. See the
[allocation workflow](apk-rebuild-release.md) for `--allocate-rebuilds`,
digest-bound approvals and recovery. Use `make rebuild-targets NATIVE_REBUILD_PACKAGES='PACKAGE …'`
for a targeted rebuild.

### Serving and device upgrades

The standard endpoints under the configured `base_url` are
`/current/native/packages.adb` and `/kernel-upgrades/packages.adb`.
Check both indexes and download changed APKs over HTTP after promotion.

Device upgrades require separate authorization.
Check [existing base package constraints](base-files-upgrade.md) first.
For routers retaining a pre-amd64 kernel, including a rescue entry, complete
the [one-time loader migration](native-kernel-m12.md#legacy-module-loader)
before upgrading the device to the split `ubox` package.

For LAN serving, adapt the example `configs/native-apk-feeds.nginx.conf`
and `lan-apk-feeds.service` to the server address, allowed clients, service
user and destination. Serve only the active APKs and signed indexes. The
native example denies HTTP access to staging. Check the destination's
SELinux labels and verify the served bytes after an authorized promotion.

A device administrator can configure `base_url` and `repositories=native`
on the device and run `sudo lan-apk-feeds-sync`. Check the installed world,
retained kernels and [upgrade simulation](apk-upgrade-preflight.md) separately.
Use an active APK cache for the managed transaction. Feed publication,
device configuration and installation each require authorization.

### Authorized rollback

Keep `public/current` and `public/kernel-upgrades` as managed links through
`public/active`. Only the coordinator changes the active batch.
To restore a previously published feed batch, pass
`--rollback native-RELEASE_ID` to `publish-changed-feeds.sh` with the
recorded release ID. The host checks the two signed snapshots, their file
digests and the frozen manifest against the private receipt. Old schema 1
receipts retain their baseline requirement and are read locally. Rollback
does not free an APK identity or change any device.

### Retaining reviewed development rebuilds

When a local experiment produced a different signed APK under a published
version, first establish which bytes the release should ship. To ship the
local change, allocate a new version. To keep the existing release, record
only the reviewed pairs in `$NATIVE_WORK_DIR/retain-published.json`
(`build_dir/native/retain-published.json` by default). This optional local
file maps each exact APK filename to the two full lowercase SHA-256 digests
of the signed files. For example, replace both placeholders before use.

```json
{
  "example-1-r1.apk": {
    "local": "<SHA-256 of the local signed APK>",
    "published": "<SHA-256 of the active current/native APK>"
  }
}
```

The coordinator reads this file for workspace publication and frozen VM
artifacts. It never adds entries automatically. A match requires the exact
local bytes, the active feed's manifest and the signed published file.
Kernel and UAPI inputs are excluded. A new local digest or version follows
the normal publication checks. A changed or missing published original
stops the selection. Remove obsolete entries after a version change.

With selections enabled, a full release runs the same package graph as
`world` through `rolling-packages`, then runs `make images` against the
isolated signed candidate. The image and ISO use the same index as the
frozen release. The development repository and M2 remain intact. Ordinary
local builds and already frozen `--artifacts` keep their original inputs.
Use `./scripts/publish-changed-feeds.sh --dry-run` for local validation of
existing outputs. `build-and-publish.sh --dry-run` still runs the build.
An existing frozen bundle keeps its exact signed bytes, without new local
retention rules or automatic ADB stream substitution.

## Release records

See [M16 validation](native-build-m16-validation.md) for the current checks.
[Earlier native batches](archive/release/native-publications.md) and
[the per-feed implementation](archive/release/per-feed-publication.md) are archived.
