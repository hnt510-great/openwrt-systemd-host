# Local LAN APK feeds

## Publishing from a source checkout

This checkout uses the LAN feed address and destination shown below in
`configs/lan-apk-feeds.json`. For another server, pass your own URL and
writable destination in `--config FILE`. A new installation needs only the native
build outputs and its signing keys. The host reads local files and ignores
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

The [2026-12-16 validation record](native-build-incremental-20261216.md) covers
incremental build decisions, router and desktop VM tests, and verification of
the signed feeds against a frozen native bundle.

The standard endpoints under the configured `base_url` are
`/current/native/packages.adb` and `/kernel-upgrades/packages.adb`.
Check both indexes and download changed APKs over HTTP after promotion.

```sh
python3 scripts/build-and-publish.py build-only --vm-artifacts /path/to/new-bundle -j16
./scripts/publish-changed-feeds.sh --artifacts /path/to/new-bundle --dry-run
./scripts/publish-changed-feeds.sh --artifacts /path/to/new-bundle
```

For rolling publication use `./scripts/build-and-publish.sh --rolling -j16`.
For existing outputs use `./scripts/publish-changed-feeds.sh --dry-run`
before promotion. Inspect same-version conflicts before allocating releases.
Keep the original signed bytes for unchanged packages in a separate candidate.
Changed content needs a new identity. See the
[allocation workflow](apk-rebuild-release.md) for `--allocate-rebuilds`,
digest-bound approvals and recovery. Use `make rebuild-targets NATIVE_REBUILD_PACKAGES='PACKAGE …'`
for a targeted rebuild. Device upgrades require separate authorization.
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

### Native first-release validation

On 2026-12-07 the build host published `7.3.8-92-openwrt` as batch
`native-tnr4jpwi`. The frozen ISO passed a fresh offline installation
with 1,526 packages and guest DHCP, LuCI HTTPS and SSH checks. The
physical router fetched both signed indexes, and its coordinated
upgrade simulation passed with zero changes. After the confirmed LAN
DNS and source change, nginx recorded HTTP 200 for the router's
`colrm-2.42.2-r1.apk` download. The package count moved from 1,526 to
1,527, the command returned the expected output, and the kernel remained
at generation 92. The succeeding release is the baseline-upgrade test
candidate.

### Native GCC kernel publication on 2026-12-10

Batch `native-f1uy0gne` advanced the feed from generation 94 to 95. The
physical router passed the upgrade simulation while running generation 93
and subsequently booted `7.3.8-95-openwrt`. The release coordinator verified
both signed indexes before promotion, and their HTTP-served copies matched
the published hashes. [Build and physical boot record](native-kernel-build-plan.md#第-95-代正式发布与实机启动2026-12-10)

### Native upstream-sync publication on 2026-12-10

Batch `native-h6v1dh0s` published the OpenWrt, packages and Passwall LuCI
sync as `7.3.8-96-openwrt`. The SPI patch removal and TPM TIS package split
required one Track 1 build with 304 signed APKs and 278 kmods. Both
revision retries reused that generation. The M2 inputs, LLVM and Rust
build stamps and 50 toolchain APK identities matched the pre-build state.

The kernel sequence also invalidated the GRUB PC, EFI and userspace build
stamps. Rebuilding them took about 126 seconds in total and produced the
same APK and boot-file hashes. Lua 5.1 and 5.4 share a native build state
directory and took about six seconds to rebuild during the last retry.

The release reserved new revisions for 17 userspace APKs. The six optional
systemd service packages now pin the effective `systemd=262-r3` release.
The exact frozen disk image passed 11 UEFI QEMU checks, including TPM 2.0,
Passwall and the rebuilt userspace packages. The router passed the
coordinated upgrade simulation while running generation 95. Both HTTP
indexes verified against the signing key and matched the promoted hashes.

### Native generation 97 publication on 2026-12-11

Batch `native-gs2ebmiv` published the OpenWrt and feed sync with
`7.3.8-97-openwrt` and 52 new userspace APK identities. The candidate
retained the published bytes of 164 same-version APKs, including seven M2
outputs from the separate host GCC build validation. The updated upstream
Wi-Fi scripts shipped as `wifi-scripts 1.0-r3`.

UEFI QEMU booted the exact frozen disk image and verified systemd, PAM
OpenSSH, mac80211 and Realtek module loading, hostapd, and WireGuard watchdog
start and stop. The installer ISO was built from the same signed index.
The physical router passed both publication simulations while running
generation 96. Both HTTP indexes verified against the signing key and
matched the promoted hashes. The router still ran generation 96 after
publication.

### Native amd64 publication on 2026-12-14

Batch `native-zy_qit6a` published `7.3.8-105-amd64`. It supersedes
`native-ch6e7hz0` and keeps the generation 98 and 99 images available
for rollback. The candidate contained 1,630 signed APKs and retained
the existing published bytes for 133 same-version identities. Compared
with the previous active release, it introduced 83 userspace APKs, the
seven-package Linux group and wireless-regdb. The channel includes the
`kmod` utilities and no individual `kmod-*` drivers. See the
[upgrade and VM results](native-kernel-m12.md#generation-105-validation)
before migrating a legacy device. The physical router ran generation 99
and passed the coordinated upgrade simulation with 81 planned changes.
Publication did not install the upgrade on the router.

Verifying the two signed indexes alone missed HTTP 403 responses for
15 kernel-channel APKs. They had inherited `user_tmp_t` from the frozen
bundle. Restoring the configured `httpd_sys_content_t` file contexts
left the package hashes intact. All 2,168 userspace and 35 kernel-channel
downloads then matched the published hashes. The publisher now copies
the file contents into the feed directory with mode 0644, preserving
the destination's SELinux labeling. An isolated replay from the temporary
bundle reproduced the signed kernel index and served-file labels.

### Follow-up releases on 2026-12-14

The physical router subsequently adopted generation 105, with 99 as
fallback and 92 as rescue. Batch `native-sl3kwz46` updated eight identities
including the [boot and audio fixes](native-kernel-m12.md#follow-up-boot-policy).
Batch `native-jd5rrze9` updated only [base-files](base-files-upgrade.md).
Both reused generation 105 and passed the router preflight. The active
software selection on a device also depends on its installed packages and
APK world constraints.

### Native generation 106 publication on 2026-12-15

Batch `native-m6keu7xp` replaced `native-p1xv_cyi` with Linux
`7.3.9-106-amd64` and userspace built at `77fc6b9fe4`. The coordinator
retained 51 reviewed signed files. It added 78 userspace versions and
seven kernel APKs. The kernel channel kept generations 99, 105 and 106.
The router simulation planned 55 changes, reported no blockers and passed
the baseline recheck. The router was not upgraded.

Both signed indexes and all 2,256 userspace and 39 kernel-channel APKs
matched the published SHA-256 values over HTTP. See the
[M14 and M15 release checks](native-build-m14-m15-release.md) for the
frozen package selection, media checks and build reuse results.

### Loader split on 2026-12-15

Batch `native-1hapyeuq` replaced `native-m6keu7xp` and reused generation 106.
New amd64 media exclude the loader. The physical router retained a generation
92 rescue kernel, so it received `kmodloader-compat` before promotion and the
remaining 13 upgrades from the published feeds. See the
[media, recovery boot and router checks](native-kmodloader-validation.md).

## Legacy per-feed layout

The remaining examples describe the legacy per-feed layout and its historical
destination. Use them with the corresponding checkout and old build outputs.
On this branch, invoke the old build and publish wrappers with `--legacy`
and a separate legacy destination.

The former Debian build host served the earlier per-feed format at
`http://apk.example.invalid:8088`. Its system service is `lan-apk-feeds.service` and
starts automatically at boot. The `lan-apk-feeds` package (release 6 and later)
writes `/etc/apk/repositories.d/lan-local.list` with the kernel package channel
and the current userspace snapshot of all nine repositories, including `custom`:

```text
http://apk.example.invalid:8088/kernel-upgrades/packages.adb
http://apk.example.invalid:8088/current/target/packages.adb
http://apk.example.invalid:8088/current/base/packages.adb
...
```

Userspace no longer depends on the kernel. Kernel packages carry their own
modules, and the `kmod-*` packages in `target` only hold autoload configuration
(see [kernel packages](kernel-upgrade.md)). The list is regenerated at boot and
after APK transactions, including after sysupgrade restores an older list. It
replaces an older ABI-pinned list and preserves unrelated custom repositories.

The other feeds are `base`, `luci`, `packages`, `passwall_luci`,
`passwall_packages`, `taskplan`, `video`, and `custom`. Only locally built packages are
available; this is not a mirror of every upstream package.

Before release 6, the URLs contained the router's exact kernel ABI,
`<base>/abi/<kernel-abi>/<repo>/packages.adb`. The publisher still maintains
that alias for the current build's configuration ABI, so a router that has not
yet migrated keeps resolving its feeds. The ABI-namespace sections below
describe that legacy behavior and dated publication records.

On the router, use:

```sh
sudo apk update
sudo apk add --simulate PACKAGE
sudo apk add PACKAGE
```

`apk update` refreshes indexes; it does not upgrade installed packages.

For targeted `base-files` upgrades and handling protected configuration files,
see [the base-files upgrade guide](base-files-upgrade.md).

For target-native application builds, `native-build-deps` selects the library
headers, pkg-config metadata and build tools, including the Cockpit dependency
stack. `cockpit-runtime-deps` keeps the runtime dependencies of a source-installed
Cockpit in APK world. Build and publish these packages before adding them on the
device; see [native development and migration](native-development.md#原生应用依赖与-cockpit).

Kernel adoption replaces the image's exact `kernel=<abi>` pin in
`/etc/apk/world` with `kernel` and adds `linux-image-openwrt`. Existing upstream
snapshot URLs remain commented out because this firmware needs its matching
native-systemd/glibc builds.

### Publish newly built packages

VM validation is not required for routine publication without major behavior
changes or new functionality. Relevant source/package checks and all coordinated
publisher gates remain required. Major changes and new functionality need relevant
runtime validation. Record why VM checks were not run; see
[publication readiness](publication-readiness.md) for the policy and the separate
disabled scheduled-maintenance VM workflow.

Run on the build host, from this checkout, after the package build completes:

```sh
./scripts/publish-changed-feeds.sh
```

Then run `sudo apk update` on the router. To combine building and publishing,
use this instead of a separate `make` and publisher invocation:

```sh
./scripts/build-and-publish.sh -j16 V=s
```

Make arguments are forwarded unchanged; package compilation targets also work.
Publication runs only after make succeeds. Ordinary `make` keeps its existing
behavior. Source APKs and indexes under `bin/` are not modified.

When `CONFIG_OPENWRT_KERNEL_UPGRADE=y`, this command also publishes the protected
kernel channel. Full/rolling builds reuse a verified published generation when
kernel inputs (`scripts/kernel-build-inputs.py`, schema 2, excluding image/
squashfs/ISO/GRUB config keys) match (`scripts/kernel-reuse.py`, inspectable
with `--explain-kernel`). If the router already runs the reused release, the
preflight checks that the upgrade plan leaves its kernel payloads intact.
Relevant kernel, module, configuration and toolchain changes automatically
reserve a new publication sequence in
`.config` and rebuild matching modules, even if the ABI hash stays the same.
The publisher can reuse a verified published record even without local input
history. See the generation reuse guide below for the fallback and verification
rules. Both feed types pass signature, generation, completeness and immutability
preflight before publication. Userspace views are published first. The kernel channel is exposed
last. The kernel channel keeps the **three** newest publication sequences
(`KEEP_GENERATIONS = 3` in `scripts/publish-kernel-upgrade-feed.py`), including
their matching kmods, headers and trackers. Obsolete kernel snapshots are
deleted after the signed channel switches successfully. ABI-local feeds remain
unchanged. Stale build outputs are filtered rather than deleted.
See [the kernel upgrade guide](kernel-upgrade.md#build-and-publish) and
[kernel generation reuse](kernel-generation-reuse-plan.md).

In this mode, `publish-changed-feeds.sh` also handles both feed types, without
advancing the sequence. Package-only builds require a completed matching kernel
generation; kernel/module changes should use a full build so the sequence advances
when needed. Unchanged inputs also reuse the same sequence after a failed build.
There is no router installation or reboot in either wrapper. The following
ABI-specific details also describe the original behavior with the feature off.

The wrapper uses `configs/lan-apk-feeds.json` for the destination and LAN URL.
It detects the ABI from the completed build's `kernel.version` and cross-checks
the kernel APK metadata when present. With no metadata file, it reads the
single built kernel APK. Missing or inconsistent build metadata is rejected.
The config no longer pins the publisher to one router ABI. It invokes the
Python publisher
with `--incremental`. It hashes every current APK in `bin/systemd`, copies
only new/changed APKs, and signs indexes only for affected repositories.
Changes to custom package APKs update their source repository and the
projected `custom` repository together. Unchanged packages and indexes are
reused through hard links to retained snapshots; replacements always use
new inodes so older snapshots remain unchanged.

The coordinated publisher reads APK metadata in batches of up to 32 files,
with at most four concurrent `apk adbdump` processes. Results are consumed in
source order. Snapshot integrity checks hash files with four workers and
record each snapshot once before simulation, then rehash both snapshots in
the coordinator before either pointer can move. Formal publication also
rehashes each view at its own promotion boundary. The redundant rehash at
the end of simulation is omitted. No persistent metadata or mtime cache is
used. The historical per-feed coordinator also checked its configured device
even when both feeds were unchanged. Current native publication uses the
[host-only workflow](#native-publication).

On 2026-10-27, batching and parallel hashing reduced an unprofiled no-change
dry run over 1,566 build APKs (about 0.93 GiB) from 41.5 to 32.6 seconds on
this host, before removing the redundant hash passes. Feed results, snapshot
hashes, generation and router baseline matched. This measures the no-change
case; router/network time can vary.

When any package changes, the ELF ABI audit extracts and inspects every
newest userspace APK and each ledger migration alternative. Those
extractions, and the per-alternative ELF context checks, run in at most
eight forked worker processes (more workers were slower on this host because
extraction becomes I/O-bound). Results are consumed in input order and the
first failure in that order is raised, so reports match the serial check. On
2026-11-03 a one-changed-package dry run against a reflinked copy of the live
feeds (1,087 newest APKs, 47 alternatives, no router contact) dropped from
41.5 to 21.3 seconds, with an identical manifest apart from the snapshot name.

Previously published APKs are retained when a package clean removes their
build output. With no changes, the command reports `"status": "unchanged"`
and creates no snapshot. The first run against an older publication may
create a metadata-only snapshot to initialize the APK hash inventory.

To preview changes, including signature and ABI validation, use:

```sh
./scripts/publish-changed-feeds.sh --dry-run
```

The coordinated command shows a progress bar on stderr in a terminal,
including the APK scan count, current stage and elapsed time. Percentages
describe workflow stages, not an estimate of remaining time. Redirected stderr
uses one plain-text line per stage, while stdout remains the JSON result.
Use `--no-progress` to suppress this output:

```sh
./scripts/publish-changed-feeds.sh --dry-run --no-progress
```

To publish immediately after a successful package build:

```sh
make package/custom/openwrt-desktop/compile V=s &&
  ./scripts/publish-changed-feeds.sh
```

The same command works after a full successful firmware build with a new
ABI; no shell variable or `--kernel` is needed. Run the standalone publisher
after the build finishes. If an APK changes while it is copied, publication
fails before switching the active feed. `--kernel` (or a deliberately added
`config.kernel`) remains available to explicitly pin a publication. CLI
arguments override JSON defaults. Each ABI keeps its separate snapshot alias.

Output lists `changed_packages`, `affected_repositories`, and
`same_version_rebuilds`. Increase a package's `PKG_VERSION` or `PKG_RELEASE`
for reliable upgrade detection. The low-level repository publisher rejects
same-version content changes before any active feed switch. The coordinated
wrapper runs the router preflight, and APK installation is a separate step.

`scripts/diagnose-apk-rebuild.py` evaluates same-version rebuilds and reports
actions such as `reuse_published`, `allocate_release`, and
`review_before_allocate`. The incremental publisher can retain an eligible
published APK byte for byte. For conflicts eligible for a new release, both
wrappers accept `--allocate-rebuilds` to allocate an effective release and
rebuild. Use the standalone `publish-changed-feeds.sh` entry point when passing
a digest-bound `--approval` file. See [same-version APK rebuild diagnosis and
release allocation](apk-rebuild-release.md) for the command examples, decision
table and ledger rules.

When a recipe uses `configs/apk-elf-rebuilds.mk`, choose a release newer than
the allocated outputs as well as the upstream recipe release. Two input
releases may map to the same historical migration output; an upstream bump
alone does not guarantee a new effective APK version. For example, nginx
`1.30.5-r1` and `-r2` both mapped to `-r3`; the next local recipe release is
`-r4`. Preserve historical mappings for exact dependency migration.

`base-files` embeds the checkout revision and build timestamp, so its APK version
also contains the checkout-wide Git commit count and actual HEAD hash. A local
commit therefore advances the package identity even when neither the
package-local `COMMITCOUNT` nor the upstream merge-base hash changes; routine
commits no longer need recurring base-files ledger allocations. Non-Git exports
use `SOURCE_DATE_EPOCH` and the revision hash, while SDKs can retain the locked
`BASE_FILES_VERSION`. The `base-files.version` lock records the effective `VERSION`,
including any historical ledger mapping, so rootfs installation pins the exact
APK that was built. See the [base-files version validation record](base-files-version-validation.md)
and the [rolling build and VM artifact workflow](incremental-build-acceleration-validation.md).

Passwall uses the existing LuCI Git revision versioning for code and
translations independently, rather than upstream's manually maintained
version fields. Committed code or translation updates therefore get new
versions even when upstream does not bump a release. Local uncommitted
payload changes still require a new version before publication; Git revision
versioning does not describe dirty working-tree contents.

Run `python3 scripts/tests/test-apk-source-versions.py` after changing these
recipes or LuCI versioning. It checks that nginx's current and next recipe
releases advance beyond allocated identities, and uses a temporary Git
repository to verify that Passwall code and translation commits advance
their respective versions independently and remain stable between commits.

ucode interpreters, libraries and native consumers also retain their ABI
compatibility checks. APK
packaging records a shared `ucode-abi` dependency for embedded runtimes and C
modules; publication checks the newest candidates, including retained packages,
against the interpreter provider before switching the feed. This prevents a
new module set from being published with an old netifd/rpcd runtime. See the
[ucode ABI repair and deployment record](ucode-abi-repair.md) for the mechanism,
tests, migration scope and physical-router results.

New/changed APKs are verified using `public-key.pem`; affected indexes are
signed using `private-key.pem`. Architecture and every direct kernel
dependency are checked, and the kernel package must match the configured
ABI. Wrong signatures, mismatched ABIs, conflicting custom copies, changes
to previously published kernel-dependent files, and signing-key changes
are rejected before switching the active feed.

The previous full publication mode remains available:

```sh
python3 scripts/publish-lan-apk-feeds.py --config configs/lan-apk-feeds.json
```

Full mode uses the current build outputs as the complete package set. It
retains the kernel-file preservation checks, so review errors before trying
to remove any published kernel-dependent package. This low-level command is for
the legacy ABI-specific workflow; use the combined wrappers when kernel upgrades
are enabled.

Snapshots live in `/srv/openwrt-feeds/public/snapshots/`. Each successful
publication atomically switches `/srv/openwrt-feeds/public/abi/KERNEL` to the
new snapshot. Older snapshots remain available for rollback. The manifest
records package counts, index hashes, signing-key hash, and hashes of
kernel-dependent APKs. It also records all APK file hashes for incremental
comparisons. The first snapshot is `20261014T032556.250223Z`.

### Custom source and APK feed

`feeds.conf.default` registers the existing local package sources:

```text
src-link custom ../package/custom
```

The relative link target is resolved from `feeds/`, so `feeds/custom` points
at this checkout's `package/custom`. Refresh its source index with:

```sh
./scripts/feeds update custom
```

These sources are already part of this build under `package/custom`; no
additional installation links or forced overrides are needed here. Build a
package using its existing path, for example:

```sh
make package/custom/openwrt-desktop/compile V=s
```

Then run the publisher command above and `sudo apk update` on the router.
The publisher automatically includes built APKs whose signed origin starts
with `feeds/base/custom/`, `package/custom/`, or `feeds/custom/`. It collects
all split packages, regenerates a signed `custom/packages.adb`, and verifies
signatures and kernel dependencies. Existing base/feed copies are retained;
conflicting APKs with the same filename are rejected. Source registration
and the router's binary repository serve different purposes; see
[OpenWrt feeds](https://openwrt.org/docs/guide-developer/feeds).

The router's current custom feed URL is:

```text
http://apk.example.invalid:8088/current/custom/packages.adb
```

HTTP serves only APKs, signed indexes, manifests, and repository lists from
this separate publication directory, plus browsable directory indexes and
approved firmware image files. Private keys, dot entries and the build tree are
not exposed. Requests are limited to the LAN `192.0.2.0/24` and WireGuard
clients in `10.0.0.0/24` (the router forwards the `wireguard` zone to `lan`
without masquerading, so nginx sees the client address); APK signature
verification remains enabled on the router.

### Legacy ABI-pinned feeds (pre-r6 history)

Before `lan-apk-feeds` release 6 and distribution-style kernel packages
(`linux-image-<release>`), feeds were keyed per exact kernel configuration ABI
hash (`<base>/abi/<kernel-abi>/<repo>/packages.adb`). Current `lan-apk-feeds`
unconditionally writes `/kernel-upgrades/packages.adb` and `/current/<repo>/packages.adb`
to `/etc/apk/repositories.d/lan-local.list`, while the publisher retains the
legacy `public/abi/<config-abi>/` alias for unmigrated routers. `/etc/init.d/lan-apk-feeds`
and its APK post-commit hook keep `lan-local.list` synchronized without network
access and refuse to overwrite unmanaged files.

### Service, address, and rollback

The installed unit is `/etc/systemd/system/lan-apk-feeds.service`; its source
template is `configs/lan-apk-feeds.service`. Its standalone nginx configuration
is `/etc/openwrt-feeds/nginx.conf`, sourced from
`configs/lan-apk-feeds.nginx.conf`. The service runs nginx as `openwrt-feeds`, with
a read-only filesystem and a writable `/run/lan-apk-feeds` runtime directory.
It does not use the distribution `nginx.service` or its default website.

Directory URLs ending in `/` are browsable LAN/WireGuard-only indexes (for example
`http://apk.example.invalid:8088/current/base/`), so individual APKs can
be found and downloaded from a browser. Listings omit dot entries; downloads are
still limited to `*.apk`, `packages.adb`, `manifest.json`, `repositories.list`
and approved image files, and only GET/HEAD are accepted.

To install on a host with the nginx binary available:

```sh
sudo install -d -m 755 /etc/openwrt-feeds
sudo install -m 644 configs/lan-apk-feeds.nginx.conf /etc/openwrt-feeds/nginx.conf
sudo install -m 644 configs/lan-apk-feeds.service /etc/systemd/system/lan-apk-feeds.service
sudo systemctl daemon-reload
sudo systemctl enable --now lan-apk-feeds.service
```

When replacing an already running service, use `systemctl restart` after
installing the files. For configuration-only changes, run
`sudo -u openwrt-feeds nginx -t -c /etc/openwrt-feeds/nginx.conf` before
`sudo systemctl reload lan-apk-feeds.service`. Publication itself needs no reload:
nginx follows the publisher-owned snapshot symlinks on each request. Keep this
publication tree writable only by the trusted publisher; do not place symlinks
to files outside the publication tree in it. Dotfiles,
unapproved file types, and methods other than GET/HEAD are blocked. Responses
retain `Cache-Control: no-cache` and `X-Content-Type-Options: nosniff`.

```sh
sudo systemctl status lan-apk-feeds.service
sudo journalctl -u lan-apk-feeds.service
```

The router has a dedicated DHCP reservation `dhcp.apk_server` for
`02:00:00:00:00:01` at `192.0.2.165`. The build host's NetworkManager `br0`
profile pins that bridge MAC so the reservation remains valid after reboot.
The router's `dhcp.apk_feed_dns` record resolves `apk.example.invalid` to this
address for clients using the router's DNS; no public DNS record is required.
The publisher and `/etc/lan-apk-feeds.conf` use the domain name. If the server
IP changes, update the reservation, DNS record, and nginx `listen` address.
Reload DNS and restart `lan-apk-feeds.service` on the build host. When changing
the feed origin, run `sudo lan-apk-feeds-sync` on the router. Passwall's DNS
instance also reads `/tmp/hosts`; send it SIGHUP to refresh new local records
without restarting proxy connections. The feed configuration is a package
conffile and survives configuration backups; boot regenerates `lan-local.list`.

To remove this setup, first disable/remove `lan-apk-feeds` so it no longer
regenerates the list. While preserving other subsequent changes, remove
`/etc/apk/repositories.d/lan-local.list`, remove its explicit line from
`/etc/sysupgrade.conf`, remove the local custom URL from `customfeeds.list`,
and delete `dhcp.apk_server` / `dhcp.apk_feed_dns` with UCI,
commit DHCP, and reload dnsmasq. On the host, disable the server with
`sudo systemctl disable --now lan-apk-feeds.service`. Retain backups and
published snapshots until they are no longer needed.

#### Feed rollback

If only the userspace view changed, identify the retained signed userspace
snapshot that matches the active `public/kernel-upgrades` snapshot. Under the
destination's `.upgrade-publish.lock`, atomically restore `public/current` and
the corresponding legacy ABI alias if clients still use it. If the publication
also changed `public/kernel-upgrades`, use the retained publication receipts to
identify the original pair of signed snapshots. Verify their hashes, signatures
and upgrade compatibility, then restore the pair as a coordinated operation
under the same lock. See [the coordinated publication procedure](apk-upgrade-preflight.md)
for the checks and switch order.

Refresh the router's indexes with `sudo apk update` after the aliases have been
restored. The alias changes only affect what clients can download. On-device
kernel rollback is handled separately by [kernelctl](kernel-upgrade.md).

### Validation on 2026-10-14

- Published 957 signed packages in eight repositories, including 130
  kernel-dependent packages, with signatures and direct ABI dependencies checked.
- Physical-router `apk update` passed: 1028 distinct packages available
  (including installed packages not present in the current publication).
- Downloaded `kmod-tun` over LAN and passed `apk verify` using existing router keys.
- `apk add --simulate --force-reinstall kmod-tun` selected only that module.
  All published kmods were already installed on this router, so no additional
  module was installed or loaded for this validation.
- A requested wrong kernel ABI was rejected before changing the active feed.
- Private-key paths and directory listings returned HTTP 403; an unpublished
  ABI URL returned 404.
- Host service restart and a subsequent router `apk update` passed. The unit
  is enabled for boot; the host was not rebooted to test startup.
- Router boot ID, installed package list, kernel image hash, all module-file
  hashes, network configuration, and firewall configuration were unchanged.
  procd and dnsmasq remained active; LuCI HTTPS returned 200.

No router package was installed, no firmware was flashed, and the router was
not rebooted. The dedicated DHCP reservation was the only DHCP configuration change.

### Incremental publisher validation

`python3 scripts/tests/test-lan-apk-publisher.py` exercises real signed APK
fixtures in temporary build/publication directories. Eight cases cover
unchanged runs, version upgrades with retained old outputs, reuse of unaffected
indexes, same-version payload changes without mutating old snapshots,
dry-run isolation, wrong kernel dependencies, protected kernel-package
changes, unsigned APKs, and conflicting custom copies.

The real LAN publication was migrated to hash inventory schema 2 without
changing APK or index bytes. A second production run examined 957 source
APKs and reported `unchanged`; the physical router's `apk update` succeeded.
Validation artifacts are in
`/srv/openwrt-validation/incremental-feed-validation-20261014/`.

### Automatic ABI selection validation on 2026-10-14

The combined build/publish command published snapshot
`20261014T070716.050524Z` with only `base` and `custom` indexes changed (the
new helper package). It has 1,095 source APKs and 1,172 repository entries.
All nine HTTP indexes passed signature verification; the old router's alias,
manifest and all 1,033 old APK hashes stayed unchanged. A subsequent plain
publisher invocation detected the build ABI and reported `unchanged`.

Thirteen signed-APK publisher tests and eight client tests passed. The build
wrapper's success/failure gating also passed in isolation. `make -j16 V=s`
completed; the pre-existing unrelated WeeChat Kconfig cycle warning remains
unchanged, and `.config` changed only by selecting `lan-apk-feeds`.

The exact rebuilt EFI image SHA256 is `a3e7dec7bf301901bf8a9713e15a85621844d94ada81ea8191e21e27d745755c`
(581,056,418 bytes), matching `profiles.json`. Cold boot in OVMF
selected all nine matching repositories. Reinstalling the signed helper
exercised the post-commit hook. Restoring old-ABI repository files and
rebooting the VM regenerated matching URLs and retained an unrelated custom
feed. Existing systemd and desktop-kernel smoke checks, including nested
Hyper-V QEMU/libvirt, passed. The test VM was shut down.

The physical router signature-verified the same APK and simulated a
single-package installation before installing it. It remains on its old
kernel ABI; all nine old-ABI feeds refreshed successfully. Only the helper
was added to the package inventory and world. Kernel, existing kernel pin,
loaded module names, boot ID, network, firewall and DHCP hashes were
preserved. No firmware flash or router reboot occurred. The one-time local
APK checksum pin for the helper was replaced with the normal package name
without any package changes. Backups are in
`/root/lan-apk-feeds-auto-backup-20261014.t3Gk2w/config-before.tar.gz`.

Evidence: `/srv/openwrt-validation/openwrt-feed-auto-validation-20261014/`.

### nginx migration validation on 2026-10-25

The build host now runs nginx under the existing, boot-enabled
`lan-apk-feeds.service`, on the same address and port. The distribution
`nginx.service` is disabled. Access and error logs are available through
`journalctl -u lan-apk-feeds.service`.

`python3 scripts/tests/test-lan-apk-nginx.py` starts an isolated nginx with the
production template. It checks allowed files, GET/HEAD, range downloads,
LAN denial, private-file and directory denial, missing files, and atomic
snapshot alias replacement without a reload. The nginx configuration check,
systemd unit verification, live start, and graceful reload passed.

All 82 published ABI/kernel-channel indexes and a sample APK fetched from the
LAN domain matched their on-disk SHA256 hashes. The physical router refreshed
its nine ABI feeds and kernel discovery feed successfully, reporting 4,482
available packages. Its world-file hash and boot ID were unchanged.

The previous Python unit and installed script are backed up on the build host
in `/root/lan-apk-nginx-backup-20261025T134822Z/`. To restore that server:

```sh
sudo cp -a /root/lan-apk-nginx-backup-20261025T134822Z/lan-apk-feeds.service /etc/systemd/system/
sudo install -m 755 /root/lan-apk-nginx-backup-20261025T134822Z/serve-lan-apk-feeds.py /usr/local/lib/openwrt-feeds/
sudo systemctl daemon-reload
sudo systemctl restart lan-apk-feeds.service
```
